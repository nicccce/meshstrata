"""Run the fixed ordinary T02 binaries in both real-host role assignments."""

import argparse
import base64
from contextlib import contextmanager
import hashlib
import http.client
import ipaddress
import json
import os
from pathlib import Path
import secrets
import ssl
import sys
import time
import traceback
import uuid

from hosts import API, COMMIT, hosts_for, quote, save, stamp, wait

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from stage2 import Agent as BundleBuilder, digest, encode, tomb, uid, utc

TEMPLATE_SERVER = "t02.invalid"
CONTROLLER = "meshstrata-controller"
AGENT = "meshstrata-agent"


def output(host, argv, data=None, timeout=45, check=True):
    return host.ssh("GOMAXPROCS=1 " + " ".join(map(quote, argv)),
                    data=encode(data) if data is not None else None, timeout=timeout, check=check)


def proc_rows(host, proc):
    return [json.loads(line) for line in host.get(proc[1] + ".log").splitlines()]


def command_ready(host, proc):
    result = host.ssh("head -1 " + quote(proc[1] + ".log"), check=False)
    if result.stdout.startswith(b"{"):
        return json.loads(result.stdout)
    return None


def await_value(fn, seconds=40):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            value = fn()
            if value:
                return value
        except (OSError, ssl.SSLError, http.client.HTTPException):
            pass
        time.sleep(0.15)
    raise AssertionError("condition timed out")


def get_pid(host, state):
    path = state + "/runtime/process/kernel-process.json"
    return int(json.loads(host.get(path))["PID"])


def using(host, pid, binary):
    exe = host.ssh(f"readlink /proc/{pid}/exe", check=False).stdout.decode().strip()
    return exe == host.bin + "/" + binary


