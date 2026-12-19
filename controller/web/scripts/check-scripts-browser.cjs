// Serve the production UI from disk and keep all requests in this fixture.
const assert = require('node:assert/strict')
const path = require('node:path')
const { chromium } = require(process.env.MESHSTRATA_PLAYWRIGHT_MODULE || 'playwright')
const root = path.resolve(__dirname, '../../internal/webui/dist')
const origin = 'http://127.0.0.1:5173'
const caps = {
  contract: 'meshstrata.frontend.v1', instance_id: 'checks',
  api: { auth:true, nodes:true, tasks:true, preparation:true, routes:true, catalog:true, egress:true, subscriptions:true },
  journeys: { node_setup:'unavailable', dual_reality:'unavailable', cleanup_status:'unavailable', bounded_logs:'unavailable' },
}
async function main() {
  const browser = await chromium.launch({ headless:true, executablePath:process.env.MESHSTRATA_CHROMIUM })
  try {
    const page = await browser.newPage({ locale:'zh-CN', viewport:{width:1360,height:960} })
    const errors = []
    let job, runs = [], executed = 0
    page.setDefaultTimeout(8000)
    page.on('pageerror', e => errors.push(e.message))
    page.on('console', m => { if (m.type() === 'warning' && /intlify|Vue warn/.test(m.text())) errors.push(m.text()) })
    await page.route('**/*', route => {
      const req = route.request(), url = new URL(req.url())
      const target = url.pathname
      if (url.origin !== origin) return route.abort()
      if (/^\/(?:assets\/[a-zA-Z0-9_.-]+)?$/.test(target)) {
        return route.fulfill({ path: path.join(root, target === '/' ? 'index.html' : target) })
      }
      const send = json => route.fulfill({json})
      if (target.endsWith('/auth/session')) return send({username:'admin',expires_at:new Date(Date.now()+600000).toISOString(),csrf_token:'a'.repeat(43)})
      if (target.endsWith('/capabilities')) return send(caps)
      if (target.endsWith('/nodes')) return send({items:[],next_cursor:null})
      if (target.endsWith('/scripts')) return send({runtime:'docker',network_allowed:true,items:job?[job]:[]})
      if (target.includes('/scripts/script_')) {
        const id = target.split('/')[4]
        if (req.method() !== 'GET') assert.ok(req.headers()['x-csrf-token'])
        if (req.method() === 'PUT') {
          const input = req.postDataJSON()
          assert.equal(input.language,'shell')
          assert.ok(!input.enabled && !input.network)
          job = { ...input, id, revision:1, has_secret:false, next_at:0, last_at:0, last_state:'', last_status:'' }
        }
        if (target.endsWith('/run')) {
          assert.equal(req.postDataJSON().last_run_id,runs[0]?.id ?? '')
          for (let i=0;i<6;i++) {
            const at = Date.now() - (6-i)*900000
            const output = {status:'warning',summary:'本期用量接近预警线',metrics:[
              {label:'本期已用',value:[100,204,220,351,410,425][i],max:500,unit:'GB'},
              {label:'接口延迟',value:[26,29,27,33,24,28][i],unit:'ms'}],
              rows:[{区域:'香港',状态:'正常',延迟:'28 ms'},{区域:'东京',状态:'正常',延迟:'41 ms'}]}
            runs.unshift({id:'run_'+String(i+1).padStart(32,'0'),revision:1,state:'success',trigger:'manual',
              started_at:at,finished_at:at+93,stdout:JSON.stringify(output),stderr:i===0?'<img src=x>':'流量查询完成 · 已检查 2 个区域',exit_code:0,truncated:false,synced:false,issue:''})
          }
          job.last_state='success'
          job.last_status='warning'
          job.last_at=runs[0].started_at
          executed++
        }
        if (req.method()==='DELETE') { job=null; return route.fulfill({status:204}) }
        return send({...job,runs})
      }
      return route.abort()
    })
    const shot = async name => {
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 2))
      if (process.env.MESHSTRATA_BROWSER_OUTPUT) await page.screenshot({path:path.join(process.env.MESHSTRATA_BROWSER_OUTPUT,name+'.png'),fullPage:true})
    }
    const click = name => page.getByRole('button',{name,exact:true}).click()
    await page.goto(origin + '/#/activity?tab=scripts')
    await click('新建脚本')
    await page.locator('.editor input[type=file]').setInputFiles({name:'usage.sh',mimeType:'text/plain',buffer:Buffer.from("echo '{}'")})
    await page.locator('#script-name').fill('月流量与延迟检测')
    await click('保存脚本')
    await click('立即运行')
    assert.equal(executed,0)
    await click('确认')
    await page.locator('.metrics progress').waitFor()
    assert.equal(executed,1)
    assert.equal(await page.locator('.metrics progress').getAttribute('value'),'85')
    assert.equal(await page.locator('.metric svg').count(),2)
    assert.equal(await page.locator('.output tbody tr').count(),2)
    assert.equal(await page.locator('.jobs .warning').innerText(),'预警')
    await shot('scripts-desktop')
    await page.setViewportSize({width:375,height:812})
    await shot('scripts-mobile')
    await page.locator('.history select').selectOption({index:6})
    assert.equal(await page.locator('.output img').count(),0)
    assert.ok((await page.locator('.output').innerText()).includes('<img src=x>'))
    assert.equal(await page.locator('.metrics progress').getAttribute('value'),'20')
    await click('编辑脚本')
    await shot('scripts-editor')
    await click('取消')
    await click('删除')
    await click('确认')
    await page.getByText(/还没有脚本/).waitFor()
    assert.deepEqual(errors,[])
    console.log('Script browser checks passed: upload, confirmation, trend, progress, table, text logs, mobile, delete.')
  } finally { await browser.close() }
}
main().catch(e=>{console.error(e);process.exitCode=1})
