import {wageWeek} from './periods';
import React,{useEffect,useState} from 'react';
import {Plus,Download,Pencil,Trash2,RotateCcw,CheckCircle2,Upload,Undo2} from 'lucide-react';
import {api,sum,isPayer} from './lib';
import {InDates} from './supervisor-pay';
import {DataTable,useLoad,Section,Note,ErrorText,Busy,Reload,L,inr,stamp,ddmmyyyy} from './workbench';
const today=()=>{const d=new Date();return [d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-')};
const sumAmt=(xs:any[])=>xs.reduce((a,x)=>a+Number(x.amount||0),0);
export function PaidChip({x,undo}:any){return <span className="paidchip"><span className="pill good"><CheckCircle2 size={12}/> Paid</span> <small>{ddmmyyyy(x.paid_on)}{x.paid_from?' · '+x.paid_from:''}</small>{undo&&<button className="textbtn small" onClick={undo} title="Cancel this payment"><Undo2 size={12}/>Cancel</button>}</span>}
async function undoPayment(id:number,who:string){const reason=window.prompt(`Cancel the payment to ${who}? They will show as unpaid again. Enter the reason (for example: returned by bank, wrong account).`);if(reason===null)return false;await api('wage-payments/'+id+'/reverse',{reason});return true}

const RELATIONS=['Self','Family','Friend','Contractor','Other'];
const SOURCES=['Scanify','FE','Field supervisor'];
const ref=(id:number)=>'BD-'+String(id).padStart(5,'0');
function usePayOptions(defaultRemark:string){
 const [paid,P]=useState(()=>localStorage.getItem('fl-paid-from')||'YES BANK');
 const [remark,R]=useState(defaultRemark);
 const query=`paid_from=${encodeURIComponent(paid)}&remark=${encodeURIComponent(remark)}`;
 const fields=<><L label="Paid from (Bank / GPay)"><input value={paid} onChange={e=>{P(e.target.value);localStorage.setItem('fl-paid-from',e.target.value)}}/></L>
  <L label="Remark on the sheet (optional)"><input value={remark} onChange={e=>R(e.target.value)} placeholder="e.g. FE WAGES"/></L></>;
 return {query,fields};
}

/** One bank payment sheet for every approved wage sheet in a period: the weekly sheet finance pays from. */
function PeriodSheet({step}:any){
 const [from,F]=useState(()=>wageWeek()[0]),[to,T]=useState(()=>wageWeek()[1]),[which,W]=useState('unpaid'),[touched,Touch]=useState(false);
 const opts=usePayOptions('');
 const [sheets]=useLoad<any[]>('wage-comparisons?status=',[]),[paid]=useLoad<any>('wage-payments/status',[]);
 const approved=(sheets||[]).filter((c:any)=>c.status==='Approved'),isPaid=(c:any)=>['Paid','Via claims'].includes(paid?.[c.id]?.state);
 const inside=approved.filter((c:any)=>c.period_from>=from&&c.period_to<=to);
 const count=(xs:any[],name:string)=>(xs.length?xs.length:'no')+` ${name} sheet${xs.length===1?'':'s'}`+(xs.length&&xs.every(isPaid)?' (already paid)':'');
 // Open on dates that have something to download: the latest wages still to pay, or else the latest ones paid.
 useEffect(()=>{
  if(touched||!sheets||!paid||!approved.length||inside.some((c:any)=>!isPaid(c)))return;
  const due=approved.filter((c:any)=>!isPaid(c)),from_=due.length?due:approved;
  const last=[...from_].sort((a:any,b:any)=>a.period_to<b.period_to?1:-1)[0],same=from_.filter((c:any)=>c.period_to>=last.period_from);
  Touch(true);F(same.map((c:any)=>c.period_from).sort()[0]);T(last.period_to);if(!due.length)W('all');
 },[sheets,paid]);
 const ready=from&&to&&from<=to;
 const dates=`start=${from}&end=${to}&rows=${which}&${opts.query}`;
 const [err,E]=useState('');
 const get=async(path:string)=>{E('');const r=await fetch('/api/'+path);if(!r.ok){const b=await r.json().catch(()=>({}));E(b.detail||'Could not prepare the sheet.');return}
  const a=document.createElement('a');a.href=URL.createObjectURL(await r.blob());a.download=/filename="(.+?)"/.exec(r.headers.get('content-disposition')||'')?.[1]||'Wages.xlsx';a.click();URL.revokeObjectURL(a.href)};
 return <Section step={step} title="Weekly wage reports" sub="Every approved wage sheet in your office format, one sheet in each Excel. Pay from it." how={<>It covers all ULBs whose work dates are inside the dates you choose. Approved back-dated plates are added at the end. Workers without a bank account show in red: add it under Bank details. After paying, type the payment date in the yellow column of the sheet for marking paid, then upload that sheet in step 2.</>}>
  <div className="fields six">
   <L label="From"><input type="date" value={from} onChange={e=>{Touch(true);E('');F(e.target.value)}}/></L>
   <L label="To"><input type="date" value={to} onChange={e=>{Touch(true);E('');T(e.target.value)}}/></L>
   <L label="Which workers"><select value={which} onChange={e=>{Touch(true);E('');W(e.target.value)}}><option value="unpaid">Only those not paid yet</option><option value="all">Everyone, showing who is paid</option></select></L>
   {opts.fields}
  </div>
  {ready&&sheets&&paid&&<p className="muted small">Approved in these dates: {count(inside.filter((c:any)=>c.wage_type!=='FE wages'),'regular wage')}, {count(inside.filter((c:any)=>c.wage_type==='FE wages'),'FE wage')}.</p>}
  <div className="row gap wrap">
   <button className="primary" disabled={!ready} onClick={()=>get(`wage-reports/regular?${dates}`)}><Download size={14}/>Regular wages report</button>
   <button className="primary" disabled={!ready} onClick={()=>get(`wage-reports/fe?${dates}`)}><Download size={14}/>FE wages report</button>
   <button className="soft" disabled={!ready} onClick={()=>get(`bank-sheets?${dates}`)}><Download size={14}/>Sheet for marking paid</button>
  </div>
  {ready&&<InDates from={from} to={to} rows={approved.filter((c:any)=>!isPaid(c)).map((c:any)=>({from:c.period_from,to:c.period_to,amount:sum([String(paid?.[c.id]?.direct_amount??c.total??0),'-'+String(paid?.[c.id]?.paid_amount||0)])}))} loaded={!!sheets&&!!paid} show={(a:string,b:string)=>{Touch(true);E('');F(a);T(b)}}/>}
  <ErrorText e={err}/>
 </Section>
}

export const bankLabel=(b:any)=>`${b.name} · ${b.bank?b.bank+' · ':''}····${b.last_four||String(b.account_no||'').slice(-4)} · ${b.ifsc}${b.employee_name&&b.employee_name!==b.name?' · for '+b.employee_name:''}`;

/** Add new bank details. The account holder may be a friend or family member of the employee. */
export function BankForm({initial={},onSaved,cancel,person='worker'}:any){
 const [f,F]=useState<any>({account_no:'',ifsc:'',bank:'',employee_name:'',emp_code:'',ulb:'',source:'Scanify',relation:'',pc_name:'',phone:'',note:'',...initial,name:initial.name||initial.employee_name||''});
 const [customHolder,setCustomHolder]=useState(!!initial.name&&initial.name!==initial.employee_name);
 const changeEmployee=(employee_name:string,details={})=>{
  F({...f,...details,employee_name,name:customHolder?f.name:employee_name});
 };
 const [ulbList,setUlbs]=useState<string[]>([]);
 const set=(k:string)=>(e:any)=>F({...f,[k]:e.target.value});
 const differs=f.employee_name&&f.name&&f.employee_name.trim().toLowerCase()!==f.name.trim().toLowerCase();
 return <div className="bankform">
  <div className="fields six">
   {person!=='supervisor'&&<L label="Works in"><select value={f.source} onChange={set('source')}>{SOURCES.map(x=><option key={x}>{x}</option>)}</select></L>}
   <L label="ULB"><input value={f.ulb} onChange={set('ulb')} list="bank-ulbs" placeholder="All ULBs · select or type"/><datalist id="bank-ulbs">{ulbList.map(x=><option key={x} value={x}/>)}</datalist></L>
   <EmployeePicker f={f} person={person} onType={(v:string)=>changeEmployee(v,{emp_code:''})} onPick={(e:any)=>changeEmployee(e.name,{emp_code:e.code||'',ulb:e.ulb||f.ulb,source:e.source})} onUlbs={setUlbs}/>
   <L label={person==='supervisor'?'Supervisor ID':'Worker code (Scanify / FE)'}><input value={f.emp_code} onChange={set('emp_code')} placeholder="Fills in when you select"/></L>
   <L label="Account holder name (as in bank)"><input value={f.name} onChange={e=>{
    const name=e.target.value;
    setCustomHolder(!!name.trim()&&name!==f.employee_name);
    F({...f,name});
   }} placeholder={`Can differ from the ${person}`}/></L>
   <L label={`Account holder is the ${person}'s`}><select value={f.relation||(differs?'':'Self')} onChange={set('relation')}><option value="">{differs?'Select…':'Self'}</option>{RELATIONS.map(x=><option key={x}>{x}</option>)}</select></L>
   <L label="Account number"><input value={f.account_no} onChange={set('account_no')} inputMode="numeric"/></L>
   <L label="IFSC"><input value={f.ifsc} onChange={e=>F({...f,ifsc:e.target.value.toUpperCase()})} placeholder="SBIN0001234"/></L>
   <L label="Bank name"><input value={f.bank} onChange={set('bank')} placeholder="e.g. STATE BANK OF INDIA" required/></L>
   <L label="Project Coordinator (PC)"><input value={f.pc_name} onChange={set('pc_name')} placeholder="Can be added later"/></L>
   <L label="Phone"><input value={f.phone} onChange={set('phone')} placeholder="Optional"/></L>
   <L label="Note"><input value={f.note} onChange={set('note')} placeholder="Who confirmed the account"/></L>
  </div>
  {differs&&<Note kind="warn">The account holder ({f.name}) is not the {person} ({f.employee_name}). Choose how they are related and note who confirmed this account.</Note>}
  <div className="row gap">{cancel&&<button className="soft" onClick={cancel}>Cancel</button>}
   <Busy label="Save bank details" run={async()=>{const r=await api('bank-details',{...f,relation:f.relation||(differs?'':'Self')});onSaved&&onSaved(r.id)}}/></div>
 </div>
}

/** Employee name: type a few letters and select from Scanify employees, FE records and earlier wage sheets. */
function EmployeePicker({f,onType,onPick,onUlbs,person='worker'}:any){
 const [items,I]=useState<any[]>([]),[open,O]=useState(false),[busy,B]=useState(false);
 const src=SOURCES.includes(f.source)?f.source:'';
 useEffect(()=>{let live=true;B(true);const t=setTimeout(async()=>{try{const r=await api(`bank-details/employees?source=${encodeURIComponent(src)}&ulb=${encodeURIComponent(f.ulb||'')}&search=${encodeURIComponent(f.employee_name||'')}`);if(live){I(r.employees);onUlbs&&onUlbs(r.ulbs)}}catch{}finally{live&&B(false)}},200);return()=>{live=false;clearTimeout(t)}},[src,f.ulb,f.employee_name]);
 return <label className="field" style={{position:'relative'}}><span>{person==='supervisor'?'Field supervisor':'Employee name'} · select or type</span>
  <input value={f.employee_name} onChange={e=>{onType(e.target.value);O(true)}} onFocus={()=>O(true)} onBlur={()=>setTimeout(()=>O(false),150)} placeholder={src==='FE'?'Search FE teams / employees…':src==='Field supervisor'?'Search field supervisors…':'Search Scanify employees…'} autoComplete="off" role="combobox" aria-expanded={open}/>
  {open&&<div role="listbox" style={{position:'absolute',top:'100%',left:0,right:0,zIndex:30,maxHeight:280,overflowY:'auto',background:'var(--panel, #fff)',border:'1px solid #cfd8dc',borderRadius:8,boxShadow:'0 8px 24px rgba(0,0,0,.12)'}}>
   {items.length?items.map((e,i)=><button type="button" role="option" key={i} onMouseDown={ev=>ev.preventDefault()} onClick={()=>{onPick(e);O(false)}} style={{display:'block',width:'100%',textAlign:'left',padding:'7px 10px',border:0,borderBottom:'1px solid #eef2f3',background:'transparent',cursor:'pointer'}}>
    <b>{e.name}</b>{e.has_bank&&<span className="pill good" style={{marginLeft:6}}>bank saved</span>}<small className="block muted">{[e.source,e.code&&'Code '+e.code,e.ulb].filter(Boolean).join(' · ')}</small></button>)
   :<p className="muted small" style={{padding:'8px 10px',margin:0}}>{busy?'Loading…':src==='FE'?'No FE record matches. FE names come from Scanify property counts; fetch that ULB and period there, or type the name.':'No match. Check the ULB, or type the name.'}</p>}</div>}
 </label>
}

function EditDetails({b,done}:any){
 const [f,F]=useState<any>({name:b.name||'',account_no:b.account_no||'',ifsc:b.ifsc||'',employee_name:b.employee_name||'',emp_code:b.emp_code||'',ulb:b.ulb||'',relation:b.relation||'Self',pc_name:b.pc_name||'',phone:b.phone||'',bank:b.bank||'',note:b.note||''});
 const set=(k:string)=>(e:any)=>F({...f,[k]:e.target.value});
 return <div className="bankform"><Note>Editing {ref(b.id)}. If this account was already used for a wage claim or a payment, a change to the holder, number or IFSC is saved as corrected bank details: the old account stays on that claim or payment, and wage sheets switch to the corrected one.</Note>
  <div className="fields six">
   <L label="Account holder name (as in bank)"><input value={f.name} onChange={set('name')}/></L>
   <L label="Account number"><input value={f.account_no} onChange={set('account_no')} inputMode="numeric"/></L>
   <L label="IFSC"><input value={f.ifsc} onChange={e=>F({...f,ifsc:e.target.value.toUpperCase()})}/></L>
   <L label="Worker name"><input value={f.employee_name} onChange={set('employee_name')}/></L>
   <L label="Worker code (Scanify / FE)"><input value={f.emp_code} onChange={set('emp_code')}/></L>
   <L label="ULB"><input value={f.ulb} onChange={set('ulb')}/></L>
   <L label="Account holder is the worker's"><select value={f.relation} onChange={set('relation')}>{RELATIONS.map(x=><option key={x}>{x}</option>)}</select></L>
   <L label="Project Coordinator (PC)"><input value={f.pc_name} onChange={set('pc_name')}/></L>
   <L label="Bank name"><input value={f.bank} onChange={set('bank')} required/></L>
   <L label="Phone"><input value={f.phone} onChange={set('phone')}/></L>
   <L label="Note"><input value={f.note} onChange={set('note')}/></L>
  </div>
  <div className="row gap"><button className="soft" onClick={()=>done(false)}>Cancel</button><Busy label="Save changes" run={async()=>{const r=await api('bank-details/'+b.id,f);done(true,r.id!==b.id)}}/></div>
 </div>
}

/** Wages → Bank details: every saved account, reusable on any wage sheet. */
export function BankDetailsPage(){
 const [data,err,load]=useLoad<any>('bank-details',[]);
 const [adding,A]=useState(false),[editing,Ed]=useState<any>(null),[showArchived,SA]=useState(false),[msg,M]=useState('');
 const items=(data?.items||[]).filter((r:any)=>showArchived||!r.archived);
 const archivedCount=(data?.items||[]).filter((r:any)=>r.archived).length;
 return <div className="wb-grid">
  <Section title="Bank details" sub="Save an account once, then choose it on any sheet."
   actions={<><Reload load={load}/><button className="primary" onClick={()=>{A(true);Ed(null)}}><Plus size={15}/>Add bank details</button></>}>
   {adding&&<BankForm cancel={()=>A(false)} onSaved={()=>{A(false);load()}}/>}
   {editing&&<EditDetails b={editing} done={(saved:boolean,replaced?:boolean)=>{Ed(null);if(saved){M(replaced?'This account was already used for a claim or payment, so the correction was saved as new bank details and the old account archived. Wage sheets now use the corrected account.':'Bank details updated.');load()}}}/>}
   <ErrorText e={err}/>
   <DataTable rows={items} toolbar={archivedCount?<label className="row gap small"><input type="checkbox" checked={showArchived} onChange={e=>SA(e.target.checked)}/>Show archived ({archivedCount})</label>:null} cols={[
    {key:'employee_name',label:'Worker',render:r=><>{r.employee_name||'—'}<small className="block muted small">{[r.source==='Field supervisor'?'Field supervisor':r.source&&r.source!=='Scanify'&&'Works in '+r.source,r.ulb].filter(Boolean).join(' · ')}</small></>},
    {key:'name',label:'Account holder',render:r=><>{r.name}{r.archived&&<span className="pill grey" style={{marginLeft:6}}>Archived</span>}{r.relation&&r.relation!=='Self'?<small className="block muted small">{r.relation} of the worker</small>:null}</>},
    {key:'account_no',label:'Bank account',render:r=><>{r.bank||<span className="pill red">Bank name missing</span>}<small className="block muted small">A/c {r.account_no} · IFSC {r.ifsc}</small></>},
    {key:'pc_name',label:'PC',render:r=>r.pc_name||<span className="muted small">Not added yet</span>},
    {key:'used_for',label:'Wage sheets',num:true,render:r=>r.uses?<span title={r.used_for}>{r.uses}</span>:'—'},
    {key:'edit',label:'',render:r=><span className="row gap" onClick={e=>e.stopPropagation()}>{r.archived?<Busy cls="soft small" label="Restore" run={async()=>{await api('bank-details/'+r.id+'/restore',{});M(`${r.name} restored.`);load()}}/>:<>
     <button className="soft small" onClick={()=>{Ed(r);A(false)}}><Pencil size={13}/>Edit</button>
     <Busy cls="soft small" label="Delete" confirm={r.uses?`${r.name}'s account is used on ${r.uses} wage sheet payee(s). It cannot be deleted, so it will be archived: hidden from the lists, but kept on those sheets. Continue?`:`Delete bank details for ${r.name} (····${String(r.account_no||'').slice(-4)})? If they are linked to a claim or payment they will be archived instead.`}
      run={async()=>{const x=await api('bank-details/'+r.id+'/delete',{});M(x.deleted?`Deleted bank details for ${r.name}.`:`${r.name} archived because it is used on ${x.used_on.join(', ')}. Restore it any time with "Show archived".`);load()}}/></>}</span>},
    ]} empty="No bank details saved yet. Press “Add bank details” to save a worker's account."/>
   {msg&&<Note>{msg}</Note>}
  </Section>
  </div>
}

/** On a wage comparison: pick saved bank details per payee, or add new ones, at any time including after approval. */
export function PayeeBank({c,changed,user}:any){
 const canPay=isPayer(user);
 const hold=async(p:any)=>{let note='';if(!p.hold_note){const t=window.prompt(`Hold ${p.name}'s wages (${inr(p.amount)})? Type the reason. The others on the sheet can still be paid.`);if(t===null)return;if(t.trim().length<3){M('Type the reason to hold this pay.');return}note=t}try{await api(`wage-comparisons/payees/${p.id}/hold`,{hold:!p.hold_note,note});M('');await load();changed&&changed()}catch(x:any){M(x.message)}};
 const [list,err,load]=useLoad<any[]>('wage-comparisons/'+c.id+'/payees',[c.id,c.version]);
 const [saved,,reloadSaved]=useLoad<any>(canPay?'bank-details':null,[canPay]);
 const [adding,A]=useState<any>(null),[msg,M]=useState('');
 const all=saved?.items||[];
 const closed=['Rejected','Revised'].includes(c.status)||!canPay;
 const assign=async(pid:number,bid:any)=>{await api('wage-comparisons/payees/'+pid+'/bank',{beneficiary:bid?Number(bid):null});M('');await load();changed&&changed()};
 const rank=(p:any)=>{const n=(p.name||'').trim().toLowerCase();const code=String(p.book_ref||'');const hit=(b:any)=>[b.employee_name,b.name].some(x=>(x||'').trim().toLowerCase()===n)||(code&&b.emp_code===code)||(b.used_for||'').toLowerCase().split(',').includes(n);const pool=all.filter((b:any)=>!b.archived||b.id===p.beneficiary);return [...pool.filter(hit),...pool.filter(b=>!hit(b))].map(b=>({...b,match:hit(b)}))};
 const direct=(list||[]).filter(p=>!p.claim);
 const noBank=(p:any)=>!p.beneficiary||!!p.bank_archived||!p.account_no||!p.ifsc;
 const missing=direct.filter(p=>noBank(p)&&!p.payment&&!p.hold_note).length;
 const approved=c.status==='Approved';
 const payable=(list||[]).filter(p=>approved&&canPay&&!p.claim&&!p.payment&&p.beneficiary&&!p.hold_note);
 const paidRows=direct.filter(p=>p.payment);
 const [sel,Sel]=useState<number[]>([]),[paidOn,PO]=useState(today());
 const [paidFrom,PF]=useState(()=>localStorage.getItem('fl-paid-from')||'YES BANK');
 const chosen=payable.filter(p=>sel.includes(p.id));
 const toggle=(id:number)=>Sel(sel.includes(id)?sel.filter(x=>x!==id):[...sel,id]);
 const markPaid=async()=>{
  if(!chosen.length)throw Error('Tick the payees that were paid.');
  const items=chosen.map(p=>({payee:p.id}));
  if(!window.confirm(`Mark ${chosen.length} payee(s) paid, total ₹${sumAmt(chosen).toLocaleString('en-IN')}, on ${ddmmyyyy(paidOn)} from ${paidFrom||'—'}?`))return;
  localStorage.setItem('fl-paid-from',paidFrom);
  const r=await api('wage-payments',{paid_on:paidOn,paid_from:paidFrom,items});
  Sel([]);M('');PM(`Marked ${r.count} payee(s) paid · ₹${Number(r.total).toLocaleString('en-IN')}.`);await load();changed&&changed()};
 const [pc,PC]=useState(c.pc_name||''),[pcMsg,PM]=useState('');
 const opts=usePayOptions(c.wage_type==='FE wages'?'FE WAGES':'REGULAR WAGES');
 return <Section title={canPay?'Bank payment details':'Workers’ pay'} sub={!canPay?'Hold a worker’s pay here when something is not clear. Accounts adds the bank details and pays.':c.status==='Approved'?'Choose an account for each person, then download the bank payment sheet.':c.status==='Draft'?'Choose an account for each worker before you send the sheet for checking.':'The checkers see these accounts. They never change the wages.'}
  actions={<>{canPay&&c.status==='Approved'&&direct.length>0&&<a className={'soft small'+(missing?' disabled':'')} href={missing?undefined:`/api/wage-comparisons/${c.id}/bank-sheet?${opts.query}`} onClick={e=>{if(missing){e.preventDefault();M(`Add bank details for ${missing} payee(s) first.`)}}}><Download size={14}/>Bank payment sheet</a>}<Reload load={async()=>{await load();await reloadSaved()}}/></>}>
  <ErrorText e={err}/>
  {canPay&&<div className="fields six">
   <L label="PC name for this sheet"><input value={pc} onChange={e=>PC(e.target.value)} placeholder="e.g. Rohan Kale"/></L>
   <div className="field"><span>&nbsp;</span><Busy cls="soft" label="Save PC name" disabled={pc===(c.pc_name||'')} run={async()=>{await api('wage-comparisons/'+c.id+'/pc-name',{pc_name:pc});PM('PC name saved.');changed&&changed()}}/></div>
   {c.status==='Approved'&&opts.fields}
  </div>}{pcMsg&&<Note>{pcMsg}</Note>}
  {canPay&&missing>0&&<Note kind="warn">{missing===1?'1 worker has':`${missing} workers have`} no bank account yet.</Note>}
  {!closed&&missing>0&&<div className="row gap"><Busy cls="soft" label="Use last time’s accounts" run={async()=>{const r=await api('wage-comparisons/'+c.id+'/last-accounts',{});M('');PM(`Filled ${r.filled}. Check the names below.`+(r.missing.length?` Still to choose: ${r.missing.join(', ')}.`:''));await load();changed&&changed()}}/><span className="muted small">Fills the account each worker had on their last sheet.</span></div>}
  {approved&&(list||[]).length>0&&<div className="paybar">
   <div className="paybar-sum"><b>{paidRows.length} of {direct.length} paid directly</b><small>₹{sumAmt(paidRows).toLocaleString('en-IN')} paid · ₹{sumAmt(direct.filter(p=>!p.payment)).toLocaleString('en-IN')} to pay</small></div>
   {payable.length>0&&<><L label="Paid on"><input type="date" value={paidOn} max={today()} onChange={e=>PO(e.target.value)}/></L>
   <L label="Paid from"><input value={paidFrom} onChange={e=>PF(e.target.value)} placeholder="YES BANK / GPay"/></L>
   <div style={{alignSelf:'end'}}><Busy label={chosen.length?`Mark ${chosen.length} paid · ₹${sumAmt(chosen).toLocaleString('en-IN')}`:'Mark paid'} run={markPaid}/></div></>}
  </div>}
  <div className="dt-wrap dt-cards"><table className="dt"><thead><tr>{approved&&<th style={{width:28}}>{payable.length>0&&<input type="checkbox" aria-label="Select all unpaid" checked={payable.length>0&&chosen.length===payable.length} onChange={e=>Sel(e.target.checked?payable.map(p=>p.id):[])}/>}</th>}<th>Payee</th><th>Worker / Team</th><th className="num">Amount</th><th>Bank details</th><th></th>{approved&&<th>Payment</th>}</tr></thead><tbody>
   {(list||[]).map(p=><React.Fragment key={p.id}><tr className={p.payment?'rowpaid':''}>
    {approved&&<td data-label="Tick when paid">{canPay&&!p.claim&&!p.payment&&p.beneficiary&&!p.hold_note&&<input type="checkbox" aria-label={'Paid '+p.name} checked={sel.includes(p.id)} onChange={()=>toggle(p.id)}/>}</td>}
    <td data-label="Payee"><b>{p.name}</b>{p.holder&&p.holder!==p.name&&<small className="block muted">Paid to {p.holder}{p.relation?' ('+p.relation+')':''}</small>}</td>
    <td data-label="Worker / Team">{p.label}{p.hold_note&&<small className="fs-red"><b>On hold:</b> {p.hold_note}</small>}{['Submitted','Coordinator confirmed','Approved'].includes(c.status)&&!p.payment&&!p.claim&&(!p.hold_note||user?.role==='Signatory'||p.hold_by===user?.id)&&<button className="textbtn small block" onClick={()=>hold(p)}>{p.hold_note?'Release the hold':'Hold pay'}</button>}</td><td data-label="Amount" className="num">{inr(p.amount)}</td>
    <td data-label="Bank details">{closed||p.payment?(p.holder?bankLabel({...p,name:p.payment?p.paid_holder:p.holder,account_no:p.payment?p.paid_account:p.account_no}):'—'):<select value={p.beneficiary||''} data-nobank={!noBank(p)||p.hold_note?undefined:''} onChange={e=>assign(p.id,e.target.value).catch(x=>M(x.message))} aria-label={'Bank details for '+p.name} style={{maxWidth:340,width:'100%'}}>
     <option value="">No bank details</option>{rank(p).map(b=><option key={b.id} value={b.id}>{b.match?'★ ':''}{bankLabel(b)}</option>)}</select>}</td>
    <td>{!closed&&!p.payment&&<button className="soft small" onClick={()=>A(adding?.id===p.id?null:p)}><Plus size={13}/>New</button>}</td>
    {approved&&<td data-label="Payment">{p.payment?<PaidChip x={p} undo={async()=>{try{if(await undoPayment(p.payment,p.name)){PM(`Payment to ${p.name} cancelled.`);await load();changed&&changed()}}catch(x:any){M(x.message)}}}/>:p.claim?<strong>Use claim FL-{p.claim}</strong>:p.hold_note?<span className="pill red">On hold</span>:!p.beneficiary?<span className="muted small">Add bank details first</span>:<span>Unpaid</span>}</td>}</tr>
    {adding?.id===p.id&&<tr><td colSpan={7}><BankForm initial={{employee_name:p.name,emp_code:p.book_ref||(p.qr_emp_id?String(p.qr_emp_id):''),ulb:c.ulb,source:c.wage_type==='FE wages'?'FE':'Scanify'}}
     cancel={()=>A(null)} onSaved={async(bid:number)=>{A(null);await reloadSaved();await assign(p.id,bid)}}/></td></tr>}
   </React.Fragment>)}</tbody></table></div>
  {canPay&&<p className="muted small">★ marks accounts saved or used before for this employee.{approved?' After finance transfers the money, tick the paid rows and press Mark paid. Paid rows lock their bank details; use Cancel if a transfer is returned.':' Payments can be marked once the sheet is approved.'}</p>}
  {msg&&<Note kind="warn">{msg}</Note>}
 </Section>
}

/** Wages → Paid wages: every payment recorded against approved wage sheets. */
export function PaidWages(){
 const [f,F]=useState<any>({start:'',end:'',ulb:'',wage_type:'',search:'',reversed:''});
 const q=Object.entries(f).filter(([,v])=>v).map(([k,v])=>`${k}=${encodeURIComponent(String(v))}`).join('&');
 const [data,err,load]=useLoad<any>('wage-payments?'+q,[q]);
 const [msg,M]=useState('');
 const set=(k:string)=>(e:any)=>F({...f,[k]:e.target.type==='checkbox'?(e.target.checked?'1':''):e.target.value});
 return <div className="wb-grid">
  <div className="twosteps"><PeriodSheet step={1}/><ImportPaidSheet done={(t:string)=>{M(t);load()}}/></div>
  {msg&&<Note>{msg}</Note>}
  <Section title="Paid wages"
   actions={<><a className="soft small" href={'/api/wage-payments/xlsx?'+q}><Download size={14}/>Download Excel</a><Reload load={load}/></>}>
   <div className="filterbar">
    <L label="Paid between"><input type="date" value={f.start} onChange={set('start')}/></L>
    <L label="and"><input type="date" value={f.end} onChange={set('end')}/></L>
    <L label="Wage type"><select value={f.wage_type} onChange={set('wage_type')}><option value="">All</option><option>Regular wages</option><option>FE wages</option><option>Back-dated plates</option></select></L>
    <L label="Search"><input value={f.search} onChange={set('search')} placeholder="Worker, account holder or PC"/></L>
    <label className="tick"><input type="checkbox" checked={!!f.reversed} onChange={set('reversed')}/>Show cancelled</label>
   </div>
   {data?.count>0&&<p className="listsum">{data.count} payment{data.count===1?'':'s'}, total <b>{inr(data.total)}</b></p>}
   <ErrorText e={err}/>
   <DataTable rows={data?.items||[]} initialSort="paid_on" empty="No wages paid yet. Do steps 1 and 2 above, or open an approved wage sheet and mark workers paid." cols={[
    {key:'paid_on',label:'Paid on',render:r=>ddmmyyyy(r.paid_on)},
    {key:'payee_name',label:'Worker',render:r=><>{r.payee_name}<small className="block muted">{r.ulb}</small></>},{key:'holder',label:'Paid to',render:r=><>{r.holder}<small className="block muted">····{String(r.account_no).slice(-4)} · {r.bank||r.ifsc}</small></>},
    {key:'amount',label:'Amount',money:true},{key:'paid_from',label:'Paid from'},
    {key:'period_from',label:'For',render:r=><>{r.backdated?'Back-dated plates':'Wage sheet '+r.comparison}<small className="block muted">{r.backdated?r.ref:`${ddmmyyyy(r.period_from)} – ${ddmmyyyy(r.period_to)}`}{r.pc_name&&' · PC '+r.pc_name}</small></>},
    {key:'author_name',label:'Recorded by',render:r=><>{r.author_name}<small className="block muted">{stamp(r.created)}{r.source==='Sheet upload'?' · uploaded':''}</small></>},
    {key:'reversed',label:'',render:r=>r.reversed?<span className="pill grey" title={r.reverse_reason}>Cancelled: {r.reverse_reason}</span>:<button className="textbtn small" onClick={async()=>{try{if(r.backdated){const n=window.prompt(`Cancel the payment to ${r.payee_name} (${r.ref})? It will show as approved and unpaid again. Enter the reason (for example: returned by bank).`);if(!n)return;await api('wage-registers/backdated/'+r.backdated,{action:'unpay',note:n});M(`Payment to ${r.payee_name} cancelled.`);load();return}if(await undoPayment(r.id,r.payee_name)){M(`Payment to ${r.payee_name} cancelled.`);load()}}catch(x:any){M(x.message)}}}><Undo2 size={12}/>Cancel</button>}]}/>
  </Section></div>
}

function ImportPaidSheet({done}:any){
 const [doc,D]=useState<any>(null),[preview,P]=useState<any>(null),[err,E]=useState(''),[busy,B]=useState(false);
 const [paidOn,PO]=useState(today()),[paidFrom,PF]=useState(()=>localStorage.getItem('fl-paid-from')||'YES BANK');
 const read=async(id:number)=>{E('');P(null);try{P(await api('wage-payments/import',{document:id,paid_on:paidOn,paid_from:paidFrom}))}catch(x:any){E(x.message)}};
 return <Section step={2} title="Upload the paid bank sheet" sub="After paying, type the payment date in that Excel, then upload it here." how={<>Every row with a payment date is marked paid in one go. Rows that cannot be matched are listed with the reason.</>}>
  <div className="fields six">
   <L label="Filled bank payment sheet (.xlsx)"><input type="file" accept=".xlsx" disabled={busy} onChange={async e=>{const file=e.target.files?.[0];e.target.value='';if(!file)return;B(true);try{const fd=new FormData();fd.append('file',file);const r=await api('upload',fd);const id=r.files?.[0]?.id;if(!id)throw Error(r.files?.[0]?.error||'Upload failed.');D({id,name:file.name});await read(id)}catch(x:any){E(x.message)}finally{B(false)}}}/></L>
   <L label="Payment date (if the sheet has none)"><input type="date" value={paidOn} max={today()} onChange={e=>PO(e.target.value)}/></L>
   <L label="Paid from bank (if the sheet has none)"><input value={paidFrom} onChange={e=>PF(e.target.value)}/></L>
   {doc&&<div className="field"><span>&nbsp;</span><button className="soft" onClick={()=>read(doc.id)}>Read the file again</button></div>}
  </div>
  {busy&&<p className="muted">Reading the sheet…</p>}<ErrorText e={err}/>
  {preview&&<>
   <Note kind={preview.ready.length?'info':'warn'}>{preview.file}: {preview.ready.length} worker(s) ready to mark paid, total {inr(preview.total)}.{preview.skipped.length?` ${preview.skipped.length} row(s) will be skipped (see why below).`:''}</Note>
   {preview.ready.length>0&&<DataTable search={false} rows={preview.ready} cols={[{key:'name',label:'Worker'},{key:'amount',label:'Amount',money:true},{key:'paid_on',label:'Paid on',date:true},{key:'paid_from',label:'Paid from'}]}/>}
   {preview.skipped.length>0&&<details><summary>Skipped rows ({preview.skipped.length})</summary><DataTable search={false} rows={preview.skipped} cols={[{key:'name',label:'Worker'},{key:'reason',label:'Why skipped'}]}/></details>}
   <div className="row gap"><button className="soft" onClick={()=>{P(null);D(null)}}>Cancel</button>
    {preview.ready.length>0&&<Busy label={`Mark ${preview.ready.length} paid · ${inr(preview.total)}`} confirm={`Mark ${preview.ready.length} worker(s) as paid from ${preview.file}?`} run={async()=>{const r=await api('wage-payments/import',{document:doc.id,paid_on:paidOn,paid_from:paidFrom,commit:true});localStorage.setItem('fl-paid-from',paidFrom);P(null);D(null);done(`Marked ${r.count} worker(s) as paid from the uploaded sheet · ${inr(r.total)}.`)}}/>}</div>
  </>}
 </Section>
}
