#!/usr/bin/env python3
"""Allowlisted public proof from completed private platform runs; no credentials."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

sys.dont_write_bytecode = True
from environment import ROOT, owned, sha, write


def summarize(index):
    record=json.loads((index/'result.json').read_text())
    assert record['result']=='pass' and record['failure'] is None
    proof=record['proof']
    assert proof['current_ready'] and proof['cold_source_unchanged']
    assert proof['cleanup_service_stop_exits']==[0,0]
    assert proof['cleanup_no_product_processes']
    assert proof['cleanup']['native_init_and_cgroup_removed']
    assert not proof['cleanup']['forced_residual_cleanup'] and not proof['resources']['budget_abort']
    assert proof['restore']['components']==proof['backup']['components']==2
    assert proof['restore']['admin_sessions_invalidated']
    assert proof['final_status']['controller_active'] and proof['final_status']['node_active']
    events={row['step']:row for row in record['events']}
    first=events['both_first']
    roles={}
    for role in ('controller','agent'):
        observed=proof[role]
        process=observed['process']
        roles[role]=dict(account=observed['account'],uid=process['uid'],pid=process['pid'],
            exe_sha256=process['sha256'],stdout_stderr_null=process['stdout_stderr_null'],
            template_sha256=observed['template_sha256'],
            restarted_exe_sha256=proof[role+'_after_restart']['process']['sha256'],
            version=proof['versions'][role])
    policy=proof['agent_policy']['record']['command']['policy']
    assert proof['controller_policy']['record']['command']['policy']==policy
    observation=proof['automatic_observation']
    assert observation['mode']=='real' and not observation['controlledBusyResponse']
    assert observation['sameOriginalNode'] and observation['sameOriginalPlan']
    assert observation['observePosts']==observation['applyPostsTotalInThisBrowser']==1
    node=proof['node_policy_after_restart']
    assert node['state']=='confirmed' and node['actual']['policy']==policy
    writes=[row for row in proof['logs_browser']['requests'] if row['method']=='PUT']
    assert len(writes)==1 and writes[0]['body']['policy']==policy
    _,ram=owned(index.parent)
    root=ram/(record['platform']+'-root')
    assert json.loads((root/'.b16platform').read_text())['index']==str(index.parent)
    node_image=root/proof['restore']['node_views'][0]['image'].lstrip('/')
    identity=Path('identity/management-identity.json')
    assert sha(root/'var/lib/meshstrata-node'/identity)==sha(node_image/identity)
    source_config=json.loads((root/'etc/meshstrata-node/agent.json').read_text())
    restored_config=json.loads((root/'srv/recovered/agent-000/config.json').read_text())
    assert source_config['control']['node_id']==restored_config['control']['node_id']
    return dict(result='pass',private_index=str(index.relative_to(ROOT)),private_result_sha256=sha(index/'result.json'),
        handoff_sha256=proof['candidate']['handoff_sha256'],
        manager=proof['manager'],openssl_available=proof['openssl_available'],clean_first_install=True,
        total_seconds=record['seconds'],
        first_install_to_current_ready_seconds=round(events['real_UI_new_identity_report_apply_current_ready']['seconds']-
            (first['seconds']-first['duration']),6),
        formal_stage_exits={row['step']:row['exit'] for row in record['events'] if 'exit' in row},
        served_index_sha256=proof['served_index_sha256'],
        loaded_Node_assets_verified=len(proof['node_browser']['servedAssets']),
        loaded_Logs_assets_verified=len(proof['logs_browser']['assets']),
        roles=roles,automatic_observation=observation,
        schema=proof['cold_database']['schema'],policy=policy,
        policy_revision=proof['agent_policy']['record']['command']['revision'],
        native_policy_files={role:dict(uid=proof[role+'_policy']['uid'],sha256=proof[role+'_policy']['sha256'])
            for role in ('controller','agent')},
        explicit_Logs_save_requests=1,Agent_confirmed_before_and_after_restart=True,
        cold_database_configured=proof['cold_database']['activation']['configured'],
        backup_components=2,empty_restore_components=2,restored_sessions_invalidated=True,
        restored_schema_policy_UID_and_identity_binding_checked=True,
        restored_identity_bytes_match_original_after_normal_restart=True,
        recovery_scope='formal new-medium CLI creates a data image; restored-image services/login not exercised here',
        cold_source_unchanged=True,cleanup=proof['cleanup'],normal_service_stop_exits=proof['cleanup_service_stop_exits'],
        product_processes_remaining=False,host_RAM_mount_flags_unchanged=proof['host_RAM_flags_unchanged'],
        resources=proof['resources'])


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--ubuntu',type=Path,required=True)
    p.add_argument('--alpine',type=Path,required=True)
    a=p.parse_args()
    paths=[a.ubuntu.resolve(),a.alpine.resolve()]
    assert all(path.is_relative_to(ROOT/'.local/b16platform') for path in paths)
    raw=[json.loads((path/'result.json').read_text()) for path in paths]
    candidate=raw[0]['proof']['candidate']
    for key in ('archive_sha256','entry_sha256','signed_index_sha256','node_index_sha256',
                'recovery_index_sha256','service_index_sha256','roles','index_sha256'):
        assert candidate[key]==raw[1]['proof']['candidate'][key],'platforms do not share the exact candidate'
    unchanged=subprocess.run(['git','diff','--quiet','HEAD','--','scripts/integration/b16restore'],cwd=ROOT)
    assert unchanged.returncode==0,'old delivered recovery directory has local changes'
    folder=Path(__file__).resolve().parent
    result=dict(status='passed_new_schema15_medium_both_platforms',publication_date='2026-12-10',
        execution_scope='owned local private PID/mount/network namespaces and native managers, shared host kernel; no T04',
        candidate=candidate,platforms={row['platform']:summarize(path) for path,row in zip(paths,raw)},
        prior_fixture_failure=dict(index='.local/b16platform/prepare1/ubuntu-run1',
            first_step='candidate_and_capacity',classification='exact producer status gate; no product writes',
            correction='accept observed ready handoff status while retaining all byte/signature checks'),
        b16restore_unchanged_against_current_HEAD=True,git_writes=False,
        not_tested=['production trust','cross-host T04','in-place upgrade or adoption',
            'restored-image native service deployment/login/traffic','new full protocol or debug/rotation matrix'],
        source_sha256={p.name:sha(p) for p in folder.iterdir() if p.suffix in ('.py','.sh')},
        reused_readonly_harness_sha256={name:sha(ROOT/name) for name in (
            'scripts/integration/coremedia/node-handoff.mjs','scripts/integration/coremedia/observe-check.mjs',
            'scripts/integration/b16logpolicy/journey.mjs','scripts/integration/b16restore/preflight.py',
            'scripts/integration/i04q1a/local.py','scripts/integration/i03c/local.py')})
    write(folder/'evidence.json',result)
    write(ROOT/'.local/b16-schema15-platform-qa.json',dict(status=result['status'],
        public_result='scripts/integration/b16platform/README.md',evidence='scripts/integration/b16platform/evidence.json',
        private_indices=[str(p.relative_to(ROOT)) for p in paths],controller_sha256=candidate['roles']['controller']['sha256'],
        archive_sha256=candidate['archive_sha256'],failure=None,git_writes=False))
    print(json.dumps(dict(status=result['status'],platforms=list(result['platforms']))))


if __name__=='__main__':
    main()
