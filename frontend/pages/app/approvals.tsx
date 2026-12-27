import {useState} from 'react'
import {Workspace,Heading,Notice,Empty,ResourceState,Status,dateLabel} from '../../src/components/Workspace'
import {DraftFields} from '../../src/components/RunDetail'
import {write} from '../../src/lib/api'
import {useResource} from '../../src/lib/useResource'
import type {Approval} from '../../src/lib/types'
function Approvals(){
 const requests=useResource<Approval[]>('/agency/approvals')
 const [filter,setFilter]=useState('pending'),[expanded,setExpanded]=useState<number|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[success,setSuccess]=useState('')
 async function resolve(id:number,action:'approve'|'reject'){
   if(!window.confirm(action==='approve'?'Approve this QA-passed draft for future publication? This does not publish content.':'Reject this draft?'))return
   setBusy(true);setError('');setSuccess('')
   try{await write('/agency/approvals/'+id+'/action?action='+action,'POST');setSuccess(action==='approve'?'Draft approved. Nothing was published.':'Draft rejected.');requests.reload()}
   catch(e){setError((e as Error).message)}finally{setBusy(false)}
 }
 const filtered=requests.data?.filter(a=>filter==='all'||a.status===filter)
 return <><Heading title="Approvals" description="Human review of generated deliverables. Approval never publishes automatically."/><Notice error={error} success={success}/><section className="panel"><div className="section-head"><h2>Review queue</h2><label className="inline-label">Status<select aria-label="Status" value={filter} onChange={e=>setFilter(e.target.value)}>{['pending','approved','rejected','all'].map(v=><option key={v}>{v}</option>)}</select></label></div><ResourceState {...requests}/>{filtered?.length===0&&<Empty>No {filter==='all'?'':filter+' '}requests.</Empty>}
 {filtered?.map(a=><article key={a.id} className="approval-row"><div className="section-head"><div><h3>{a.title}</h3><small>{a.action_type} · {dateLabel(a.created_at)}</small></div><Status value={a.status}/></div><p className="muted">{a.qa_passed?'Model QA passed; independently verify claims before approving.':'Approval blocked. Inspect the run in AI workflows for review details.'}</p><div className="row-actions"><button className="button" aria-expanded={expanded===a.id} onClick={()=>setExpanded(expanded===a.id?null:a.id)}>{expanded===a.id?'Hide draft':'Review draft'}</button>{a.status==='pending'&&<><button className="button primary" disabled={busy||!a.qa_passed} onClick={()=>resolve(a.id,'approve')}>Approve</button><button className="button danger" disabled={busy} onClick={()=>resolve(a.id,'reject')}>Reject</button></>}</div>{expanded===a.id&&<DraftFields value={a.payload}/>}</article>)}</section></>
}
export default function Page(){return <Workspace title="Approvals"><Approvals/></Workspace>}