class Lab:
    def __init__(self, controller, peer, out, suffix=""):
        self.host, self.other, self.out = controller, peer, out
        self.ident = ("u" if controller.label == "ubuntu" else "a") + suffix
        self.root = controller.root + "/" + self.ident
        self.state = self.root + "/controller"
        self.config = self.root + "/controller.json"
        self.keys = self.root + "/keys"
        self.control = f"https://{controller.address}:9443"
        self.origin = f"https://{controller.address}:8443"
        self.process = None
        self.api = None
        self.agents = []
        self.records = []
        self.kernel_dirs = []
        self.result_path = out / f"topology-{controller.label}{suffix}.json"
        self.timeline = out / f"timeline-{controller.label}{suffix}.jsonl"

    def event(self, case, **data):
        item = dict(case=case, at=utc(), **data)
        self.records.append(item)
        save(self.result_path, self.records)
        print(f"{self.host.label} {case}", flush=True)

    def prepare(self):
        for host in (self.host, self.other):
            host.ssh(f"mkdir -m 700 {quote(host.root+'/'+self.ident)}")
        key = self.keys
        cfg = dict(state_dir=self.state, log_level="info", listen_address="0.0.0.0:8443",
                   secure=dict(tls_cert_file=key+"/web-cert.pem", tls_key_file=key+"/web-key.pem",
                               web_ca_file=key+"/web-ca.pem", current_key_id="t02",
                               key_files={"t02": key+"/master.key"},
                               allowed_origins=["https://127.0.0.1:8443", self.origin],
                               bootstrap_file=key+"/bootstrap.json", control_listen_address="0.0.0.0:9443",
                               controller_url=self.control, server_names=[self.host.address, "127.0.0.1"]))
        self.host.put(self.config, cfg)
        self.host.run_cli("controller", "prepare-local", self.config)
        self.ca = self.host.get(key+"/web-ca.pem")
        self.api = API(self.host.address, 8443, self.ca)
        self.start()
        ca_meta = self.host.ssh("openssl x509 -in " + quote(key + "/web-cert.pem") + " -noout -dates -fingerprint -sha256").stdout.decode()
        self.api.request("/healthz")
        self.api.request("/api/v1/tasks", status=401, authenticated=False)
        credentials = dict(username="admin", password=secrets.token_urlsafe(27))
        self.api.request("/api/v1/auth/initialize", credentials, 403)
        self.host.run_cli("controller", "initialize-admin", self.config, encode(credentials))
        self.host.ssh("rm " + quote(key+"/bootstrap-proof"))
        del cfg["secure"]["bootstrap_file"]
        self.host.put(self.config, cfg)
        self.api.login(credentials)
        issue = self.issue(self.host, "guards")
        self.api.request("/api/v1/nodes", issue, 403)
        self.api.request("/api/v1/nodes", issue, 403, {"X-CSRF-Token": "wrong"})
        self.api.request("/api/v1/nodes", issue, 403,
                         {"X-CSRF-Token": self.api.csrf, "Origin": "https://wrong.invalid"})
        self.event("admin_https", certificate=ca_meta.splitlines(), verified_san=True, anonymous=401,
                   missing_bootstrap=403, bad_origin=403, missing_csrf=403, bad_csrf=403)

    def start(self):
        assert self.process is None
        self.process = self.host.launch(CONTROLLER, self.ident+"-controller", ["run", "-config", self.config])
        wait(lambda: self.api.request("/readyz", authenticated=False))
        return self.process[0]

    def stop(self, kill=False):
        if self.process:
            if kill:
                self.host.signal(self.process, "KILL")
                assert self.host.exit_status(self.process) == 137
            else:
                assert self.host.stop(self.process) == 0
            self.process = None

    def issue(self, host, name):
        return dict(expected_revision=0, idempotency_key=uid("create"), role="node",
                    connection_mode="direct", name=f"t02-{self.ident}-{name}",
                    control_address=host.address, proxy_address=host.address)

    def agent(self, host, name, *, peer_ca=True, materials=True):
        material = self.api.write("/api/v1/nodes", self.issue(host, name))
        a = Agent(self, host, name, material)
        self.agents.append(a)
        a.enroll(material, peer_ca=peer_ca, materials=materials)
        return a

    def db(self, sql, *args):
        result = output(self.host, [self.host.bin + "/test/hostprobe", "db", self.state + "/controller.db"],
                        {"sql": sql, "args": args})
        return json.loads(result.stdout)

    def task(self, task_id):
        return self.api.request("/api/v1/tasks/" + task_id)

    def state_is(self, task_id, state, seconds=60):
        def done():
            task = self.task(task_id)
            if task["state"] == state:
                return task
            assert task["state"] in ("queued", "running"), ("unexpected terminal task", task)
            return None
        return await_value(done, seconds)

    def action(self, task, action, status=202, headers=True):
        url = f"/api/v1/tasks/{task['id']}/{action}"
        body = dict(expected_revision=task["revision"], idempotency_key=uid(action))
        return self.api.write(url, body, status) if headers else self.api.request(url, body, status)

    def submit(self, targets, kind="publish", *, deadline=180, error=None, stop=True):
        plan = dict(mutation=dict(expected_revision=1, idempotency_key=uid("submit")),
                    plan=dict(kind=kind, subject=dict(id=uid("release"), revision=1),
                              deadline=utc(deadline), nodes=targets))
        if stop:
            self.stop()
        submitted = self.host.run_cli("controller", "submit-release", self.config, encode(plan), error=error)
        if submitted:
            task = submitted["task_id"]
            with self.timeline.open("a") as stream:
                stream.write(json.dumps({"at": utc(), "task": task, "kind": kind,
                                         "targets": [target["node_id"] for target in targets]}) + "\n")
            return task
        return None

    def project(self, task, agent):
        rows = self.db("""SELECT a.target_revision,a.target_digest,n.artifact_digest,n.effective_digest,
                                  r.sequence,r.received_at,r.payload_digest,CAST(r.payload AS TEXT)
                           FROM b04_artifacts a JOIN b04_node_state n USING(node_id)
                           JOIN b04_results r USING(task_id,node_id)
                           WHERE a.task_id=? AND a.node_id=? AND r.verification='verified'""", task, agent.node)
        assert len(rows) == 1, rows
        revision, target, artifact, effective, seq, received, sha, payload = rows[0]
        assert digest(payload.encode()) == sha
        assert target == artifact and target != effective
        assert json.loads(payload)["effective_digest"] == effective
        return dict(target_revision=revision, target_digest=target, controller_artifact_digest=artifact,
                    controller_effective_digest=effective, sequence=seq, received_at=received, result_digest=sha)

    @contextmanager
    def client(self, server, listener, *, wrong=False):
        peer = self.other if server.host == self.host else self.host
        base = peer.root + "/" + self.ident + "/" + uid("client")
        peer.ssh("mkdir -m 700 " + quote(base))
        self.kernel_dirs.append((peer, base))
        raw = listener["credential"]
        protocol = listener["protocol"]
        item = dict(name="selected", type=protocol, server=server.host.address, port=listener["port"], udp=True)
        if protocol == "ss2022":
            item.update(type="ss", cipher=listener["cipher"], password=raw["password"])
            if wrong:
                item["password"] = base64.b64encode(secrets.token_bytes(16)).decode()
        elif protocol in ("trojan", "hysteria2"):
            item.update(password=secrets.token_urlsafe(25) if wrong else raw["password"],
                        sni=TEMPLATE_SERVER, fingerprint=server.cert_fingerprint, **{"skip-cert-verify": False})
        elif protocol == "vless":
            item.update(uuid=str(uuid.uuid4()) if wrong else raw["uuid"], tls=True, flow="xtls-rprx-vision",
                        servername=TEMPLATE_SERVER, **{"client-fingerprint": "chrome",
                           "reality-opts": {"public-key": server.reality_pub, "short-id": listener["short_ids"][0]}})
        else:
            raise AssertionError(protocol)
        path = base + "/client.json"
        for attempt in range(3):
            port = peer.free_port()
            peer.put(path, {"socks-port": port, "bind-address": "127.0.0.1", "allow-lan": False,
                            "mode": "rule", "log-level": "warning", "tun": {"enable": False},
                            "dns": {"enable": False}, "proxies": [item], "rules": ["MATCH,selected"]})
            proc = peer.launch("mihomo", self.ident + "-" + protocol + "-client", ["-d", base, "-f", path])
            try:
                wait(lambda: peer.port_open(port, proc[0]), seconds=6)
                break
            except AssertionError:
                peer.stop(proc)
                log = peer.get(proc[1] + ".log")
                if b"address already in use" not in log or attempt == 2:
                    raise
                self.event("probe_fixture_bind_retry", host=peer.label, protocol=protocol,
                           client_port=port, known_address_in_use=True)
        try:
            yield peer, f"127.0.0.1:{port}", proc
        finally:
            peer.stop(proc)
            peer.ssh("rm -f " + quote(path))

    def probe(self, server, listener):
        for wrong in (False, True):
            with self.client(server, listener, wrong=wrong) as (host, socks, proc):
                result = json.loads(output(host, [host.bin+"/test/hostprobe", "probe"],
                                           dict(socks=socks, tcp=server.echo["tcp"],
                                                udp=server.echo["udp"] if not wrong else "")).stdout)
                if not wrong:
                    valid = result
                else:
                    denied = result["tcp"] == "closed"
                    if listener["protocol"] == "hysteria2":
                        raw = host.get(proc[1] + ".log")
                        denied = b"authentication failed, status code: 404" in raw
                    bad = {"observation": result["tcp"], "explicit_denial": denied, "at": result["at"]}
        self.event("public_protocol", server=server.host.label, client=self.other.label if server.host == self.host else self.host.label,
                   protocol=listener["protocol"], public_port=listener["port"], identity=listener["authorization"]["identity_id"],
                   tcp=valid["tcp"], business_udp=valid["udp"], timestamps=[valid["at"], bad["at"]],
                   bad_credentials=bad, passed=valid["tcp"] == "echo_matched" and valid["udp"] and bad["explicit_denial"])
        assert valid["tcp"] == "echo_matched" and valid["udp"] and bad["explicit_denial"] and bad["observation"] != "echo_matched"

    def status(self):
        for host in (self.host, self.other):
            root = quote(host.bin)
            raw = host.ssh(f"""
                date -u +%FT%TZ
                sed -n '/^MemAvailable:/p' /proc/meminfo
                sed -n '/^oom_kill /p' /proc/vmstat
                for f in /proc/[0-9]*/exe; do
                    p=$(readlink "$f" 2>/dev/null)
                    case "$p" in {root}/*)
                        echo "$f ${{p##*/}}"
                        sed -n '/^VmRSS:/p; /^VmHWM:/p' "${{f%/exe}}/status" 2>/dev/null ;;
                    esac
                done
            """, check=False).stdout
            with (host.out / f"rss-{self.ident}.txt").open("ab") as log:
                log.write(raw)

    def close(self):
        failures = []
        for a in reversed(self.agents):
            try:
                a.stop()
            except Exception as exc:
                failures.append(f"{a.name} stop: {exc}")
        try:
            self.stop()
        except Exception as exc:
            failures.append(f"Controller stop: {exc}")
        for a in reversed(self.agents):
            if a.prepared:
                try:
                    a.stop_kernel()
                except Exception as exc:
                    failures.append(f"{a.name} kernel stop: {exc}")
        for host in (self.host, self.other):
            for proc in reversed(host.processes):
                if using(host, proc[0], proc[2]):
                    try:
                        host.stop(proc)
                    except Exception as exc:
                        failures.append(f"{host.label} {proc[2]} {proc[0]}: {exc}")
        self.event("topology_cleanup", errors=failures)
        assert not failures


