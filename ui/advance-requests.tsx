import React,{useEffect,useState} from 'react';
import {ChevronRight,Plus} from 'lucide-react';
import {api,dateStr,Modal,FIN,PAYERS} from './lib';
import {DataTable,useLoad,Section,Note,ErrorText,Busy,L,inr,ddmmyyyy,stamp} from './workbench';
import {PAY_MODES,REF_LABEL} from './supervisor-settlement';
import {ReviewPanel} from './review-flow';
import {ActionBar,Steps,useReview} from './process';
import {STAGE} from './hub';

/* An advance is asked for, checked, verified and approved before any money is given (advance_requests.py). */

const STATE:any={Approved:'Approved, to pay',Paid:'Paid',Rejected:'Rejected'};
const now=(r:any)=>r.status==='Submitted'?STAGE[r.stage]||'Being checked':STATE[r.status]||r.status;
const tone=(r:any)=>r.status==='Paid'?'good':r.status==='Rejected'?'red':r.status==='Approved'?'blue':'amber';

function Ask({close,saved}:any){
 const [d,err]=useLoad<any>('advance-requests/supervisors',[]);
 const [f,F]=useState<any>({supervisor:'',kind:'Advance',amount:'',needed_on:dateStr(),purpose:''}),[e,E]=useState('');
 const set=(k:string)=>(x:any)=>F({...f,[k]:x.target.value});
 return <Modal title="Ask for an advance" sub="It is checked, verified and approved before any money is given." onClose={close}>
  <form onSubmit={async x=>{x.preventDefault();E('');try{const r=await api('advance-requests',f);await saved(r.id)}catch(y:any){E(y.message)}}}>
   <div className="pad"><div className="fields">
    <L label="Field supervisor" wide><select required autoFocus value={f.supervisor} onChange={set('supervisor')}><option value="">Choose…</option>{(d?.items||[]).map((x:any)=><option key={x.id} value={x.id}>{x.name} · {x.code}{x.ulb?' · '+x.ulb:''}</option>)}</select></L>
    <L label="Amount (₹)"><input required inputMode="decimal" value={f.amount} onChange={set('amount')} placeholder="e.g. 5000"/></L>
    <L label="Needed by"><input required type="date" value={f.needed_on} onChange={set('needed_on')}/></L>
    <L label="Used for"><select value={f.kind} onChange={set('kind')}><option value="Advance">Expenses</option><option value="Advance for QR payments">Daily QR payments</option></select></L>
    <L label="What it is for" wide><input required value={f.purpose} onChange={set('purpose')} placeholder="e.g. travel and hotel, Panvel, 1 to 7 January"/></L>
   </div>{d&&!d.items.length&&<Note kind="warn">No field supervisor is linked to you yet. Ask Accounts to add your supervisors.</Note>}<ErrorText e={err||e}/></div>
   <footer><button type="button" className="soft" onClick={close}>Cancel</button><button className="primary">Send for checking</button></footer>
  </form></Modal>;
}

