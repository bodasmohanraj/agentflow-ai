import {FormEvent,useState} from 'react'
import {Workspace,Heading,Notice,ResourceState,dateLabel} from '../../src/components/Workspace'
import {saveToken,write} from '../../src/lib/api'
import {useResource} from '../../src/lib/useResource'
import type {User} from '../../src/lib/types'
function Settings(){
 const user=useResource<User>('/auth/me')
 const [current,setCurrent]=useState(''),[next,setNext]=useState(''),[confirm,setConfirm]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState(''),[success,setSuccess]=useState('')
 async function submit(e:FormEvent){e.preventDefault();setError('');setSuccess('');if(next!==confirm){setError('New passwords do not match.');return}
 setBusy(true);try{const token=await write<{access_token:string}>('/auth/change-password','POST',{current_password:current,new_password:next});saveToken(token.access_token);setCurrent('');setNext('');setConfirm('');setSuccess('Password changed. Previous sessions are invalidated.')}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
 return <><Heading title="Settings" description="Manage your account security."/><div className="overview-grid"><section className="panel"><h2>Account</h2><ResourceState {...user}/>{user.data&&<dl className="account-details"><dt>Name</dt><dd>{user.data.full_name||'Not added'}</dd><dt>Email</dt><dd>{user.data.email}</dd><dt>Role</dt><dd>{user.data.role}</dd><dt>Joined</dt><dd>{dateLabel(user.data.created_at)}</dd></dl>}</section><section className="panel"><h2>Change password</h2><form onSubmit={submit} className="stack-form"><label>Current password<input required type="password" autoComplete="current-password" value={current} onChange={e=>setCurrent(e.target.value)}/></label><label>New password<input required type="password" minLength={12} maxLength={256} autoComplete="new-password" value={next} onChange={e=>setNext(e.target.value)}/></label><label>Confirm password<input required type="password" minLength={12} maxLength={256} autoComplete="new-password" value={confirm} onChange={e=>setConfirm(e.target.value)}/></label><small>Use at least 12 characters.</small><Notice error={error} success={success}/><button type="submit" className="button primary" disabled={busy}>{busy?'Updating…':'Update password'}</button></form></section></div></>
}
export default function Page(){return <Workspace title="Settings"><Settings/></Workspace>}
