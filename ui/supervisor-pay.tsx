import {AccountLink} from './account-link';
import {expensePeriod} from './periods';
import React,{useState} from 'react';
import {Plus,Download,Send,CheckCircle2,Undo2,XCircle,ChevronLeft,ChevronRight} from 'lucide-react';
import {api,sum,isPayer,Modal} from './lib';
import {DataTable,useLoad,Section,Note,ErrorText,Busy,Reload,L,inr,stamp,ddmmyyyy} from './workbench';
import {BankForm,bankLabel} from './bank';
import {PAY_MODES} from './supervisor-settlement';

/* Approval and payment of field supervisor expense sheets: the same steps as wages
   (choose bank account → send for checking → project manager approves → bank payment sheet → mark paid). */

const today=()=>{const d=new Date();return [d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-')};
export const STATE_TONE:any={'Draft':'grey','Waiting for approval':'amber','Unpaid':'blue','Part paid':'amber','Paid':'good','Rejected':'red'};
export const STATE_LABEL:any={'Draft':'Draft','Waiting for approval':'Waiting for approval','Unpaid':'Approved · not paid','Part paid':'Part paid','Paid':'Paid','Rejected':'Rejected'};
export const StatePill=({state}:any)=><span className={'pill '+(STATE_TONE[state]||'grey')}>{STATE_LABEL[state]||state}</span>;
const usePaidFrom=()=>{const [v,V]=useState(()=>localStorage.getItem('fl-paid-from')||'YES BANK');return [v,(x:string)=>{V(x);localStorage.setItem('fl-paid-from',x)}] as const};
async function cancelPayment(id:number,who:string,amount:any){const reason=window.prompt(`Cancel the payment of ${inr(amount)} to ${who}? It will show as unpaid again. Enter the reason (for example: returned by bank, wrong account).`);if(reason===null)return false;await api('supervisor-payments/'+id+'/reverse',{reason});return true}

export const usable=(b:any)=>!!b&&!b.archived&&!!b.account_no&&!!b.ifsc;

/** On a supervisor expense sheet: bank account and payments. */
export function PayPanel({s,id,user,canWrite,changed,compare}:any){
 const p=s.pay;
 const canPay=canWrite&&isPayer(user);
 const [saved,,reloadSaved]=useLoad<any>(canPay?'bank-details':null,[canPay]);
 const [adding,A]=useState(false),[msg,M]=useState(''),[err,E]=useState('');
 const [paidOn,PO]=useState(today()),[paidFrom,PF]=usePaidFrom(),[typed,Am]=useState<string|null>(null);
 const amount=typed??String(p.balance??'');
 const [mode,Mo]=useState('Bank transfer'),[paidTo,PT]=useState('');
 const bankMode=mode==='Bank transfer';
 const setBank=async(bid:any)=>{E('');try{await api(`supervisor-expenses/${id}/bank`,{beneficiary:bid?Number(bid):null});changed()}catch(x:any){E(x.message)}};
 const name=(s.name||'').trim().toLowerCase();
 const pool=(saved?.items||[]).filter((b:any)=>!b.archived||b.id===p.bank?.id);
 const isMatch=(b:any)=>p.used_before.includes(b.id)||[b.employee_name,b.name].some((x:any)=>(x||'').trim().toLowerCase()===name);
 const own=pool.filter(isMatch),others=pool.filter((b:any)=>!isMatch(b));
 const stranger=p.bank&&saved&&!pool.some((b:any)=>b.id===p.bank.id&&isMatch(b));
 const approved=p.status==='Approved';
 const fullyPaid=p.state==='Paid';
 // Approved with nothing to pay: the advance covered the sheet, or more (a minus sheet: the supervisor owes the rest).
 const settled=approved&&!Number(p.approved_amount)&&!Number(p.paid);
 const owes=settled?Number(s.settlement?.excess||0):0;
 const bankLocked=p.status==='Rejected'||fullyPaid||!canPay;
 const pay=async()=>{
  const amt=amount.trim();
  const to=bankMode?p.bank?.name:(paidTo.trim()||s.name);
  if(!window.confirm((bankMode&&stranger?`Note: this account is in the name of ${p.bank.name}, not ${s.name}. `:'')+`Confirm you checked the signed final expense sheet. Record ${inr(amt)} paid to ${to} by ${mode} on ${ddmmyyyy(paidOn)}${paidFrom?' from '+paidFrom:''}?${Number(amt)<Number(p.balance)?` ${inr(Number(p.balance)-Number(amt))} will still be due.`:''}`))return;
  await api('supervisor-payments',{signed_sheet:true,paid_on:paidOn,paid_from:paidFrom,mode,paid_to:bankMode?'':paidTo,items:[{sheet:id,amount:amt}]});Am(null);PT('');M('Payment recorded.');changed()};
 return <div className="panel pad fs-paypanel">
  <div className="row gap" style={{justifyContent:'space-between',alignItems:'center',flexWrap:'wrap'}}><h3 style={{margin:0}}>{p.status==='Draft'?'Bank account to pay':'Payment'}</h3>{settled?<span className={'pill '+(owes>0?'red':'good')}>{owes>0?`Nothing to pay · supervisor owes ${inr(String(owes))}`:'Nothing to pay'}</span>:<StatePill state={p.state}/>}</div>
  {p.status==='Draft'&&<>
   {p.compared&&!p.open_upload&&<div className="fs-next"><div><b>✓ Compared with the supervisor's sheet.</b> Final sheet saved {stamp(p.compared.settled_at)}{p.compared.total?': '+inr(p.compared.total):''}.</div></div>}
   {p.blockers.length>0?<Note kind="warn"><b>Before sending for checking:</b> {p.blockers.join(' ')} {p.open_upload&&compare&&<button className="textbtn" onClick={()=>compare(p.open_upload)}>Open the comparison</button>}</Note>
    :null}
  </>}
  {approved&&<>
   <div className="fs-sum" style={{marginTop:6}}>
    <div><span>Approved</span><b>{inr(p.approved_amount)}</b><small>by {p.approved_by} on {ddmmyyyy(String(p.approved_at||'').slice(0,10))}{p.approve_note?' · '+p.approve_note:''}</small></div>
    <div><span>Paid</span><b>{Number(p.paid)>0?inr(p.paid):'—'}</b><small>{p.payments.filter((x:any)=>!x.reversed).length} payment(s)</small></div>
    {owes>0?<div><span>Still to pay</span><b style={{color:'#b42318'}}>− {inr(String(owes))}</b><small>The supervisor owes this. It stays on Advances until a later sheet takes it off or it is returned.</small></div>
     :<div className={fullyPaid?'':'fs-pay'}><span>Still to pay</span><b>{inr(p.balance)}</b>{settled&&<small>The advance covered this sheet.</small>}</div>}
    <div hidden={!canPay&&!p.bank}><span>Pay to</span><b style={{fontSize:'1rem'}}>{p.bank?.name||(fullyPaid?s.name:'Not chosen')}</b><small>{p.bank?`····${String(p.bank.account_no).slice(-4)} · ${p.bank.bank||p.bank.ifsc}`:fullyPaid?[...new Set((p.payments||[]).filter((x:any)=>!x.reversed&&x.mode).map((x:any)=>x.mode))].join(', '):'Choose the bank account below'}</small></div>
   </div>
  </>}
  {canPay&&p.status!=='Rejected'&&!(fullyPaid&&!p.bank)&&<div className="fs-bankrow">
   <L label="Pay to bank account">{bankLocked?<span className="fs-bankfixed">{p.bank?bankLabel(p.bank):'Not chosen'}</span>
    :<select value={p.bank?.id||''} data-nobank={usable(p.bank)?undefined:''} onChange={e=>setBank(e.target.value)} aria-label="Bank account for this supervisor"><option value="">Choose a saved bank account…</option>{own.length>0&&<optgroup label={'Accounts of '+s.name}>{own.map((b:any)=><option key={b.id} value={b.id}>{bankLabel(b)}</option>)}</optgroup>}{others.length>0&&<optgroup label="Accounts of other people">{others.map((b:any)=><option key={b.id} value={b.id}>{bankLabel(b)}</option>)}</optgroup>}</select>}</L>
   {!bankLocked&&p.last_bank&&<button className="primary small" onClick={()=>setBank(p.last_bank.id)}>Use last account: {p.last_bank.name} ····{String(p.last_bank.account_no).slice(-4)}</button>}
   {!bankLocked&&<button className="soft small" onClick={()=>A(!adding)}><Plus size={13}/>New bank details</button>}
   {canPay&&approved&&!fullyPaid&&p.bank&&<a className="soft small" href={`/api/supervisor-expenses/${id}/bank-sheet?paid_from=${encodeURIComponent(paidFrom)}`}><Download size={14}/>Bank payment sheet</a>}
  </div>}
  {adding&&<BankForm person="supervisor" initial={{employee_name:s.name,name:s.name,ulb:s.ulb,pc_name:s.pc_name,phone:s.phone,source:'Field supervisor'}} cancel={()=>A(false)}
   onSaved={async(bid:number)=>{A(false);await reloadSaved();await setBank(bid)}}/>}
  {canPay&&!p.bank&&!fullyPaid&&p.status!=='Rejected'&&<p className="muted small">{saved&&!own.length?`No bank account is saved for ${s.name} yet. Press “New bank details” to add it.`:p.status==='Draft'?'Choose the account before you send the sheet for checking.':'No bank account was chosen. Choose it here, or see the reason in History.'}</p>}
  {canPay&&p.bank&&!usable(p.bank)&&!fullyPaid&&<Note kind="warn">This account was removed or is incomplete. Choose another one.</Note>}
  {canPay&&p.status==='Draft'&&usable(p.bank)&&<p className="muted small">The checkers see this account. Change it here if the money goes to another one.</p>}
  {canPay&&stranger&&!fullyPaid&&<Note kind="warn"><b>This account is in the name of {p.bank.name}, not {s.name}.</b> Check it before you pay.</Note>}
  {approved&&!fullyPaid&&canPay&&<div className="paybar">
   <div className="paybar-sum"><b>Record a payment</b><small>Choose how it was paid. For a part payment, type the amount paid; the rest stays due.</small></div>
   <L label="How paid"><select value={mode} onChange={e=>Mo(e.target.value)}>{PAY_MODES.map(m=><option key={m}>{m}</option>)}</select></L>
   <L label="Paid on"><input type="date" value={paidOn} max={today()} onChange={e=>PO(e.target.value)}/></L>
   <L label="Paid from"><input value={paidFrom} onChange={e=>PF(e.target.value)} placeholder={mode==='Cash'?'Office cash':'YES BANK / GPay'}/></L>
   {!bankMode&&<L label={mode==='UPI'?'Paid to (UPI ID or phone)':mode==='Cash'?'Received by':'Cheque in the name of'}><input value={paidTo} onChange={e=>PT(e.target.value)} placeholder={s.name}/></L>}
   <L label={`Amount paid (to pay ${inr(p.balance)})`}><input value={amount} onChange={e=>Am(e.target.value)} inputMode="decimal"/></L>
   <div style={{alignSelf:'end'}}><Busy label={`Mark ${/^\d+(\.\d{1,2})?$/.test(amount.trim())?inr(amount.trim())+' ':''}paid`} disabled={(bankMode&&!p.bank)||!(Number(amount)>0)} run={pay}/>{bankMode&&!p.bank&&<span className="muted small block">Choose the bank account above first, or pick UPI, Cash or Cheque.</span>}</div>
  </div>}
  {s.bills_awaited>0&&<Note kind="warn">{s.bills_awaited} line{s.bills_awaited===1?' is':'s are'} waiting for a bill. Paying is allowed; file the bill when it comes (Bill photos, or “Bill received” on the line). To keep the money back until then, use “Hold an amount” in Settlement.</Note>}
  {p.payments.length>0&&<div className="dt-wrap"><table className="dt"><thead><tr><th>Paid on</th><th>How paid</th><th>Paid to</th><th>Paid from</th><th className="num">Amount</th><th>Recorded by</th><th></th></tr></thead><tbody>
   {p.payments.map((x:any)=><tr key={x.id} className={x.reversed?'muted':''}><td>{ddmmyyyy(x.paid_on)}</td><td>{x.mode||'Bank transfer'}</td><td>{x.holder}{x.account_no?<small>····{String(x.account_no).slice(-4)} · {x.bank||x.ifsc}</small>:x.paid_to&&x.paid_to!==x.holder?<small>{x.paid_to}</small>:null}</td><td>{x.paid_from||'—'}</td><td className="num">{x.reversed?<s>{inr(x.amount)}</s>:inr(x.amount)}</td>
    <td>{x.author_name}<small>{stamp(x.created)}{x.source==='Sheet upload'?' · from uploaded sheet':''}</small></td>
    <td>{x.reversed?<span className="pill grey" title={x.reverse_reason}>Cancelled: {x.reverse_reason}</span>:canPay&&<button className="textbtn small" onClick={async()=>{try{if(await cancelPayment(x.id,s.name,x.amount)){M('Payment cancelled.');changed()}}catch(e:any){E(e.message)}}}><Undo2 size={12}/>Cancel payment</button>}</td></tr>)}
  </tbody></table></div>}
  <ErrorText e={err}/>{msg&&<Note>{msg}</Note>}
 </div>;
}

/** Who still has to be paid: tick the ones you paid and press one button. The payment details are asked after that. */
function ToPay({waiting,open,done}:any){
 const [data,err,load]=useLoad<any>('supervisor-payments/due',[]);
 const [sel,Sel]=useState<number[]>([]),[dates,Dates]=useState<string[]|null>(null),[every,Ev]=useState(false),[asking,Ask]=useState(false);
 const items:any[]=data?.items||[];
 // The present expense dates, or the latest dates with something to pay when the present ones have nothing yet.
 const inside=(x:any,[a,b]:string[])=>(!a||x.period_end>=a)&&(!b||x.period_start<=b);
 const now=expensePeriod(today());
 const span=dates||(!items.length||items.some(x=>inside(x,now))?now:expensePeriod(items.map(x=>x.period_end).sort().pop()));
 const recent=items.filter(x=>inside(x,span)),shown=every?items:recent,chosen=shown.filter(x=>sel.includes(x.id));
 const total=(l:any[])=>inr(sum(l.map(x=>String(x.balance))));
 const show=(d:string[])=>{Dates(d);Ev(false);Sel([])};
 const step=(n:number)=>{const d=new Date(span[n<0?0:1]+'T00:00:00Z');d.setUTCDate(d.getUTCDate()+n);show(expensePeriod(d.toISOString().slice(0,10)))};
 const hidden=items.filter(x=>!shown.includes(x)),valid=!!span[0]&&!!span[1]&&span[0]<=span[1];
 const excel=async()=>{
  const r=await fetch(`/api/supervisor-payments/chosen-sheet?sheets=${chosen.map(x=>x.id).join(',')}&paid_from=${encodeURIComponent(localStorage.getItem('fl-paid-from')||'YES BANK')}`);
  if(!r.ok)throw Error((await r.json().catch(()=>({}))).detail||'Could not prepare the Excel.');
  const a=document.createElement('a');a.href=URL.createObjectURL(await r.blob());a.download=`Supervisor-bank-payments-${ddmmyyyy(today()).replace(/\//g,'-')}.xlsx`;a.click();URL.revokeObjectURL(a.href)};
 return <Section title="Supervisors to pay" sub="Pay them from your bank, tick their names and press “Mark paid”. No money is sent from here." actions={<Reload load={load}/>}>
  <ErrorText e={err}/>
  {!data&&!err&&<p className="muted">Loading…</p>}
  {data&&!items.length&&<p>Nobody is waiting for payment.{waiting>0&&` ${waiting} sheet${waiting===1?' is':'s are'} still being checked.`}</p>}
  {items.length>0&&<>
   <div className="filterbar">
    <div className="stepper" role="group" aria-label="Expense dates">
     <button className="iconbtn" aria-label="Previous dates" title="Previous dates" disabled={!valid} onClick={()=>step(-1)}><ChevronLeft size={16}/></button>
     <L label="Period from"><input type="date" value={span[0]} onChange={e=>show([e.target.value,span[1]])}/></L>
     <L label="Period to"><input type="date" value={span[1]} onChange={e=>show([span[0],e.target.value])}/></L>
     <button className="iconbtn" aria-label="Next dates" title="Next dates" disabled={!valid} onClick={()=>step(1)}><ChevronRight size={16}/></button></div>
    <button className={'soft small'+(every?' selected':'')} aria-pressed={every} onClick={()=>{Dates(span);Ev(true);Sel([])}}>All dates</button>
    <div className="row gap" style={{alignItems:'center',flexWrap:'wrap',marginLeft:'auto'}}><span role="status"><b>{chosen.length?`${chosen.length} ticked, ${total(chosen)}`:`${total(shown)} to pay`}</b></span>
     <Busy cls="soft" label="Excel for the bank" disabled={!chosen.length} run={excel}/>
     <button className="primary" disabled={!chosen.length} onClick={()=>Ask(true)}>Mark paid</button></div></div>
   {hidden.length>0&&<p className="muted small">{shown.length?'':'Nothing to pay in these dates. '}{hidden.length} more unpaid sheet{hidden.length===1?'':'s'}, {total(hidden)}, in other dates. Press “All dates” to see {hidden.length===1?'it':'them'}.</p>}
   {shown.length>0&&<div className="dt-wrap dt-cards"><table className="dt"><thead><tr><th style={{width:34}}><input type="checkbox" aria-label="Tick all" checked={chosen.length===shown.length} onChange={e=>Sel(e.target.checked?shown.map(x=>x.id):[])}/></th><th>Supervisor</th><th>Expenses of</th><th>Bank account</th><th className="num">To pay</th></tr></thead><tbody>
    {shown.map(x=><tr key={x.id} className={sel.includes(x.id)?'selected':''}>
     <td data-label="I paid this"><input type="checkbox" aria-label={`Paid ${x.name}, ${inr(x.balance)}`} checked={sel.includes(x.id)} onChange={e=>Sel(e.target.checked?[...sel,x.id]:sel.filter(i=>i!==x.id))}/></td>
     <td data-label="Supervisor">{open?<button className="textbtn" onClick={()=>open(x.id)}><b>{x.name}</b></button>:<b>{x.name}</b>}<small className="block muted">{x.ulb||x.supervisor_code}</small></td>
     <td data-label="Expenses of"><span className="nowrap">{ddmmyyyy(x.period_start)} – {ddmmyyyy(x.period_end)}</span></td>
     <td data-label="Bank account">{x.ready?<>{x.holder}<small className="block muted">····{x.last4}{x.bank?' · '+x.bank:''}</small></>:<span className="fs-red">No account. {open?<button className="textbtn" onClick={()=>open(x.id)}>Add it</button>:'Open the sheet to add it.'}</span>}</td>
     <td data-label="To pay" className="num"><b>{inr(x.balance)}</b>{Number(x.paid)>0&&<small className="block muted">{inr(x.paid)} paid before</small>}</td></tr>)}
   </tbody></table></div>}</>}
  {asking&&<PaidDialog items={chosen} close={()=>Ask(false)} done={(x:string)=>{Ask(false);Sel([]);Dates(span);load();done(x)}}/>}
 </Section>;
}

/** Asked once, after the supervisors are ticked: when, how and from which bank they were paid. */
function PaidDialog({items,close,done}:any){
 const [paidOn,PO]=useState(today()),[paidFrom,PF]=usePaidFrom(),[mode,Mo]=useState('Bank transfer');
 const bank=mode==='Bank transfer',missing=bank?items.filter((x:any)=>!x.ready):[],all=inr(sum(items.map((x:any)=>String(x.balance))));
 return <Modal title={`Mark ${all} as paid`} sub="Only after you have paid them and checked the signed final sheets." onClose={close}><div className="pad">
  <div className="dt-wrap"><table className="dt"><tbody>{items.map((x:any)=><tr key={x.id}><td><b>{x.name}</b><small className="block muted">{bank?(x.ready?`${x.holder} ····${x.last4}`:'No bank account'):`${ddmmyyyy(x.period_start)} – ${ddmmyyyy(x.period_end)}`}</small></td><td className="num"><b>{inr(x.balance)}</b></td></tr>)}</tbody></table></div>
  <div className="fields" style={{margin:'14px 0'}}>
   <L label="Paid on"><input type="date" value={paidOn} max={today()} onChange={e=>PO(e.target.value)}/></L>
   <L label="How paid"><select value={mode} onChange={e=>Mo(e.target.value)}>{PAY_MODES.map(m=><option key={m}>{m}</option>)}</select></L>
   <L label="Paid from"><input value={paidFrom} onChange={e=>PF(e.target.value)} placeholder="YES BANK / GPay"/></L></div>
  {missing.length>0&&<Note kind="warn">{missing.map((x:any)=>x.name).join(', ')}: no bank account. Untick, add the account first, or choose another way under “How paid”.</Note>}
  <div className="row gap" style={{justifyContent:'flex-end'}}><button className="soft" onClick={close}>Cancel</button>
   <Busy label={`Yes, ${all} is paid`} disabled={!paidOn||missing.length>0} run={async()=>{
    const r=await api('supervisor-payments',{signed_sheet:true,paid_on:paidOn,paid_from:paidFrom,mode,items:items.map((x:any)=>({sheet:x.id,amount:x.balance}))});
    done(`Marked ${r.count} sheet${r.count===1?'':'s'} paid, ${inr(r.total)}.`)}}/></div>
 </div></Modal>;
}

/** Expenses → Pay supervisors: who is to be paid, and the paid list. */
export function PaySupervisors({user,open}:any){
 const [counts,,loadCounts]=useLoad<any>('supervisor-payments/counts',[]);
 const [f,F]=useState<any>({start:'',end:'',pc:'',search:'',mode:'',reversed:''});
 const q=Object.entries(f).filter(([,v])=>v).map(([k,v])=>`${k}=${encodeURIComponent(String(v))}`).join('&');
 const [data,err,load]=useLoad<any>('supervisor-payments?'+q,[q]);
 const [msg,M]=useState('');
 const refresh=()=>{load();loadCounts()};
 const set=(k:string)=>(e:any)=>F({...f,[k]:e.target.type==='checkbox'?(e.target.checked?'1':''):e.target.value});
 const c=(k:string)=>counts?.[k]||{count:0,amount:'0'};
 return <div className="wb-grid">
  <ToPay waiting={c('Waiting for approval').count} open={open} done={(x:string)=>{M(x);refresh()}}/>
  {msg&&<Note>{msg}</Note>}
  <Section title="Paid supervisor expenses"
   actions={<><a className="soft small" href={'/api/supervisor-payments/xlsx?'+q}><Download size={14}/>Excel of these payments</a><Reload load={refresh}/></>}>
   <div className="filterbar">
    <L label="Paid between"><input type="date" value={f.start} onChange={set('start')}/></L>
    <L label="and"><input type="date" value={f.end} onChange={set('end')}/></L>
    <L label="Project Coordinator (PC)"><input list="fs-pay-pcs" value={f.pc} onChange={set('pc')} placeholder="All PCs — type a name"/></L>
    <L label="Search"><input value={f.search} onChange={set('search')} placeholder="Supervisor, account holder or ULB"/></L>
    <L label="How paid"><select value={f.mode} onChange={set('mode')}><option value="">All</option>{PAY_MODES.map(m=><option key={m}>{m}</option>)}</select></L>
    <label className="tick"><input type="checkbox" checked={!!f.reversed} onChange={set('reversed')}/>Show cancelled</label>
   </div>
   <datalist id="fs-pay-pcs">{[...new Set((data?.items||[]).map((x:any)=>x.pc_name).filter(Boolean))].map((x:any)=><option key={x} value={x}/>)}</datalist>
   {data?.count>0&&<p className="listsum">{data.count} payment{data.count===1?'':'s'}, total <b>{inr(data.total)}</b></p>}
   <ErrorText e={err}/>
   <DataTable rows={data?.items||[]} onRow={open?(r:any)=>open(r.sheet):undefined} empty="No supervisor paid yet." cols={[
    {key:'paid_on',label:'Paid on',render:(r:any)=><>{ddmmyyyy(r.paid_on)}<small className="block muted">{r.mode||'Bank transfer'}{r.paid_from?', '+r.paid_from:''}</small></>},
    {key:'supervisor_name',label:'Supervisor',render:(r:any)=><><AccountLink id={r.supervisor} name={r.supervisor_name}/><small>{r.ulb||r.supervisor_code}</small></>},
    {key:'holder',label:'Paid to',render:(r:any)=><>{r.holder}{r.account_no&&<small className="block muted">····{String(r.account_no).slice(-4)} · {r.bank||r.ifsc}</small>}</>},
    {key:'amount',label:'Amount',money:true},
    {key:'period_start',label:'For',render:(r:any)=><><span className="nowrap">{ddmmyyyy(r.period_start)} – {ddmmyyyy(r.period_end)}</span>{r.pc_name&&<small className="block muted">PC {r.pc_name}</small>}</>},
    {key:'author_name',label:'Recorded by',render:(r:any)=><>{r.author_name}<small className="block muted">{stamp(r.created)}{r.source==='Sheet upload'?' · uploaded':''}</small></>},
    {key:'sheet',label:'Expense sheet',render:(r:any)=><span className="row gap" style={{flexWrap:'nowrap'}}>{open&&<button className="soft small" onClick={e=>{e.stopPropagation();open(r.sheet)}}>Open sheet</button>}<a className="soft small" href={`/api/supervisor-expenses/${r.sheet}/xlsx`} onClick={e=>e.stopPropagation()} aria-label={`Expense sheet of ${r.supervisor_name} in Excel`}><Download size={13}/>Excel</a></span>},
    {key:'reversed',label:'',render:(r:any)=>r.reversed?<span className="pill grey" title={r.reverse_reason}>Cancelled: {r.reverse_reason}</span>:<button className="textbtn small" onClick={async(e)=>{e.stopPropagation();try{if(await cancelPayment(r.id,r.supervisor_name,r.amount)){M(`Payment to ${r.supervisor_name} cancelled.`);refresh()}}catch(x:any){M(x.message)}}}><Undo2 size={12}/>Cancel</button>}]}/>
  </Section></div>;
}
