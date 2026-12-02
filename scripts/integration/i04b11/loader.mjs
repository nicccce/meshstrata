import { readFile, writeFile, mkdir, mkdtemp, readdir, rm, symlink } from 'node:fs/promises'
import { resolve, dirname } from 'node:path'
import { pathToFileURL } from 'node:url'
export async function loadModules(root) {
  const { default: ts } = await import(pathToFileURL(resolve(root,'controller/web/node_modules/typescript/lib/typescript.js')).href)
  const base=resolve(root,'.local/b11-runtime');await mkdir(base,{recursive:true,mode:0o700})
  const temp=await mkdtemp(resolve(base,'modules-'));await symlink(resolve(root,'controller/web/node_modules'),resolve(temp,'node_modules'),'dir')
  const files=[]
  async function walk(dir){ for(const item of await readdir(resolve(root,'controller/web/src',dir),{withFileTypes:true})) { const file=`${dir}/${item.name}`;if(item.isDirectory()) await walk(file);else if(file.endsWith('.ts'))files.push(file) } }
  await walk('data')
  files.push('app/query.ts','locale.ts','preferences.ts')
  for(const file of files){const raw=await readFile(resolve(root,'controller/web/src',file),'utf8'),js=ts.transpileModule(raw,{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext}}).outputText.replace(/(from\s+['"])(\.[^'"]+)(['"])/g,(_all,p,path,q)=>`${p}${path.endsWith('/b11')?path+'/index':path}.mjs${q}`)
    const target=resolve(temp,file.replace(/\.ts$/,'.mjs'));await mkdir(dirname(target),{recursive:true});await writeFile(target,js)
  }
  return { load:name=>import(pathToFileURL(resolve(temp,`${name}.mjs`)).href), cleanup:()=>rm(temp,{recursive:true,force:true}) }
}
