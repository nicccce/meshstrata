#!/usr/bin/env python3
"""Mount only the marked own empty/new installation volume onto this own /opt."""
import pathlib,sys,json,subprocess
ROOT=pathlib.Path(__file__).resolve().parents[3];root=pathlib.Path(sys.argv[1]).resolve();m=json.loads((root/'.first-opt.json').read_text());run=pathlib.Path(m['run']);storage=pathlib.Path(m['storage']);assert run.parent==ROOT/'.local/coredeploy'and storage==run/(m['case']+'-opt')and root==pathlib.Path((run/'ram-base').read_text().strip())/(m['case']+'-root');assert m['case'].startswith('alpine-openrc-first');assert json.loads((storage/'.meshstrata-coreopenrc-opt').read_text())==m;assert not(root/'opt').is_symlink();subprocess.run(['mount','--bind',str(storage),str(root/'opt')],check=True)
