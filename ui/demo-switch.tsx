import React from 'react';
import {api} from './lib';
import {useLoad} from './workbench';

const PART:any={Accounts:'junior accounts, first check',Verifier:'accountant, second check',PCS:'coordinator',Signatory:'project manager, final approval'};
/** Practice data only: change to another sample person in one step, to follow a sheet from login to login. */
export function DemoSwitch({user,moved}:any){
 const [d]=useLoad<any>('demo/people',[user?.id]);
 return <label className="demo-switch"><span>Demo: you are</span><select aria-label="Try as another person (demo only)" value={user.id} onChange={async e=>{try{await api('demo/switch',{person:Number(e.target.value)});await moved()}catch(x:any){window.alert(x.message)}}}>
  {(d?.items||[{id:user.id,name:user.name,role:user.role}]).map((p:any)=><option key={p.id} value={p.id}>{p.name}, {PART[p.role]||p.role}</option>)}</select></label>;
}
