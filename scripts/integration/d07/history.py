#!/usr/bin/env python3
"""Read-only, whitelisted historical evidence index. Never emits RPC bodies."""
import datetime
import hashlib
import json
from pathlib import Path
import tarfile

ROOT=Path(__file__).resolve().parents[3]


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def index(p):return dict(path=str(p),sha256=sha(p),bytes=p.stat().st_size)


def main():
    evidence=json.loads((ROOT/'documents/backend-delivery/T03-R06-evidence.json').read_text())
    phase=next(p for p in evidence['phases'] if p['result']=='fail')
    root=Path(phase['privateEvidenceRoot'])/phase['phase']
    selected=[root/'rpc-0-0081-input.json',root/'rpc-0-0081-output.json',root/'snapshot-final-0.json',
              root/'source/t03_r06-remote.py',root/'source/t03_r06-run.py',root/'source/t03-worker.py',
              root.parent/'host0-logs.tar.gz']
    request=json.loads(selected[0].read_text())
    final=json.loads(selected[2].read_text())
    state=Path(request['state'])
    matching=[]
    for p in final['managed_processes']:
        argv=p['argv']
        if '-f' in argv and Path(argv[argv.index('-f')+1]).is_relative_to(state):
            matching.append(dict(pid=p['pid'],start=p['start'],argv_sha256=hashlib.sha256(('\0'.join(argv)+'\0').encode()).hexdigest()))
    proofs=[]
    for label in ['before-offline-new-pin','during-offline-new-pin']:
        for p in root.glob(label+'-node_*.json'):
            v=json.loads(p.read_text())
            for a in v.get('active',[]):
                if a['pid']==149972:
                    selected.append(p)
                    proofs.append(dict(phase=label,pid=a['pid'],start=a['start'],peer_pid=a['api_peer_pid'],
                                       socket_fd_inodes=a['socket_fd_inodes']))
    unix=[]
    for line in final['unix'].splitlines():
        cols=line.split(maxsplit=7)
        if len(cols)==8 and cols[7]==str(state/'runtime/api/m.sock'):
            unix.append(dict(flags=cols[3],state=cols[5],socket_inode=cols[6]))
    with tarfile.open(root.parent/'host0-logs.tar.gz') as t:
        m=next(m for m in t.getmembers() if m.name.startswith('worker-error'))
        raw=t.extractfile(m).read()
        error=dict(member=m.name,sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw),
                   strict_peer_assertion_present=b'assert peer_pid==int(proc.name)' in raw)
    protected=evidence['originalReportsSHA256'] | evidence['finalToolSHA256']
    matches={}
    for path, expected in protected.items():
        assert not any(x in path for x in ('agent/integration/t02-artifact/','scripts/integration/t02/','scripts/integration/__pycache__/'))
        p=ROOT/path
        matches[path]=dict(expected=expected,actual=sha(p),matches=sha(p)==expected)
    for p in [ROOT/'documents/backend-delivery/T03-R06.md',ROOT/'documents/backend-delivery/T03-R06-evidence.json']:
        matches[str(p.relative_to(ROOT))]=dict(actual=sha(p),d07_reference=True)
    result=dict(failure='T03-R06-F01',actual_peer_pid_uid_gid_persisted=False,
                expected=dict(pid=149972,start='42842088'),strict_selection_final_snapshot_candidates=matching,
                final_snapshot_at=datetime.datetime.fromtimestamp(final['time_ns']/1e9,datetime.timezone.utc).isoformat(),
                final_unix_rows=unix,final_file_stat_present=False,final_fd_map_present=False,
                last_saved_fd_peer_proofs=proofs,error_log=error,evidence_index=[index(p) for p in selected],
                actual_stage_helper_matches_current={name:sha(root/'source'/snapshot)==sha(ROOT/'scripts/integration/t03_r06'/name)
                                                    for name,snapshot in [('remote.py','t03_r06-remote.py'),('run.py','t03_r06-run.py')]},
                preserved=dict(old_files_count=len(evidence['originalReportsSHA256']),tools_count=len(evidence['finalToolSHA256']),all_match=all(v.get('matches',True) for v in matches.values())))
    (ROOT/'.local/d07/history.json').write_text(json.dumps(result,indent=2))
    (ROOT/'.local/d07/protected.json').write_text(json.dumps(matches,indent=2))
    print(json.dumps({k:v for k,v in result.items() if k not in ('evidence_index','last_saved_fd_peer_proofs')}))


if __name__=='__main__':main()