class Agent(BundleBuilder):
    def __init__(self, lab, host, name, material):
        self.lab, self.host, self.name, self.node = lab, host, name, material["node_id"]
        self.base = host.root + "/" + lab.ident + "/" + name
        self.state = self.base + "/s"
        self.runtime = self.state + "/runtime"
        self.config = self.base + "/agent.json"
        self.process = None
        self.prepared = False
        self.order = 0
        self.echo = None

    def enroll(self, material, *, peer_ca, materials):
        h = self.host
        peer = self.lab.other if h == self.lab.host else self.lab.host
        route = h.ssh(f"ip -4 route get {quote(peer.address)}").stdout.decode().split()
        self.bind_address = str(ipaddress.IPv4Address(route[route.index("src")+1]))
        h.ssh("mkdir -m 700 " + quote(self.base))
        ca, token = self.base+"/node-ca.pem", self.base+"/token"
        h.put(ca, material["ca_pem"])
        h.put(token, material["token"])
        url = material["controller_url"] if h != self.lab.host else "https://127.0.0.1:9443"
        self.value = dict(state_dir=self.state, log_level="info",
                          control=dict(mode="runtime", controller_url=url, ca_file=ca,
                                       ca_fingerprint=material["ca_fingerprint"], node_id=self.node, token_file=token),
                          runtime=dict(mihomo_binary=h.bin+"/mihomo"))
        if peer_ca:
            wrong_ca = self.base + "/wrong-ca.pem"
            h.put(wrong_ca, self.lab.ca)
            wrong_cfg = self.base + "/wrong-ca.json"
            wrong = dict(self.value["control"], ca_file=wrong_ca)
            wrong.pop("ca_fingerprint")
            h.put(wrong_cfg, dict(self.value, state_dir=self.base+"/wrong-ca-state", control=wrong))
            h.run_cli("agent", "enroll", wrong_cfg, error="enrollment")
        h.put(self.config, self.value)
        h.run_cli("agent", "enroll", self.config)
        h.ssh("rm " + quote(token))
        del self.value["control"]["token_file"]
        h.put(self.config, self.value)
        h.run_cli("agent", "prepare-runtime", self.config)
        self.prepared = True
        before = h.digest(self.runtime+"/checkpoint.key")
        h.run_cli("agent", "prepare-runtime", self.config, error="agent control dependency unavailable")
        assert h.digest(self.runtime+"/checkpoint.key") == before
        if materials:
            self.install_materials()
        self.lab.event("runtime_prepared", agent=h.label, node=self.node, agent_role=self.name,
                       transport="verified loopback mTLS" if h == self.lab.host else "verified public mTLS",
                       wrong_ca_rejected=peer_ca, repeat_key_unchanged=True)

    def install_materials(self):
        h = self.host
        cert, key, reality = [dict(id=uid(prefix), purpose=purpose) for prefix, purpose in (
            ("cert", "tls_certificate"), ("key", "tls_private_key"), ("reality", "reality_private_key"))]
        self.materials = cert, key, reality

        def path(ref):
            return self.runtime + "/config/materials/" + ref["id"] + "." + ref["purpose"]

        cert_path, key_path, reality_path = map(path, self.materials)
        h.ssh("set -e; openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -days 1 "
              f"-subj /CN={TEMPLATE_SERVER} -addext subjectAltName=DNS:{TEMPLATE_SERVER} "
              f"-out {quote(cert_path)} -keyout {quote(key_path)}; chmod 600 {quote(cert_path)} {quote(key_path)}")
        self.cert_fingerprint = hashlib.sha256(h.ssh(f"openssl x509 -in {quote(cert_path)} -outform DER").stdout).hexdigest()
        self.reality_pub = json.loads(output(h, [h.bin+"/test/hostprobe", "reality", reality_path]).stdout)
        self.value["runtime"]["materials"] = list(self.materials)
        h.put(self.config, self.value)
        proc = h.launch("test/hostprobe", self.lab.ident+"-"+self.name+"-echo", ["echo"],
                        encode(dict(cert=cert_path, key=key_path)))
        self.echo = await_value(lambda: command_ready(h, proc), 8)

    def details(self):
        return self.lab.api.request("/api/v1/nodes/" + self.node)

    def wait_online(self):
        wait(lambda: self.details()["control"] == "online", seconds=55)

    def start(self, online=True):
        assert self.process is None
        self.process = self.host.launch(AGENT, self.lab.ident+"-"+self.name+"-agent", ["run", "-config", self.config])
        if online:
            self.wait_online()
        return self.process[0]

    def stop(self, kill=False):
        if self.process:
            if kill:
                self.host.signal(self.process, "KILL")
                assert self.host.exit_status(self.process) == 137
            else:
                assert self.host.stop(self.process) == 0
            self.process = None

    def stop_kernel(self):
        self.host.run_cli("agent", "stop-runtime", self.config)

    def pid(self):
        return get_pid(self.host, self.state)

    def inspect(self, live=False):
        h = self.host
        state = self.state
        if live:
            state = self.base + "/" + uid("snapshot")
            dst = quote(state+"/runtime/checkpoint")
            src = self.runtime + "/checkpoint"
            h.ssh(f"set -e; mkdir -m 700 -p {dst}; cp {quote(self.runtime+'/checkpoint.key')} {quote(state+'/runtime/')}; "
                  f"cp {quote(src+'/initialized.aead')} {quote(src+'/checkpoint.aead')} {dst}")
        try:
            raw = output(h, [h.bin+"/test/stage2-inspect", "-state", state, "-node", self.node]).stdout
            return json.loads(raw)
        finally:
            if live:
                h.ssh(f"rm -f {quote(state+'/runtime/checkpoint/initialized.aead')} "
                      f"{quote(state+'/runtime/checkpoint/checkpoint.aead')} {quote(state+'/runtime/checkpoint.key')}")

    def listener(self, expires_at, fixed_port, protocol="ss2022", address=None):
        listener = super().listener(expires_at, fixed_port)
        listener["listener_id"] = uid("listener")
        listener["address"] = address or self.bind_address
        if protocol == "ss2022":
            return listener
        cert, key, reality = self.materials
        listener.update(protocol=protocol, transport="udp" if protocol == "hysteria2" else "tcp", cipher="")
        if protocol in ("trojan", "hysteria2"):
            listener.update(certificate=cert, private_key=key)
            listener["credential"]["password"] = secrets.token_urlsafe(25)
        elif protocol == "vless":
            listener.update(reality_key=reality, reality_destination=self.echo["tls"],
                            server_names=[TEMPLATE_SERVER], short_ids=[secrets.token_hex(8)])
            listener["credential"].update(password="", uuid=str(uuid.uuid4()))
        return listener


