import React,{useEffect,useState} from 'react';
import {ChevronRight} from 'lucide-react';
import {DataTable,Section,ErrorText,Reload,Signed,ddmmyyyy,inr,useLoad} from './workbench';
import {SheetView} from './supervisor-expenses';
import {STAGE} from './hub';

/* The coordinator's own pages: every expense and wage sheet of their field supervisors, at every step. Read only,
   except the coordinator's own review and answers. */

const DONE=(r:any)=>r.state==='Paid'||r.state==='Rejected';
const GROUPS:[string,(r:any)=>boolean][]=[['Your turn',r=>r.mine],['Being checked',r=>r.state==='Waiting for approval'],['Not sent yet',r=>r.state==='Draft'],['Approved, to be paid',r=>['Unpaid','Part paid'].includes(r.state)],['Paid',r=>r.state==='Paid'],['All sheets',()=>true]];
const now=(r:any)=>r.state==='Waiting for approval'?STAGE[r.stage]||'Being checked':({Draft:'Accounts is entering the bills',Unpaid:'Approved, to be paid','Part paid':'Part paid',Paid:'Paid',Rejected:'Rejected'} as any)[r.state]||r.state;
const tone=(r:any)=>r.mine?'amber':r.state==='Paid'?'good':r.state==='Rejected'?'red':r.state==='Waiting for approval'?'blue':'grey';

export function TeamExpenses({user,openId,clearOpenId,changed,home=false,open}:any){
 const [d,err,load]=useLoad<any>('team/expenses',[]);
 const [pick,Pick]=useState(''),[id,Id]=useState<number|null>(null);
 useEffect(()=>{if(openId){Id(openId);clearOpenId()}},[openId]);
 const all=d?.items||[],group=pick||(all.some((r:any)=>r.mine)?'Your turn':'All sheets');
 const rows=home?all.filter((r:any)=>!DONE(r)&&!r.mine):all.filter(GROUPS.find(g=>g[0]===group)![1]);
 if(home&&!rows.length)return null;
 const table=<DataTable search={!home&&rows.length>8} rows={rows.map((r:any)=>({...r,key:r.id}))} onRow={(r:any)=>home?open('fs_expense_sheet',r.id):Id(r.id)}
  empty={d&&!d.supervisors?'No field supervisor is linked to you yet. Ask Accounts to choose you as the coordinator of your supervisors.':'No sheet here.'} cols={[
  {key:'name',label:'Field supervisor',render:(r:any)=><><b>{r.name}</b><small>{r.ulb||r.supervisor_code}</small></>},
  {key:'period_start',label:'Period',render:(r:any)=><span className="nowrap">{ddmmyyyy(r.period_start)} <small>to {ddmmyyyy(r.period_end)}</small></span>},
  {key:'total',label:'Claimed',money:true},{key:'net_payable',label:'To pay',num:true,render:(r:any)=><Signed v={r.net_payable} note="supervisor owes"/>},
  {key:'bills_awaited',label:'Bills not submitted',num:true,render:(r:any)=>r.bills_awaited?<span className="pill amber">{r.bills_awaited}</span>:'—'},
  {key:'state',label:'Now',render:(r:any)=><><span className={'pill '+tone(r)}>{r.mine?'Your turn':now(r)}</span>{r.late&&<small className="fs-red">{r.working_days} days, late</small>}</>},
  {key:'go',label:'',render:()=><span className="linklike">Open <ChevronRight size={13}/></span>}]}/>;
 if(home)return <Section title="Your supervisors’ other sheets" sub="You can open them any time. Nothing to do on these now.">{table}</Section>;
 return <Section title="Your supervisors’ expense sheets" sub="Open a sheet to see every bill, what was cut and why." actions={<Reload load={load}/>}>
  <div className="subtabs" role="group" aria-label="Show sheets">{GROUPS.map(([g,f])=>{const n=all.filter(f).length;return g==='All sheets'||g===group||n?<button key={g} aria-pressed={group===g} onClick={()=>Pick(g)}>{g} ({n})</button>:null})}</div>
  <ErrorText e={err}/>{table}
  {id&&<SheetView key={id} id={id} team opts={{categories:d?.categories||[],form_heads:[]}} user={user} canWrite={false} close={()=>Id(null)} changed={async()=>{await load();changed&&changed()}} reopen={(n:number)=>Id(n)}/>}
 </Section>;
}

export function TeamWages({open}:any){
 const [d,err,load]=useLoad<any>('team/wages',[]);
 return <Section title="Your ULBs’ wage sheets" sub="Wages do not wait for you. Open a sheet to see the figures or to answer a question." actions={<Reload load={load}/>}>
  <ErrorText e={err}/><DataTable search={false} rows={(d?.items||[]).map((r:any)=>({...r,key:r.id}))} onRow={(r:any)=>open('wage_comparison',r.id)} empty="No wage sheet names you as the coordinator yet." cols={[
   {key:'ulb',label:'ULB',render:(r:any)=><><b>{r.ulb}</b><small>{r.wage_type}</small></>},{key:'period_from',label:'Period',render:(r:any)=>`${ddmmyyyy(r.period_from)} to ${ddmmyyyy(r.period_to)}`},{key:'total',label:'Wages',money:true},
   {key:'status',label:'Now',render:(r:any)=><><span className={'pill '+(r.status!=='Approved'?'blue':r.paid?'good':'grey')}>{r.status==='Approved'?(r.paid?'Paid':'Approved, to be paid'):STAGE[r.stage]||'Being checked'}</span>{r.open_remarks>0&&<small className="fs-red">{r.open_remarks} open remark{r.open_remarks===1?'':'s'}</small>}</>},
   {key:'go',label:'',render:()=><span className="linklike">Open <ChevronRight size={13}/></span>}]}/>
 </Section>;
}
