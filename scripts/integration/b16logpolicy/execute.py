"""Real same-candidate lifecycle acceptance; invoked only inside an owned netns."""
import contextlib
import datetime
import json
import os
from pathlib import Path
import signal
import ssl
import subprocess
import sys
import threading
import time
import traceback

from contract import PolicyAPI, SETTINGS
from disk import limits, public, snapshot
from fixture import enroll, lib, make
from load import tls_errors
from preflight import ROOT, sha


def write(path, value):
    path.write_text(json.dumps(value, indent=2) + '\n')
    path.chmod(0o600)


def execute(index):
    descriptor = json.loads((index / 'input.json').read_text())
    out, inputs = Path(descriptor['out']), descriptor['inputs']
    assert out.parent == Path('/tmp') and out.name.startswith('meshstrata-b16logpolicy-')
    assert (out / 'owner.json').read_bytes() == (index / 'owner.json').read_bytes()
    assert os.readlink('/proc/self/ns/net') != descriptor['host_net']
    subprocess.run(['ip', 'link', 'set', 'lo', 'up'], check=True)
    run = make(inputs, out)
    server = lib.TCP(('127.0.0.1', 0), lib.Echo)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    run.echo, run.proxies = '127.0.0.1:' + str(server.server_address[1]), {}
    phase, failure, browser = 'ordinary_HTTPS_Controller_and_Agent', None, None
    proof = dict(artifacts={k: v for k, v in inputs.items() if k not in ('assets', 'dist')}, stages=[])
    began = time.monotonic()
    sequence = 0

    def stage(name, **values):
        nonlocal phase
        phase = name
        if values:
            proof['stages'].append(dict(stage=name, **values))
        print(json.dumps(dict(stage=name)), flush=True)

    def ui(action, **fields):
        nonlocal sequence, browser
        sequence += 1
        folder = out / ('%02d-' % sequence + action)
        folder.mkdir(mode=0o700)
        metadata = dict(root=str(ROOT), output=str(folder), origin=run.origin,
            password=run.password, web_cert=str(out / 'browser-tls/web.pem'), assets=inputs['assets'],
            node_id=node['id'], action=action, session_file=str(out / 'browser-session.json'), **fields)
        write(folder / 'input.json', metadata)
        environment = dict(os.environ,
            TMPDIR=descriptor['browser_temp'],
            LD_LIBRARY_PATH=str(ROOT / '.local/browser-check/libs/usr/lib/x86_64-linux-gnu'),
            FONTCONFIG_FILE=str(ROOT / '.local/browser-check/fonts.conf'))
        log = (folder / 'browser.log').open('wb')
        browser = subprocess.Popen(['node', str(Path(__file__).with_name('journey.mjs')), str(folder / 'input.json')],
            env=environment, stdout=log, stderr=log, start_new_session=True)
        try:
            if action == 'conflict':
                lib.wait_for(lambda: (folder / 'loaded.json').exists() or browser.poll() is not None, 30)
                assert (folder / 'loaded.json').exists(), 'browser failed before conflict handoff'
                fresh = api.settings()
                winning = dict(fresh['policy'], level='error')
                changed = api.save(winning, fresh['revision'])
                write(folder / 'concurrent-write.json', changed)
                write(folder / 'continue.json', dict(ready=True))
            assert browser.wait(timeout=60) == 0, 'real Settings Logs UI failed'
        finally:
            log.close()
        observed = json.loads((folder / 'browser-result.json').read_text())
        proof['stages'].append(dict(stage='UI_' + action, matched_assets=len(observed['assets']),
            writes=sum(row['method'] != 'GET' for row in observed['requests']), idle_no_refresh=True))
        reply = folder / 'response.json'
        return json.loads(reply.read_text()) if reply.exists() else None

    def files(component):
        state = node['state'] if component == 'agent' else controller_state
        return snapshot(state, component)

    def restart_agent():
        node['process'].stop()
        node['process'] = run.launch(run.agent, node['config'], 'agent-restart-' + str(len(run.processes)))
        assert sha(Path('/proc', str(node['process'].p.pid), 'exe')) == inputs['roles']['agent']['sha256']
        lib.wait_for(lambda: run.cli(run.agent, 'healthcheck', node['config']) is None, 10)

    def controller_ready():
        return run.http.raw('GET', '/readyz', authenticated=False)[2] == 200

    def local_policy():
        reply = subprocess.run([str(run.agent), 'healthcheck', '-config', str(node['config'])],
                               capture_output=True, timeout=5)
        assert reply.returncode == 0
        return json.loads(reply.stdout)['log_policy']

    try:
        run.start_controller()
        prior_error = run.proxy_server.handle_error
        def proxy_error(request, address):
            kind = sys.exc_info()[0]
            if kind and issubclass(kind, (BrokenPipeError, ConnectionResetError, ssl.SSLEOFError)):
                proof['browser_cancelled_response_writes'] = proof.get('browser_cancelled_response_writes', 0) + 1
                return
            prior_error(request, address)
        run.proxy_server.handle_error = proxy_error
        node = enroll(run, out)
        controller_cfg = json.loads(run.ccfg.read_text())
        controller_state = Path(controller_cfg['state_dir'])
        api = PolicyAPI(run.http, node['id'])
        proof['frontend_mode'] = run.frontend_mode
        proof['actual_executables'] = {role: sha(Path('/proc', str(proc), 'exe')) for role, proc in (
            ('controller', run.cp.p.pid), ('agent', node['process'].p.pid))}
        assert all(proof['actual_executables'][role] == inputs['roles'][role]['sha256'] for role in ('controller', 'agent'))
        initial = api.settings()
        assert initial['configured'] is False
        # Enrollment's normal first synchronization may still own the policy
        # slot. Read its receipt rather than racing it with an extra refresh.
        initial_node = lib.wait_for(lambda: (value if (value := api.node_status()).get('actual') else None), 12)
        assert initial_node['actual']['source'] == 'startup_config'
        stage('startup_baseline_not_overridden', configured=False)

        if inputs.get('focus', 'all') == 'all':
            policy = dict(level='info', file_bytes=1024, files=2, total_bytes=4096, retention_seconds=60)
            stage('UI_save_five_fields_and_confirm')
            saved = ui('save', policy=policy)
            assert saved['controller']['state'] == 'confirmed'
            assert saved['controller']['report']['policy'] == policy
            api.confirmed(saved, 'info')
            ui('read', expected_node_state='confirmed', expected_effective='info')
            restart_agent()
            api.confirmed(saved, 'info')
            agent_files = files('agent')
            assert any(row['level'] == 'INFO' and row['msg'] == 'Agent started' for row in agent_files['records'])
            tail = run.http.api('POST', '/api/v1/nodes/' + node['id'] + '/logs/tail', dict(max_lines=50, max_bytes=4096))
            write(out / 'Agent-tail-private.json', tail)
            def entry(row):
                return (datetime.datetime.fromisoformat(row['time'].replace('Z', '+00:00')), row['level'], row['msg'])
            disk_entries = {entry(row) for row in agent_files['records']}
            assert tail['records'] and all(entry(row) in disk_entries for row in tail['records'])
            stage('real_Agent_file_and_tail_match', records=len(tail['records']), files=public(agent_files))

            stage('real_size_and_file_count_rotation')
            port = int(controller_cfg['listen_address'].rsplit(':', 1)[1])
            load = tls_errors(run.cp.p.pid, inputs['roles']['controller']['sha256'], port, descriptor['host_net'], 128)
            first = files('controller')
            limits(first, policy)
            assert len(first['files']) == 2
            assert any(row['level'] == 'ERROR' and row['msg'] == 'HTTP TLS handshake failed' for row in first['records'])
            old = {row['name'] for row in first['files']}
            tls_errors(run.cp.p.pid, inputs['roles']['controller']['sha256'], port, descriptor['host_net'], 128)
            second = files('controller')
            limits(second, policy)
            assert not old.intersection(row['name'] for row in second['files'])
            stage('real_size_and_file_count_rotation_pass', load=load, before=public(first), after=public(second))

            stage('UI_total_limit_and_real_retention')
            policy = dict(policy, files=4, total_bytes=1536, retention_seconds=6)
            saved = ui('save', policy=policy)
            api.confirmed(saved, 'info')
            tls_errors(run.cp.p.pid, inputs['roles']['controller']['sha256'], port, descriptor['host_net'], 32)
            bounded = files('controller')
            limits(bounded, policy)
            assert bounded['files'] and len(bounded['files']) < policy['files']
            retention_started = time.monotonic()
            lib.wait_for(lambda: not files('controller')['files'], 9)
            stage('real_total_and_retention_pass', bounded=public(bounded),
                real_elapsed_seconds=time.monotonic() - retention_started, test_clock=False, backdated_files=False)

            policy = dict(level='warn', file_bytes=4096, files=4, total_bytes=16384, retention_seconds=120)
            stage('UI_invalid_and_concurrent_save')
            saved = ui('save', policy=policy)
            api.confirmed(saved, 'warn')
            ui('invalid')
            before_invalid = api.settings()
            invalid = api.save(dict(policy, level='debug'), before_invalid['revision'], status=(400,))
            assert invalid['error']['code'] == 'INVALID_ARGUMENT'
            assert api.settings()['revision'] == before_invalid['revision']
            ui('conflict', policy=dict(policy, file_bytes=3072))
            assert api.settings()['policy']['level'] == 'error'
            saved = ui('save', policy=policy)
            api.confirmed(saved, 'warn')

        else:
            policy = dict(level='warn', file_bytes=4096, files=4, total_bytes=16384, retention_seconds=120)
            stage('final_candidate_UI_base_save')
            saved = ui('save', policy=policy)
            api.confirmed(saved, 'warn')

        stage('UI_debug_then_close_disconnect_and_restart')
        debug = ui('debug', duration_seconds=20)
        assert debug['controller']['state'] == 'confirmed'
        assert debug['controller']['report']['effective_level'] == 'debug'
        api.confirmed(debug, 'debug')
        expiry = datetime.datetime.fromisoformat(debug['debug_until'].replace('Z', '+00:00')).timestamp()
        assert time.time() + 8 < expiry, 'insufficient real lease time for active restart'
        before_debug = files('agent')
        restart_agent()
        active = api.confirmed(debug, 'debug')
        during = files('agent')
        count = lambda value, msg: sum(row['level'] == 'INFO' and row['msg'] == msg for row in value['records'])
        assert count(during, 'Agent started') > count(before_debug, 'Agent started')
        assert count(during, 'Agent stopped') > count(before_debug, 'Agent stopped')
        assert active['actual']['debug_until'] == debug['debug_until']
        stable_agent_pid = node['process'].p.pid
        run.cp.stop()  # Only the owned control endpoint goes away; Agent remains running.
        before_expiry_stop_count = count(during, 'Agent stopped')
        while time.time() < expiry + 0.4:
            assert node['process'].p.poll() is None
            time.sleep(min(0.1, max(0.01, expiry + 0.4 - time.time())))
        assert node['process'].p.pid == stable_agent_pid
        if inputs.get('focus') == 'expiry' or inputs.get('final_candidate'):
            # Read the actual state before health/report access can itself
            # consume an expired lease. The background manager must persist it.
            record = json.loads((node['state'] / 'logs/.managed-policy.json').read_text())
            assert record['consumed'] is True
            assert record['command']['revision'] == debug['revision']
            stage('final_expiry_consumption_persisted_without_query', consumed=True,
                  same_Agent_PID=True, controller_offline=True)
        local = local_policy()
        assert local['effective_level'] == 'warn' and local['debug_state'] == 'expired'
        assert local['debug_until'] == debug['debug_until']
        write(out / 'offline-local-policy-private.json', local)
        node['process'].stop()  # This ordinary INFO event must now be suppressed locally.
        after = files('agent')
        assert count(after, 'Agent stopped') == before_expiry_stop_count
        restart_agent()
        after_restart = files('agent')
        assert count(after_restart, 'Agent started') == count(during, 'Agent started')
        run.cp = run.launch(run.controller, run.ccfg, 'controller-after-debug')
        lib.wait_for(controller_ready, 20)
        restored = api.settings()
        assert restored['controller']['report']['effective_level'] == 'warn'
        assert restored['controller']['report']['debug_state'] == 'expired'
        actual = api.confirmed(debug, 'warn', timeout=20)
        assert actual['actual']['debug_until'] == debug['debug_until']
        assert actual['actual']['debug_state'] == 'expired'
        ui('read', expected_node_state='confirmed', expected_effective='warn')
        stage('debug_local_expiry_proven', browser_closed=True, controller_disconnected=True,
            same_Agent_PID_through_expiry=True, active_restart_preserved_deadline=True,
            post_expiry_restart_did_not_reopen=True, lower_level_event_observed=True,
            lower_level_event_suppressed_after_expiry=True)

        if inputs.get('focus', 'all') == 'all':
            stage('UI_save_while_Agent_offline')
            node['process'].stop()
            lib.wait_for(lambda: api.node_status()['connection'] == 'offline', 12)
            next_policy = dict(policy, level='error', file_bytes=2048)
            offline_saved = ui('save', policy=next_policy)
            offline = api.node_status()
            assert offline['connection'] == 'offline' and offline['state'] == 'offline'
            assert offline['actual']['revision'] < offline_saved['revision']
            ui('read', expected_node_state='offline')
            restart_agent()
            current = api.confirmed(offline_saved, 'error', timeout=20)
            ui('read', expected_node_state='confirmed', expected_effective='error')
            stage('offline_desired_then_actual_confirmed', saved_while_offline=True,
                offline_not_called_applied=True, reconnect_latest_confirmed=current['state'] == 'confirmed')
        for role in ('controller', 'agent'):
            proof[role + '_final_files'] = public(files(role))
        proof['stdout_stderr_bytes'] = sum(path.stat().st_size for path in out.glob('*.log'))
        assert proof['stdout_stderr_bytes'] == 0
        proof['versions'] = {role: json.loads(subprocess.run([inputs['roles'][role]['path'], 'version'],
            capture_output=True, check=True, timeout=10).stdout) for role in ('controller', 'agent')}
        phase = 'complete'
    except BaseException as error:
        failure = dict(first_step=phase, type=type(error).__name__)
        (out / 'private-traceback.txt').write_text(traceback.format_exc())
    finally:
        if browser and browser.poll() is None:
            os.killpg(browser.pid, signal.SIGTERM)
            with contextlib.suppress(subprocess.TimeoutExpired): browser.wait(10)
        for process in reversed(run.processes):
            with contextlib.suppress(Exception): process.stop()
        if hasattr(run, 'proxy_server'):
            run.proxy_server.shutdown(); run.proxy_server.server_close()
        server.shutdown(); server.server_close()
        proof['all_registered_processes_exited'] = all(p.p.poll() is not None for p in run.processes)
        record = dict(result='fail' if failure else 'pass', failure=failure, phase=phase,
                      seconds=time.monotonic() - began, proof=proof)
        write(index / 'result.json', record); write(out / 'result.json', record)
        write(ROOT / '.local/b16-log-policy-qa.json', dict(status=record['result'], failure=failure,
            private_index=str(index.relative_to(ROOT))))
        print(json.dumps(dict(result=record['result'], failure=failure)), flush=True)
    return 1 if failure else 0