def wait_checkpoint(agent, predicate, seconds=25):
    def observe():
        cp = agent.inspect(live=True)
        return cp if predicate(cp) else None
    return await_value(observe, seconds)


def matches(state, phase, task):
    value = state["checkpoint"].get(phase)
    return value is not None and value["task_id"] == task


def source_ports(lab, entry):
    return lab.db("SELECT DISTINCT state FROM b04_ports WHERE identity_id=?", entry["authorization"]["identity_id"])


def public_release(lab, a, b):
    expires = utc(1800)
    specs = [(28443, "ss2022"), (28444, "trojan"), (28445, "vless"), (28446, "hysteria2")]
    live = {agent: [agent.listener(expires, port, protocol) for port, protocol in specs] for agent in (a, b)}
    a.start()
    targets = [a.target(live[a], deps=[b]), b.target(live[b])]
    lab.submit(targets, stop=False, error="already in use")
    task = lab.submit(targets)
    assert lab.db("SELECT fetched FROM b04_targets WHERE task_id=?", task) == [[0], [0]]
    pid = lab.start()
    a.wait_online()
    blocked = lab.db("SELECT phase,fetched FROM b04_targets WHERE task_id=? AND node_id=?", task, a.node)
    assert blocked == [["queued", 0]]
    lab.action(lab.task(task), "cancel", status=403, headers=False)
    lab.event("durable_submission_and_dag_offline", task=task, controller_pid=pid, upstream=blocked,
              store_unfetched_before_restart=True, cancel_without_csrf=403)
    b.start()
    done = lab.state_is(task, "succeeded")
    assert all(node["applied"] and node["verification"] == "verified" for node in done["nodes"])
    order = lab.db("SELECT node_id,received_at FROM b04_results WHERE task_id=? AND verification='verified' ORDER BY received_at", task)
    assert [row[0] for row in order] == [b.node, a.node] and order[0][1] < order[1][1]
    for agent in (b, a):
        projection = lab.project(task, agent)
        old = agent.pid()
        agent.stop()
        observed = agent.inspect()
        assert matches(observed, "Verified", task)
        assert observed["checkpoint"]["Verified"]["effective_digest"] == projection["controller_effective_digest"]
        assert observed["outbox"] == 0 and using(agent.host, old, "mihomo")
        agent.start()
        new = agent.pid()
        assert old == new
        lab.event("verified_target_and_same_pid_adoption", task=task, agent=agent.host.label, node=agent.node,
                  task_state=done["state"], projection=projection,
                  agent_effective=observed["checkpoint"]["Verified"]["effective_digest"],
                  receipt_outbox=observed["outbox"], kernel_pid_before=old, kernel_pid_after=new)
    lab.event("dag_verified_order", task=task, downstream_first=order)
    for agent in (b, a):
        for listener in live[agent]:
            try:
                lab.probe(agent, listener)
            except Exception as exc:
                with (lab.out / f"{lab.host.label}-public-probe-private-error.log").open("a") as log:
                    traceback.print_exc(file=log)
                lab.event("public_protocol_failure", agent=agent.host.label, protocol=listener["protocol"],
                          error=type(exc).__name__)
        lab.status()
    return task, live


