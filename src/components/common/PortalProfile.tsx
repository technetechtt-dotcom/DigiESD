import React from 'react';
import { useDemoStorage } from '../../hooks/useDemoStorage';
export function PortalProfile({role,name,detail}:{role:string;name:string;detail:string}) {
 const [bio,setBio]=useDemoStorage('profile-'+role,'');
 const [draft,setDraft]=React.useState(bio);
 const [saved,setSaved]=React.useState(false);
 return <section className="bg-white rounded-lg border p-6 space-y-4"><h1 className="text-xl font-semibold">{role === 'mentor' ? 'Mentor' : 'Organisation'} profile</h1><p>{name} · {detail}</p><form className="space-y-3" onSubmit={e=>{e.preventDefault();setBio(draft.trim());setSaved(true);}}><label className="block">Demo profile description<textarea className="block border rounded w-full p-2" value={draft} maxLength={1000} onChange={e=>{setDraft(e.target.value);setSaved(false);}} /></label><button className="bg-gray-900 text-white rounded px-4 py-2" type="submit">Save demo profile</button>{saved&&<p role="status">Saved in this browser.</p>}</form><p className="text-sm text-gray-600">This demonstration does not provide real accounts, password management, MFA or server sessions.</p></section>;
}
