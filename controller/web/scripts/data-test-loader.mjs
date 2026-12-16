import { readFile, writeFile, mkdir, mkdtemp, readdir, rm } from 'node:fs/promises'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { resolve, dirname } from 'node:path'
import ts from 'typescript'
export async function loadDataModules(extra = []) {
  const root = fileURLToPath(new URL('../',import.meta.url)), base = resolve(root,'node_modules/.cache')
  await mkdir(base,{ recursive: true })
  const temp = await mkdtemp(resolve(base,'i04-data-'))
  const files = (await readdir(resolve(root,'src/data'))).filter(n => n.endsWith('.ts')).map(n => `data/${n}`)
  files.push('app/access.ts','app/live-session.ts','app/query.ts','locale.ts','preferences.ts', ...extra)
  for (const file of files) {
    const source = await readFile(resolve(root,'src',file),'utf8')
    const js = ts.transpileModule(source,{ compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ESNext } }).outputText.replace(/(from\s+['"])(\.[^'"]+)(['"])/g,(_all,p,path,q) => `${p}${path}.mjs${q}`)
    const target = resolve(temp,file.replace(/\.ts$/,'.mjs')); await mkdir(dirname(target),{ recursive: true }); await writeFile(target,js)
  }
  return { load: name => import(pathToFileURL(resolve(temp,`${name}.mjs`)).href), cleanup: () => rm(temp,{ recursive: true, force: true }) }
}
