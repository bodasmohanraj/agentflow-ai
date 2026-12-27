import {FormEvent,useState} from 'react'
import {write} from '../lib/api'
import {useResource} from '../lib/useResource'
import type {Client} from '../lib/types'
import {Heading,Notice,Empty,ResourceState,Status,dateLabel} from './Workspace'
type RecordItem = {id:number;client_id?:number;status?:string|null;created_at:string|null;[key:string]:unknown}
type Field = {key:string;label:string;long?:boolean;required?:boolean;options?:string[];defaultValue?:string}
type Props = {title:string;singular:string;path:string;description:string;fields:Field[];nameKey:string;secondaryKey:string;needsClient?:boolean;allowDelete?:boolean}
export default function Records({title,singular,path,description,fields,nameKey,secondaryKey,needsClient,allowDelete}:Props){
  const records=useResource<RecordItem[]>(path)
  const clients=useResource<Client[]>(needsClient?'/agency/clients':null)
  const [editing,setEditing]=useState<RecordItem|null>(null)
  const [open,setOpen]=useState(false)
  const [values,setValues]=useState<Record<string,string>>({})
  const [clientId,setClientId]=useState('')
  const [search,setSearch]=useState('')
  const [error,setError]=useState('')
  const [success,setSuccess]=useState('')
  const [busy,setBusy]=useState(false)
  function edit(record:RecordItem|null){
    setEditing(record);setValues(Object.fromEntries(fields.map(f=>[f.key,String(record?.[f.key]??f.defaultValue??'')])))
    setClientId(String(record?.client_id??''));setError('');setSuccess('');setOpen(true)
  }
  async function save(e:FormEvent){e.preventDefault();setBusy(true);setError('');setSuccess('')
    try{
      const payload:Record<string,unknown>=Object.fromEntries(fields.map(f=>[f.key,values[f.key]?.trim()||null]))
      if(needsClient&&!editing)payload.client_id=Number(clientId)
      await write(path+(editing?'/'+editing.id:''),editing?'PATCH':'POST',payload)
      setSuccess(editing?'Changes saved.':singular+' created.');setOpen(false);records.reload()
    }catch(e){setError((e as Error).message)}finally{setBusy(false)}
  }
  async function remove(r:RecordItem){
    if(!window.confirm('Delete '+String(r[nameKey])+'? This cannot be undone.'))return
    setBusy(true);setError('');setSuccess('')
    try{await write(path+'/'+r.id,'DELETE');setSuccess(singular+' deleted.');records.reload()}
    catch(e){setError((e as Error).message)}finally{setBusy(false)}
  }
  const matches=records.data?.filter(r=>[r[nameKey],r[secondaryKey],clients.data?.find(c=>c.id===r.client_id)?.business_name].some(v=>String(v??'').toLowerCase().includes(search.toLowerCase())))
  return <>
    <Heading title={title} description={description} action={<button className="button primary" disabled={busy} onClick={()=>edit(null)}>+ Add {singular.toLowerCase()}</button>}/>
    <Notice error={!open?error:undefined} success={success}/>
    {open&&<section className="panel editor"><div className="section-head"><h2>{editing?'Edit':'New'} {singular.toLowerCase()}</h2><button className="button ghost" onClick={()=>{setOpen(false);setError('')}} disabled={busy}>Cancel</button></div>
      <form onSubmit={save} className="form-grid">
        {needsClient&&<label>Client<select aria-label="Client" required value={clientId} onChange={e=>setClientId(e.target.value)} disabled={!!editing||busy}><option value="">Select a client</option>{clients.data?.map(c=><option key={c.id} value={c.id}>{c.business_name}</option>)}</select></label>}
        {needsClient&&clients.error&&<Notice error={clients.error}/>}
        {needsClient&&clients.data?.length===0&&<p className="muted">Create a client before adding this record.</p>}
        {fields.map(f=><label className={f.long?'span-two':''} key={f.key}>{f.label}{f.options?<select aria-label={f.label} value={values[f.key]} onChange={e=>setValues({...values,[f.key]:e.target.value})}>{!f.options.includes(values[f.key])&&<option value={values[f.key]}>{values[f.key]||'Select status'}</option>}{f.options.map(o=><option key={o}>{o}</option>)}</select>:f.long?<textarea rows={3} maxLength={20000} required={f.required} value={values[f.key]} onChange={e=>setValues({...values,[f.key]:e.target.value})}/>:<input maxLength={f.required?256:2000} required={f.required} value={values[f.key]} onChange={e=>setValues({...values,[f.key]:e.target.value})}/>}</label>)}
        <div className="span-two"><Notice error={error}/><button disabled={busy||(!!needsClient&&!editing&&!clientId)} className="button primary" type="submit">{busy?'Saving…':'Save '+singular.toLowerCase()}</button></div>
      </form></section>}
    <section className="panel"><div className="section-head"><h2>{title} directory</h2><input type="search" aria-label={'Search '+title.toLowerCase()} placeholder="Search…" value={search} onChange={e=>setSearch(e.target.value)}/></div>
      <ResourceState {...records}/>
      {records.data&&matches?.length===0&&<Empty>{search?'No matching records.':'No records yet. Add your first '+singular.toLowerCase()+'.'}</Empty>}
      {!!matches?.length&&<div className="table-scroll"><table><thead><tr><th>Name</th>{needsClient&&<th>Client</th>}<th>Details</th>{matches.some(r=>'status'in r)&&<th>Status</th>}<th>Created</th><th>Actions</th></tr></thead><tbody>
      {matches.map(r=><tr key={r.id}><td><strong>{String(r[nameKey])}</strong></td>{needsClient&&<td>{clients.data?.find(c=>c.id===r.client_id)?.business_name||'Client #'+r.client_id}</td>}<td className="truncate">{String(r[secondaryKey]||'—')}</td>{'status'in r&&<td><Status value={r.status??null}/></td>}<td>{dateLabel(r.created_at)}</td><td><div className="row-actions"><button className="button small" disabled={busy} onClick={()=>edit(r)}>Edit</button>{allowDelete&&<button className="button small danger" disabled={busy} onClick={()=>remove(r)}>Delete</button>}</div></td></tr>)}
      </tbody></table></div>}
    </section>
  </>
}
