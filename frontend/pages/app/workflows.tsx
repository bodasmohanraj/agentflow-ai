import {FormEvent,useEffect,useRef,useState} from 'react'
import Link from 'next/link'
import {Workspace,Heading,Notice,Empty,ResourceState,Status,dateLabel} from '../../src/components/Workspace'
import {useResource} from '../../src/lib/useResource'
import {write,apiFetch} from '../../src/lib/api'
import RunDetail from '../../src/components/RunDetail'
import type {Client,Run,WorkflowConfig} from '../../src/lib/types'
const stages=['Research','Strategy','Content','Quality assurance','Human review']
function Workflows(){
 const clients=useResource<Client[]>('/agency/clients'),config=useResource<WorkflowConfig>('/agency/workflow/config')
 const [offset,setOffset]=useState(0)
 const runs=useResource<Run[]>('/agency/workflow/runs?limit=20&offset='+offset)
 const [clientId,setClientId]=useState(''),[service,setService]=useState('Social media marketing'),[topic,setTopic]=useState('')
 const [confirmed,setConfirmed]=useState('')
 const [revisions,setRevisions]=useState<number|null>(null)
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[selected,setSelected]=useState<number|null>(null)
 const [detail,setDetail]=useState<Run|null>(null),[poll,setPoll]=useState(0)
 const pending=useRef<{body:string;key:string}|null>(null)
 const limit=config.data?.max_revisions??0
 const budget=config.data?.mode==='live'?Math.min(limit,revisions??(config.data.external_data_transfer?0:1)):0
 const reload=runs.reload
 function inspect(id:number|null){
   setSelected(id);setDetail(null);setError('');setPoll(p=>p+1)
 }
 useEffect(()=>{
   if(selected===null)return
   let active=true
   let timer:ReturnType<typeof setTimeout>
   async function refresh(){
     try{
       const run=await apiFetch<Run>('/agency/workflow/runs/'+selected)
       if(!active)return
       setDetail(run)
       if(run.status==='queued'||run.status==='running')timer=setTimeout(refresh,1800)
       else reload()
     }catch(e){if(active)setError((e as Error).message)}
   }
   refresh()
   return ()=>{active=false;clearTimeout(timer)}
 },[selected,poll,reload])
 useEffect(()=>{
   if(!runs.data?.some(r=>['queued','running'].includes(r.status)))return
   const timer=setTimeout(reload,4500)
   return ()=>clearTimeout(timer)
 },[runs.data,reload])
 async function start(e:FormEvent){
   e.preventDefault();setBusy(true);setError('')
   try{
     const payload={client_id:Number(clientId),service_requested:service,target_topic:topic,max_revisions:budget,
       ...(confirmed.trim()?{confirmed_campaign_lines:confirmed.trim()}:{})}
     const body=JSON.stringify(payload)
     if(pending.current?.body!==body)pending.current={body,key:crypto.randomUUID()}
     const res=await write<{execution_id:number}>('/agency/workflow/jobs','POST',{...payload,request_id:pending.current.key})
     pending.current=null;setConfirmed('');setOffset(0);inspect(res.execution_id);reload()
   }catch(e){setError((e as Error).message)}finally{setBusy(false)}
 }
 async function cancel(id:number){
   setBusy(true)
   try{await write('/agency/workflow/runs/'+id+'/cancel','POST');inspect(id);reload()}
   catch(e){setError((e as Error).message);setPoll(p=>p+1)}finally{setBusy(false)}
 }
 return <>
  <Heading title="AI workflows" description="Queue a campaign, follow its progress and review each draft."/>
  <div className="panel"><div className="section-head"><h2>New campaign</h2>{config.data&&<Status value={config.data.mode}/>}</div>
   <ResourceState {...config}/>{config.data?.mode==='mock'&&<div className="notice warning">Development mock mode: generated content is simulated, QA is not performed, and publication approval is blocked.</div>}{config.data?.mode==='live'&&(!config.data.configured?<div className="notice error">{config.data.message||'Configure a live provider in the backend environment, then restart it.'}</div>:<div className="provider-profile">
    <div><small>Primary provider</small><strong>{config.data.primary?.provider.replaceAll('_',' ')} · {config.data.primary?.model}</strong><small>{config.data.primary?.local?'Loopback endpoint':'External endpoint'} · {config.data.primary?.max_output_tokens} max output tokens per call</small></div>
    {config.data.writing_model&&config.data.writing_model!==config.data.primary?.model&&<div><small>Writing model</small><strong>{config.data.writing_model}</strong></div>}
    {config.data.fallback&&<div><small>Opt-in fallback</small><strong>{config.data.fallback.provider.replaceAll('_',' ')} · {config.data.fallback.model}</strong><small>Only used after eligible transient failures.</small></div>}
    <small>Configuration loaded; connection has not been tested by this read-only check.</small>
    {config.data.external_data_transfer?<div className="notice warning">Live generation may send client profile and campaign context to the configured external provider and incur charges. Review client data before running.</div>:<div className="notice">Local endpoint selected. Verify the chosen model runs locally; no external fallback is configured.</div>}
   </div>)}
   <div className="pipeline">{stages.map((s,i)=><div key={s}><span>{i+1}</span>{s}</div>)}</div>
   <form onSubmit={start} className="form-grid">
   <label>Client<select aria-label="Client" required value={clientId} onChange={e=>{setClientId(e.target.value);setConfirmed('')}} disabled={busy}><option value="">Select a client</option>{clients.data?.map(c=><option key={c.id} value={c.id}>{c.business_name}</option>)}</select></label>
   <label>Service<input required maxLength={256} value={service} onChange={e=>setService(e.target.value)} disabled={busy}/></label>
   <label className="span-two">Campaign topic<textarea rows={3} value={topic} maxLength={2000} onChange={e=>setTopic(e.target.value)} disabled={busy}/></label>
   {config.data?.mode==='live'&&<label className="span-two">Client-confirmed lines (optional)
     <textarea rows={2} maxLength={2000} disabled={busy} value={confirmed} onChange={e=>setConfirmed(e.target.value)}/>
     <small>Enter only exact wording confirmed by the client, one line per claim or offer. Leave blank when none are confirmed. This applies only to this run.</small>
   </label>}
   {config.data?.mode==='live'&&config.data.configured&&<label className="span-two">Automatic revisions
     <select value={budget} disabled={busy} onChange={e=>setRevisions(Number(e.target.value))}>{Array.from({length:limit+1},(_,n)=><option key={n} value={n}>{n===0?'Off':n===1?'Up to 1 rewrite':'Up to '+n+' rewrites'}</option>)}</select>
     <small>Each draft has three channel-specific writing steps and a QA review. Up to {6+4*budget} model calls before any provider fallback. A person must review the final draft.</small>
   </label>}
   <div className="span-two"><ResourceState {...clients}/>{clients.data?.length===0&&<p><Link href="/app/clients">Create a client</Link> to start.</p>}<button type="submit" className="button primary" disabled={!clientId||!config.data||busy||(config.data.mode==='live'&&!config.data.configured)}>{busy?'Please wait…':config.data?.mode==='live'?'Queue live workflow':'Queue workflow'}</button></div>
   </form>
  </div>
  <Notice error={error}/>
  {selected!==null&&error&&<button className="button" onClick={()=>inspect(selected)}>Refresh run</button>}
  {selected!==null&&!detail&&!error&&<p role="status">Loading run…</p>}
  {detail&&<RunDetail run={detail} onClose={()=>inspect(null)} onCancel={busy?undefined:()=>cancel(detail.id)}/>}
  <section className="panel"><div className="section-head"><h2>Execution history</h2><button className="button" onClick={runs.reload}>Refresh</button></div><ResourceState {...runs}/>
  {runs.data?.length===0?<Empty>No runs on this page.</Empty>:runs.data&&<div className="table-scroll"><table><thead><tr><th>Task</th><th>Status</th><th>Mode</th><th>Tokens</th><th>Started</th><th></th></tr></thead><tbody>{runs.data.map(r=><tr key={r.id}><td>{r.task}</td><td><Status value={r.status}/></td><td><Status value={r.run_mode}/></td><td>{r.token_usage??'—'}</td><td>{dateLabel(r.created_at)}</td><td><button className="button small" disabled={busy} onClick={()=>inspect(r.id)}>Inspect</button></td></tr>)}</tbody></table></div>}
  <div className="pagination"><button className="button" disabled={!offset||runs.loading} onClick={()=>setOffset(o=>Math.max(0,o-20))}>Previous</button><span>Page {offset/20+1}</span><button className="button" disabled={runs.loading||!runs.data||runs.data.length<20} onClick={()=>setOffset(o=>o+20)}>Next</button></div></section>
 </>
}
export default function Page(){return <Workspace title="AI workflows"><Workflows/></Workspace>}