def expiry(lab, agent, retained):
    # Two independent Trojan Listeners on the same production kernel.
    short = agent.listener(utc(28), 38443, "trojan")
    keep = next(item for item in retained if item["protocol"] == "trojan")
    task = lab.submit([agent.target([*retained, short])])
    lab.start()
    lab.state_is(task, "succeeded")
    project = lab.project(task, agent)
    pid = agent.pid()
    with lab.client(agent, short) as (source, old, _), lab.client(agent, keep) as (_, good, _):
        holder = source.launch("test/hostprobe", lab.ident+"-ttl-hold", ["hold"],
                               encode(dict(old=old, keep=good, target=agent.echo["tcp"],
                                           expiry=short["authorization"]["expires_at"])))
        await_value(lambda: command_ready(source, holder), 8)
        before = lab.process[0]
        lab.stop(kill=True)
        assert source.exit_status(holder, seconds=65) == 0
        started, result = proc_rows(source, holder)
        assert result["old"] == "closed" and result["retained"] == "echo_matched"
        assert result["fresh_old"] == "closed"
        assert not agent.host.port_open(short["port"]) and agent.pid() == pid
        assert source_ports(lab, short) == [["reserved"]]
        offline = agent.inspect(live=True)
        assert offline["outbox"] >= 1
        after = lab.start()
        await_value(lambda: source_ports(lab, short) == [["released"]], 65)
        records = lab.db("""SELECT b.sequence,b.cleanup_state,b.payload_digest,r.effective_digest
                            FROM b04_results b JOIN b04_restrictions r USING(task_id,node_id,sequence)
                            WHERE r.identity_id=? ORDER BY b.sequence""", short["authorization"]["identity_id"])
        assert [row[1] for row in records] == ["pending", "confirmed"]
        post = lab.db("SELECT artifact_digest,effective_digest FROM b04_node_state WHERE node_id=?", agent.node)[0]
        assert post[0] == project["target_digest"] and post[1] != project["controller_effective_digest"]
        lab.event("controller_offline_ttl", task=task, node=agent.node, agent=agent.host.label,
                  controller_pid_before=before, controller_pid_after=after, maintained_kernel_pid=pid,
                  streams_opened=started, streams_after_expiry=result, offline_outbox=offline["outbox"],
                  restriction_results=records, artifact_digest=post[0], effective_digest=post[1],
                  final_port_state="released")
    tombstone = tomb(short, "expired")
    # The normal management rollback creates a distinct artifact. Explicit source
    # identity continuity is preserved when that artifact is filtered.
    rollback = lab.action(lab.task(task), "rollback")["task_id"]
    done = lab.state_is(rollback, "succeeded")
    assert all(node["rollback"] == "confirmed" for node in done["nodes"])
    assert not agent.host.port_open(short["port"])
    replacement = agent.listener(utc(1000), short["port"], "trojan")
    reused = lab.submit([agent.target([*retained, replacement], tombs=[tombstone])])
    lab.start()
    lab.state_is(reused, "succeeded")
    assert agent.host.port_open(replacement["port"])
    lab.probe(agent, replacement)
    lab.event("rollback_and_reuse", original=task, rollback=rollback, reuse=reused, port=replacement["port"],
              old_identity=short["authorization"]["identity_id"], new_identity=replacement["authorization"]["identity_id"])
    return [*retained, replacement]


