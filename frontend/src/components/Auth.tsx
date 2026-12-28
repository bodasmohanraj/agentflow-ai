import {FormEvent,useState} from 'react'
import Link from 'next/link'
import Head from 'next/head'
import {useRouter} from 'next/router'
import {login,write} from '../lib/api'
import {Brand,Notice} from './Workspace'
export default function Auth({register=false}:{register?:boolean}){
 const router=useRouter(),[name,setName]=useState(''),[email,setEmail]=useState(''),[password,setPassword]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false)
 const closed=process.env.NEXT_PUBLIC_REGISTRATION==='closed'
 if(closed&&register)return <div className="auth-form"><div className="panel stack-form"><Brand/><h1>Registration is closed</h1><p>Contact the workspace owner for access.</p><Link href="/login">Sign in</Link></div></div>
 async function submit(e:FormEvent){e.preventDefault();setBusy(true);setError('')
 try{if(register)await write('/auth/register','POST',{email,password,full_name:name});await login(email,password);await router.push('/app')}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
 return <div className="auth-page"><Head><title>{register?'Create account':'Sign in'} | AgentFlow AI</title></Head><div className="auth-brand"><Brand/><h1>One workspace for your AI agency.</h1><p>Organize clients, design marketing campaigns, run agent workflows and keep people in the approval loop.</p><div className="auth-flow">{['Research','Strategy','Content','Review'].map((a,i)=><span key={a}><b>{i+1}</b>{a}</span>)}</div></div><div className="auth-form"><form onSubmit={submit} className="panel stack-form"><h1>{register?'Create your account':'Welcome back'}</h1><p className="muted">{register?'Start your agency workspace.':'Sign in to your workspace.'}</p>{register&&<label>Full name<input required autoComplete="name" value={name} onChange={e=>setName(e.target.value)}/></label>}<label>Email<input type="email" required autoComplete="email" value={email} onChange={e=>setEmail(e.target.value)}/></label><label>Password<input type="password" required minLength={register?12:1} maxLength={register?256:1024} autoComplete={register?'new-password':'current-password'} value={password} onChange={e=>setPassword(e.target.value)}/></label>{register&&<small>At least 12 characters.</small>}<Notice error={error}/><button className="button primary full" type="submit" disabled={busy}>{busy?'Please wait…':register?'Create account':'Sign in'}</button>{!closed&&<p className="muted">{register?'Already have an account?':'New to AgentFlow?'} <Link href={register?'/login':'/register'}>{register?'Sign in':'Create account'}</Link></p>}</form></div></div>
}
