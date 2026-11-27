#!/usr/bin/env python3
"""Owned ordinary Unix services, NOT Meshstrata product reproductions."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time

import peer


def serve(path):
    def work():
        s=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
        s.bind(str(path));s.listen(8)
        Path(str(path)+'.ready').write_text('ready')
        while True:
            c,_=s.accept();c.close()
    t=threading.Thread(target=work);t.start();t.join()


def main(root):
    os.umask(0o077)
    root=root.resolve();root.mkdir(mode=0o700)
    cfg=root/'fake-config.json';cfg.write_text('{}')
    running=[];rows=[]
    def start(name, path):
        ready=Path(str(path)+'.ready')
        if ready.exists():ready.unlink()
        log=(root/(name+'.log')).open('wb')
        p=subprocess.Popen([sys.executable,str(Path(__file__).resolve()),'--serve',str(path),'-f',str(cfg)],stdout=log,stderr=log)
        initial=peer.identity(p.pid)
        running.append((p,initial,log))
        deadline=time.monotonic()+3
        while not ready.exists() and p.poll() is None and time.monotonic()<deadline:time.sleep(.01)
        assert ready.exists()
        current=peer.identity(p.pid)
        expected={k:current[k] for k in ('pid','start','exe','exe_device','exe_inode','argv_sha256')}
        return p,expected
    def stop(p):
        initial=next(i for q,i,_ in running if q==p)
        current=peer.identity(p.pid)
        # Python can initially still be in exec transition; capture stable argv here.
        assert current['start']==initial['start']
        assert Path(current['exe']).resolve()==Path(sys.executable).resolve()
        raw=(Path('/proc')/str(p.pid)/'cmdline').read_bytes()
        assert str(Path(__file__).resolve()).encode() in raw and str(root).encode() in raw
        p.terminate();p.wait(3)
    def check(name, path, expected, should_accept, **kwargs):
        r=peer.observe(path,expected,root/'peers.jsonl',name,**kwargs)
        rows.append(peer.summary(r))
        assert r['accepted']==should_accept,name
    try:
        path=root/'api.sock'
        a,expected=start('original',path)
        check('ordinary-thread-listener-positive',path,expected,True)
        parent=peer.identity(os.getpid())
        wrong={k:parent[k] for k in ('pid','start','exe','exe_device','exe_inode','argv_sha256')}
        check('same-uid-other-pid',path,wrong,False)
        check('wrong-start',path,dict(expected,start=str(int(expected['start'])+1)),False)
        other=root/'other.sock';b,_=start('duplicate-candidate',other)
        check('ambiguous-process-selection',path,expected,False,binary=Path(expected['exe']),state=root)
        stop(b)
        # An unlinked listener and a replacement can both retain the same name
        # in /proc/net/unix. A fresh connect selects the replacement pathname.
        path.unlink();replacement,_=start('replacement',path)
        check('unlinked-old-listener-replaced-same-uid',path,expected,False)
        stop(replacement)
        check('stale-socket-file',path,expected,False)
    finally:
        for p,_,log in reversed(running):
            if p.poll() is None:stop(p)
            log.close()
        result=dict(kind='ordinary Unix diagnostic controls; not product reproductions',rows=rows,
                    all_owned_children_exited=all(p.poll() is not None for p,_,_ in running))
        (root/'result.json').write_text(json.dumps(result,indent=2))
    print(json.dumps(dict(cases=[dict(phase=r['phase'],accepted=r['accepted'],codes=r['codes']) for r in rows],children_exited=result['all_owned_children_exited'])))


if __name__=='__main__':
    if sys.argv[1]=='--serve':serve(Path(sys.argv[2]))
    else:main(Path(sys.argv[1]))