def cold_expiry(lab, agent, retained):
    short = agent.listener(utc(22), agent.host.free_port(), address="127.0.0.1")
    task = lab.submit([agent.target([*retained, short])])
    lab.start()
    lab.state_is(task, "succeeded")
    old_pid = agent.pid()
    agent.stop()
    agent.stop_kernel()
    lab.stop()
    from datetime import datetime
    end = datetime.fromisoformat(short["authorization"]["expires_at"]).timestamp()
    time.sleep(max(0, end-time.time()+1.2))
    assert not using(agent.host, old_pid, "mihomo")
    agent.start(online=False)
    await_value(lambda: agent.host.port_open(retained[0]["port"]))
    assert not agent.host.port_open(short["port"])
    new_pid = agent.pid()
    cp = agent.inspect(live=True)
    assert new_pid != old_pid and cp["tombstones"] >= 1 and cp["outbox"] >= 1
    lab.start()
    await_value(lambda: source_ports(lab, short) == [["released"]], 65)
    lab.event("cold_offline_ttl", task=task, agent=agent.host.label, kernel_pid_before=old_pid, kernel_pid_after=new_pid,
              outbox_before_controller=cp["outbox"], retained_ready_before_control=True, expired_port_closed=True)


def foreign_and_reject(lab, a, b, live):
    port = b.host.free_port()
    holder = b.host.launch("test/hostprobe", lab.ident+"-foreign", ["listener", "tcp4", f"127.0.0.1:{port}"])
    await_value(lambda: command_ready(b.host, holder), 8)
    conflict = b.listener(utc(600), port, address="127.0.0.1")
    task = lab.submit([a.target(live[a], deps=[b]), b.target([*live[b], conflict])])
    pid = b.pid()
    try:
        lab.start()
        terminal = lab.state_is(task, "failed")
        downstream = next(item for item in terminal["nodes"] if item["node_id"] == b.node)
        assert downstream["verification"] == "failed" and downstream["rollback"] == "confirmed", downstream
        assert lab.db("SELECT fetched FROM b04_targets WHERE task_id=? AND node_id=?", task, a.node) == [[0]]
        assert using(b.host, holder[0], "test/hostprobe") and b.host.port_open(port)
        retry = lab.action(terminal, "retry", status=409)
        assert retry["error"]["code"] == "GRANT_ORIGIN_UNCERTAIN"
        lab.event("foreign_tcp_and_dag_failure", task=task, agent=b.host.label, holder_pid=holder[0],
                  fixed_port=port, upstream_fetched=0, retry=retry["error"]["code"], kernel_pid_before=pid,
                  kernel_pid_after=b.pid(), rollback=downstream["rollback"])
    finally:
        b.host.stop(holder)
    assert not b.host.port_open(port)

    reject = lab.submit([b.target(live[b], reject=True)])
    lab.start()
    terminal = lab.state_is(reject, "failed")
    node = terminal["nodes"][0]
    assert node["verification"] == "failed" and node["rollback"] == "confirmed"
    lab.event("reject_failed_and_verified_rollback", task=reject, agent=b.host.label, result=node)


