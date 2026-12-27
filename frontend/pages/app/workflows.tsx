import {FormEvent,useState} from 'react'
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
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[detail,setDetail]=useState<Run|null>(null),[detailBusy,setDetailBusy]=useState(false)
 async function start(e:FormEvent){e.preventDefault();setBusy(true);setError('');setDetail(null)
   try{const res=await write<{execution_id:number;approval_id:number}>('/agency/workflow/run','POST',{client_id:Number(clientId),service_requested:service,target_topic:topic,...(confirmed.trim()?{confirmed_campaign_lines:confirmed.trim()}:{})})
     setConfirmed('')
     setDetail(await apiFetch<Run>('/agency/workflow/runs/'+res.execution_id))}
   catch(e){setError((e as Error).message)}finally{setBusy(false);setOffset(0);runs.reload()}
 }
 async function inspect(id:number){setDetailBusy(true);setError('');try{setDetail(await apiFetch<Run>('/agency/workflow/runs/'+id))}catch(e){setError((e as Error).message)}finally{setDetailBusy(false)}}
 return <>
  <Heading title="AI workflows" description="Run a campaign and inspect each completed stage."/>
  <div className="panel"><div className="section-head"><h2>New campaign</h2>{config.data&&<Status value={config.data.mode}/>}</div>
   <ResourceState {...config}/>{config.data?.mode==='mock'&&<div className="notice warning">Development mock mode: generated content is simulated, QA is not performed, and publication approval is blocked.</div>}{config.data?.mode==='live'&&(!config.data.configured?<div className="notice error">{config.data.message||'Configure a live provider in the backend environment, then restart it.'}</div>:<div className="provider-profile">
    <div><small>Primary provider</small><strong>{config.data.primary?.provider.replaceAll('_',' ')} · {config.data.primary?.model}</strong><small>{config.data.primary?.local?'Loopback endpoint':'External endpoint'} · {config.data.primary?.max_output_tokens} max output tokens per call</small></div>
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
   <div className="span-two"><ResourceState {...clients}/>{clients.data?.length===0&&<p><Link href="/app/clients">Create a client</Link> to start.</p>}<button type="submit" className="button primary" disabled={!clientId||!config.data||busy||(config.data.mode==='live'&&!config.data.configured)}>{busy?'Running workflow…':config.data?.mode==='live'?'Run live workflow':'Run workflow'}</button></div>
   </form>
  </div>
  <Notice error={error}/>
  {detail&&<RunDetail run={detail} onClose={()=>setDetail(null)}/>}
  <section className="panel"><div className="section-head"><h2>Execution history</h2><button className="button" onClick={runs.reload}>Refresh</button></div><ResourceState {...runs}/>
  {runs.data?.length===0?<Empty>No runs on this page.</Empty>:runs.data&&<div className="table-scroll"><table><thead><tr><th>Task</th><th>Status</th><th>Mode</th><th>Tokens</th><th>Started</th><th></th></tr></thead><tbody>{runs.data.map(r=><tr key={r.id}><td>{r.task}</td><td><Status value={r.status}/></td><td><Status value={r.run_mode}/></td><td>{r.token_usage??'—'}</td><td>{dateLabel(r.created_at)}</td><td><button className="button small" disabled={detailBusy} onClick={()=>inspect(r.id)}>Inspect</button></td></tr>)}</tbody></table></div>}
  <div className="pagination"><button className="button" disabled={!offset||runs.loading} onClick={()=>setOffset(o=>Math.max(0,o-20))}>Previous</button><span>Page {offset/20+1}</span><button className="button" disabled={runs.loading||!runs.data||runs.data.length<20} onClick={()=>setOffset(o=>o+20)}>Next</button></div></section>
 </>
}
export default function Page(){return <Workspace title="AI workflows"><Workflows/></Workspace>}
