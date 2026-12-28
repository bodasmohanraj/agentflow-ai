import Link from 'next/link'
import type {Run} from '../lib/types'
import {Status,JsonView} from './Workspace'

const record = (value:unknown):Record<string,unknown> => value && typeof value==='object' && !Array.isArray(value) ? value as Record<string,unknown> : {}
const str = (value:unknown) => typeof value==='string' ? value : 'Unknown'
const number = (value:unknown) => typeof value==='number' && Number.isFinite(value) ? value : null
const label = (value:unknown) => str(value).replaceAll('_',' ')
const duration = (value:unknown) => number(value)==null?'—':(number(value)!/1000).toFixed(2)+'s'
const money = (value:unknown) => number(value)==null?'Unknown':'$'+number(value)!.toFixed(6)
const sections = [
 {key:'research_data',title:'Research context'},
 {key:'strategy_data',title:'Marketing strategy'},
 {key:'content_data',title:'Campaign deliverables'},
 {key:'qa_data',title:'Quality review'},
]
export function DraftFields({value}:{value:unknown}){
 const fields=Object.entries(record(value)).filter(([key])=>!['status','external_fact_check_performed','model_review','word_counts','revision_reasons','approved'].includes(key))
 return <div className="draft-fields">{fields.map(([key,val])=><div key={key}><h4>{label(key)}</h4>{Array.isArray(val)?<ul>{val.map((v,i)=><li key={i}>{typeof v==='string'?v:JSON.stringify(v)}</li>)}</ul>:typeof val==='string'?<p>{val}</p>:typeof val==='boolean'?<Status value={val?'approved':'rejected'}/>:<JsonView value={val}/>}</div>)}</div>
}
export function ReviewOutcome({run}:{run:Run}){
 const output=record(run.output), qa=record(output.qa_data)
 if(run.status!=='completed')return null
 if(run.run_mode==='mock')return <div className="notice warning">Simulated draft. QA was skipped and approval is blocked.</div>
 const passed=run.run_mode==='live'&&output.qa_passed===true&&qa.approved===true
 const issues=Array.isArray(qa.revision_reasons)?qa.revision_reasons.filter((item):item is string=>typeof item==='string'):[]
 return <div className={passed?'notice success':'notice warning'} role="status">
   <strong>{passed?'Ready for human review':'Needs revision'}</strong>
   {passed?<p>Verify claims and offers before approving. Nothing has been published.</p>:<>
     <p>Publication approval is blocked. Review the draft and run a revised campaign.</p>
     {issues.length>0&&<ul>{issues.map((issue,index)=><li key={index}>• {issue}</li>)}</ul>}
     {qa.approved===false&&!issues.length&&<p>The model declined the draft. See Quality review for its comments.</p>}
   </>}
 </div>
}
export default function RunDetail({run,onClose,onCancel}:{run:Run;onClose:()=>void;onCancel?:()=>void}){
 const output=record(run.output),usage=record(output.provider_usage)
 const stages=Array.isArray(output.stages)?output.stages.map(record):[]
 const drafts=Array.isArray(output.draft_history)?output.draft_history.map(record):[]
 const working=run.status==='queued'||run.status==='running'
 const attempt=number(output.round)||0
 const attempts=Array.isArray(usage.attempts)?usage.attempts.map(record):[]
 return <section className="panel run-detail">
  <div className="section-head"><h2>Run #{run.id}</h2><button className="button" onClick={onClose}>Close</button></div>
  <div className="row-actions"><Status value={run.status}/><Status value={run.run_mode}/><span className="muted">{run.task}</span></div>
  {working&&<div className="job-progress">
   <div role="status"><small>{run.status==='queued'?'Waiting in queue':attempt?'Draft '+attempt+' of up to '+(1+(number(output.max_revisions)||0)):'Preparing campaign'}</small>
   <strong>{output.current_stage?label(output.current_stage):'Campaign queued'}</strong>
   <p>You can leave this page and return through execution history. Cancelling stops the next step. A call already in progress may still finish and incur charges.</p></div>
   <button className="button" disabled={!onCancel} onClick={onCancel}>Cancel run</button>
  </div>}
  {run.status==='cancelled'&&<div className="notice">Cancelled. No approval was created. Usage for any call in progress may be missing.</div>}
  <ReviewOutcome run={run}/>
  {drafts.length>0&&<div className="revision-trail"><h3>Revision history</h3>
   {drafts.map((draft,i)=>{const qa=record(draft.qa_data)
     const reasons=Array.isArray(qa.revision_reasons)?qa.revision_reasons.map(str):[]
     return <details className="draft-section" key={i}><summary>Draft {i+1} · Returned for revision</summary>
      <ul>{(reasons.length?reasons:[str(qa.notes)]).map((reason,j)=><li key={j}>{reason}</li>)}</ul>
      <DraftFields value={draft.content_data}/>
     </details>
   })}
  </div>}
  <div className="usage-grid">
   <div><small>Duration</small><strong>{duration(run.execution_time_ms)}</strong></div>
   <div><small>Total reported tokens</small><strong>{run.token_usage??'Unknown'}</strong></div>
   <div><small>Estimated provider cost · USD</small><strong>{money(run.estimated_cost)}</strong></div>
  </div>
  {run.token_usage==null&&number(usage.known_reported_tokens)!=null&&<p className="muted">Known partial usage: {number(usage.known_reported_tokens)} tokens. Full usage is unavailable.</p>}
  {run.status==='failed'&&<div className="notice error">Workflow stopped: {label(output.error_code)}. No approval was created for this failed run.</div>}
  {stages.length>0&&<div className="run-stages">{stages.map((s,i)=><div key={i}><span>{number(s.round)?'Draft '+s.round+' · ':''}{label(s.stage)}</span><Status value={str(s.status)}/><small>{duration(s.duration_ms)}</small></div>)}</div>}
  {attempts.length>0&&<div className="provider-attempts"><div className="section-head"><h3>Provider attempts</h3>{usage.fallback_used===true&&<span className="status warn">Fallback used</span>}</div><div className="table-scroll"><table><thead><tr><th>Stage</th><th>Provider / model</th><th>Status</th><th>Tokens</th><th>Est. USD</th></tr></thead><tbody>{attempts.map((a,i)=><tr key={i}><td>{label(a.stage)}</td><td>{label(a.provider)}<small className="model-label">{str(a.model)}</small></td><td><Status value={str(a.status)}/>{a.error_code!=null&&<small className="model-label">{label(a.error_code)}</small>}</td><td>{number(a.token_usage)??'—'}</td><td>{money(a.estimated_cost_usd)}</td></tr>)}</tbody></table></div><small>Estimates use configured rates and reported usage; unknown values are not zero. Local hardware costs are not included.</small></div>}
  {run.status==='completed'&&sections.map(s=>Boolean(output[s.key])&&<details className="draft-section" key={s.key} open={s.key==='content_data'||(s.key==='qa_data'&&run.run_mode==='live'&&output.qa_passed===false)||undefined}><summary>{s.title}</summary>{s.key==='qa_data'&&<p className="muted">Model comments can be incomplete. Verify claims independently. No content was published.</p>}<DraftFields value={output[s.key]}/></details>)}
  {run.output&&<details className="draft-section"><summary>Stored JSON</summary><JsonView value={run.output}/></details>}
  {run.status==='completed'&&<Link className="button primary" href="/app/approvals">Open approvals</Link>}
 </section>
}
