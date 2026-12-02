import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { readFile, writeFile, mkdir } from 'node:fs/promises'
import { resolve, dirname } from 'node:path'
import { pathToFileURL } from 'node:url'
import { loadModules } from './loader.mjs'
const root = resolve(process.argv[2] ?? '.'), modules = await loadModules(root)
try {
  const require = createRequire(resolve(root,'controller/web/package.json')), ts = require('typescript'), compiler = require('@vue/compiler-sfc')
  const files = ['app/context.ts','app/query.ts','composables/useRequestScope.ts','features/routes/live.ts','features/routes/LiveFeedback.vue','features/routes/LiveTask.vue','features/routes/LiveRoutesPage.vue','features/routes/LiveRouteDetailPage.vue','features/egress/LiveEgressPanel.vue','features/route-editor/LiveRouteEditorPage.vue','features/routes/locales/en.ts','features/routes/locales/zh-CN.ts']
  for (const file of files) {
    const raw = await readFile(resolve(root,'controller/web/src',file),'utf8')
    const code = file.endsWith('.vue') ? compiler.compileScript(compiler.parse(raw).descriptor,{ id:'b10-ssr', inlineTemplate:true }).content : raw
    const js = ts.transpileModule(code,{ compilerOptions: { module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ES2022 } }).outputText.replace(/from (['"])(\.[^'"]+)\1/g,(_match,q,specifier) => `from ${q}${specifier.replace(/\.vue$/,'').replace(/\/b10$/,'/b10/index')}.js${q}`)
    const dest = resolve(modules.out,file.replace(/\.(vue|ts)$/,'.js')); await mkdir(dirname(dest),{recursive:true}); await writeFile(dest,js)
  }
  const runtime = resolve(modules.out,'runtime.mjs')
  await writeFile(runtime,`export { createSSRApp, h, shallowRef } from 'vue'; export { renderToString } from '@vue/server-renderer'; export { createRouter, createMemoryHistory, RouterView } from 'vue-router'; export { createI18n } from 'vue-i18n'; export { NDialogProvider } from 'naive-ui';`)
  const { createSSRApp,h,shallowRef,renderToString,createRouter,createMemoryHistory,RouterView,createI18n,NDialogProvider } = await import(pathToFileURL(runtime))
  const { appContextKey } = await modules.load('app/context'), { createLiveContext } = await modules.load('data/context')
  const { default: Editor } = await modules.load('features/route-editor/LiveRouteEditorPage'), { default: Egress } = await modules.load('features/egress/LiveEgressPanel')
  let requests = 0
  for (const language of ['en','zh-CN']) {
    const { default: messages } = await modules.load('features/routes/locales/'+language)
    const context = createLiveContext({fetcher: async () => { requests++; throw Error('unexpected request') }})
    const router = createRouter({ history:createMemoryHistory(), routes:[{path:'/routes/new',name:'route-new',component:Editor},{path:'/egress',name:'test-egress',component:Egress,props:{nodeId:'node_'+'2'.repeat(32)}}] })
    const i18n = createI18n({legacy:false,locale:language,messages:{[language]:{features:{routes:messages}}}})
    const app = createSSRApp({render: () => h(NDialogProvider,null,{default: () => h(RouterView)})})
    app.use(router); app.use(i18n); app.provide(appContextKey,shallowRef(context))
    await router.push('/routes/new'); await router.isReady()
    const editor = await renderToString(app)
    assert.ok(editor.includes(messages.live.quickUnavailable)); assert.ok(editor.includes(messages.live.memoryDraft))
    assert.ok(editor.includes(messages.live.policyRequired)); assert.equal((editor.match(/<article/g) ?? []).length,2)
    assert.ok(new RegExp(`<button[^>]*disabled[^>]*>${messages.live.publish}</button>`).test(editor))
    assert.ok(new RegExp(`<button[^>]*disabled[^>]*>${messages.live.saveDraft}</button>`).test(editor))
    await router.push('/egress'); const egress = await renderToString(app)
    assert.ok(egress.includes(messages.live.dnsRequired)); assert.ok(!egress.includes('MATCH →'))
    context.dispose()
  }
  assert.equal(requests,0)
  // Source-level responsive constraints, not a substitute for a 390px browser render.
  for (const file of files.filter(f => f.endsWith('.vue'))) {
    const raw = await readFile(resolve(root,'controller/web/src',file),'utf8')
    assert.ok(!/(?:[;{])\s*min-width:\s*(?:[4-9]\d\d|\d{4,})px/.test(raw),file)
    assert.ok(!/(?:[;{])\s*width:\s*(?:[4-9]\d\d|\d{4,})px/.test(raw),file)
  }
  process.stdout.write('B10 Vue SSR checks passed: en/zh actual editor and egress components, two fixed hops, missing DNS/material guidance, disabled save/publish/quick setup, zero implicit network/demo, responsive width constraints. Browser/390px visual interaction not tested.\n')
} finally { await modules.cleanup() }
