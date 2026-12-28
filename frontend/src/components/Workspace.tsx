import {ReactNode,useEffect,useState} from 'react'
import Link from 'next/link'
import Head from 'next/head'
import {useRouter} from 'next/router'
import {apiFetch,getToken,logout} from '../lib/api'
import type {User} from '../lib/types'

const navigation = [
  {href:'/app',label:'Overview',symbol:'◈'},
  {href:'/app/clients',label:'Clients',symbol:'◎'},
  {href:'/app/projects',label:'Projects',symbol:'▤'},
  {href:'/app/workflows',label:'AI workflows',symbol:'⌘'},
  {href:'/app/strategies',label:'Strategies',symbol:'✳'},
  {href:'/app/approvals',label:'Approvals',symbol:'✓'},
  {href:'/app/analytics',label:'Analytics',symbol:'▥'},
  {href:'/app/settings',label:'Settings',symbol:'⚙'},
]

export function Brand(){return <Link href="/" className="brand"><span className="brand-mark" aria-hidden>↗</span><span>agentflow<span className="brand-ai"> AI</span></span></Link>}

export function Workspace({title,children}:{title:string;children:ReactNode}) {
  const router = useRouter()
  const [user,setUser] = useState<User|null>(null)
  const [error,setError] = useState('')
  const [dark,setDark] = useState(false)
  const [menu,setMenu] = useState(false)
  useEffect(() => {
    if (!getToken()) {router.replace('/login');return}
    let active = true
    apiFetch<User>('/auth/me').then(u=>{if(active)setUser(u)}).catch(e=>{if(active)setError(e.message)})
    return ()=>{active=false}
  }, [router])
  useEffect(()=>{setDark(localStorage.getItem('agentflow-theme')==='dark')},[])
  function toggleTheme(){const next=!dark;setDark(next);localStorage.setItem('agentflow-theme',next?'dark':'light')}
  return <div className={dark?'workspace dark':'workspace'}>
    <Head><title>{title} | AgentFlow AI</title></Head>
    <a className="skip-link" href="#main-content">Skip to content</a>
    <aside className={menu?'sidebar sidebar-open':'sidebar'}>
      <Brand/>
      <nav aria-label="Workspace navigation">
        {navigation.map(n=><Link key={n.href} href={n.href} className={router.pathname===n.href?'nav-link selected':'nav-link'} aria-current={router.pathname===n.href?'page':undefined} onClick={()=>setMenu(false)}><span aria-hidden>{n.symbol}</span>{n.label}</Link>)}
      </nav>
      <div className="sidebar-bottom"><div className="profile"><span className="avatar">{(user?.full_name||user?.email||'A').slice(0,1).toUpperCase()}</span><div><strong>{user?.full_name||'Your workspace'}</strong><small>{user?.email||''}</small></div></div><button className="button ghost full" onClick={logout}>Sign out</button></div>
    </aside>
    <div className="workspace-body">
      <header className="topbar"><div className="topbar-title"><button className="button ghost mobile-menu" aria-label="Toggle navigation" aria-expanded={menu} onClick={()=>setMenu(!menu)}>☰</button><span>Workspace</span><span className="crumb">/</span><strong>{title}</strong></div><button className="button ghost" onClick={toggleTheme} aria-label={dark?'Use light theme':'Use dark theme'}>{dark?'☀ Light':'☾ Dark'}</button></header>
      <main id="main-content" className="main">
        {error?<Notice error={error}/>:user?children:<div role="status" className="panel">Loading workspace…</div>}
      </main>
    </div>
  </div>
}
export function Heading({title,description,action}:{title:string;description?:string;action?:ReactNode}){return <div className="page-heading"><div><h1>{title}</h1>{description&&<p>{description}</p>}</div>{action}</div>}
export function Notice({error,success}:{error?:string;success?:string}){return error?<div className="notice error" role="alert">{error}</div>:success?<div className="notice success" role="status">{success}</div>:null}
export function Empty({children}:{children:ReactNode}){return <div className="empty">{children}</div>}
export function Status({value}:{value:string|null}){return <span className={'status '+(['active','completed','approved','live'].includes(value||'')?'good':['failed','rejected'].includes(value||'')?'bad':['pending','queued','running','mock','paused'].includes(value||'')?'warn':'neutral')}>{value||'Unknown'}</span>}
export function dateLabel(value:string|null){if(!value)return '—';const d=new Date(/Z$|[+-]\d\d:\d\d$/.test(value)?value:value+'Z');return Number.isNaN(d.getTime())?'—':d.toLocaleString(undefined,{dateStyle:'medium',timeStyle:'short'})}
export function ResourceState({loading,error,reload}:{loading:boolean;error:string;reload:()=>void}){return loading?<p role="status" className="muted">Loading…</p>:error?<><Notice error={error}/><button className="button" onClick={reload}>Try again</button></>:null}
export function JsonView({value}:{value:unknown}){return <pre className="json-view">{JSON.stringify(value,null,2)}</pre>}