def runtime_failclosed(lab, agent, retained):
    h = agent.host
    agent.stop()
    old = agent.pid()
    key = agent.runtime+"/checkpoint.key"
    saved = key+".t02-original"
    before = h.digest(key)
    checkpoint = agent.runtime+"/checkpoint/checkpoint.aead"
    csave = checkpoint+".t02-original"
    for case, path, original, error, corrupt in (
        ("missing_key", key, saved, "runtime checkpoint key unavailable", None),
        ("wrong_key", key, saved, "CHECKPOINT_INVALID_OR_WRONG_KEY", bytes(32)),
        ("bad_checkpoint", checkpoint, csave, "CHECKPOINT_INVALID_OR_WRONG_KEY", b"t02 invalid ciphertext"),
    ):
        h.ssh(f"mv {quote(path)} {quote(original)}")
        try:
            if corrupt is not None:
                h.put(path, corrupt)
            h.run_cli("agent", "run", agent.config, error=error)
            assert not using(h, old, "mihomo")
            assert not h.port_open(retained[0]["port"])
            lab.event(case, agent=h.label, owned_pid=old, process_stopped=True)
        finally:
            h.ssh(f"mv -f {quote(original)} {quote(path)}")
        agent.start()
        assert h.port_open(retained[0]["port"])
        old = agent.pid()
        agent.stop()
    assert h.digest(key) == before
    cfg = agent.base+"/downgrade.json"
    h.put(cfg, dict(state_dir=agent.state, control=dict(agent.value["control"], mode="control_only")))
    h.run_cli("agent", "run", cfg, error="runtime state requires runtime mode")
    lab.event("runtime_mode_downgrade_denied", agent=h.label)
    agent.start()


