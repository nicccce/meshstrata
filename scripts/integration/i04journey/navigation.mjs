// Read-only diagnostics: no router/context hooks, API bodies, tokens or console text.
export function observeNavigation(page,origin){
 const events=[]
 const assetPaths=text=>[...text.matchAll(/(?:https?:\/\/[^\s)"']+)?(\/assets\/[A-Za-z0-9_.-]+\.(?:js|css))/g)].map(m=>m[1])
 const typeOf=text=>/navigation guard/i.test(text)?'navigation_guard':/Vue Router/i.test(text)?'vue_router':/Vue warn/i.test(text)?'vue_warning':/dynamically imported|module script|chunk/i.test(text)?'module_load':/network|fetch/i.test(text)?'network':'other'
 page.on('console',message=>{
  if(['error','warning'].includes(message.type()))events.push({event:'console',level:message.type(),category:typeOf(message.text()),assets:assetPaths(message.text())})
 })
 page.on('pageerror',error=>events.push({event:'pageerror',type:error.name,category:typeOf(error.message),assets:assetPaths(error.stack??'')}))
 page.on('requestfailed',request=>{
  const u=new URL(request.url())
  if(u.origin===origin&&u.pathname.startsWith('/assets/'))events.push({event:'asset_request_failed',path:u.pathname,error:/net::[A-Z_]+/.exec(request.failure()?.errorText??'')?.[0]??'network_error'})
 })
 page.on('response',response=>{
  const u=new URL(response.url())
  if(u.origin!==origin)return
  if(u.pathname.startsWith('/assets/'))events.push({event:'asset_response',path:u.pathname,status:response.status()})
  if(u.pathname==='/api/v1/subscriptions')events.push({event:'subscription_list_response',method:response.request().method(),status:response.status()})
 })
 page.on('framenavigated',frame=>{if(frame===page.mainFrame())events.push({event:'main_frame_navigation',hash:new URL(frame.url()).hash.split('?')[0]})})
 async function snapshot(label){
  const value=await page.evaluate(()=>({hash:location.hash.split('?')[0],title:document.title,
   headings:[...document.querySelectorAll('h1')].filter(e=>e.getClientRects().length).map(e=>e.textContent?.trim()),
   dialogs:[...document.querySelectorAll('[role=dialog]')].filter(e=>e.getClientRects().length).map(e=>({headings:[...e.querySelectorAll('h1,h2,h3,[role=heading]')].map(v=>v.textContent?.trim()),buttons:[...e.querySelectorAll('button')].map(v=>v.textContent?.trim())})),
   sidebar:[...document.querySelectorAll('aside a')].map(e=>({text:e.textContent?.trim(),href:e.getAttribute('href'),current:e.getAttribute('aria-current')}))}))
  const item={event:'snapshot',label,...value};events.push(item);return item
 }
 return {events,snapshot}
}
