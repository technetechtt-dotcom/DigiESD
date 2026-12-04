import React from 'react';
import { useDemoStorage } from '../../hooks/useDemoStorage';
import { useOrgScope } from '../../hooks/useOrgScope';
import { useMentorScope } from '../../hooks/useMentorScope';
import { useBeneficiaryScope } from '../../hooks/useBeneficiaryScope';
import { Role } from '../../types/platform';
type Request = {id:string; title:string; date:string; notes:string};
export function WorkspaceTools({role,page}:{role:Role;page:string}) {
 const [requests,setRequests]=useDemoStorage<Request[]>('requests-'+role+'-'+page,[]);
 const [read,setRead]=useDemoStorage<boolean>('welcome-read-'+role,false);
 const [title,setTitle]=React.useState('');
 const [date,setDate]=React.useState('');
 const [notes,setNotes]=React.useState('');
 const [feedback,setFeedback]=React.useState('');
 const org=useOrgScope(), mentor=useMentorScope(), beneficiary=useBeneficiaryScope();
 const exportReport=()=>{
   const data=role==='organization'?{programmes:org.programmes,enrollments:org.enrollments,reports:org.reports}:role==='mentor'?{tasks:mentor.tasks,sessions:mentor.sessions,reports:mentor.reports}:{tasks:beneficiary.tasks,sessions:beneficiary.sessions};
   const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='digiesd-demo-report.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
 };
 const heading=page==='notifications'?'Notifications':page==='exports'?'Reports & exports':page==='support'?'Help & support':'Appointment requests';
 return <section className="bg-white border rounded-lg p-5 space-y-4"><h1 className="text-xl font-semibold">{heading}</h1>
 {page==='notifications'?<><p>{read?'No unread notifications.':'1 unread demonstration notification'}</p><div className="border p-3 rounded"><p>Welcome to DigiESD. This is a local demonstration.</p>{!read&&<button className="underline" onClick={()=>setRead(true)}>Mark as read</button>}</div></>:page==='exports'?<><p>Download a JSON report of the demonstration records available to this portal.</p><button className="bg-gray-900 text-white rounded p-2" onClick={exportReport}>Download report</button></>:<>
 <p>Requests are saved locally for demonstration only. They are not sent to a mentor or support team.</p>
 <form className="space-y-3" onSubmit={e=>{e.preventDefault();if(!title.trim()||!notes.trim()||(page==='appointments'&&(!date||new Date(date).getTime()<=Date.now()))){setFeedback('Enter a title, notes and a future appointment time if required.');return;}setRequests(old=>[...old,{id:crypto.randomUUID(),title:title.trim(),date,notes:notes.trim()}]);setTitle('');setNotes('');setDate('');setFeedback('Demo request saved locally.');}}>
 <label className="block">Subject<input required maxLength={120} className="block w-full border rounded p-2" value={title} onChange={e=>setTitle(e.target.value)}/></label>
 {page==='appointments'&&<label className="block">Requested date and time<input type="datetime-local" required className="block border rounded p-2" value={date} onChange={e=>setDate(e.target.value)}/></label>}
 <label className="block">Notes<textarea required maxLength={1000} className="block w-full border rounded p-2" value={notes} onChange={e=>setNotes(e.target.value)}/></label>
 <button className="bg-gray-900 text-white rounded p-2" type="submit">Save demo request</button><p role="status">{feedback}</p></form>
 <h2 className="font-semibold">Saved requests</h2>{requests.length===0?<p>No requests yet.</p>:requests.map(r=><article className="border rounded p-3" key={r.id}><strong>{r.title}</strong><p>{r.date}</p><p className="break-words">{r.notes}</p><button className="underline" onClick={()=>setRequests(old=>old.filter(x=>x.id!==r.id))}>Remove request</button></article>)}</>}
 </section>;
}