def crash_boundaries(lab, a, retained):
    h = a.host
    def new_listener():
        item = a.listener(utc(900), h.free_port(), address="127.0.0.1")
        retained.append(item)
        return item
    candidate = new_listener()
    task = lab.submit([a.target(retained)])
    old = a.pid()
    h.ssh(f'test "$(readlink /proc/{old}/exe)" = {quote(h.bin+"/mihomo")} && kill -STOP {old}')
    try:
        lab.start()
        wait_checkpoint(a, lambda cp: matches(cp, "Candidate", task))
        killed = a.process[0]
        a.stop(kill=True)
        offline = a.inspect()
        assert matches(offline, "Candidate", task) and not matches(offline, "Applied", task)
    finally:
        h.ssh(f'test "$(readlink /proc/{old}/exe)" = {quote(h.bin+"/mihomo")} && kill -CONT {old}')
    a.start()
    lab.state_is(task, "succeeded")
    assert a.pid() != old
    lab.event("sigkill_candidate", task=task, node=a.node, killed_agent_pid=killed,
              kernel_pid_before=old, kernel_pid_after=a.pid(), applied_at_kill=False,
              recovered=lab.project(task, a))

    new_listener()
    task = lab.submit([a.target(retained)])
    lab.start()
    wait_checkpoint(a, lambda cp: matches(cp, "Applied", task) and not matches(cp, "Verified", task))
    killed = a.process[0]
    a.stop(kill=True)
    offline = a.inspect()
    assert matches(offline, "Applied", task) and not matches(offline, "Verified", task)
    assert lab.db("SELECT count(*) FROM b04_results WHERE task_id=?", task) == [[0]]
    a.start()
    lab.state_is(task, "succeeded")
    lab.event("sigkill_applied", task=task, node=a.node, killed_agent_pid=killed,
              result_count_at_kill=0, recovered=lab.project(task, a))

    last = new_listener()
    task = lab.submit([a.target(retained)])
    cp_pid = lab.start()
    await_value(lambda: h.port_open(last["port"]), 35)
    lab.host.signal(lab.process, "STOP")
    try:
        wait_checkpoint(a, lambda cp: cp["outbox"] and matches(cp, "Verified", task))
        killed = a.process[0]
        a.stop(kill=True)
        offline = a.inspect()
        assert matches(offline, "Verified", task) and offline["outbox"] > 0
        assert lab.db("SELECT count(*) FROM b04_results WHERE task_id=?", task) == [[0]]
        lab.stop(kill=True)
    finally:
        if lab.process and using(lab.host, cp_pid, CONTROLLER):
            lab.host.signal(lab.process, "CONT")
    a.start(online=False)
    lab.start()
    lab.state_is(task, "succeeded")
    await_value(lambda: a.inspect(live=True)["outbox"] == 0, 60)
    lab.event("sigkill_verified_outbox", task=task, node=a.node, killed_agent_pid=killed,
              killed_controller_pid=cp_pid, outbox_at_kill=offline["outbox"], outbox_after=0,
              recovered=lab.project(task, a))


def run_case(lab, fn, *args):
    try:
        return fn(lab, *args)
    except Exception as exc:
        with (lab.out / f"{lab.host.label}{lab.ident}-{fn.__name__}-private-error.log").open("a") as stream:
            traceback.print_exc(file=stream)
        lab.event("case_failure", name=fn.__name__, error=type(exc).__name__)
        # A negative case can leave the Controller deliberately stopped.
        if not lab.process:
            lab.start()
        for agent in lab.agents:
            if not agent.process and agent.prepared:
                agent.start()
        return None


def topology(controller, peer, out, args):
    lab = Lab(controller, peer, out, args.suffix)
    try:
        lab.prepare()
        a = lab.agent(controller, "local")
        b = lab.agent(peer, "remote")
        _, live = public_release(lab, a, b)
        if not args.baseline:
            continued = run_case(lab, expiry, b, live[b])
            if continued:
                live[b] = continued
            run_case(lab, foreign_and_reject, a, b, live)
            run_case(lab, cold_expiry, a, live[a])
            run_case(lab, runtime_failclosed, b, live[b])
            run_case(lab, crash_boundaries, a, live[a])
        assert lab.db("PRAGMA foreign_key_check") == []
        assert lab.db("SELECT count(*) FROM schema_migrations") == [[7]]
        lab.status()
        lab.event("integrity", schema_migrations=7, foreign_key_violations=0)
    except Exception:
        with (out / f"topology-{controller.label}{args.suffix}-private-error.log").open("a") as log:
            traceback.print_exc(file=log)
        lab.event("topology_aborted")
    finally:
        lab.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run")
    parser.add_argument("--controller", choices=["ubuntu", "alpine", "both"], default="both")
    parser.add_argument("--baseline", action="store_true", help="only authorize and publish the baseline")
    parser.add_argument("--suffix", choices=["", "2", "3", "4"], default="")
    args = parser.parse_args()
    os.umask(0o077)
    out, hosts = hosts_for(args.run)
    try:
        for i, controller in enumerate(hosts):
            if args.controller in (controller.label, "both"):
                topology(controller, hosts[1-i], out, args)
    finally:
        for host in hosts:
            host.close_master()


if __name__ == "__main__":
    main()
