#!/usr/bin/env python3
"""Real original signed schema12 cold archive, independently kept for new-tool compatibility."""
import argparse
import contextlib
import json
from pathlib import Path
import sys
import threading
import time
import traceback

sys.dont_write_bytecode = True
from preflight import ROOT, package, sha
from checks import cold_database
from recovery import Tool
from seed import load
from isolate import enter, launch, write

BASE = ROOT / '.local/b16rc-delivery/meshstrata-b16-local-rc1/roles'
KEY_SHA = '9f76c35df648cd579e126ca5ec32bb39aeeb18c14d0c856258588b5c0e2e2678'
INDEX_SHA = '7babec439ec1add1fcf2f41645e91f41bfbdb9bb5ce6ea97cfd96d8b10a94e29'
TOOL_SHA = 'e3eeefac70b1e6ebb73c1441c8da071751d01816f7fedd70f76bd8a21a2dcc21'


def inputs():
    release = package(dict(directory=str(BASE / 'node'), trust_key=str(BASE / 'node/review-key.pub'),
        trust_key_sha256=KEY_SHA, sha256sums_sha256=INDEX_SHA), 12)
    binary = BASE / 'recovery/meshstrata-recovery'
    assert sha(binary) == TOOL_SHA
    return dict(release=release, recovery=dict(path=str(binary), sha256=TOOL_SHA),
                controller=dict(path=str(BASE / 'node/meshstrata-controller'),
                                sha256=sha(BASE / 'node/meshstrata-controller')))


def inside(index):
    descriptor, out = enter(index)
    approved = descriptor['approved']
    lib = load('legacy_recovery_q1a', 'scripts/integration/i04q1a/local.py').lib
    source = out / 'source'; source.mkdir(mode=0o700)
    run = lib.Run(source, Path(approved['controller']['path']), Path('/unused-agent'), Path('/unused-kernel'))
    server = lib.TCP(('127.0.0.1', 0), lib.Echo)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    run.echo, run.proxies = '127.0.0.1:' + str(server.server_address[1]), {}
    for name in ('archives', 'keys', 'cli'): (out / name).mkdir(mode=0o700)
    tool = Tool(approved['recovery'], approved['release'], out / 'cli', descriptor['ram'])
    phase, failure, proof = 'ordinary_schema12_Controller', None, dict(approved=approved)
    began = time.monotonic()
    try:
        run.start_controller()
        assert sha(Path('/proc', str(run.cp.p.pid), 'exe')) == approved['controller']['sha256']
        source_config = run.ccfg
        source_state = Path(json.loads(source_config.read_text())['state_dir'])
        source_db = source_state / 'controller.db'
        run.cp.stop()
        proof['source_schema'] = cold_database(source_db, 12)
        original_db_sha = sha(source_db)
        key, archive, target = out / 'keys/recovery.key', out / 'archives/schema12.msb', out / 'old-tool-restored'
        phase = 'original_signed_tool_schema12_cold_backup'
        tool.run('keygen', ['-output', key])
        proof['backup'] = tool.backup(archive, key, source_config)
        assert proof['backup']['components'] == 1
        phase = 'original_signed_tool_empty_target_restore'
        proof['restore'] = tool.restore(archive, key, target)
        assert proof['restore']['admin_sessions_invalidated']
        assert cold_database(target / 'controller/state/controller.db', 12) == proof['source_schema']
        assert sha(source_db) == original_db_sha
        phase = 'restored_schema12_normal_HTTPS_login'
        run.ccfg = target / 'controller/config.json'
        run.cp = run.launch(run.controller, run.ccfg, 'schema12-restored')
        lib.wait_for(lambda: run.http.raw('GET', '/readyz', authenticated=False)[2] == 200, 15)
        run.http.api('GET', '/api/v1/auth/session', status=(401,))
        run.login()
        assert run.http.api('GET', '/api/v1/auth/session')['csrf_token']
        run.cp.stop()
        assert cold_database(target / 'controller/state/controller.db', 12)['schema'] == list(range(1,13))
        write(out / 'private-baseline.json', dict(origin=run.origin,password=run.password,
            source_config=str(source_config),source_state=str(source_state),key=str(key),archive=str(archive),
            old_restored_target=str(target),controller=approved['controller']))
        proof.update(old_session_rejected=True,normal_password_login=True,source_unchanged=True,
            new_recovery_binary_used=False,archive_sha256=sha(archive),cli_calls=tool.calls)
        phase = 'legacy_original_CLI_pass_new_tool_compatibility_pending'
    except BaseException as error:
        failure = dict(first_step=phase,type=type(error).__name__)
        (out / 'private-traceback.txt').write_text(traceback.format_exc())
    finally:
        with contextlib.suppress(Exception): run.close()
        server.shutdown();server.server_close()
        proof['all_registered_processes_exited'] = all(p.p.poll() is not None for p in run.processes)
        record = dict(result='fail' if failure else 'pass_legacy_original_CLI',failure=failure,
            phase=phase,seconds=time.monotonic()-began,proof=proof,new_tool_schema12_compatibility=False,
            schema15_recovery_tested=False)
        write(index / 'result.json',record);write(out / 'result.json',record)
        print(json.dumps(dict(result=record['result'],failure=failure)),flush=True)
    return 1 if failure else 0


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run',type=Path,required=True);parser.add_argument('--inside',action='store_true')
    args=parser.parse_args()
    if args.inside:return inside(args.run.resolve())
    approved=inputs()
    return launch(__file__,args.run,dict(approved=approved))


if __name__=='__main__':raise SystemExit(main())
