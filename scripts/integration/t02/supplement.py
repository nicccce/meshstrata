"""Targeted T02 artifact, wildcard and independent offline outbox scenarios."""

import argparse
from datetime import datetime, timezone
import gzip
import json
import os
import time

from hosts import hosts_for, quote, save
from topology import Lab, await_value, output, run_case, source_ports, using
from stage2 import encode, tomb, uid, utc


def peer(agent, mode, data=None, other=None, failure=False):
    h = agent.host
    args = [h.bin+"/test/stage2-peer", "-config", agent.config, "-mode", mode]
    if other:
        assert other.host == h
        args.extend(["-other-config", other.config, "-wrong-ca", agent.base+"/wrong-ca.pem"])
    result = output(h, args, data=data, timeout=35, check=False)
    if failure:
        assert result.returncode == 1 and any(
            marker in result.stderr for marker in (b"remote error: tls: bad certificate", b"websocket: bad handshake"))
        return None
    assert result.returncode == 0, (mode, result.returncode)
    return json.loads(result.stdout) if result.stdout else None


def artifact_probe(agent, command, mode):
    h = agent.host
    key = {name: command[source] for name, source in (
        ("TaskID", "task_id"), ("NodeID", "node_id"), ("TargetRevision", "target_revision"), ("TargetDigest", "target_digest"))}
    return json.loads(output(h, [h.bin+"/test/t02-artifact", "-config", agent.config, "-mode", mode], data=key).stdout)


def setup_probe(host, out):
    manifest = (out / "ARTIFACT-PROBE.SHA256SUMS").read_bytes()
    dst = quote(host.bin+"/test/t02-artifact")
    host.ssh(f"gzip -dc > {dst}.part && chmod 700 {dst}.part && mv {dst}.part {dst}",
             gzip.compress((out/"t02-artifact").read_bytes(), compresslevel=1), timeout=450)
    host.put(host.bin+"/test/ARTIFACT-PROBE.SHA256SUMS", manifest)
    host.ssh(f"cd {quote(host.bin+'/test')} && sha256sum -c ARTIFACT-PROBE.SHA256SUMS")


