import Link from 'next/link'
import {Workspace,Heading,ResourceState,Empty,Status,dateLabel} from '../../src/components/Workspace'
import {useResource} from '../../src/lib/useResource'
import type {Stats,Run} from '../../src/lib/types'
const cards: {key:keyof Stats;label:string;href:string;symbol:string}[] = [
 {key:'total_clients',label:'Total clients',href:'/app/clients',symbol:'◎'},
 {key:'active_projects',label:'Active projects',href:'/app/projects',symbol:'▤'},
 {key:'pending_approvals',label:'Pending approvals',href:'/app/approvals',symbol:'✓'},
 {key:'completed_projects',label:'Completed projects',href:'/app/projects',symbol:'▣'},
 {key:'running_agents',label:'Running workflows',href:'/app/workflows',symbol:'⌘'},
 {key:'completed_tasks',label:'Completed workflows',href:'/app/workflows',symbol:'↗'},
]
function Overview(){
  const stats=useResource<Stats>('/agency/dashboard/stats')
  const runs=useResource<Run[]>('/agency/workflow/runs?limit=5')
  return <>
    <Heading title="Agency overview" description="Monitor your clients, campaigns and agent activity." action={<Link href="/app/workflows" className="button primary">+ Run workflow</Link>}/>
    <ResourceState {...stats}/>
    {stats.data&&<div className="metrics">{cards.map(c=><Link key={c.key} href={c.href} className="metric panel"><span className="metric-symbol" aria-hidden>{c.symbol}</span><span className="metric-label">{c.label}</span><strong>{stats.data![c.key]}</strong><span className="metric-link">View details ↗</span></Link>)}</div>}
    <div className="overview-grid">
      <section className="panel"><div className="section-head"><h2>Recent workflows</h2><Link href="/app/workflows">View all</Link></div><ResourceState {...runs}/>{runs.data?.length===0?<Empty>No workflows yet. Start one for a client.</Empty>:runs.data?.map(r=><div className="activity" key={r.id}><div><strong>{r.task}</strong><small>{dateLabel(r.created_at)} · {r.run_mode||'Unknown mode'}</small></div><Status value={r.status}/></div>)}</section>
      <section className="panel"><h2>Workspace actions</h2><div className="action-links">{[{href:'/app/clients',label:'Add a client',desc:'Create a business profile'},{href:'/app/projects',label:'Manage projects',desc:'Track your campaign delivery'},{href:'/app/approvals',label:'Review deliverables',desc:'Inspect drafts and QA results'},{href:'/app/analytics',label:'Explore analytics',desc:'Review your actual workspace metrics'}].map(a=><Link key={a.href} href={a.href}><span><strong>{a.label}</strong><small>{a.desc}</small></span><span aria-hidden>→</span></Link>)}</div></section>
    </div>
  </>
}
export default function Page(){return <Workspace title="Overview"><Overview/></Workspace>}
