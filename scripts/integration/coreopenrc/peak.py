#!/usr/bin/env python3
"""Measure official empty-target restore on an existing cold archive, no rebuild."""
import pathlib,sys,json,os,time,threading,hashlib
sys.dont_write_bytecode=True
import complete as c
run,ram=c.owned(pathlib.Path(sys.argv[1]));case=sys.argv[2];out=ram/sys.argv[3];assert not out.exists();out.mkdir(mode=0o700);inst=c.Instance(run,case,out);h=json.loads((run/'reviewed-handoff.json').read_text());destination='/srv/recovered-space-probe';assert not(inst.root/destination.lstrip('/')).exists();assert not any(c.processes(inst.root,k)for k in('meshstrata-controller','meshstrata-agent','mihomo'));before=c.state_hashes(inst.root);samples=[];done=threading.Event()
def sample():
 while not done.is_set():
  s=os.statvfs(ram);samples.append(dict(epoch=time.time(),tmp_free=s.f_bavail*s.f_frsize));done.wait(.02)
sample_thread=threading.Thread(target=sample);sample_thread.start();started=time.monotonic()
try:
 v=inst.cli(*c.mapped(h,'restore',{'--target':destination}),'--ack-original-node-paths',check=False,timeout=180);(out/'restore.stdout').write_bytes(v.stdout);(out/'restore.stderr').write_bytes(v.stderr);assert v.returncode==0;assert before==c.state_hashes(inst.root);receipt=json.loads((inst.root/destination.lstrip('/')/'restore-receipt.json').read_text());assert len(receipt['node_views'])==1
finally:done.set();sample_thread.join()
minimum=min(x['tmp_free']for x in samples);proof=dict(result='pass',samples=len(samples),seconds=time.monotonic()-started,initial_tmp_free_bytes=samples[0]['tmp_free'],minimum_tmp_free_bytes=minimum,maximum_additional_shared_tmpfs_bytes=samples[0]['tmp_free']-minimum,reserve_bytes=128<<20,source_hashes_unchanged=True,source_role_program_copy_bytes=0,archive_sha256=c.sha(inst.root/'private-backups/controller.msb'),target=destination,scope='actual same official B18 empty-target restore; shared tmpfs free-space sampling20ms, no exclusive attribution of concurrent host changes');assert minimum>=128<<20;c.lib.write(out/'samples.json',samples);c.lib.write(out/'result.json',proof);print(json.dumps({k:proof[k]for k in('result','samples','seconds','minimum_tmp_free_bytes','maximum_additional_shared_tmpfs_bytes')}))
