// Run against a local Vite server. All API calls use in-memory fixtures.
const assert = require('node:assert/strict')
const { chromium } = require(process.env.MESHSTRATA_PLAYWRIGHT_MODULE || 'playwright')
const base = process.env.MESHSTRATA_PREVIEW_URL || 'http://127.0.0.1:5173'
const nodeId = 'node_' + '1'.repeat(32)
const nextId = 'node_' + '2'.repeat(32)
const caps = {
  contract:'meshstrata.frontend.v1', instance_id:'console_tests',
  api:{ auth:true,nodes:true,tasks:true,preparation:true,routes:true,catalog:true,egress:true,subscriptions:true },
  journeys:{ node_setup:'unavailable',dual_reality:'unavailable',cleanup_status:'unavailable',bounded_logs:'unavailable' },
}
const node = {
  id:nodeId,name:'edge-01',revision:1,updated_at:new Date().toISOString(),connection_mode:'direct', role:'node',
  control_address:'192.0.2.5',proxy_address:'192.0.2.5:20000',control:'offline',tunnel:'unknown',
  verification:'not_checked',target_dns_revision:1,last_confirmed_at:null,
}
async function run() {
  const browser = await chromium.launch({ headless:true, executablePath:process.env.MESHSTRATA_CHROMIUM, args:['--no-sandbox','--disable-gpu','--disable-dev-shm-usage'] })
  try {
    const page = await browser.newPage({ locale:'zh-CN', viewport:{width:1360,height:860} })
    page.setDefaultTimeout(30000)
    let loggedIn = false, attempts = 0, removed = 0
    let quota = { node_id: nodeId, revision: 1, interfaces: ['eth0', 'lo'], policy: null, usage: null }
    const errors = []
    let planned, generatedProfile, generatedSubscription, saved
    let profileWrites = 0, reads = 0
    const pin = kind => ({id:kind+'_'+'5'.repeat(32),revision:1,digest:'d'.repeat(64)})
    const routeItem = {pin:pin('route'),name:'Fixture route',published:pin('route'),egress:pin('policy'),egress_is_default:true,business_udp:false}
    const plan = {id:'setup_'+'3'.repeat(32),revision:1,digest:'a'.repeat(64)}
    const expires = new Date(Date.now()+900000).toISOString()
    page.on('pageerror', e=>errors.push(e.message))
    page.on('console', m=>{ if (m.type()==='warning' && /intlify|Vue warn/.test(m.text())) errors.push(m.text()) })
    page.on('dialog', d=>d.accept())
    if (process.env.MESHSTRATA_STATIC) {
      const path = require('node:path')
      const root = path.resolve(__dirname, '../../internal/webui/dist')
      await page.route('**/*', route => {
        const url = new URL(route.request().url())
        if (url.origin !== base || !/^\/(?:assets\/[a-zA-Z0-9_.-]+)?$/.test(url.pathname)) return route.abort()
        return route.fulfill({ path: path.join(root, url.pathname === '/' ? 'index.html' : url.pathname) })
      })
    }
    await page.route('**/api/**', route=>{
      const req = route.request(), url = new URL(req.url()), path = url.pathname
      const send = (json,status=200) => route.fulfill({json,status})
      if (path.endsWith('/auth/session')) return loggedIn ? send({ username:'admin',csrf_token:'a'.repeat(43),expires_at:new Date(Date.now()+600000).toISOString() }) : send({error:{code:'UNAUTHENTICATED'}},401)
      if (path.endsWith('/login')) { loggedIn = true; attempts++; return route.fulfill({status:204}) }
      if (path.endsWith('/capabilities')) return send(url.search ? {...caps,contract:'meshstrata.frontend.v2',setup:{contract:'meshstrata.setup.v1',control_protocol:'meshstrata.control.v2.setup-v1',api_installed:true,installer:'unavailable'}} : caps)
      if (path.endsWith('/settings/node-setup')) return send({
        canaries:[{host:'192.0.2.12',port:8445},{host:'2001:db8::1',port:80}], builtin:true,
        api_endpoint:'192.0.2.12:443', reality:{destination:'192.0.2.12:8445',server_name:'console.example'},
      })
      if (path.endsWith('/settings/node-setup/resolve')) {
        assert.equal(req.postDataJSON().name, 'custom.example')
        return send({addresses:['192.0.2.45']})
      }
      if (path.endsWith('/setup-plan')) {
        planned=req.postDataJSON().choices
        return send({contract:'meshstrata.setup.v1',node_id:nodeId,node_revision:1,plan,expires_at:expires,choices:planned})
      }
      if (path.endsWith('/'+nodeId)) return send(node)
      if (path.endsWith('/nodes') && url.searchParams.get('limit')==='25' && quota.revision>1) return send({items:removed?[]:[node],next_cursor:null})
      if (path.endsWith('/traffic/quotas')) return send({items:[quota]})
      if (path.endsWith('/traffic-quota') && req.method()==='PUT') {
        const input = req.postDataJSON()
        const at = '2026-12-15T12:00:00Z'
        assert.equal(input.expected_revision, quota.revision)
        assert.ok(req.headers()['x-csrf-token'])
        if (!input.disable) {
          assert.deepEqual(input.policy,{interface:'eth0',direction:'tx',limit_bytes:'500000000000',warn_percent:80,reset_day:1,utc_offset:8})
          assert.equal(input.set_used_bytes,'425000000000')
        }
        quota = { ...quota, revision:quota.revision+1, policy:input.policy ?? null, usage:input.disable?null:{
          starts_at:'2026-11-30T16:00:00Z', resets_at:'2026-12-31T16:00:00Z', as_of:at, baseline_at:at,
          sample_count:0, expected_samples:0, baseline_bytes:input.set_used_bytes, used_bytes:input.set_used_bytes,
          remaining_bytes:'75000000000', status:'warning',
        }}
        return send(quota)
      }
      if (path.endsWith('/nodes') && req.method()==='GET' && url.searchParams.get('limit')==='200' && !removed) {
        return send({items:[
          node,
          {...node,id:'node_'+'3'.repeat(32),name:'reverse-01',connection_mode:'reverse_tunnel'},
          {...node,id:nextId,name:'exit-01'},
        ],next_cursor:null})
      }
      if (path.endsWith('/enrollment')) return send({node_id:nodeId,state:'pending',expires_at:null,relay_node_id:null})
      if (path.endsWith('/setup')) return send({contract:'meshstrata.setup.v1',node_id:nodeId,node_revision:1,plan:planned?plan:null,state:planned?'awaiting_install':'unplanned',report:null,candidate:null,observed_at:null,expires_at:planned?expires:null,prepared:null})
      if (path.endsWith('/'+nodeId+'/remove') && req.method()==='POST') {
        removed++
        assert.equal(req.postDataJSON().expected_revision,1)
        return send({task_id:'task_'+'2'.repeat(32)},202)
      }
      if (path.endsWith('/routes')) return send({items:[routeItem],next_cursor:null})
      if (path.endsWith('/rule-profiles') && req.method()==='POST') {
        profileWrites++
        generatedProfile = req.postDataJSON()
        return send({pin:pin('profile')},202)
      }
      if (path.endsWith('/subscriptions') && req.method()==='POST') {
        const retry = !!generatedSubscription
        generatedSubscription = req.postDataJSON()
        if (!retry) return send({error:{code:'DEPENDENCY_IN_USE'}},409)
        saved = {...generatedSubscription,id:pin('sub').id,revision:1,updated_at:new Date().toISOString(),
          entries:[],sync:'pending',desired_revision:1,confirmed_revision:null,revoked_at:null,operations:[],route_adoption:null}
        return send(saved,202)
      }
      if (saved && path.endsWith('/subscriptions/'+saved.id)) {
        reads++
        return send(reads === 1 ? saved : {...saved,sync:'confirmed',confirmed_revision:1})
      }
      if (saved && path.endsWith('/'+saved.id+'/preview')) return send({
        proxy_labels:[],groups:[],issues:[],rules:['DOMAIN-SUFFIX,docs.example,All-Proxies','MATCH,All-Proxies'],
        client_groups:[{name:'All-Proxies',type:'select',proxies:['自动选择','故障转移','DIRECT',routeItem.name]}],
      },202)
      if (req.method()!=='GET') errors.push(req.method()+' '+path)
      return send({items:[],next_cursor:null})
    })
    async function inspect(name) {
      await page.waitForTimeout(320)
      const overflow = await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth)
      if (overflow>2) {
        const elements = await page.evaluate(() => [...document.querySelectorAll('body *')].filter(e=>e.getBoundingClientRect().right > innerWidth+2).map(e=>e.tagName+'.'+e.className).slice(0,8))
        errors.push(name+' overflows by '+overflow+' '+elements.join(' '))
      }
      if (process.env.MESHSTRATA_BROWSER_OUTPUT) await page.screenshot({path:process.env.MESHSTRATA_BROWSER_OUTPUT+'/'+name+'.png'})
    }
    await page.goto(base)
    await page.locator('#live-password').waitFor()
    await inspect('login')
    await page.locator('[type=submit]').click()
    await page.locator('.field-error').waitFor()
    assert.equal(attempts,0)
    await page.fill('#live-password','test')
    await page.locator('[type=submit]').click()
    await page.locator('.guide a').waitFor()
    await inspect('overview')
    await page.locator('.guide a').click()
    await page.locator('#create-proxy').waitFor()
    await inspect('enrollment')
    assert.equal(await page.locator('#create-control').count(),0)
    assert.equal(await page.locator('form input:visible').count(),2)
    await page.locator('#create-advanced summary').click()
    await page.locator('#custom-control').click()
    await page.locator('#create-control').waitFor()
    await page.locator('#custom-control').click()
    await page.locator('#create-advanced summary').click()
    await page.locator('.help-tip').first().hover()
    await page.locator('.n-tooltip').waitFor()
    await page.mouse.move(0,0)
    await page.locator('.help-tip').first().focus()
    await page.locator('.n-tooltip').waitFor()
    await page.keyboard.press('Escape')
    await page.locator('.n-tooltip').waitFor({state:'hidden'})
    await page.fill('#create-proxy','https://wrong.example')
    await page.locator('form [type=submit]').click()
    await page.locator('#create-proxy-error').waitFor()
    await page.mouse.move(0,0)
    await page.setViewportSize({width:375,height:812})
    await inspect('mobile-enroll')
    for (const [url,id] of [['/overview','overview'],['/nodes','nodes'],['/routes/new','route'],['/client-config/subscriptions/new','subscription'],['/nodes/'+nodeId,'detail']]) {
      await page.goto(base+'/#'+url)
      await page.waitForURL('**/#'+url)
      await page.locator('h1').first().waitFor()
      await inspect('mobile-'+id)
      if (id==='detail') {
        await page.locator('#setup-summary').waitFor()
        const monitor = page.locator('.quota')
        await monitor.getByText('设置流量额度').click()
        await monitor.locator('input[list]').fill('eth0')
        await monitor.locator('label select').first().selectOption('tx')
        await monitor.locator('#quota-limit').fill('0')
        assert.ok(await monitor.locator('[type=submit]').isDisabled())
        await monitor.locator('#quota-limit').fill('500')
        await monitor.locator('#quota-reading').fill('425')
        await inspect('mobile-quota-form')
        await monitor.locator('[type=submit]').click()
        await monitor.getByText('接近上限').waitFor()
        assert.equal(await monitor.locator('progress').getAttribute('value'),'85')
        assert.ok(await monitor.locator('h2').evaluate(el => el.getBoundingClientRect().top > 55))
        await inspect('mobile-quota')
        await page.setViewportSize({width:1360,height:860})
        await monitor.scrollIntoViewIfNeeded()
        await inspect('desktop-quota')
        await page.goto(base+'/#/nodes')
        await page.locator('td .meter.warning').waitFor()
        await inspect('quota-list')
        await page.locator('a.node-link').first().click()
        await page.setViewportSize({width:375,height:812})
        await monitor.getByText('调整额度').click()
        assert.equal(await monitor.locator('#quota-reading').inputValue(),'')
        await monitor.getByText('关闭监测并清除设置').click()
        await monitor.getByText('设置流量额度').waitFor()
        assert.equal(quota.policy,null)
        await page.locator('#setup-summary').waitFor()
        assert.ok((await page.locator('#setup-summary').innerText()).includes('console.example'))
        assert.ok(!(await page.locator('#plan-advanced').evaluate(el=>el.open)))
        await page.setViewportSize({width:1360,height:860})
        await inspect('setup')
        await page.locator('#plan-advanced summary').click()
        assert.equal(await page.locator('#plan-bootstrap').inputValue(),'1.1.1.1')
        assert.equal(await page.locator('#plan-resolvers').inputValue(),'https://1.1.1.1/dns-query')
        assert.equal(await page.locator('#plan-destination').inputValue(),'192.0.2.12:8445')
        await page.locator('#plan-names').fill('custom.example')
        await page.locator('#resolve-reality').click()
        await page.waitForFunction(()=>document.getElementById('plan-destination').value==='192.0.2.45:443')
        await page.locator('#restore-target').click()
        assert.equal(await page.locator('#plan-names').inputValue(),'console.example')
        const probe = page.locator('.field').filter({has: page.locator('#probe-label')})
        await probe.getByText('192.0.2.12:8445').waitFor()
        await probe.locator('.n-base-selection').click()
        await page.getByText('[2001:db8::1]:80',{exact:true}).click()
        await probe.getByText('[2001:db8::1]:80').waitFor()
        await page.setViewportSize({width:375,height:812})
        await page.reload()
        await page.locator('#setup-summary').waitFor()
        assert.equal(await page.locator('#plan-relay').count(),0)
        await page.locator('form .approval .n-checkbox').first().click()
        assert.ok(await page.locator('form [type=submit]').isEnabled())
        await page.locator('form [type=submit]').click()
        await page.waitForFunction(()=>!document.getElementById('setup-summary'))
        assert.equal(planned.reality_destination,'192.0.2.12:8445')
        assert.deepEqual(planned.canary,{host:'192.0.2.12',port:8445})
        assert.deepEqual(planned.server_names,['console.example'])
        assert.deepEqual(planned.allowed_next_nodes,[])
        assert.deepEqual(planned.dns,{bootstrap:['1.1.1.1'],resolvers:['https://1.1.1.1/dns-query'],ipv6:false})
      }
      if (id==='route') {
        assert.equal(await page.locator('article select').count(),1)
        assert.equal(await page.locator('.editor input').first().inputValue(),'route-01')
      }
      if (id==='subscription') {
        assert.ok(await page.locator('[type=datetime-local]').inputValue())
        await page.getByText('Fixture route',{exact:false}).first().waitFor()
        assert.equal(await page.locator('.subscription-form select:visible').first().inputValue(),'split')
        await page.getByText('DNS 解析设置（高级）').click()
        const dns = page.locator('.subscription-form .columns textarea')
        assert.equal(await dns.last().inputValue(),'https://1.1.1.1/dns-query')
        await dns.last().fill('invalid')
        await page.locator('.subscription-form button.primary').click()
        await page.waitForTimeout(100)
        assert.ok(await page.locator('.subscription-form .field-error').count()>=2)
        assert.equal(generatedProfile,undefined)
        await page.getByRole('button',{name:'恢复推荐 DNS'}).click()
        await page.locator('.subscription-form .route-row input[type=checkbox]').first().check()
        await page.getByText('查看、粘贴或编辑分流规则').click()
        await page.locator('.add-rule input').fill('docs.example')
        await page.locator('.add-rule button').click()
        assert.ok((await page.locator('.rule-source textarea').inputValue()).startsWith('DOMAIN-SUFFIX,docs.example,PROXY\n'))
        await inspect('mobile-routing')
        await page.locator('.subscription-form button.primary').click()
        await page.locator('.problem').waitFor()
        assert.ok(generatedProfile.source.includes('DOMAIN-SUFFIX,cn,DIRECT'))
        assert.ok(generatedProfile.source.endsWith('MATCH,PROXY'))
        assert.deepEqual(generatedSubscription.profile,pin('profile'))
        assert.deepEqual(generatedSubscription.routes,[routeItem.published])
        assert.equal(generatedSubscription.preferences.auto_select,true)
        assert.equal(generatedSubscription.preferences.mode,'system_proxy')
        assert.deepEqual(generatedSubscription.preferences.dns.direct,['https://dns.alidns.com/dns-query','https://doh.pub/dns-query'])
        await page.locator('.subscription-form button.primary').click()
        await page.getByText('已同步',{exact:true}).waitFor()
        assert.equal(profileWrites,1)
        await page.getByRole('button',{name:'预览分流规则'}).click()
        await page.getByText(/DOMAIN-SUFFIX,docs.example,All-Proxies/).waitFor()
        await inspect('mobile-subscription-preview')
      }
    }
    await page.locator('.retire summary').click()
    assert.ok(!(await page.locator('.retire code').first().innerText()).includes('--confirm'))
    await page.locator('.retire .n-checkbox').nth(1).click()
    assert.ok((await page.locator('.retire code').first().innerText()).endsWith('--purge'))
    await page.locator('.retire .n-button--error-type').click()
    const modal = page.locator('.n-modal')
    const submit = modal.locator('.n-button--error-type')
    assert.ok(await submit.isDisabled())
    await modal.locator('input').fill(node.name)
    await submit.click()
    await page.waitForURL('**/#/nodes')
    assert.equal(removed,1)
    assert.deepEqual(errors,[])
    console.log('Console UX passed: login, onboarding, traffic quota, help, invalid input, mobile layouts and confirmed node removal.')
  } finally { await browser.close() }
}
run().catch(e=>{console.error(e);process.exitCode=1})
