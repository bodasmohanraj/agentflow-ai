import {useState} from 'react'
import {Workspace,Heading,Empty,ResourceState} from '../../src/components/Workspace'
import {useResource} from '../../src/lib/useResource'
import type {Analytics,KPIs} from '../../src/lib/types'
function Bars({rows}:{rows:[string,number][]}){
 const max=Math.max(1,...rows.map(r=>r[1]))
 return rows.length===0?<Empty>No data available.</Empty>:<div className="bars">{rows.map(([label,value],i)=><div key={label+i}><div className="bar-label"><span>{label}</span><strong>{value}</strong></div><div className="bar-track" role="meter" aria-label={label} aria-valuenow={value} aria-valuemin={0} aria-valuemax={max}><div style={{width:(100*value/max)+'%'}}/></div></div>)}</div>
}
function AnalyticsPage(){
 const [days,setDays]=useState(30)
 const summary=useResource<Analytics>('/agency/analytics/summary'),kpi=useResource<KPIs>('/agency/analytics/kpis?days='+days)
 const totals=summary.data
 const completed=totals?totals.successful_executions+totals.failed_executions:0
 return <><Heading title="Analytics" description="Actual workspace data, scoped to your account."/><ResourceState {...summary}/>
 {totals&&<div className="metrics">{[['Clients',totals.total_clients],['Projects',totals.total_projects],['Strategies',totals.total_strategies],['Workflow runs',totals.total_agent_executions],['Pending approvals',totals.pending_approvals],['Completion rate',completed?Math.round(100*totals.successful_executions/completed)+'%':'—']].map(([label,value])=><div className="panel metric" key={label}><span className="metric-label">{label}</span><strong>{value}</strong></div>)}</div>}
 <section className="panel"><div className="section-head"><h2>Period growth</h2><select aria-label="Comparison period" value={days} onChange={e=>setDays(Number(e.target.value))}>{[7,30,90,365].map(d=><option key={d} value={d}>Last {d} days</option>)}</select></div><ResourceState {...kpi}/>{kpi.data&&<><div className="growth-grid">{[['Client growth',kpi.data.client_growth_last_30d],['Workflow activity growth',kpi.data.agent_execution_trend]].map(([label,value])=><div key={label}><p>{label}</p><strong>{typeof value==='number'?(value>0?'+':'')+value.toFixed(1)+'%':'New baseline'}</strong></div>)}</div><small>Compared with the preceding equal-length period. A zero prior count has no percentage baseline.</small></>}</section>
 {kpi.data&&<div className="overview-grid"><section className="panel"><h2>Project distribution · all time</h2><Bars rows={Object.entries(kpi.data.project_status_distribution)}/></section><section className="panel"><h2>Workflow outcomes · all time</h2><Bars rows={ [['Completed',kpi.data.success_count],['Failed',kpi.data.failure_count]] }/></section><section className="panel"><h2>Top clients by strategies · all time</h2><Bars rows={kpi.data.top_clients.map(c=>[c.name,c.strategies])}/></section></div>}
 </>
}
export default function Page(){return <Workspace title="Analytics"><AnalyticsPage/></Workspace>}