def artifact_cases(lab):
    interrupted = lab.agent(lab.host, "interrupted", materials=False)
    witness = lab.agent(lab.host, "witness", peer_ca=False, materials=False)
    known = interrupted.listener(utc(750), lab.host.free_port(), address="127.0.0.1")
    original = lab.submit([interrupted.target([known])])
    lab.start()
    interrupted.start()
    complete = lab.state_is(original, "succeeded")
    await_value(lambda: interrupted.inspect(live=True)["outbox"] == 0)
    interrupted.stop()

    uncertain = interrupted.listener(utc(750), lab.host.free_port(), address="127.0.0.1")
    task = lab.submit([interrupted.target([known, uncertain])], deadline=30)
    before = lab.start()
    first = peer(interrupted, "fetch-drop", other=witness)
    assert first["task_id"] == task
    assert lab.db("SELECT phase,fetched FROM b04_targets WHERE task_id=?", task) == [["armed", 1]]
    assert lab.db("SELECT count(*) FROM b04_results WHERE task_id=?", task) == [[0]]
    assert interrupted.inspect()["outbox"] == 0
    lab.stop(kill=True)
    after = lab.start()
    again = peer(interrupted, "fetch-drop")
    assert first == again
    binding = artifact_probe(interrupted, first, "binding")
    assert interrupted.inspect()["outbox"] == 0 and not lab.host.port_open(uncertain["port"])
    lab.event("artifact_response_drop_controller_crash_replay", task=task, node=interrupted.node,
              target_revision=first["target_revision"], target_digest=first["target_digest"],
              first_open_committed=True, tls_wrong_ca_rejected=True, other_node_status=403,
              result_rows_at_controller_kill=0, controller_pid_before=before, controller_pid_after=after,
              same_command=True, binding=binding)
    end = lab.state_is(task, "timed_out", 45)
    retry = lab.action(end, "retry", status=409)
    assert retry["error"]["code"] == "GRANT_ORIGIN_UNCERTAIN"
    replacement = interrupted.listener(utc(750), uncertain["port"], address="127.0.0.1")
    intents = [tomb(uncertain, "revoked"), tomb(known, "revoked")]
    lab.submit([interrupted.target([replacement], tombs=intents)], kind="cleanup", error="PORT_IN_USE")
    lab.start()
    cleanup = lab.submit([interrupted.target([], tombs=intents)], kind="cleanup", deadline=90)
    lab.start()
    interrupted.start()
    await_value(lambda: source_ports(lab, known) == [["released"]], 70)
    assert source_ports(lab, uncertain) == [["pending_cleanup"]]
    assert lab.task(cleanup)["nodes"][0]["cleanup"] == "pending"
    uses = lab.db("SELECT origin_task_id FROM b04_grants WHERE identity_id=?", uncertain["authorization"]["identity_id"])
    assert uses == [[task]]
    lab.event("ambiguous_origin_partial_cleanup", original=task, cleanup=cleanup,
              retained_origin=uses[0][0], retry=retry["error"]["code"],
              known=source_ports(lab, known)[0][0], unknown=source_ports(lab, uncertain)[0][0],
              port_reuse_rejected="PORT_IN_USE")

    fallback = lab.agent(lab.other, "fallback")
    item = fallback.listener(utc(650), 28443)
    replacement_task = lab.submit([fallback.target([item])])
    lab.start()
    fallback.start()
    lab.state_is(replacement_task, "succeeded")
    lab.probe(fallback, item)
    lab.event("independent_authorized_recovery", original=task, replacement=replacement_task,
              node=fallback.node, port=item["port"], old_port_state=source_ports(lab, uncertain)[0][0])

    drained = await_value(lambda: fallback.inspect(live=True)["outbox"] == 0)
    assert drained
    prior = lab.project(replacement_task, fallback)
    rows = lab.db("SELECT CAST(payload AS TEXT) FROM b04_results WHERE task_id=? AND node_id=? AND sequence=?",
                  replacement_task, fallback.node, prior["sequence"])
    result = json.loads(rows[0][0])
    fallback.stop()
    before = lab.db("SELECT count(*) FROM b04_results")
    for mode in ("replay", "conflict", "wrong-digest"):
        peer(fallback, mode, data=result)
    assert lab.db("SELECT count(*) FROM b04_results") == before
    lab.event("exact_receipt_and_conflict", task=replacement_task, sequence=prior["sequence"],
              payload_digest=prior["result_digest"], replay_receipt=True, conflict_without_receipt=True,
              wrong_digest_without_receipt=True, persisted_rows_before=before[0][0], persisted_rows_after=before[0][0])
    fallback.start()
    sockets = fallback.host.control_sockets(fallback.process[0])
    assert sockets
    rev = fallback.details()["revision"]
    removed = lab.api.write(f"/api/v1/nodes/{fallback.node}/remove",
                            dict(expected_revision=rev, idempotency_key=uid("remove")), status=202)
    await_value(lambda: not (sockets & fallback.host.control_sockets(fallback.process[0])))
    assert lab.task(removed["task_id"])["nodes"][0]["cleanup"] == "pending"
    fallback.stop()
    peer(fallback, "fetch-drop", failure=True)
    artifact_denial = artifact_probe(fallback, result, "removed")
    lab.event("node_removal", node=fallback.node, removal=removed["task_id"], old_ws_closed=True,
              old_certificate_control_denied=True, artifact_denied=artifact_denial, cleanup="pending")

    # Explicitly cancel an offline, unfetched node's publication using the
    # authenticated management action, with a never-opened grant.
    cancel_entry = witness.listener(utc(480), witness.host.free_port(), address="127.0.0.1")
    cancel = lab.submit([witness.target([cancel_entry])])
    lab.start()
    lab.action(lab.task(cancel), "cancel")
    lab.state_is(cancel, "cancelled")
    lab.event("management_cancel", task=cancel, fetched=lab.db("SELECT fetched FROM b04_targets WHERE task_id=?", cancel)[0][0])


def wildcard(lab):
    agent = lab.agent(lab.other, "wildcard", materials=False)
    port = 28443
    item = agent.listener(utc(120), port, address="0.0.0.0")
    task = lab.submit([agent.target([item])])
    # The production failure path may stop its kernel quickly. Observe only
    # this instance's bound port and inode while the Agent attempts activation.
    target = agent.host
    record = agent.runtime+"/process/kernel-process.json"
    porthex = f"{port:04X}"
    script = rf'''
    i=0
    while [ "$i" -lt 60 ]; do
      pid=$(sed -n 's/.*"PID":\([0-9][0-9]*\).*/\1/p' {quote(record)} 2>/dev/null)
      case "$pid" in
        ''|0) ;;
        *[!0-9]*) exit 2 ;;
        *)
          if [ "$(readlink /proc/$pid/exe)" = {quote(target.bin+'/mihomo')} ]; then
            ids=$(for f in /proc/$pid/fd/*; do readlink "$f" 2>/dev/null; done)
            for table in tcp tcp6 udp udp6; do
              awk '$2 ~ /:{porthex}$/ {{print $2,$4,$10}}' /proc/$pid/net/$table 2>/dev/null |
              while read -r addr state inode; do
                case "$ids" in *"socket:[$inode]"*)
                  printf '%s %s %s %s %s\n' "$pid" "$table" "$addr" "$state" "$inode";;
                esac
              done
            done
          fi;;
      esac
      i=$((i+1))
      sleep 0.08
    done
    '''
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=1) as pool:
        witness = pool.submit(target.ssh, script, None, 20, False)
        lab.start()
        agent.start()
        outcome = lab.state_is(task, "failed")
        raw = witness.result().stdout.decode()
    save(target.out / f"wildcard-{lab.ident}-private.txt", raw)
    rows = sorted({tuple(line.split()[1:4]) for line in raw.splitlines() if len(line.split()) == 5})
    lab.event("ipv4_wildcard_reproduction", task=task, node=agent.node, agent=agent.host.label, port=port,
              expected_address="0.0.0.0", expected_transports=["tcp", "udp"],
              captured_owned_sockets=rows, task_result=outcome["nodes"][0])
    agent.stop()
    agent.stop_kernel()


