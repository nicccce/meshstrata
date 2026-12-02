#!/usr/bin/env python3
"""Run one supplied readonly command with only runtime, medium and QA output visible."""
import ctypes,json,os,pathlib,stat,subprocess,sys
ROOT=pathlib.Path(__file__).resolve().parents[3]
class Header(ctypes.Structure):_fields_=[('version',ctypes.c_uint),('pid',ctypes.c_int)]
class Data(ctypes.Structure):_fields_=[('effective',ctypes.c_uint),('permitted',ctypes.c_uint),('inheritable',ctypes.c_uint)]
def mount(src,dest,ro=False):
 subprocess.run(['mount','--bind',str(src),str(dest)],check=True)
 if ro:subprocess.run(['mount','-o','remount,bind,ro',str(dest)],check=True)
desc=pathlib.Path(sys.argv[1]).resolve();d=json.loads(desc.read_text());run=pathlib.Path(d['run']);assert run.parent==ROOT/'.local/coremedia'and desc.parent==run;ram=pathlib.Path(json.loads((run/'owner.json').read_text())['ram']);assert ram.parent==pathlib.Path('/tmp')and ram.name.startswith('meshstrata-coremedia-')and(run/'owner.json').read_bytes()==(ram/'owner.json').read_bytes();root=pathlib.Path(d['root']);assert root.parent==ram and(root/'.owner').read_text()==str(run);base=ROOT/'.local/b16service/run1/alpine-root';assert(base/'.meshstrata-b16service').read_text()=='alpine\n';media=pathlib.Path(d['media']).resolve();scratch=pathlib.Path(d['scratch']);assert media.is_dir()and scratch.parent==run and scratch.name.startswith('scratch-');assert d['mount_name'].startswith('/media/')and '..'not in pathlib.PurePosixPath(d['mount_name']).parts
subprocess.run(['mount','--make-rprivate','/'],check=True)
for part in('usr','bin','sbin','lib','lib64'):
 src=base/part;dest=root/part
 if src.is_symlink():dest.symlink_to(src.readlink())
 elif src.is_dir():dest.mkdir(mode=0o755);dest.chmod(0o755);mount(src,dest,True)
for part in('etc','proc','dev','tmp','media','qa','qa-out','root','out','sys'):(root/part).mkdir(mode=0o755,exist_ok=True);(root/part).chmod(0o755)
(root/'etc/os-release').write_bytes((base/'usr/lib/os-release').read_bytes());(root/'etc/passwd').write_text('root:x:0:0:root:/root:/bin/sh\n');(root/'qa/run.sh').write_bytes(pathlib.Path(d['script']).read_bytes());(root/'qa/approved-pins.json').write_bytes(pathlib.Path(d['pins']).read_bytes());mount(scratch,root/'tmp');(root/'tmp').chmod(0o1777);dest=root/d['mount_name'].lstrip('/');dest.mkdir(mode=0o755,parents=True);mount(media,dest,True);output=pathlib.Path(d['output']);assert output.parent==run;mount(output,root/'qa-out')
subprocess.run(['mount','-t','tmpfs','-o','mode=755,nosuid,dev','tmpfs',str(root/'dev')],check=True)
for name,minor in(('null',3),('zero',5),('random',8),('urandom',9)):os.mknod(root/'dev'/name,stat.S_IFCHR|0o666,os.makedev(1,minor));(root/'dev'/name).chmod(0o666)
subprocess.run(['mount','-t','proc','-o','nosuid,nodev,noexec','proc',str(root/'proc')],check=True);libc=ctypes.CDLL(None,use_errno=True);os.chroot(root);os.chdir('/')
# PID1 now has the target root, so /proc/1/root cannot expose the host repository.
for cap in range(64):libc.prctl(24,cap,0,0,0)
h=Header(0x20080522,0);values=(Data*2)();assert libc.capset(ctypes.byref(h),ctypes.byref(values))==0;assert libc.prctl(38,1,0,0,0)==0;os.execve('/bin/sh',['/bin/sh','/qa/run.sh'],{'PATH':'/usr/sbin:/usr/bin:/sbin:/bin','LANG':'C'})
