import assert from 'node:assert/strict'
import { readFile, writeFile, chmod } from 'node:fs/promises'
import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import { X509Certificate, createHash } from 'node:crypto'
const input = JSON.parse(await readFile(process.argv[2],'utf8'))
const { root,output,origin } = input
const { chromium } = await import(pathToFileURL(resolve(root,'.local/browser-check/node_modules/playwright/index.mjs')).href)
const labels = (await import('data:text/javascript,'+encodeURIComponent(await readFile(resolve(root,'controller/web/src/features/nodes/locales/en.ts'),'utf8')))).default.live
const cert = new X509Certificate(await readFile(input.web_cert_file)), spki = createHash('sha256').update(cert.publicKey.export({ type: 'spki',format: 'der' })).digest('base64')
const checks = [], errors = [], requests = []
let browser, page, phase = 'launch', outcome = 'failed', material, plan, token = ''
try {
 browser = await chromium.launch({ headless: true,executablePath: resolve(root,'.local/browser-check/browsers/chromium_headless_shell-1194/chrome-linux/headless_shell'),args: ['--no-sandbox',`--ignore-certificate-errors-spki-list=${spki}`] })
 const context = await browser.newContext({ viewport: { width: 1280,height: 900 },locale: 'en-US',acceptDownloads: true,permissions: ['clipboard-read','clipboard-write'] })
 page = await context.newPage(); page.setDefaultTimeout(30000)
 page.on('pageerror',() => errors.push('pageerror'))
 page.on('request',r => { const u = new URL(r.url()); if (u.pathname.startsWith('/api/v1/')) requests.push({ method: r.method(),path: u.pathname }) })
 const button = key => page.getByRole('button',{ name: labels[key],exact: true }), field = key => page.getByLabel(labels[key],{ exact: true })
 const action = async (key,path) => { const waiting = page.waitForResponse(r => new URL(r.url()).pathname === path && r.request().method() === 'POST'); await button(key).click(); const response = await waiting; assert.ok(response.ok()); return response.json() }
 phase = 'login-normal-navigation'
 await page.goto(origin+'/#/login'); await page.locator('#live-password').fill(input.password); await page.getByRole('button',{ name: 'Sign in',exact: true }).click(); await page.getByRole('heading',{ name: 'Overview',exact: true }).waitFor()
 await page.getByRole('link',{ name: 'Nodes',exact: true }).first().click(); await page.getByRole('link',{ name: labels.add,exact: true }).click()
 await field('name').fill('B09 actual node'); await field('controlAddress').fill('127.0.0.1'); await field('address').fill('127.0.0.1')
 material = await action('create','/api/v1/nodes'); token = material.token; const nodePath = `/api/v1/nodes/${material.node_id}`
 await page.getByRole('heading',{ name: 'B09 actual node',exact: true }).waitFor(); await button('generate').waitFor(); assert.equal(await field('oneTimeToken').count(),0); checks.push('ordinary_https_login_sidebar_real_node_creation_and_initial_token_handoff')
 phase = 'actual-plan'
 for (const [key,value] of Object.entries({ listen: '127.0.0.1',advertised: '127.0.0.1',first: String(input.pool_first),last: String(input.pool_first+3),requested: '0',destination: `127.0.0.1:${input.reality_port}`,names: 'test.local',bootstrap: '127.0.0.1',resolvers: '127.0.0.1',canary: '127.0.0.1',canaryPort: String(input.canary_port) })) await field(key).fill(value)
 const approve = page.getByLabel(new RegExp(labels.approveChoices)); await approve.check(); plan = await action('generate',nodePath+'/setup-plan'); assert.equal(plan.node_revision,material.revision); await page.getByText(labels.states.awaiting_report,{ exact: false }).waitFor(); checks.push('real_explicit_revision_plan_and_awaiting_report_readback')
 phase = 'command-and-input'
 for (const [key,value] of Object.entries({ trustHash: input.review_key_sha256,installerHash: input.installer_sha256,trustKey: input.review_key_file,caFile: input.management_ca_file,caFingerprint: material.ca_fingerprint,apiEndpoint: new URL(origin).host,protectEndpoints: '127.0.0.1:8081' })) await field(key).fill(value)
 await field('approveTrust').check(); const command = await field('command').inputValue(); assert.ok(!command.includes(token)); await button('copyCommand').click(); assert.equal(await page.evaluate(() => navigator.clipboard.readText()),command)
 await field('approveInput').check(); const downloadEvent = page.waitForEvent('download'); await button('downloadInput').click(); const download = await downloadEvent, destination = resolve(output,'node-setup.input'); await download.saveAs(destination); await chmod(destination,0o600)
 const generated = JSON.parse(await readFile(destination,'utf8')); assert.deepEqual(generated.plan,plan); assert.equal(generated.enrollment_token,token); assert.equal(generated.contract,'meshstrata.setup.v1')
 await writeFile(resolve(output,'command.txt'),command,{ mode: 0o600 }); assert.ok(!(await page.evaluate(() => JSON.stringify({ ...localStorage }))).includes(token)); checks.push('real_controller_plan_token_download_public_command_clipboard_and_storage_boundary')
 phase = 'real-reissue-stale'
 await page.getByText(labels.reissue,{ exact: true }).click(); const reissued = await action('confirmReissue',nodePath+'/enrollment'); token = reissued.token; assert.ok(reissued.revision > plan.node_revision); await page.getByText(labels.stale,{ exact: true }).waitFor(); assert.equal(await approve.isChecked(),false); assert.equal(await button('generate').isDisabled(),true)
 await approve.check(); const newPlan = await action('generate',nodePath+'/setup-plan'); assert.equal(newPlan.node_revision,reissued.revision); assert.deepEqual(newPlan.choices,plan.choices); assert.notDeepEqual(newPlan.plan,plan.plan); await page.getByText(labels.states.awaiting_report,{ exact: false }).waitFor(); checks.push('real_reissued_token_revision_stale_then_explicit_same_choices_new_plan')
 phase = 'real-policy-rejection'
 await field('canaryPort').fill(String(input.denied_port)); await approve.check(); await button('generate').click(); await page.getByText(/LOCAL_POLICY_DENIED/).waitFor(); checks.push('real_controller_independent_allowlist_denial_visible_without_revision_retry')
 phase = 'refresh-unreported-boundary'
 await page.reload(); await page.getByRole('heading',{ name: 'B09 actual node',exact: true }).waitFor(); await page.getByText(labels.states.awaiting_report,{ exact: false }).waitFor(); assert.equal(await field('oneTimeToken').count(),0); assert.equal(await button('apply').count(),0); assert.equal(await page.getByRole('link',{ name: labels.openRoute,exact: true }).count(),0); assert.ok(await button('downloadInput').isDisabled()); checks.push('real_reload_unreported_state_no_secret_no_false_install_apply_ready_or_editor_link')
 assert.deepEqual(errors,[]); outcome = 'passed'
} catch { process.exitCode = 1; console.error(`B09 real Controller browser check failed in ${phase}; raw values suppressed.`) }
finally {
 await writeFile(resolve(output,'browser-result.json'),JSON.stringify({ outcome,phase,checks,page_errors: errors,request_count: requests.length,first_unverified_boundary: 'Execute the downloaded typed input and approved command on a real Ubuntu/systemd or Alpine/OpenRC node; then report/apply/current-ready via UI. This run does not install a service.' },null,2),{ mode: 0o600 })
 if (outcome === 'failed' && page) await writeFile(resolve(output,'failed-ui.txt'),(await page.locator('body').innerText()).replaceAll(token || '[none]','[redacted]').replaceAll(input.password,'[redacted]'),{ mode: 0o600 }).catch(() => {})
 await browser?.close(); input.password = ''; token = ''; material = undefined
 if (outcome === 'passed') console.log(`B09 real HTTPS Controller/SQLite browser checks passed: ${checks.length}; installer/platform boundary remains separate.`)
}
