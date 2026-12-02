#!/usr/bin/env python3
import hashlib,json,os,pathlib,subprocess,sys
ROOT=pathlib.Path(__file__).resolve().parents[3]
root=pathlib.Path(sys.argv[1]).resolve();m=json.loads((root/'.meshstrata-coredeploy').read_text());run=pathlib.Path(m['run']);ram=pathlib.Path((run/'ram-base').read_text().strip());assert root==ram/(m['case']+'-root')and m['case'].startswith('alpine-openrc')and m['case'].replace('-','').isalnum();assert(run/'owner.json').read_bytes()==(ram/'owner.json').read_bytes()
for item in json.loads((root/'.readonly-programs.json').read_text()):
 source=pathlib.Path(item['source']);dest=root/item['target'];assert str(source).startswith(str(ROOT)+'/.local/');assert dest.is_relative_to(root/'opt')and dest.is_file()and not dest.is_symlink();assert hashlib.file_digest(source.open('rb'),'sha256').hexdigest()==item['sha256'];subprocess.run(['mount','--bind',str(source),str(dest)],check=True);subprocess.run(['mount','-o','remount,bind,ro',str(dest)],check=True)
