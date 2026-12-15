import assert from 'node:assert/strict'
import { readFile, writeFile, access } from 'node:fs/promises'
import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import { X509Certificate, createHash } from 'node:crypto'

const input = JSON.parse(await readFile(process.argv[2], 'utf8'))
const { root, output, origin, subscription_id: id } = input
const { chromium } = await import(pathToFileURL(resolve(root, '.local/browser-check/node_modules/playwright/index.mjs')).href)
const cert = new X509Certificate(await readFile(resolve(output, 'browser-tls/web-cert.pem')))
const spki = createHash('sha256').update(cert.publicKey.export({ type: 'spki', format: 'der' })).digest('base64')
const checks = []
let browser, context, page, phase = 'launch', failure
const save = async (name, value) => writeFile(resolve(output, name), JSON.stringify(value) + '\n', { mode: 0o600 })
const button = name => page.getByRole('button', { name, exact: true })
const copied = async () => {
  const response = page.waitForResponse(r => new URL(r.url()).pathname === `/api/v1/subscriptions/${id}/download-link` && r.request().method() === 'POST')
  await button('Copy URL').click()
  assert.ok((await response).ok())
  const url = await page.evaluate(() => navigator.clipboard.readText())
  assert.equal(url, input.url)
}
const download = async () => {
  const result = page.waitForEvent('download')
  await button('Download Mihomo config').click()
  const download = await result
  const bytes = await readFile(await download.path())
  return createHash('sha256').update(bytes).digest('hex')
}
try {
  browser = await chromium.launch({ headless: true, executablePath: resolve(root, '.local/browser-check/browsers/chromium_headless_shell-1194/chrome-linux/headless_shell'), args: ['--no-sandbox', `--ignore-certificate-errors-spki-list=${spki}`] })
  context = await browser.newContext({ viewport: { width: 1280, height: 900 }, locale: 'en-US', permissions: ['clipboard-read', 'clipboard-write'] })
  page = await context.newPage()
  page.setDefaultTimeout(30000)
  phase = 'login'
  await page.goto(origin + '/#/login')
  await page.locator('#live-account').fill('admin')
  await page.locator('#live-password').fill(input.password)
  await button('Sign in').click()
  await page.getByRole('heading', { name: 'Overview', exact: true }).waitFor()
  await page.goto(origin + '/#/client-config/subscriptions/' + id)
  phase = 'published_update'
  await page.getByText('A newer route version has been published.', { exact: true }).waitFor()
  await copied()
  assert.equal(await download(), input.old_sha256)
  checks.push('browser_initial_url_and_download')
  await button('Adopt this route version').click()
  await page.getByText('Confirm to synchronize this route version for the subscription. The subscription URL stays the same.', { exact: true }).waitFor()
  await page.getByLabel('Confirm the reviewed action and impact.').check()
  const response = page.waitForResponse(r => new URL(r.url()).pathname === `/api/v1/subscriptions/${id}/route-adoptions` && r.request().method() === 'POST')
  await button('Confirm action').click()
  const accepted = await response
  assert.equal(accepted.status(), 202)
  const request = accepted.request().postDataJSON()
  assert.deepEqual(request.route, input.latest)
  const body = await accepted.json()
  assert.equal(body.route_adoption.state, 'pending')
  assert.equal(body.route_adoption.confirmed_available, true)
  await save('browser-request.json', request)
  phase = 'pending'
  await page.getByText('The route version is synchronizing and awaiting confirmation.', { exact: true }).waitFor()
  await page.getByText('The confirmed configuration is still available to download.', { exact: true }).waitFor()
  await copied()
  assert.equal(await download(), input.old_sha256)
  checks.push('browser_adoption_and_pending_original_url')
  await save('browser-pending.json', { checks })
  const deadline = Date.now() + 90000
  while (Date.now() < deadline) {
    try { await access(resolve(output, 'browser-resume.json')); break } catch { await page.waitForTimeout(250) }
  }
  await access(resolve(output, 'browser-resume.json'))
  phase = 'confirmed'
  await button('Follow for at most 120 seconds').click()
  await page.getByText('The route version is confirmed. Refresh the existing subscription URL to obtain the new configuration.', { exact: true }).waitFor({ timeout: 120000 })
  await copied()
  const updated = await download()
  assert.notEqual(updated, input.old_sha256)
  await save('browser-updated.json', { sha256: updated })
  checks.push('browser_confirmed_original_url_returns_new_config')
} catch (error) {
  failure = { phase, type: error.name }
  await writeFile(resolve(output, 'browser-private-error.txt'), String(error.stack), { mode: 0o600 })
  process.exitCode = 1
} finally {
  const sensitive = context ? (await context.cookies()).map(c => c.value) : []
  await save('browser-secrets.json', { secrets_base64: sensitive.map(v => Buffer.from(v).toString('base64')) })
  await save('browser-result.json', { result: failure ? 'fail' : 'pass', failure, checks })
  await browser?.close()
}
