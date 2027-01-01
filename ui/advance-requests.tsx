import React,{useEffect,useState} from 'react';
import {ChevronRight,Plus,Printer,X} from 'lucide-react';
import {api,dateStr,Modal,FIN,isPayer} from './lib';
import {DataTable,useLoad,Section,Note,ErrorText,Busy,L,inr,ddmmyyyy,stamp} from './workbench';
import {PAY_MODES} from './supervisor-settlement';
import {ReviewPanel} from './review-flow';
import {ActionBar,Steps,useReview} from './process';
import {STAGE} from './hub';
import {Difference,isMoney} from './qr-advances';

/* The office's Bank Advance Request Form: filled, checked, verified, approved and paid on one day (advance_requests.py). */

const STATE:any={Approved:'Approved, to pay',Paid:'Paid',Rejected:'Rejected'};
const now=(r:any)=>r.status==='Submitted'?STAGE[r.stage]||'Being checked':STATE[r.status]||r.status;
const tone=(r:any)=>r.status==='Paid'?'good':r.status==='Rejected'?'red':r.status==='Approved'?'blue':'amber';

const blank=()=>({item:'',purpose:'',quantity:'',value:''});
const WHAT=['Food','Local travel','Travel tickets','Hotel','Petrol','Xerox and stationery','Site material'];
const plus=(a:any[])=>a.reduce((t,r)=>t+(isMoney(r.value)?Math.round(Number(String(r.value).replace(/[₹,\s]/g,''))*100):0),0)/100;
const late=(n:number)=>`Late by ${n} ${n===1?'day':'days'}`;

/** The box at the top right of the paper form, filled from our own records. */
function LastAdvance({p}:any){
 return <div className="af-last"><h3>Last advance</h3>{!p?<p className="muted">None recorded for this supervisor.</p>:<dl><div><dt>Received</dt><dd>{inr(p.amount)} on {ddmmyyyy(p.date)}</dd></div>
  {p.period_from&&<div><dt>For</dt><dd>{ddmmyyyy(p.period_from)} to {ddmmyyyy(p.period_to)}</dd></div>}
  <div><dt>Expenses sent</dt><dd className={p.sent_on?'':'fs-red'}>{p.sent_on?`${inr(p.sent_amount)} on ${ddmmyyyy(p.sent_on)}`:'Not sent yet'}</dd></div></dl>}</div>;
}
const Photo=({src,alt}:any)=><a target="_blank" rel="noopener" href={src} title="Open larger"><img src={src} alt={alt}/></a>;
const MISS:any={needed_on:'date of advance',period:'period',rows:'items and values'};
/** What the reader could not make out on the form, in words. */
const unclear=(r:any)=>[!r?.date&&'needed_on',!(r?.period_from&&r?.period_to)&&'period',!r?.rows?.length&&'rows'].filter(Boolean).map((k:any)=>MISS[k]);
const readRows=(r:any)=>r?.rows?.length?[...r.rows.map((x:any)=>({...blank(),...x})),blank()]:[blank(),blank()];
const readTop=(b:any)=>({needed_on:b.read?.date||'',period_from:b.read?.period_from||'',period_to:b.read?.period_to||'',location:b.read?.location||b.ulb||''});

