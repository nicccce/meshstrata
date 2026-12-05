import { APIError,cancelled,argument } from './errors'
// One explicitly initiated request. No retries, polling or retained timer. Race
// cancellation even when a test/transport does not honor the supplied signal.
export async function boundedResourceQuery<T>(query:(signal:AbortSignal)=>Promise<T>,parent:AbortSignal,budgetMs:number):Promise<T> {
  if(!Number.isFinite(budgetMs)||budgetMs<1||budgetMs>120000)return argument()
  if(parent.aborted)throw cancelled()
  const timeout=new AbortController(),signal=AbortSignal.any([parent,timeout.signal])
  let abort!:()=>void
  const stopped=new Promise<never>((_resolve,reject)=>{abort=()=>reject(timeout.signal.aborted&&!parent.aborted?new APIError({code:'STATUS_QUERY_TIMEOUT'}):cancelled());signal.addEventListener('abort',abort,{once:true})})
  const timer=setTimeout(()=>timeout.abort(),budgetMs)
  try { const result=await Promise.race([query(signal),stopped]);if(signal.aborted)throw timeout.signal.aborted&&!parent.aborted?new APIError({code:'STATUS_QUERY_TIMEOUT'}):cancelled();return result }
  finally {clearTimeout(timer);signal.removeEventListener('abort',abort)}
}
