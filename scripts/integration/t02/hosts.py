"""T02 host supervision, fixed artifact verification and IPv4 preflight."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import ipaddress
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "t01"))
from audit import listening
from remote import API, Host as T01Host, KEY, ROOT, quote, save, stamp, wait
from transport import summarize

COMMIT = "e31787e9d75da298d73c6950852b497ea279d3f5"
FIXED = ROOT / ".local/stage2-artifacts" / COMMIT
TCP = [9443, 28443, 28444, 28445, 38443]
UDP = [28443, 28446, 38443]
BUILD_TCP = [8443, 9443, 38443]
BUILD_UDP = [38443]

INVENTORY = r"""
date -u +%FT%TZ
. /etc/os-release
printf 'platform=%s version=%s\n' "$ID" "$VERSION_ID"
uname -mr
cat /proc/1/comm
if command -v rc-status >/dev/null; then rc-status --runlevel; fi
head -4 /proc/meminfo
df -Pk /root /tmp
sed -n '/^oom_kill /p' /proc/vmstat
cat /sys/fs/cgroup/memory.events 2>/dev/null || true
(ss -H -lntup || netstat -lntup) 2>/dev/null
"""

class Host(T01Host):
    def __init__(self, label, address, run, out, socket_tag=""):
        super().__init__(label, str(ipaddress.IPv4Address(address)), run, out)
        self.root = "/root/" + run
        self.bin = self.root + "/bin"
        self.master = f"/tmp/{run}-{label}{socket_tag}.sock"
        self.ssh_options = [
            "ssh", "-i", KEY, "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes",
            "-o", "StrictHostKeyChecking=yes", "-o", "ConnectTimeout=10",
            "-o", "ControlMaster=auto", "-o", "ControlPersist=20",
            "-o", f"ControlPath={self.master}", "-o", "ServerAliveInterval=10",
            "-o", "ServerAliveCountMax=3",
        ]

    def ssh(self, command, data=None, timeout=60, check=True):
        result = subprocess.run(
            [*self.ssh_options, "root@" + self.address, "umask 077; " + command],
            input=data, stdin=subprocess.DEVNULL if data is None else None,
            capture_output=True, timeout=timeout,
        )
        if result.returncode and result.stderr:
            with (self.out / "ssh-errors.log").open("ab") as log:
                log.write(result.stderr + b"\n")
        if check and result.returncode:
            raise AssertionError(f"{self.label}: remote command exit {result.returncode}")
        return result

    def close_master(self):
        if Path(self.master).exists():
            result = subprocess.run(
                [*self.ssh_options, "-O", "exit", "root@" + self.address],
                capture_output=True, timeout=10,
            )
            assert result.returncode == 0 or not Path(self.master).exists()
        if Path(self.master).exists():
            wait(lambda: not Path(self.master).exists(), seconds=5)

    def port_open(self, port, pid=None):
        match = f'awk \'$2 ~ /:{port:04X}$/ && $4 == "0A" {{print $10}}\''
        if pid is None:
            return bool(self.ssh(f"{match} /proc/net/tcp /proc/net/tcp6", check=False).stdout.strip())
        result = self.ssh(
            f'for ino in $({match} /proc/{pid}/net/tcp /proc/{pid}/net/tcp6 2>/dev/null); do '
            f'for f in /proc/{pid}/fd/*; do test "$(readlink "$f" 2>/dev/null)" = "socket:[$ino]" && exit 0; done; done; exit 1',
            check=False,
        )
        return result.returncode == 0

    def free_port(self):
        return int(self.ssh(f"{quote(self.bin+'/test/hostprobe')} free-port").stdout)

    def verify(self, phase):
        raw = self.ssh(
            f"set -e; cd {quote(self.bin)}; sha256sum -c SHA256SUMS; "
            f'test "$(cat COMMIT)" = {COMMIT}; '
            "./meshstrata-controller version > ../controller-version.check; "
            "./meshstrata-agent version > ../agent-version.check; "
            "cmp ../controller-version.check controller-version.json; "
            "cmp ../agent-version.check agent-version.json; ./mihomo -v; "
            "cd test; sha256sum -c SHA256SUMS"
        ).stdout
        for relative in ("SHA256SUMS", "test/SHA256SUMS"):
            assert self.get(self.bin + "/" + relative) == (FIXED / relative).read_bytes()
        save(self.out / f"verify-{phase}.txt", raw)
        return raw

    def launch(self, binary, name, args, data=None):
        if not re.fullmatch(r"[a-zA-Z0-9_.-]+", name):
            raise ValueError("invalid process label")
        base = self.root + "/evidence/" + name + "-" + str(time.time_ns())
        argv = " ".join(quote(x) for x in [self.bin + "/" + binary, *args])
        if data is not None:
            self.put(base + ".stdin", data)
        source = quote(base + ".stdin") if data is not None else "/dev/null"
        inner = (
            f"export GOMAXPROCS=1; {argv} < {source} & p=$!; "
            f'echo "$p" > {quote(base+".pid")}; wait "$p"; echo "$?" > {quote(base+".exit")}'
        )
        self.ssh(f"nohup sh -c {quote(inner)} > {quote(base+'.log')} 2>&1 < /dev/null &")
        wait(lambda: self.ssh("test -s " + quote(base + ".pid"), check=False).returncode == 0)
        proc = (int(self.get(base + ".pid")), base, binary)
        self.processes.append(proc)
        return proc

    def signal(self, proc, name):
        pid, _, binary = proc
        exe = self.bin + "/" + binary
        self.ssh(f'test "$(readlink /proc/{pid}/exe)" = {quote(exe)} && kill -{name} {pid}')

    def exit_status(self, proc, seconds=15):
        _, base, _ = proc
        wait(lambda: self.ssh("test -s " + quote(base + ".exit"), check=False).returncode == 0, seconds=seconds)
        return int(self.get(base + ".exit"))

    def stop(self, proc):
        pid, base, binary = proc
        if self.ssh(f'test "$(readlink /proc/{pid}/exe)" = {quote(self.bin+"/"+binary)}', check=False).returncode == 0:
            self.signal(proc, "TERM")
        return self.exit_status(proc)

    def run_cli(self, component, action, config, data=None, error=None):
        binary = self.bin + "/meshstrata-" + component
        result = self.ssh(
            "GOMAXPROCS=1 " + " ".join(map(quote, [binary, action, "-config", config])),
            data, check=False,
        )
        save(self.out / f"{component}-{action}-{time.time_ns()}.log", result.stdout + result.stderr)
        if error is not None:
            assert result.returncode == 1 and error.encode() in result.stderr, (self.label, component, action)
            return {}
        assert result.returncode == 0, (self.label, component, action, result.returncode)
        return json.loads(result.stdout)


def hosts_for(run, socket_tag=""):
    if not re.fullmatch(r"t02-[a-z0-9]{4,16}", run):
        raise ValueError("use a unique short t02- name")
    out = ROOT / ".local" / run
    ips = re.findall(r"^\|\s*`(\d+\.\d+\.\d+\.\d+)`\s*\|", (ROOT / ".local/test-servers.md").read_text(), re.M)
    assert len(ips) == len(set(ips)) == 2
    return out, [Host(label, addr, run, out, socket_tag) for label, addr in zip(("ubuntu", "alpine"), ips)]


def deploy(host, archive):
    snapshot = host.ssh(INVENTORY).stdout
    assert f"platform={host.label} ".encode() in snapshot and b"x86_64" in snapshot
    save(host.out / "inventory-before-private.txt", snapshot)
    assert not any(int(p.rsplit(":", 1)[1]) in set(TCP + UDP + BUILD_TCP) for _, p in listening(snapshot.decode())
                   if p.rsplit(":", 1)[1].isdigit()), f"{host.label} planned port occupied"
    host.ssh(f"set -e; mkdir -m 700 {quote(host.root)}; mkdir -m 700 {quote(host.bin)} {quote(host.root+'/evidence')}")
    host.ssh(f"tar -xzf - -C {quote(host.bin)}", archive, timeout=900)
    host.verify("deploy")
    return host.label


def netargs(tcp, udp):
    return ["-tcp", ",".join(map(str, tcp)), "-udp", ",".join(map(str, udp))]


def preflight(hosts, out):
    servers = []
    results = []
    try:
        jobs = []
        for source, dest in ((hosts[0], hosts[1]), (hosts[1], hosts[0])):
            build_ip = dest.ssh('printf "%s" "$SSH_CONNECTION"').stdout.decode().split()[0]
            ipaddress.IPv4Address(build_ip)
            ports = sorted(set(TCP + BUILD_TCP))
            server = dest.launch("test/netprobe", "transport-listener", [
                "-mode", "server", "-duration", "60s",
                "-allow", ",".join(["127.0.0.1", source.address, build_ip]),
                *netargs(ports, UDP),
            ])
            servers.append((dest, server))
            wait(lambda: b'"event":"ready"' in dest.get(server[1] + ".log"), seconds=8)
            jobs += [(dest, dest, "loopback", "127.0.0.1", ports, UDP),
                     (source, dest, "public-peer", dest.address, TCP, UDP),
                     (None, dest, "public-build", dest.address, BUILD_TCP, BUILD_UDP)]

        def run(job):
            source, dest, scope, address, tcp, udp = job
            args = ["-target", address, *netargs(tcp, udp)]
            if source:
                argv = " ".join(map(quote, [source.bin + "/test/netprobe", *args]))
                result = source.ssh(argv, timeout=18)
                label = source.label
            else:
                result = subprocess.run([FIXED / "test/netprobe", *args], capture_output=True, timeout=18)
                label = "build"
            save(dest.out / f"transport-{scope}-{label}-private.jsonl", result.stdout + result.stderr)
            return summarize(result.stdout, label, dest.label, scope, result.returncode)

        with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
            results = list(pool.map(run, jobs))
        return results
    finally:
        for dest, server in servers:
            dest.stop(server)
            save(dest.out / "transport-listener-private.jsonl", dest.get(server[1] + ".log"))
        save(out / "preflight.json", results)


def helpers(host, out):
    test_dir = host.bin + "/test"
    for name in ("hostprobe", "storage.test"):
        payload = gzip.compress((out / name).read_bytes(), compresslevel=1)
        path = quote(test_dir + "/" + name)
        host.ssh(f"gzip -dc > {path}.part && chmod 700 {path}.part && mv {path}.part {path}",
                 payload, timeout=450)
    manifest = (out / "HELPERS.SHA256SUMS").read_bytes()
    host.put(test_dir + "/HELPERS.SHA256SUMS", manifest)
    host.ssh(f"cd {quote(test_dir)} && sha256sum -c HELPERS.SHA256SUMS && ./hostprobe pidfd")
    return {"host": host.label, "separate_helper_hashes": True, "pidfd_open_and_signal_zero": True}


def modules(host, out):
    bin_dir = host.bin + "/test"
    tests = [
        ("runtime.test", "^Test(RealMihomoRuntime|OfflineExpiryClockFloorReplayAndRenewal|LongFetchPreemptedByExpiryAndRecovery|FalseReloadSuccessAndRollbackFailure|HelloPagesByCountAndWireBytes|RestrictionsBatchedByOriginalTask)$"),
        ("storage.test", "^TestI02UpgradePreservesStageOneRelationships$"),
    ]
    records = []
    for name, regex in tests:
        log = host.root + "/evidence/" + name + ".log"
        r = host.ssh(f"B05_MIHOMO_BINARY={quote(host.bin+'/mihomo')} GOMAXPROCS=1 "
                     f"{quote(bin_dir+'/'+name)} -test.v -test.run {quote(regex)} -test.timeout 6m > {quote(log)} 2>&1",
                     timeout=420, check=False)
        raw = host.get(log)
        save(host.out / (name + "-private.log"), raw)
        lines = [line.strip() for line in raw.decode(errors="replace").splitlines()
                 if line.lstrip().startswith(("--- PASS:", "--- FAIL:", "--- SKIP:"))]
        records.append({"test": name, "exit": r.returncode, "subtests": lines, "at": stamp()})
    return records


def audit(host):
    raw = host.ssh(INVENTORY).stdout
    save(host.out / "inventory-after-private.txt", raw)
    before = (host.out / "inventory-before-private.txt").read_text()
    scan = f"""
    for f in /proc/[0-9]*/exe; do
        p=$(readlink "$f" 2>/dev/null)
        case "$p" in {quote(host.bin)}/*) echo "$f $p";; esac
    done
    """
    active = host.ssh(scan).stdout
    unix = host.ssh("cat /proc/net/unix").stdout
    assert not active and (host.root + "/").encode() not in unix, f"{host.label}: active test processes or sockets"
    host.ssh(f'find {quote(host.root)} -type s -exec rm -- {{}} +')
    host.verify("final")
    after = raw.decode()
    assert listening(before) == listening(after), f"{host.label}: host listeners changed"
    status = host.ssh(f"stat -c '%a:%u' {quote(host.root)}; du -sk {quote(host.root)}").stdout.decode().splitlines()
    assert status[0] == "700:0"
    host.close_master()
    return {"processes": 0, "active_unix": 0, "same_listener_endpoints": True,
            "root_mode": "0700", "artifact_verification": True, "ssh_master_closed": True,
            "oom_kill_before": before.split("oom_kill ", 1)[1].splitlines()[0],
            "oom_kill_after": after.split("oom_kill ", 1)[1].splitlines()[0]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run")
    parser.add_argument("phase", choices=["deploy", "preflight", "helpers", "modules", "audit"])
    args = parser.parse_args()
    os.umask(0o077)
    out, hosts = hosts_for(args.run)
    try:
        if args.phase == "deploy":
            archive = (out / "artifacts.tar.gz").read_bytes()
            with ThreadPoolExecutor(max_workers=2) as pool:
                result = list(pool.map(lambda host: deploy(host, archive), hosts))
        elif args.phase == "preflight":
            result = preflight(hosts, out)
        elif args.phase == "helpers":
            with ThreadPoolExecutor(max_workers=2) as pool:
                result = list(pool.map(lambda host: helpers(host, out), hosts))
        elif args.phase == "modules":
            with ThreadPoolExecutor(max_workers=2) as pool:
                result = dict(zip((host.label for host in hosts), pool.map(lambda host: modules(host, out), hosts)))
        else:
            result = {host.label: audit(host) for host in hosts}
        save(out / f"{args.phase}-result.json", result)
        print(json.dumps(result))
    finally:
        for host in hosts:
            host.close_master()


if __name__ == "__main__":
    main()