/** The office's Bank Advance Request Form on screen. The total and the last advance are worked out here, not typed. */
function Ask({close,saved,user,from}:any){
 const fin=FIN.includes(user?.role);
 const [d,err]=useLoad<any>('advance-requests/supervisors',[]);
 const [f,F]=useState<any>({supervisor:from?String(from.supervisor):'',kind:'Advance',needed_on:dateStr(),location:from?.ulb||'',period_from:dateStr(),period_to:'',...(from?.form?readTop(from):{})}),[e,E]=useState('');
 const [rows,R]=useState<any[]>(readRows(from?.read)),[photo,Ph]=useState<any>(from||null),[file,Fi]=useState<File|null>(null),[busy,B]=useState(false);
 const [last]=useLoad<any>(f.supervisor?`advance-requests/previous?supervisor=${f.supervisor}`:null,[f.supervisor]);
 const [sent]=useLoad<any>(fin&&f.supervisor?`advance-requests/received?supervisor=${f.supervisor}`:null,[f.supervisor]);
 const set=(k:string)=>(x:any)=>F({...f,[k]:x.target.value});
 const person=(x:any)=>{const s=(d?.items||[]).find((y:any)=>String(y.id)===x.target.value);Ph(null);F({...f,supervisor:x.target.value,location:s?.ulb||''})};
 const choose=(b:any)=>{Ph(b);Fi(null);if(b.form&&!rows.some(r=>Object.values(r).some(Boolean))){F({...f,...readTop(b)});R(readRows(b.read))}};
 const miss=photo?.form?unclear(photo.read):[];
 const cell=(i:number,k:string)=>(x:any)=>R(rows.map((r,j)=>j===i?{...r,[k]:x.target.value}:r));
 const total=plus(rows),bad=rows.some(r=>r.value&&!isMoney(r.value));
 const send=async(x:any)=>{x.preventDefault();if(busy)return;B(true);E('');
  try{const r=await api('advance-requests',{...f,items:rows.filter(r=>Object.values(r).some(Boolean)),...(photo?{photo:photo.id}:{})});
   if(file){const b=new FormData();b.set('file',file);try{await api(`advance-requests/${r.id}/photo`,b)}catch(y:any){window.alert('The form is sent for checking, but its photo was not added. '+y.message)}}
   await saved(r.id)}catch(y:any){E(y.message)}finally{B(false)}};
 return <Modal wide title="Bank advance request form" sub="First check, second check and final approval, all on the same day. Then it is paid." onClose={close}>
  <form onSubmit={send}><datalist id="advance-items">{WHAT.map(w=><option key={w} value={w}/>)}</datalist>
   <div className={'pad af'+(photo?' seen':'')}><div className="af-main">
    {photo?.form&&<Note kind="warn">{miss.length===3?<><b>The handwriting could not be read.</b> Type it from the photo.</>:<><b>Filled from the photo. Check every box with it.</b>{miss.length>0&&` Not clear, so type it: ${miss.join(', ')}.`}{!photo.read?.location&&' The location is the usual one of this supervisor.'}</>}</Note>}
    <div className="fields af-top">
     <L label="Name of field supervisor"><select required autoFocus={!from} value={f.supervisor} onChange={person}><option value="">Choose…</option>{(d?.items||[]).map((x:any)=><option key={x.id} value={x.id}>{x.name} · {x.code}{x.ulb?' · '+x.ulb:''}</option>)}</select></L>
     <L label="Date of advance"><input required type="date" value={f.needed_on} onChange={set('needed_on')}/></L>
     <L label="For location"><input required value={f.location} onChange={set('location')} placeholder="Town or site"/></L>
     <L label="Period from"><input required type="date" value={f.period_from} onChange={set('period_from')}/></L>
     <L label="Period to"><input required type="date" min={f.period_from} value={f.period_to} onChange={set('period_to')}/></L>
     <L label="Used for"><select value={f.kind} onChange={set('kind')}><option value="Advance">Expenses</option><option value="Advance for QR payments">Daily QR payments</option></select></L></div>
    <div className="af-scroll"><table className="af-rows" aria-label="Items of the form"><thead><tr><th>Sr.</th><th>Item or service</th><th>Particulars / purpose</th><th>Quantity</th><th>Approx. value (₹)</th><th/></tr></thead><tbody>
     {rows.map((r,i)=><tr key={i}><td>{i+1}</td><td><input aria-label={`Item ${i+1}`} list="advance-items" required={!i} value={r.item} onChange={cell(i,'item')} placeholder={i?'':'e.g. Food'}/></td>
      <td><input aria-label={`Purpose ${i+1}`} value={r.purpose} onChange={cell(i,'purpose')} placeholder={i?'':'e.g. breakfast, lunch, dinner'}/></td><td><input aria-label={`Quantity ${i+1}`} value={r.quantity} onChange={cell(i,'quantity')} placeholder={i?'':'e.g. 2 days'}/></td>
      <td><input aria-label={`Value ${i+1}`} className="num" inputMode="decimal" aria-invalid={!!r.value&&!isMoney(r.value)} value={r.value} onChange={cell(i,'value')}/></td>
      <td>{rows.length>1&&<button type="button" className="iconbtn" aria-label={`Remove row ${i+1}`} onClick={()=>R(rows.filter((_,j)=>j!==i))}><X size={14}/></button>}</td></tr>)}</tbody>
     <tfoot><tr><td/><td colSpan={2}>{rows.length<10&&<button type="button" className="textbtn small" onClick={()=>R([...rows,blank()])}>+ Add a row</button>}</td><th>Total</th><th className="num">{inr(total)}</th><td/></tr></tfoot></table></div>
    {d&&!d.items.length&&<Note kind="warn">No field supervisor is linked to you yet. Ask Accounts to add your supervisors.</Note>}<ErrorText e={err||e}/></div>
   <aside>{f.supervisor&&last&&<LastAdvance p={last.previous}/>}
    <div className="af-photo"><h3>Photo of the form</h3>{photo?<><Photo src={`/api/advance-requests/received/${photo.id}/picture`} alt="Form sent by the supervisor"/><button type="button" className="textbtn small" onClick={()=>Ph(null)}>Not this photo</button></>
     :<>{sent?.items.length>0&&<><p className="small muted">Photos sent by this supervisor. Choose the form.</p><div className="af-sent">{sent.items.slice(0,8).map((b:any)=><button type="button" key={b.id} onClick={()=>choose(b)} aria-label={`Use photo ${b.id}`}>{/\.pdf$/i.test(b.file_name)?<span>PDF</span>:<img src={`/api/supervisor-expenses/bills/${b.id}/file`} alt="" loading="lazy"/>}{b.form&&<em>Form</em>}</button>)}</div></>}
      <input type="file" aria-label="Photo of the form" accept="image/jpeg,image/png,image/webp,application/pdf" onChange={x=>Fi(x.target.files?.[0]||null)}/><p className="small muted">Optional. It stays with the request.</p></>}</div></aside></div>
   <footer><button type="button" className="soft" onClick={close}>Cancel</button><button className="primary" disabled={busy||bad||!total}>{busy?'Sending…':total?`Send ${inr(total)} for checking`:'Send for checking'}</button></footer>
  </form></Modal>;
}

