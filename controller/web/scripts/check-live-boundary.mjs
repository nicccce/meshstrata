import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { resolve, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'
import ts from 'typescript'
const src = fileURLToPath(new URL('../src/',import.meta.url)), visited = new Set()
async function walk(path) {
  if (visited.has(path)) return; visited.add(path)
  const raw = await readFile(path,'utf8'), ast = ts.createSourceFile(path,raw,ts.ScriptTarget.Latest,true)
  assert.ok(!/console\.|localStorage|sessionSecrets|useSimulatedTask|demo\/workspace|demo\/seeds/.test(raw),`live dependency crosses boundary: ${path}`)
  for (const statement of ast.statements) {
    if (!ts.isImportDeclaration(statement) || statement.importClause?.isTypeOnly || !ts.isStringLiteral(statement.moduleSpecifier)) continue
    const specifier = statement.moduleSpecifier.text
    if (specifier.startsWith('.')) { assert.ok(!specifier.includes('features/')); await walk(resolve(dirname(path),`${specifier}.ts`)) }
  }
}
await walk(resolve(src,'data/context.ts'))
const layout = await readFile(resolve(src,'app/AppLayout.vue'),'utf8'), router = await readFile(resolve(src,'app/router.ts'),'utf8')
assert.ok(layout.includes('appContext.mode === \'demo\'')); assert.ok(layout.includes('<LiveUnavailable v-else'))
assert.ok(router.includes("appContext.value.mode === 'live' && to.name !== 'live-unavailable'"))
const api = await readFile(resolve(src,'api.ts'),'utf8'); assert.ok(!/await fetch\(/.test(api),'legacy system read must use shared HTTP')
console.log(`Live dependency boundary passed: ${visited.size} shared modules, no demo/feature state or storage dependency; mounted pages remain gated`)
