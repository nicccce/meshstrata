import { createRequire } from 'node:module'
import { readFile, readdir, mkdir, mkdtemp, writeFile, symlink, rm } from 'node:fs/promises'
import { resolve, dirname } from 'node:path'
import { pathToFileURL } from 'node:url'
export async function loadModules(root) {
  const require = createRequire(resolve(root,'controller/web/package.json')), ts = require('typescript')
  const runtime = resolve(process.env.B10_RUNTIME ?? '/root/meshstrata/.local/i04b10')
  await mkdir(runtime,{ recursive: true, mode: 0o700 })
  const out = await mkdtemp(resolve(runtime,'modules-'))
  await symlink(resolve(root,'controller/web/node_modules'),resolve(out,'node_modules'),'dir')
  await writeFile(resolve(out,'package.json'),' { "type": "module" } ')
  async function compile(directory) {
    for (const entry of await readdir(resolve(root,'controller/web/src',directory),{ withFileTypes: true })) {
      const file = `${directory}/${entry.name}`
      if (entry.isDirectory()) { await compile(file); continue }
      if (!file.endsWith('.ts')) continue
      const source = await readFile(resolve(root,'controller/web/src',file),'utf8')
      const js = ts.transpileModule(source,{ compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText.replace(/from (['"])(\.[^'"]+)\1/g,(_match,q,specifier) => `from ${q}${specifier}.js${q}`)
      const dest = resolve(out,file.replace(/\.ts$/,'.js')); await mkdir(dirname(dest),{ recursive: true }); await writeFile(dest,js)
    }
  }
  await compile('data')
  return { out, load: file => import(pathToFileURL(resolve(out,file+'.js'))), cleanup: () => rm(out,{ recursive: true, force: true }) }
}