function Request({id,user,close,changed}:any){
 const [a,err,load]=useLoad<any>('advance-requests/'+id,[id]);
 const review=useReview('advance',id,a?.version),rv=review.d;
 const [amount,A]=useState<string|null>(null),[diff,D]=useState(false),[pay,P]=useState<any>({date:dateStr(),mode:'Bank transfer',paid_from:localStorage.getItem('fl-paid-from')||'YES BANK'});
 if(!a)return <Modal title="Advance request" onClose={close}><p className="pad">{err||'Loading…'}</p></Modal>;
 const done=async()=>{A(null);D(false);await load();await changed()};
 const act=(action:string,more:any={})=>async()=>{await api(`advance-requests/${id}/action`,{action,version:a.version,...more});await done()};
 const unsaved=amount!==null&&amount!==a.amount,approved=a.status==='Approved';
 const reject=async(why:string)=>act('reject',{note:why})();
 return <><Modal wide title={`Advance for ${a.name}`} sub={`${a.code}${a.ulb?' · '+a.ulb:''}${a.pc_name?' · Coordinator '+a.pc_name:''}`} onClose={()=>diff?D(false):close()}><div className="pad">
  <Steps rv={review} state={a.status} paid={a.paid_on&&{at:a.paid_on,by:a.paid_name}}/>
  {a.late>0&&<Note kind="warn">{late(a.late)}. An advance should be checked, approved and paid on its own date.</Note>}
  <div className="fs-sum"><div><span>Amount</span><b>{inr(a.amount)}</b>{a.asked!==a.amount&&<small>Asked for {inr(a.asked)}</small>}</div>
   <div><span>Date of advance</span><b>{ddmmyyyy(a.needed_on)}</b><small>{a.kind==='Advance'?'For expenses':'For daily QR payments'}</small></div>
   <div><span>Earlier advances not settled</span><b className={Number(a.still_owed)>0?'fs-red':''}>{inr(a.still_owed)}</b>{a.owed.slice(0,3).map((x:any,i:number)=><small key={i}>{inr(x.outstanding)} from {ddmmyyyy(x.date)}{x.overdue?', overdue':''}</small>)}</div>
   <div><span>Asked by</span><b style={{fontSize:'1rem'}}>{a.author_name}</b><small>{stamp(a.created)}</small></div></div>
  {a.rows.length?<div className="pad0 af mt"><div className="af-main"><p className="af-line"><b>{a.location}</b>, {ddmmyyyy(a.period_from)} to {ddmmyyyy(a.period_to)}</p>
    <div className="af-scroll"><table className="af-rows read" aria-label="Items of the form"><thead><tr><th>Sr.</th><th>Item or service</th><th>Particulars / purpose</th><th>Quantity</th><th>Approx. value</th></tr></thead>
     <tbody>{a.rows.map((r:any,i:number)=><tr key={i}><td>{i+1}</td><td>{r.item}</td><td>{r.purpose}</td><td>{r.quantity}</td><td className="num">{r.value?inr(r.value):''}</td></tr>)}</tbody>
     <tfoot><tr><td/><td/><td/><th>Total</th><th className="num">{inr(a.asked)}</th></tr></tfoot></table></div></div>
    <aside><LastAdvance p={a.previous}/>{a.form_digest&&<div className="af-photo"><h3>Photo of the form</h3><Photo src={`/api/advance-requests/${id}/picture`} alt="Signed form"/></div>}</aside></div>
   :<p className="mt"><b>For:</b> {a.purpose}</p>}
  {a.approve_note&&<Note><b>Note from the final approval:</b> {a.approve_note}</Note>}
  {a.status_note&&<Note kind="warn">Rejected: {a.status_note}</Note>}
  {rv?.can.correct&&(rv.turn||user?.role==='Verifier')&&<div className="row gap wrap mt"><L label="Change the amount (₹)"><input inputMode="decimal" value={amount??a.amount} onChange={x=>A(x.target.value)}/></L>
   {unsaved&&<div style={{alignSelf:'end'}}><button type="button" className="soft" disabled={!isMoney(amount)} onClick={()=>D(true)}>Save amount</button></div>}</div>}
  {approved&&isPayer(user)&&<div className="paybar" id="advance-pay"><div className="paybar-sum"><b>Record the payment</b><small>Approved by {a.approved_name}</small>{a.bank&&<small>{a.bank.name}, {a.bank.bank} {a.bank.account_no}, {a.bank.ifsc}</small>}</div>
   <L label="How paid"><select value={pay.mode} onChange={x=>P({...pay,mode:x.target.value})}>{PAY_MODES.map(m=><option key={m}>{m}</option>)}</select></L>
   <L label="Paid on"><input type="date" max={dateStr()} value={pay.date} onChange={x=>P({...pay,date:x.target.value})}/></L>
   <L label="Paid from"><input value={pay.paid_from} onChange={x=>P({...pay,paid_from:x.target.value})}/></L>
   <div style={{alignSelf:'end'}}><Busy label={`Mark ${inr(a.amount)} paid`} run={act('pay',pay)}/></div></div>}
  {a.status==='Paid'&&<Note>Paid {ddmmyyyy(a.paid_on)} by {a.paid_mode}. It is now on “Field supervisor advances” until it is taken off a sheet or returned.</Note>}
  {a.status!=='Rejected'&&<ReviewPanel rv={review} user={user} changed={done}/>}
  <details className="mt"><summary className="muted small">History</summary><DataTable search={false} rows={a.history} cols={[{key:'time',label:'Time',render:(r:any)=>stamp(r.time)},{key:'name',label:'By'},{key:'event',label:'What'},{key:'detail',label:'Details'}]}/></details>
  <ActionBar rv={review} user={user} state={a.status} changed={done} unsaved={unsaved} unsavedText="Save the new amount first."
   approve={user.role==='Signatory'?{label:`Approve ${inr(a.amount)}`,run:act('approve')}:null}
   pay={approved&&isPayer(user)&&user.duties?.pay?{amount:inr(a.amount),label:'Go to payment',run:()=>document.getElementById('advance-pay')?.scrollIntoView({behavior:'smooth',block:'center'})}:null}
   menu={[['Accounts','Verifier','Signatory','Auditor','PCS'].includes(user.role)&&{label:'Print the form',help:'The office form, filled in.',run:()=>window.open(`/api/advance-requests/${id}/form`,'_blank','noopener')},a.status==='Submitted'&&FIN.includes(user.role)&&{label:'Reject this advance',help:'No money is given.',danger:true,ask:'Reject this advance? Type the reason.',run:reject},
    approved&&user.role==='Signatory'&&{label:'Cancel this advance',help:'No money is given.',danger:true,ask:'Cancel this approved advance? Type the reason.',run:reject}]}/>
 </div></Modal>
 {diff&&<Difference who={a.name} asked={a.amount} gives={amount} button="Save amount" close={()=>D(false)} save={(why:string)=>act('change',{amount,note:why})()}
  reasons={Number(amount)<Number(a.amount)?['Earlier advance not settled','Fewer days of work','Value is higher than usual']:['More days of work','Travel cost is higher']}/>}</>;
}

