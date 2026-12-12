"""Fresh product-empty thin roots over reviewed immutable distro trees."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[3]
EXCLUDE = (
 'etc/meshstrata-controller','etc/meshstrata-node','var/lib/meshstrata-controller','var/lib/meshstrata-node',
 'etc/systemd/system/meshstrata-controller.service','etc/systemd/system/meshstrata-node.service',
 'etc/systemd/system/multi-user.target.wants/meshstrata-controller.service',
 'etc/systemd/system/multi-user.target.wants/meshstrata-node.service',
 'etc/init.d/meshstrata-controller','etc/init.d/meshstrata-node',
 'etc/runlevels/default/meshstrata-controller','etc/runlevels/default/meshstrata-node',
 'var/lib/apt','var/cache','var/log')


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def write(path,value):
    path.write_text(json.dumps(value,indent=2)+'\n');path.chmod(0o600)


def free(path):
    value=os.statvfs(path);return value.f_bavail*value.f_frsize


def source(platform):
    assert platform in ('ubuntu','alpine')
    base=ROOT/'.local/b16service/run1'/(platform+'-root')
    assert (base/'.meshstrata-b16service').read_text()==platform+'\n'
    assert not Path((base/'.b16s-cgroup').read_text().strip()).exists(),'source distro instance still active'
    return base


def ignore(base,folder,names):
    relative=Path(folder).relative_to(base)
    return [name for name in names if any(str(relative/name)==p or str(relative/name).startswith(p+'/') for p in EXCLUDE)]


def survey():
    handoff=ROOT/'.local/b16-schema15-media-ready.json'
    if not handoff.exists():handoff=ROOT/'.local/b16-recovery-ready.json'
    roles=json.loads(handoff.read_text())['roles']
    product=Path(roles['agent']['path']).parent
    controller=Path(roles['controller']['path']).stat().st_size
    node=sum((product/name).stat().st_size for name in ('meshstrata-controller','meshstrata-agent','mihomo'))
    result=dict(root_available=free(ROOT),tmp_available=free('/tmp'),ram_available=free('/dev/shm'),
                planned_installed_program_bytes=controller+node,largest_node_staging_bytes=node,
                mode='serial RAM-backed clean installation; no role program premounts',platforms={})
    for platform in ('ubuntu','alpine'):
        base=source(platform);size=0;files=0
        for part in ('etc','var'):
            for folder,dirs,names in os.walk(base/part,followlinks=False):
                omitted=ignore(base,folder,dirs+names)
                dirs[:]=[n for n in dirs if n not in omitted]
                for name in names:
                    path=Path(folder)/name
                    if name not in omitted and path.is_file() and not path.is_symlink():
                        size+=path.stat().st_size;files+=1
        result['platforms'][platform]=dict(base=str(base),mutable_OS_bytes=size,mutable_OS_files=files,
            os_release_sha256=sha(base/'usr/lib/os-release'),source_init_stopped=True)
    # Conservative duplicate staging plus browser/workspace allowance. Only one
    # platform is active; immutable OS/payload inputs are never copied wholesale.
    result['planned_RAM_requirement']=controller+2*node+max(v['mutable_OS_bytes'] for v in result['platforms'].values())+(64<<20)+(128<<20)
    result['RAM_gap']=max(0,result['planned_RAM_requirement']-result['ram_available'])
    return result


def prepare(index):
    index=index.resolve();assert index.parent==ROOT/'.local/b16platform' and not index.exists()
    budget=survey();assert budget['root_available']>=16<<20 and not budget['RAM_gap']
    os.umask(0o077);index.mkdir(mode=0o700,parents=True)
    ram=Path(tempfile.mkdtemp(prefix='meshstrata-b16platform-',dir='/dev/shm'))
    write(index/'owner.json',dict(purpose='schema15 dual-platform independent first-install QA',ram=str(ram)))
    (ram/'owner.json').write_bytes((index/'owner.json').read_bytes())
    write(index/'budget.json',budget)
    for platform in ('ubuntu','alpine'):
        base=source(platform);root=ram/(platform+'-root');root.mkdir(mode=0o755);root.chmod(0o755)
        for part in ('usr','bin','sbin','lib','lib64'):
            original=base/part
            if original.is_symlink():(root/part).symlink_to(original.readlink())
            elif original.is_dir():(root/part).mkdir(mode=0o755);(root/part).chmod(0o755)
        for part in ('etc','var'):
            shutil.copytree(base/part,root/part,symlinks=True,ignore=lambda folder,names:ignore(base,folder,names))
        for name in ('passwd','group','shadow','gshadow'):
            path=root/'etc'/name
            if path.exists():path.write_bytes(b''.join(row for row in path.read_bytes().splitlines(keepends=True)
                if not row.startswith((b'meshstrata-controller:',b'meshstrata-node:'))))
        for part in ('proc','sys','dev','run','tmp','root','opt','home','secure','media','srv','var/log','var/cache'):
            (root/part).mkdir(mode=0o755,parents=True,exist_ok=True);(root/part).chmod(0o755)
        (root/'tmp').chmod(0o1777)
        write(root/'.b16platform',dict(index=str(index),platform=platform,root=str(root),base=str(base)))
        assert all(not(root/p).exists() for p in EXCLUDE[:4])
        assert not any('meshstrata-' in row for row in (root/'etc/passwd').read_text().splitlines())
        assert not any((root/p).exists() for p in EXCLUDE[4:12])
        assert not any((root/'opt').iterdir())
        write(index/(platform+'-clean.json'),dict(root=str(root),product_accounts_config_state_units_absent=True,
            preinstalled_program_bytes=0,immutable_distro_parts_only_on_boot=True))
    return index,ram,budget


def owned(index):
    index=index.resolve();assert index.parent==ROOT/'.local/b16platform'
    item=json.loads((index/'owner.json').read_text());ram=Path(item['ram'])
    assert ram.parent==Path('/dev/shm') and ram.name.startswith('meshstrata-b16platform-')
    assert (ram/'owner.json').read_bytes()==(index/'owner.json').read_bytes()
    return index,ram


def init_pid(index,platform):
    index,ram=owned(index);root=ram/(platform+'-root')
    group=Path((root/'.cgroup').read_text().strip())
    assert group.parent==Path('/sys/fs/cgroup') and group.name.startswith('meshstrata-b16platform-')
    for path in group.rglob('cgroup.procs'):
        for word in path.read_text().split():
            pid=int(word)
            try:
                nspid=next(row.split()[1:] for row in Path('/proc',word,'status').read_text().splitlines() if row.startswith('NSpid:'))
                if nspid[-1]=='1' and len(nspid)>1 and Path(os.readlink('/proc/'+word+'/root'))==root:
                    return pid,root,group
            except (OSError,StopIteration):pass
    raise RuntimeError('owned native init not live')


class Instance:
    def __init__(self,index,platform):
        self.index,self.ram=owned(index);self.platform=platform
        self.pid,self.root,self.group=init_pid(index,platform)
    def join(self):
        (self.group/'cgroup.procs').write_text(str(os.getpid()))
    def command(self,*args):
        return ['nsenter','--target',str(self.pid),'--mount','--net','--pid','--uts','--ipc','--cgroup',
            '--root=/proc/'+str(self.pid)+'/root','--wd=/proc/'+str(self.pid)+'/root',
            '/bin/sh','-c','test -f /.b16platform && exec "$@"','--',*map(str,args)]
    def popen(self,args,**kwargs):
        return subprocess.Popen(self.command(*args),start_new_session=True,preexec_fn=self.join,**kwargs)
    def cli(self,*args,check=True,stdin=None,timeout=45):
        p=self.popen(args,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        try:stdout,stderr=p.communicate(stdin,timeout=timeout)
        except subprocess.TimeoutExpired:
            p.terminate();stdout,stderr=p.communicate(timeout=10);raise
        result=subprocess.CompletedProcess(args,p.returncode,stdout,stderr)
        if check:assert result.returncode==0,'owned native command rejected; capture diagnostics in caller'
        return result
    def service(self,role,action):
        name='meshstrata-'+('node' if role=='agent' else 'controller')
        return self.cli(*(['systemctl',action,name] if self.platform=='ubuntu' else ['rc-service',name,action]))
    def mount(self,*args):
        return subprocess.run(['nsenter','--target',str(self.pid),'--mount',*map(str,args)],capture_output=True,check=True,timeout=15)


def boot(index,platform):
    index,ram=owned(index);root=ram/(platform+'-root')
    group=Path('/sys/fs/cgroup')/('meshstrata-b16platform-'+platform+'-'+str(time.monotonic_ns()))
    group.mkdir();(group/'memory.max').write_text(str(768<<20));(group/'pids.max').write_text('512')
    (root/'.cgroup').write_text(str(group)+'\n')
    def join():(group/'cgroup.procs').write_text(str(os.getpid()))
    with (ram/(platform+'-boot.log')).open('ab',buffering=0) as log:
        process=subprocess.Popen(['unshare','--mount','--pid','--fork','--uts','--ipc','--net','--cgroup',
            '--kill-child=KILL','/bin/bash',str(Path(__file__).with_name('init.sh')),str(root),platform],
            stdout=log,stderr=log,preexec_fn=join,start_new_session=True)
    deadline=time.monotonic()+45
    while time.monotonic()<deadline:
        try:
            instance=Instance(index,platform)
            if platform=='ubuntu':
                status=instance.cli('systemctl','show','q1b-test.target','--property=ActiveState','--value',check=False,timeout=3)
                if status.returncode==0 and status.stdout.strip()==b'active':return instance
            else:
                runtime=Path('/proc',str(instance.pid),'root/run/openrc')
                starting=runtime/'starting'
                if (runtime/'softlevel').read_text().strip()=='default' and (not starting.exists() or not any(starting.iterdir())):
                    return instance
        except (OSError,RuntimeError,subprocess.TimeoutExpired):pass
        assert process.poll() is None,'owned native init exited; inspect private boot.log'
        time.sleep(.2)
    raise RuntimeError('native init did not reach isolated target/runlevel')


def stop(index,platform):
    index,ram=owned(index);root=ram/(platform+'-root')
    group=Path((root/'.cgroup').read_text().strip())
    try:
        instance=Instance(index,platform)
        for role in ('agent','controller'):
            with __import__('contextlib').suppress(Exception):instance.service(role,'stop')
        os.kill(instance.pid,9)
    except (OSError,RuntimeError):pass
    forced=False
    for _ in range(100):
        if not any(p.read_text().strip() for p in group.rglob('cgroup.procs')):break
        time.sleep(.05)
    else:forced=True;(group/'cgroup.kill').write_text('1');time.sleep(.3)
    peak=int((group/'memory.peak').read_text())
    for path in sorted((p for p in group.rglob('*') if p.is_dir()),key=lambda p:len(p.parts),reverse=True):path.rmdir()
    group.rmdir()
    return dict(native_init_and_cgroup_removed=True,forced_residual_cleanup=forced,memory_peak_bytes=peak)
