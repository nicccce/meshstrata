// Exercise the live route editor against a local Vite server or embedded web assets.
// All administrative requests are intercepted. No controller or agent is needed.
const assert = require('node:assert/strict')
const path = require('node:path')
const { chromium } = require(process.env.MESHSTRATA_PLAYWRIGHT_MODULE || 'playwright')
const base = process.env.MESHSTRATA_PREVIEW_URL || 'http://127.0.0.1:5173'
const caps = {
  contract: 'meshstrata.frontend.v1', instance_id: 'route_tests',
  api: { auth:true, nodes:true, tasks:true, preparation:true, routes:true, catalog:true, egress:true, subscriptions:true },
  journeys: { node_setup:'unavailable', dual_reality:'unavailable', cleanup_status:'unavailable', bounded_logs:'unavailable' },
}
const now = new Date().toISOString(), expires = new Date(Date.now()+900000).toISOString()
const id = (kind, n) => kind+'_'+String(n).repeat(32)
const pin = (kind, n) => ({ id:id(kind,n), revision:1, digest:String(n).repeat(64) })
const nodes = ['Entry', 'Exit', 'Relay'].map((name,i) => ({
  id:id('node',i+1), name, revision:4, updated_at:now, connection_mode:'direct', role:'node',
  control_address:'192.0.2.'+(i+1), proxy_address:'192.0.2.'+(i+1)+':23450', control:'online', tunnel:'unknown',
  verification:'not_checked', target_dns_revision:1, last_confirmed_at:null,
}))
const [entry, exit, relay] = nodes
function setup(node) {
  const n = nodes.indexOf(node)+1
  const socket = pin('socket',n)
  const endpoint = {host:node.control_address,port:0,protocol:'vless',cipher:'',server_name:'test.example',reality_public_key:'a'.repeat(42)+'A',short_id:'0123'}
  const dns = {pin:pin('dns',n),bootstrap:['192.0.2.53'],resolvers:['192.0.2.53'],ipv6:false}
  const sockets = [{pin:socket,protocol:'vless',pool_first:23450,pool_last:23451,spec:{address:'0.0.0.0',requested_port:0,transport:'tcp',certificate:null,private_key:null,reality_key:null,reality_destination:'192.0.2.10:443',server_names:['test.example'],short_ids:['0123']}}]
  const hop = {node_id:node.id,node_revision:4,node_config:socket,socket,dns:dns.pin,dial_ip:node.control_address,endpoint}
  const observation = {revision:4,observed_at:now,expires_at:expires,current:true,capabilities:[]}
  const preparation = {node_id:node.id,revision:4,prepared_revision:2,dns,sockets,dependencies:[],observation}
  const allowed_next_nodes = node === entry ? [exit.id,relay.id] : node === relay ? [exit.id] : []
  return {
    contract:'meshstrata.setup.v1', node_id:node.id, node_revision:4, state:'ready',
    plan:pin('setup',n), report:pin('report',n), observed_at:now, expires_at:expires,
    candidate:{dns,sockets,endpoint}, prepared:{hop,preparation,allowed_next_nodes},
  }
}