export function AdvanceRequests({user,openId,clearOpenId}:any){
 const [all,setAll]=useState(user?.role==='PCS'),[d,err,load]=useLoad<any>('advance-requests'+(all?'?all=1':''),[all]);
 const [ask,Ask_]=useState<any>(null),[id,Id]=useState<number|null>(null),[more,More]=useState(false);
 useEffect(()=>{if(openId){Id(openId);clearOpenId()}},[openId]);
 const fin=FIN.includes(user?.role),[got,,again]=useLoad<any>(fin?'advance-requests/received':null,[]);
 const fresh=async()=>{await load();if(fin)await again()};
 const may=['Accounts','Verifier','Signatory','PCS'].includes(user?.role);
 return <Section title="Advance requests" sub="The office advance form. First check, second check, final approval and payment, all on the same day." actions={may&&<button className="primary" onClick={()=>Ask_({})}><Plus size={15}/>New advance form</button>}>
  {got?.items.length>0&&<Note kind="warn"><b>{got.items.length===1?'1 form photo is':got.items.length+' form photos are'} waiting. Open it, check it with the photo and send it.</b> {got.items.slice(0,more?300:6).map((b:any)=><button key={b.id} className="textbtn" onClick={()=>Ask_({from:b})}>{b.name}, {ddmmyyyy(b.uploaded_at.slice(0,10))}</button>)}{!more&&got.items.length>6&&<button className="textbtn" onClick={()=>More(true)}>Show all {got.items.length}</button>}</Note>}
  <label className="small"><input type="checkbox" checked={all} onChange={x=>setAll(x.target.checked)}/> Show older paid and rejected too</label>
  <ErrorText e={err}/>
  <DataTable rows={d?.items||[]} onRow={(r:any)=>Id(r.id)} empty="No advance is waiting." cols={[
   {key:'name',label:'Supervisor',render:(r:any)=><><b>{r.name}</b><small>{r.code}{r.pc_name?' · PC '+r.pc_name:''}</small></>},{key:'purpose',label:'For',render:(r:any)=><>{r.purpose}{r.period_from&&<small>{r.location}, {ddmmyyyy(r.period_from)} to {ddmmyyyy(r.period_to)}</small>}</>},
   {key:'needed_on',label:'Date',render:(r:any)=><>{r.needed_on===dateStr()?'Today':ddmmyyyy(r.needed_on)}{r.late>0&&<small className="fs-red">{late(r.late)}</small>}</>},{key:'amount',label:'Amount',money:true},
   {key:'status',label:'Now',render:(r:any)=><span className={'pill '+tone(r)}>{now(r)}</span>},{key:'go',label:'',render:()=><span className="linklike">Open <ChevronRight size={13}/></span>}]}/>
  {ask&&<Ask user={user} from={ask.from} close={()=>Ask_(null)} saved={async(n:number)=>{Ask_(null);await fresh();Id(n)}}/>}
  {id&&<Request key={id} id={id} user={user} close={()=>Id(null)} changed={fresh}/>}
 </Section>;
}