function Request({id,user,close,changed}:any){
 const [a,err,load]=useLoad<any>('advance-requests/'+id,[id]);
 const review=useReview('advance',id,a?.version),rv=review.d;
 const [amount,A]=useState<string|null>(null),[note,N]=useState(''),[pay,P]=useState<any>({date:dateStr(),mode:'Bank transfer',paid_from:localStorage.getItem('fl-paid-from')||'YES BANK',reference:''});
 if(!a)return <Modal title="Advance request" onClose={close}><p className="pad">{err||'Loading…'}</p></Modal>;
 const done=async()=>{A(null);N('');await load();await changed()};
 const act=(action:string,more:any={})=>async()=>{await api(`advance-requests/${id}/action`,{action,version:a.version,note,...more});await done()};
 const unsaved=amount!==null&&amount!==a.amount,approved=a.status==='Approved';
 const reject=async(why:string)=>act('reject',{note:why})();
 return <Modal wide title={`Advance for ${a.name}`} sub={`${a.code}${a.ulb?' · '+a.ulb:''}${a.pc_name?' · Coordinator '+a.pc_name:''}`} onClose={close}><div className="pad">
  <Steps rv={review} state={a.status} paid={a.paid_on&&{at:a.paid_on,by:a.paid_name}}/>
  <div className="fs-sum"><div><span>Amount</span><b>{inr(a.amount)}</b>{a.asked!==a.amount&&<small>Asked for {inr(a.asked)}</small>}</div>
   <div><span>Needed by</span><b>{ddmmyyyy(a.needed_on)}</b><small>{a.kind==='Advance'?'For expenses':'For daily QR payments'}</small></div>
   <div><span>Earlier advances not settled</span><b className={Number(a.still_owed)>0?'fs-red':''}>{inr(a.still_owed)}</b>{a.owed.slice(0,3).map((x:any,i:number)=><small key={i}>{inr(x.outstanding)} from {ddmmyyyy(x.date)}{x.overdue?', overdue':''}</small>)}</div>
   <div><span>Asked by</span><b style={{fontSize:'1rem'}}>{a.author_name}</b><small>{stamp(a.created)}</small></div></div>
  <p className="mt"><b>For:</b> {a.purpose}</p>
  {a.status_note&&<Note kind="warn">Rejected: {a.status_note}</Note>}
  {rv?.can.check&&<div className="row gap wrap mt"><L label="Change the amount (₹)"><input inputMode="decimal" value={amount??a.amount} onChange={x=>A(x.target.value)}/></L>
   {unsaved&&<><L label="Why"><input value={note} onChange={x=>N(x.target.value)} placeholder="e.g. earlier advance not settled"/></L><div style={{alignSelf:'end'}}><Busy cls="soft" label="Save amount" run={act('change',{amount})}/></div></>}</div>}
  {approved&&PAYERS.includes(user.role)&&<div className="paybar" id="advance-pay"><div className="paybar-sum"><b>Record the payment</b><small>Approved by {a.approved_name}</small></div>
   <L label="How paid"><select value={pay.mode} onChange={x=>P({...pay,mode:x.target.value})}>{PAY_MODES.map(m=><option key={m}>{m}</option>)}</select></L>
   <L label="Paid on"><input type="date" max={dateStr()} value={pay.date} onChange={x=>P({...pay,date:x.target.value})}/></L>
   <L label="Paid from"><input value={pay.paid_from} onChange={x=>P({...pay,paid_from:x.target.value})}/></L>
   <L label={REF_LABEL[pay.mode]}><input value={pay.reference} onChange={x=>P({...pay,reference:x.target.value})}/></L>
   <div style={{alignSelf:'end'}}><Busy label={`Mark ${inr(a.amount)} paid`} disabled={pay.mode!=='Cash'&&!pay.reference.trim()} run={act('pay',pay)}/></div></div>}
  {a.status==='Paid'&&<Note>Paid {ddmmyyyy(a.paid_on)} by {a.paid_mode}{a.paid_ref?', '+a.paid_ref:''}. It is now on “Field supervisor advances” until it is taken off a sheet or returned.</Note>}
  {a.status!=='Rejected'&&<ReviewPanel rv={review} user={user} changed={done}/>}
  <details className="mt"><summary className="muted small">History</summary><DataTable search={false} rows={a.history} cols={[{key:'time',label:'Time',render:(r:any)=>stamp(r.time)},{key:'name',label:'By'},{key:'event',label:'What'},{key:'detail',label:'Details'}]}/></details>
  <ActionBar rv={review} user={user} state={a.status} changed={done} unsaved={unsaved} unsavedText="Save the new amount first."
   approve={user.role==='Signatory'?{label:`Approve ${inr(a.amount)}`,run:act('approve')}:null}
   pay={approved&&PAYERS.includes(user.role)&&user.duties?.pay?{amount:inr(a.amount),label:'Go to payment',run:()=>document.getElementById('advance-pay')?.scrollIntoView({behavior:'smooth',block:'center'})}:null}
   menu={[a.status==='Submitted'&&FIN.includes(user.role)&&{label:'Reject this advance',help:'No money is given.',danger:true,ask:'Reject this advance? Type the reason.',run:reject},
    approved&&user.role==='Signatory'&&{label:'Cancel this advance',help:'No money is given.',danger:true,ask:'Cancel this approved advance? Type the reason.',run:reject}]}/>
 </div></Modal>;
}

export function AdvanceRequests({user,openId,clearOpenId}:any){
 const [all,setAll]=useState(user?.role==='PCS'),[d,err,load]=useLoad<any>('advance-requests'+(all?'?all=1':''),[all]);
 const [ask,Ask_]=useState(false),[id,Id]=useState<number|null>(null);
 useEffect(()=>{if(openId){Id(openId);clearOpenId()}},[openId]);
 const may=[...FIN,'PCS'].includes(user?.role);
 return <Section title="Advance requests" sub="Ask, first check, second check, Signatory approval, then Accounts pays." actions={may&&<button className="primary" onClick={()=>Ask_(true)}><Plus size={15}/>Ask for an advance</button>}>
  <label className="small"><input type="checkbox" checked={all} onChange={x=>setAll(x.target.checked)}/> Show paid and rejected too</label>
  <ErrorText e={err}/>
  <DataTable rows={d?.items||[]} onRow={(r:any)=>Id(r.id)} empty="No advance is waiting." cols={[
   {key:'name',label:'Supervisor',render:(r:any)=><><b>{r.name}</b><small>{r.code}{r.pc_name?' · PC '+r.pc_name:''}</small></>},{key:'purpose',label:'For'},
   {key:'needed_on',label:'Needed by',render:(r:any)=>ddmmyyyy(r.needed_on)},{key:'amount',label:'Amount',money:true},
   {key:'status',label:'Now',render:(r:any)=><span className={'pill '+tone(r)}>{now(r)}</span>},{key:'go',label:'',render:()=><span className="linklike">Open <ChevronRight size={13}/></span>}]}/>
  {ask&&<Ask close={()=>Ask_(false)} saved={async(n:number)=>{Ask_(false);await load();Id(n)}}/>}
  {id&&<Request key={id} id={id} user={user} close={()=>Id(null)} changed={load}/>}
 </Section>;
}
