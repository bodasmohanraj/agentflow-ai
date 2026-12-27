import {FormEvent,useState} from 'react'
import Link from 'next/link'
import {Workspace,Heading,Notice,Empty,ResourceState,Status,dateLabel,JsonView} from '../../src/components/Workspace'
import {useResource} from '../../src/lib/useResource'
import {write,apiFetch} from '../../src/lib/api'
import type {Client,Run} from '../../src/lib/types'
const stages=['Research','Strategy','Content','Quality assurance','Human review']
function Workflows(){
 const clients=useResource<Client[]>('/agency/clients'),config=useResource<{mode:string}>('/agency/workflow/config')
 const [offset,setOffset]=useState(0)
 const runs=useResource<Run[]>('/agency/workflow/runs?limit=20&offset='+offset)
 const [clientId,setClientId]=useState(''),[service,setService]=useState('Social media marketing'),[topic,setTopic]=useState('')
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[success,setSuccess]=useState(''),[detail,setDetail]=useState<Run|null>(null),[detailBusy,setDetailBusy]=useState(false)
 async function start(e:FormEvent){e.preventDefault();setBusy(true);setError('');setSuccess('');setDetail(null)
   try{const res=await write<{execution_id:number;approval_id:number}>('/agency/workflow/run','POST',{client_id:Number(clientId),service_requested:service,target_topic:topic});setSuccess('Workflow completed. Draft sent to the approval queue.');setDetail(await apiFetch<Run>('/agency/workflow/runs/'+res.execution_id))}
   catch(e){setError((e as Error).message)}finally{setBusy(false);setOffset(0);runs.reload()}
 }
 async function inspect(id:number){setDetailBusy(true);setError('');try{setDetail(await apiFetch<Run>('/agency/workflow/runs/'+id))}catch(e){setError((e as Error).message)}finally{setDetailBusy(false)}}
 return <>
  <Heading title="AI workflows" description="Run a campaign and inspect each completed stage."/>
  <div className="panel"><div className="section-head"><h2>New campaign</h2>{config.data&&<Status value={config.data.mode}/>}</div>
   <ResourceState {...config}/>{config.data?.mode==='mock'&&<div className="notice warning">Development mock mode: generated content is simulated, QA is not performed, and publication approval is blocked.</div>}{config.data?.mode==='live'&&<div className="notice">Live mode may invoke your configured AI provider and incur usage charges.</div>}
   <div className="pipeline">{stages.map((s,i)=><div key={s}><span>{i+1}</span>{s}</div>)}</div>
   <form onSubmit={start} className="form-grid">
   <label>Client<select aria-label="Client" required value={clientId} onChange={e=>setClientId(e.target.value)} disabled={busy}><option value="">Select a client</option>{clients.data?.map(c=><option key={c.id} value={c.id}>{c.business_name}</option>)}</select></label>
   <label>Service<input required maxLength={256} value={service} onChange={e=>setService(e.target.value)} disabled={busy}/></label>
   <label className="span-two">Campaign topic<textarea rows={3} value={topic} maxLength={2000} onChange={e=>setTopic(e.target.value)} disabled={busy}/></label>
   <div className="span-two"><ResourceState {...clients}/>{clients.data?.length===0&&<p><Link href="/app/clients">Create a client</Link> to start.</p>}<button type="submit" className="button primary" disabled={!clientId||!config.data||busy}>{busy?'Running workflow…':'Run workflow'}</button></div>
   </form>
  </div>
  <Notice error={error} success={success}/>
  {detail&&<section className="panel"><div className="section-head"><h2>Run #{detail.id}</h2><button className="button" onClick={()=>setDetail(null)}>Close</button></div><p><Status value={detail.status}/> <Status value={detail.run_mode}/> · {detail.token_usage??'Unknown'} tokens · {detail.execution_time_ms==null?'Unknown duration':(detail.execution_time_ms/1000).toFixed(2)+'s'}</p><JsonView value={detail.output??{message:'No stored output'}}/><Link className="button" href="/app/approvals">Open approvals</Link></section>}
  <section className="panel"><div className="section-head"><h2>Execution history</h2><button className="button" onClick={runs.reload}>Refresh</button></div><ResourceState {...runs}/>
  {runs.data?.length===0?<Empty>No runs on this page.</Empty>:runs.data&&<div className="table-scroll"><table><thead><tr><th>Task</th><th>Status</th><th>Mode</th><th>Tokens</th><th>Started</th><th></th></tr></thead><tbody>{runs.data.map(r=><tr key={r.id}><td>{r.task}</td><td><Status value={r.status}/></td><td><Status value={r.run_mode}/></td><td>{r.token_usage??'—'}</td><td>{dateLabel(r.created_at)}</td><td><button className="button small" disabled={detailBusy} onClick={()=>inspect(r.id)}>Inspect</button></td></tr>)}</tbody></table></div>}
  <div className="pagination"><button className="button" disabled={!offset||runs.loading} onClick={()=>setOffset(o=>Math.max(0,o-20))}>Previous</button><span>Page {offset/20+1}</span><button className="button" disabled={runs.loading||!runs.data||runs.data.length<20} onClick={()=>setOffset(o=>o+20)}>Next</button></div></section>
 </>
}
export default function Page(){return <Workspace title="AI workflows"><Workflows/></Workspace>}