def batch(lab, lifetime):
    agent = lab.agent(lab.host, "batch", materials=False)
    agent.start()
    expires = utc(lifetime)
    cutoff = datetime.fromisoformat(expires).timestamp()
    active = []
    origins = []
    # 51 origins x 2 actual restriction results = 102. The final separate
    # origin with 33 grants exercises the per-result split independently.
    for count in [1]*51 + [33]:
        added = []
        for _ in range(count):
            chosen = agent.host.free_port()
            while chosen in {l["port"] for l in active + added}:
                chosen = agent.host.free_port()
            item = agent.listener(expires, chosen, address="127.0.0.1")
            item.update(transport="tcp", business_udp=False)
            added.append(item)
        active.extend(added)
        task = lab.submit([agent.target(active)], deadline=min(180, cutoff-time.time()-6))
        lab.start()
        lab.state_is(task, "succeeded", 120)
        origins.append(task)
        if len(origins) in (1, 10, 20, 30, 40, 51, 52):
            lab.status()
            lab.event("bulk_source_progress", source_tasks=len(origins), listeners=len(active), task=task,
                      expires=expires, remaining_to_expiry_seconds=round(cutoff-time.time(), 2))
    await_value(lambda: agent.inspect(live=True)["outbox"] == 0)
    assert lab.db("SELECT count(DISTINCT origin_task_id),count(*) FROM b04_grants WHERE node_id=?", agent.node) == [[52, 84]]
    lab.stop()
    time.sleep(max(0, cutoff-time.time()+0.5))
    draft = await_value(lambda: (p if (p := agent.inspect(live=True))["outbox"] >= 106 else None), 100)
    agent.stop()
    frozen = agent.inspect()
    assert frozen["outbox"] == draft["outbox"] == 106 and frozen["tombstones"] == 84, frozen
    assert lab.db("SELECT count(*) FROM b04_restrictions WHERE node_id=?", agent.node) == [[0]]
    lab.event("bulk_independent_offline_events", agent=agent.host.label, node=agent.node, source_tasks=origins,
              confirmed_origin_count=52, outbox=frozen["outbox"], tombstones=frozen["tombstones"],
              controller_restrictions_before=0, expires=expires)
    lab.start()
    agent.start()
    await_value(lambda: agent.inspect(live=True)["outbox"] == 0, 120)
    result = lab.db("""SELECT b.task_id,b.sequence,b.cleanup_state,b.payload_digest,length(b.payload),
                              count(r.identity_id)
                       FROM b04_results b JOIN b04_restrictions r USING(task_id,node_id,sequence)
                       WHERE b.node_id=? GROUP BY b.task_id,b.sequence ORDER BY b.received_at""", agent.node)
    assert len(result) == 106 and {r[0] for r in result} == set(origins)
    assert sorted((r[2], r[5]) for r in result if r[0] == origins[-1]) == [
        ("confirmed", 1), ("confirmed", 32), ("pending", 1), ("pending", 32)]
    assert lab.db("SELECT state,count(*) FROM b04_ports WHERE node_id=? GROUP BY state", agent.node) == [["released", 84]]
    assert lab.db("SELECT count(*) FROM b04_references WHERE node_id=? AND identity_id IS NOT NULL AND released_at IS NULL",
                  agent.node) == [[0]]
    lab.event("bulk_drained", agent=agent.host.label, outbox=0, count=len(result), results=result,
              known_count_limit_per_hello=100, actual_hello_frames_captured=False,
              size_column_definition="canonical result JSON bytes", released_ports=84, active_identity_references=0)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("run")
    p.add_argument("case", choices=["deploy-helper", "artifact", "wildcard", "batch"])
    p.add_argument("--controller", choices=["ubuntu", "alpine", "both"], default="both")
    p.add_argument("--lifetime", type=int, default=520)
    args = p.parse_args()
    os.umask(0o077)
    out, hosts = hosts_for(args.run, "-" + args.case)
    try:
        if args.case == "deploy-helper":
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=2) as pool:
                list(pool.map(lambda h: setup_probe(h, out), hosts))
            return
        for i, host in enumerate(hosts):
            if args.controller not in ("both", host.label):
                continue
            lab = Lab(host, hosts[1-i], out, suffix={"artifact": "r", "wildcard": "w", "batch": "g"}[args.case])
            try:
                lab.prepare()
                if args.case == "batch":
                    run_case(lab, batch, args.lifetime)
                else:
                    run_case(lab, artifact_cases if args.case == "artifact" else wildcard)
            finally:
                lab.close()
    finally:
        for host in hosts:
            host.close_master()


if __name__ == "__main__":
    main()
