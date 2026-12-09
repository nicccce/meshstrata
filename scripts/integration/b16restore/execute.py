"""Public Recovery CLI acceptance with real cold states; no verified-pipeline bypass."""
import contextlib
import http.cookiejar
import json
import os
from pathlib import Path
import subprocess
import threading
import time
import traceback

from checks import cold_database, policy, restored_logs
from isolate import enter, write
from preflight import sha
from recovery import Tool
from seed import load


def execute(index):
    descriptor, out = enter(index)
    inputs = descriptor['inputs']
    roles = inputs['roles']
    seed_index = Path(descriptor['seed_index'])
    seed_out = Path((seed_index / 'private-output').read_text().strip())
    seed = json.loads((seed_out / 'private-baseline.json').read_text())
    baseline = json.loads((seed_index / 'seed-result.json').read_text())['proof']
    legacy_index = Path(descriptor['legacy_index'])
    legacy_out = Path((legacy_index / 'private-output').read_text().strip())
    legacy = json.loads((legacy_out / 'private-baseline.json').read_text())
    legacy_proof = json.loads((legacy_index / 'result.json').read_text())['proof']
    lib = load('recovery_real_q1a', 'scripts/integration/i04q1a/local.py').lib
    PolicyAPI = load('recovery_real_policy', 'scripts/integration/b16logpolicy/contract.py').PolicyAPI
    for name in ('archives', 'keys', 'targets', 'cli15', 'cli12', 'cli-old'):
        (out / name).mkdir(mode=0o700)
    current, agent_config, server, mounted, preserved = None, None, None, False, None
    required = Path(seed['agent_state'])
    owned, tools, proof = [], [], dict(evidence_level=inputs['evidence_level'], roles=roles, stages=[])
    phase, failure, began = 'source_and_release_identity', None, time.monotonic()

    def stage(name, **values):
        nonlocal phase
        phase = name
        proof['stages'].append(dict(stage=name, **values))
        print(json.dumps(dict(stage=name)), flush=True)

    def launch(binary, config, label):
        process = lib.Owned([binary['path'], 'run', '-config', config], out / (label + '.log'), start_new_session=True)
        owned.append(process)
        assert sha(Path('/proc', str(process.p.pid), 'exe')) == binary['sha256']
        return process

    def stop_runtime(config):
        result = subprocess.run([roles['agent']['path'], 'stop-runtime', '-config', str(config)],
                                capture_output=True, timeout=20)
        assert result.returncode == 0, 'ordinary owned stop-runtime rejected'

    def stop_agent():
        nonlocal current
        if current:
            current.stop(); current = None
        if agent_config:
            stop_runtime(agent_config)

    def unmap():
        nonlocal mounted
        if mounted:
            subprocess.run(['umount', str(required)], check=True, capture_output=True)
            mounted = False
            required.rmdir()

    def map_node(view):
        nonlocal mounted, preserved
        assert Path(view['required_state_path']) == required
        image = Path(view['image'])
        assert image.is_relative_to(out / 'targets')
        if preserved is None:
            assert required.is_relative_to(seed_out)
            assert policy(required) == baseline['agent_policy']
            preserved = required.with_name(required.name + '.QA-cold-source')
            assert not preserved.exists()
            write(index / 'source-map-private.json', dict(original=str(required), preserved=str(preserved)))
            required.rename(preserved)
        else:
            unmap()
        assert not required.exists(), 'never hide a live/nonempty original state'
        required.mkdir(mode=0o700)
        subprocess.run(['mount', '--bind', str(image), str(required)], check=True, capture_output=True)
        mounted = True

    def local_policy(config):
        value = subprocess.run([roles['agent']['path'], 'healthcheck', '-config', str(config)],
                               capture_output=True, timeout=5)
        assert value.returncode == 0
        return json.loads(value.stdout)['log_policy']

    def started_agent(config, label):
        nonlocal current, agent_config
        agent_config = Path(config)
        current = launch(roles['agent'], agent_config, label)
        observed = lib.wait_for(lambda: local_policy(agent_config), 12)
        assert observed['policy'] == seed['base_policy']
        assert observed['effective_level'] == seed['base_policy']['level']
        assert observed['debug_state'] == 'expired'
        assert observed['revision'] == baseline['agent_policy']['revision']
        assert observed['debug_until'] == baseline['agent_policy']['debug_until']
        assert observed['authority'] == baseline['agent_policy']['authority']
        assert sha(required / 'identity/management-identity.json') == baseline['node_identity_sha256']
        return observed

    def version_rejected(result, target):
        assert b'BACKUP_VERSION_OR_RELEASE_MISMATCH' in result.stderr
        assert not Path(target).exists()

    try:
        proof['versions'] = {}
        for role, item in roles.items():
            info = subprocess.run([item['path'], 'version'], capture_output=True, timeout=10)
            assert info.returncode == 0
            proof['versions'][role] = json.loads(info.stdout)
        assert roles['agent']['sha256'] == baseline['roles']['agent']['sha256']
        assert roles['controller']['sha256'] == baseline['roles']['controller']['sha256']
        assert sha(Path(inputs['release15']['directory']) / 'meshstrata-agent') == roles['agent']['sha256']
        assert policy(seed['controller_state']) == baseline['controller_policy']
        assert policy(required) == baseline['agent_policy']
        assert cold_database(Path(seed['controller_state']) / 'controller.db', 15) == baseline['cold_database']
        source_db_sha = sha(Path(seed['controller_state']) / 'controller.db')
        assert inputs.get('release12'), 'old archive compatibility requires exact old release'
        for item in (legacy['controller'], legacy_proof['approved']['recovery']):
            assert sha(item['path']) == item['sha256'], 'legacy role changed'
        assert inputs['release12']['sha256sums_sha256'] == legacy_proof['approved']['release']['sha256sums_sha256']
        tool12 = Tool(roles['recovery'], inputs['release12'], out / 'cli12', descriptor['ram'], legacy['controller'])
        tool15 = Tool(roles['recovery'], inputs['release15'], out / 'cli15', descriptor['ram'], roles['controller'])
        tools.extend([tool12, tool15])

        stage('new_CLI_original_schema12_archive_empty_restore')
        legacy_target = out / 'targets/old-archive-new-tool'
        receipt12 = tool12.restore(legacy['archive'], legacy['key'], legacy_target)
        assert receipt12['admin_sessions_invalidated']
        assert cold_database(legacy_target / 'controller/state/controller.db', 12)['schema'] == list(range(1, 13))
        cfg12 = legacy_target / 'controller/config.json'
        c12 = json.loads(cfg12.read_text())
        cp12 = launch(legacy['controller'], cfg12, 'legacy-new-tool-controller')
        http12 = lib.HTTP(legacy['origin'], Path(c12['secure']['web_ca_file']))
        lib.wait_for(lambda: http12.raw('GET', '/readyz', authenticated=False)[2] == 200, 15)
        http12.api('POST', '/api/v1/auth/login', dict(username='admin', password=legacy['password']), status=(204,))
        assert http12.api('GET', '/api/v1/auth/session')['csrf_token']
        cp12.stop()
        stage('new_CLI_schema12_backward_compatibility_pass', schema=12, normal_password_login=True)

        stage('schema15_normal_Agent_only_and_combined_cold_backup')
        key = out / 'keys/recovery.key'
        tool15.run('keygen', ['-output', key])
        node_archive, both_archive = out / 'archives/agent.msb', out / 'archives/both.msb'
        node_backup = tool15.backup(node_archive, key, agent_configs=[seed['agent_config']])
        both_backup = tool15.backup(both_archive, key, seed['controller_config'], [seed['agent_config']])
        assert node_backup['components'] == 1 and both_backup['components'] == 2
        assert sha(Path(seed['controller_state']) / 'controller.db') == source_db_sha
        assert policy(required) == baseline['agent_policy']
        proof['backups'] = dict(agent=node_backup, combined=both_backup)

        stage('cross_profile_and_old_tool_refusal_before_target')
        t = out / 'targets/old12-with-profile15'
        version_rejected(tool15.restore(legacy['archive'], legacy['key'], t, False), t)
        t = out / 'targets/schema15-with-profile12'
        version_rejected(tool12.restore(both_archive, key, t, False), t)
        old = Tool(legacy_proof['approved']['recovery'], inputs['release15'], out / 'cli-old', descriptor['ram'])
        tools.append(old)
        t = out / 'targets/schema15-with-old-tool'
        version_rejected(old.restore(both_archive, key, t, False), t)
        stage('exact_12_15_boundaries_pass', cross_profiles_rejected=True, old_tool_rejects15=True, targets_absent=True)

        # Re-create only the owned original canary in this new private network.
        config_source = json.loads(Path(seed['controller_config']).read_text())
        canary = config_source['secure']['egress_probes'][0]
        server = lib.TCP(('127.0.0.1', int(canary.rsplit(':', 1)[1])), lib.Echo)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        stage('Agent_only_empty_restore_preserves_control_state')
        node_target = out / 'targets/agent-only'
        node_restore = tool15.restore(node_archive, key, node_target)
        assert len(node_restore['node_views']) == 1
        image = Path(node_restore['node_views'][0]['image'])
        restored_logs(image)
        assert policy(image) == baseline['agent_policy']
        map_node(node_restore['node_views'][0])
        started_agent(node_target / 'agent-000/config.json', 'Agent-only-restored')
        stop_agent(); unmap()
        stage('Agent_only_offline_native_policy_pass', original_bytes=True, consumed=True, expired=True, no_Controller_needed=True)

        stage('combined_empty_restore_preserves_database_and_both_records')
        both_target = out / 'targets/combined'
        both_restore = tool15.restore(both_archive, key, both_target)
        assert both_restore['components'] == 2 and both_restore['admin_sessions_invalidated']
        controller_image = both_target / 'controller/state'
        agent_image = Path(both_restore['node_views'][0]['image'])
        for state, expected in [(controller_image, baseline['controller_policy']), (agent_image, baseline['agent_policy'])]:
            restored_logs(state)
            assert policy(state) == expected
        assert cold_database(controller_image / 'controller.db', 15) == baseline['cold_database']
        map_node(both_restore['node_views'][0])
        started_agent(both_target / 'agent-000/config.json', 'combined-Agent-offline')
        restored_cfg = both_target / 'controller/config.json'
        restored = json.loads(restored_cfg.read_text())
        cp = launch(roles['controller'], restored_cfg, 'combined-Controller')
        http = lib.HTTP(seed['origin'], Path(restored['secure']['web_ca_file']))
        lib.wait_for(lambda: http.raw('GET', '/readyz', authenticated=False)[2] == 200, 15)
        cookies = '; '.join(row['name'] + '=' + row['value'] for row in seed['old_session'])
        http.api('GET', '/api/v1/auth/session', status=(401,), authenticated=False, extra={'Cookie': cookies})
        http.api('POST', '/api/v1/auth/login', dict(username='admin', password=seed['password']), status=(204,))
        http.csrf = http.api('GET', '/api/v1/auth/session')['csrf_token']
        api = PolicyAPI(http, seed['node_id'])
        settings = api.settings()
        assert settings['revision'] == baseline['controller_policy']['revision']
        assert settings['configured'] and settings['policy'] == seed['base_policy']
        assert settings['controller']['report']['effective_level'] == seed['base_policy']['level']
        assert settings['controller']['report']['debug_state'] == 'expired'
        lib.wait_for(lambda: http.api('GET', '/api/v1/nodes/' + seed['node_id'])['control'] == 'online', 20)
        api.confirmed(settings, seed['base_policy']['level'], timeout=20)
        replay = http.api('POST', '/api/v1/settings/logs/debug', seed['debug_request'])
        assert replay['replayed'] is True and replay['revision'] == settings['revision']
        assert replay['debug_until'] == baseline['agent_policy']['debug_until'] and replay['debug_state'] == 'expired'
        stage('restored_login_identity_and_exact_debug_replay_pass', old_session_rejected=True,
            same_identity=True, latest_policy_confirmed=True, replay_did_not_extend=True)

        stage('normal_restored_restart_does_not_reopen_debug')
        stop_agent(); cp.stop()
        cp = launch(roles['controller'], restored_cfg, 'Controller-second-start')
        lib.wait_for(lambda: http.raw('GET', '/readyz', authenticated=False)[2] == 200, 15)
        started_agent(both_target / 'agent-000/config.json', 'Agent-second-start')
        again = api.settings()
        assert again['revision'] == settings['revision'] and again['debug_until'] == settings['debug_until']
        assert again['controller']['report']['effective_level'] == seed['base_policy']['level']
        assert again['controller']['report']['debug_state'] == 'expired'
        api.confirmed(again, seed['base_policy']['level'], timeout=20)
        stop_agent(); cp.stop(); unmap()
        assert policy(preserved) == baseline['agent_policy']
        assert sha(Path(seed['controller_state']) / 'controller.db') == source_db_sha
        proof['source_unchanged'] = True
        proof['archive_sha256'] = dict(agent=sha(node_archive), combined=sha(both_archive))
        stage('complete', schema15_Agent_and_combined=True, schema12_new_tool_compatible=True,
              old_tool_and_cross_profiles_refused=True, restart_did_not_reopen=True)
    except BaseException as error:
        failure = dict(first_step=phase, type=type(error).__name__)
        (out / 'private-traceback.txt').write_text(traceback.format_exc())
    finally:
        cleanup_errors = []
        with contextlib.suppress(Exception): stop_agent()
        for process in reversed(owned):
            with contextlib.suppress(Exception): process.stop()
        try:
            unmap()
            if preserved is not None and preserved.exists():
                if required.exists(): required.rmdir()
                preserved.rename(required)
        except Exception as error:
            # The parent repairs this exact owned source path after all cgroup
            # processes and their private mount namespace have exited.
            cleanup_errors.append(type(error).__name__)
        if server:
            server.shutdown(); server.server_close()
        proof['all_registered_processes_exited'] = all(p.p.poll() is not None for p in owned)
        proof['cleanup_errors'] = cleanup_errors
        if cleanup_errors and failure is None:
            failure = dict(first_step='owned_source_mapping_cleanup', type=cleanup_errors[0])
        proof['original_cold_source_path_restored'] = required.exists() and not mounted
        proof['CLI_calls'] = [row for tool in tools for row in tool.calls]
        record = dict(result='fail' if failure else 'pass', failure=failure, phase=phase,
            seconds=time.monotonic()-began, proof=proof)
        write(index / 'result.json', record); write(out / 'result.json', record)
        write(Path(__file__).resolve().parents[3] / '.local/b16-recovery-qa.json', dict(
            status=record['result'], failure=failure, private_seed_index=str(seed_index),
            private_legacy_index=str(legacy_index), private_run_index=str(index),
            signed_media_tested=False, git_writes=False))
        print(json.dumps(dict(result=record['result'], failure=failure)), flush=True)
    return 1 if failure else 0