async function scenario(browser, name, expected) {
  const page = await browser.newPage({ locale:'zh-CN', viewport:{width:name==='three-hop'?375:1360,height:860} })
  page.setDefaultTimeout(10000)
  const writes = [], errors = []
  const policy = pin('policy',7), draft = pin('route',8), task = id('task',9)
  let saved, revokeNext = false
  const byId = key => page.getByTestId('route-'+key)
  const select = byId('node'), submit = byId('submit')
  page.on('pageerror', error => errors.push(error.message))
  page.on('console', msg => { if (msg.type()==='warning' && /intlify|Vue warn/.test(msg.text())) errors.push(msg.text()) })
  if (process.env.MESHSTRATA_STATIC) {
    const root = path.resolve(__dirname, '../../internal/webui/dist')
    await page.route('**/*', route => {
      const url = new URL(route.request().url())
      if (url.origin !== base || !/^\/(?:assets\/[a-zA-Z0-9_.-]+)?$/.test(url.pathname)) return route.abort()
      return route.fulfill({path:path.join(root,url.pathname==='/'?'index.html':url.pathname)})
    })
  }
  await page.route('**/api/**', route => {
    const request = route.request(), url = new URL(request.url()), resource = url.pathname.replace(/^\/api\/v1\//,'')
    const send = (json,status=200) => route.fulfill({json,status})
    if (request.method()==='GET') {
      if (resource==='auth/session') return send({username:'admin',csrf_token:'a'.repeat(43),expires_at:expires})
      if (resource==='capabilities') return send(url.search ? {...caps,contract:'meshstrata.frontend.v2',setup:{contract:'meshstrata.setup.v1',control_protocol:'meshstrata.control.v2.setup-v1',api_installed:true,installer:'unavailable'}} : caps)
      if (resource==='nodes') return send({items:nodes,next_cursor:null})
      for (const node of nodes) {
        if (resource==='nodes/'+node.id) return send(node)
        if (resource==='nodes/'+node.id+'/setup') {
          const status = setup(node)
          if (revokeNext && node===entry) status.prepared.allowed_next_nodes = []
          return send(status)
        }
      }
      if (resource==='tasks/'+task) return send({id:task,revision:1,kind:'publish',subject:{id:draft.id,revision:1},state:'queued',deadline:expires,created_at:now,nodes:[]})
      if (resource==='routes/'+draft.id) return send(saved)
      return send({items:[],next_cursor:null})
    }
    const body = request.postDataJSON()
    writes.push({method:request.method(),resource,body})
    if (resource==='egress-policies/default') return send({pin:policy})
    if (resource==='routes') {
      saved = {...body,pin:draft,published:null}
      return send(saved)
    }
    if (resource==='routes/'+draft.id+'/validate') {
      const blocking = name==='blocked-review' ? [{code:'DEPENDENCY_IN_USE',path:'/hops/0',line:0,column:0}] : []
      const warnings = name==='warning' ? [{code:'EGRESS_NOT_CHECKED',path:'/egress',line:0,column:0}] : []
      return send({pin:draft,nodes:expected.map(node=>node.id),blocking,warnings})
    }
    if (resource==='routes/'+draft.id+'/publish') return send({task_id:task},202)
    return send({error:{code:'INVALID_ARGUMENT'}},400)
  })
  async function inspect(suffix) {
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth+2),suffix+' overflows')
    if (process.env.MESHSTRATA_BROWSER_OUTPUT) {
      await page.evaluate(()=>window.scrollTo({top:0,behavior:'instant'}))
      await page.screenshot({path:path.join(process.env.MESHSTRATA_BROWSER_OUTPUT,'route-'+suffix+'.png'),fullPage:true})
    }
  }
  try {
    await page.goto(base+'/#/routes/new')
    await select.first().selectOption(exit.id)
    if (expected.length>1) {
      await byId('chain').click()
      assert.equal(await select.first().inputValue(),exit.id)
      assert.ok(await select.nth(1).locator('option[value="'+exit.id+'"]').evaluate(option=>option.disabled))
      await select.nth(1).selectOption(entry.id)
      await byId('blocked').first().waitFor()
      assert.ok(await submit.isDisabled())
      assert.ok(await byId('save').isDisabled())
      await inspect(name+'-denied')
      await byId('move-up').first().click()
      await byId('blocked').first().waitFor({state:'hidden'})
      if (expected.length===3) {
        await byId('add-hop').click()
        assert.equal(await select.last().inputValue(),exit.id)
        await select.nth(1).selectOption(relay.id)
      }
    } else {
      await byId('chain').click()
      await byId('direct').click()
    }
    await page.locator('[data-testid="route-submit"]:enabled').waitFor()
    assert.deepEqual(await select.evaluateAll(rows=>rows.map(row=>row.value)), expected.map(node=>node.id))
    assert.equal(await page.locator('.editor input').first().inputValue(),expected.map(n=>n.name).join(' → '))
    assert.equal(await page.getByText('VLESS + REALITY',{exact:true}).count(),expected.length)
    assert.deepEqual(writes,[], 'Choosing or reordering nodes must not create egress resources')
    await inspect(name)
    revokeNext = name==='revoked'
    await submit.click()
    if (revokeNext) {
      await byId('blocked').first().waitFor()
      assert.deepEqual(writes,[], 'Authorization must be rechecked before resolving egress')
      assert.deepEqual(errors,[])
      return
    }
    const actions = ['egress-policies/default','routes','routes/'+draft.id+'/validate']
    if (name==='blocked-review') {
      await page.getByText(/DEPENDENCY_IN_USE/).first().waitFor()
    } else {
      if (name==='warning') {
        await page.getByText(/EGRESS_NOT_CHECKED/).first().waitFor()
        assert.deepEqual(writes.map(w=>w.resource),actions)
        await submit.click()
      }
      await page.getByText(task,{exact:true}).waitFor()
      actions.push('routes/'+draft.id+'/publish')
    }
    assert.deepEqual(writes.map(w=>w.method+' '+w.resource),actions.map(action=>'POST '+action))
    assert.equal(writes[0].body.node_id,expected.at(-1).id)
    assert.deepEqual(writes[0].body.dns,setup(expected.at(-1)).prepared.hop.dns)
    assert.deepEqual(saved.egress,policy)
    assert.equal(saved.egress_is_default,true)
    assert.equal(saved.business_udp,false)
    assert.deepEqual(saved.hops,expected.map(node=>{
      const {node_revision,socket,...hop} = setup(node).prepared.hop
      return hop
    }))
    for (const {body} of writes.slice(2)) assert.deepEqual(body.pin,draft)
    assert.deepEqual(errors,[])
  } catch (error) {
    console.error(name, writes.map(w=>w.resource),errors,await page.locator('body').innerText())
    throw error
  } finally { await page.close() }
}

async function run() {
  const browser = await chromium.launch({headless:true,executablePath:process.env.MESHSTRATA_CHROMIUM,args:['--no-sandbox','--disable-gpu','--disable-dev-shm-usage']})
  try {
    await scenario(browser,'direct',[exit])
    await scenario(browser,'two-hop',[entry,exit])
    await scenario(browser,'three-hop',[entry,relay,exit])
    await scenario(browser,'revoked',[entry,exit])
    await scenario(browser,'blocked-review',[exit])
    await scenario(browser,'warning',[exit])
    console.log('Route UX passed for direct, two-hop, mobile three-hop, next-hop authorization, swap, automatic egress and publish checks.')
  } finally { await browser.close() }
}
run().catch(error=>{console.error(error);process.exitCode=1})
