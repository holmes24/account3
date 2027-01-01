import {AccountLink} from './account-link';
import {configuredPeriod} from './periods';
import {PersonDialog} from './field-team';
import React,{useEffect,useState} from 'react';
import {createPortal} from 'react-dom';
import {Check,ChevronLeft,ChevronRight,QrCode,Upload,X,ZoomIn} from 'lucide-react';
import {api,dateStr,Modal} from './lib';
import {Section,ErrorText,ddmmyyyy,inr} from './workbench';

const rs=(paise:number)=>inr((paise/100).toFixed(2));
function range(date:string,opts:any,supervisor?:any){
 const person=opts?.supervisors?.find(s=>String(s.id)===String(supervisor));
 const [start,end]=configuredPeriod(date,opts?.cycles,supervisor,person?.ulb);
 return {start,end};
}
function useInbox(filters:any,revision:number,poll=false){
 const [data,set]=useState<any>(),[error,fail]=useState('');
 const url='qr-inbox?'+new URLSearchParams(filters);
 useEffect(()=>{
  let active=true;
  fail('');
  set(null);
  const timer=setTimeout(()=>api(url).then(x=>{if(active)set(x)}).catch(e=>{if(active)fail(e.message)}),150);
  return ()=>{active=false;clearTimeout(timer)};
 },[url,revision]);
 useEffect(()=>{
  if(!poll)return;
  let active=true;
  const timer=setInterval(async()=>{
   if(document.hidden)return;
   try{const result=await api(url);if(active){set(result);fail('')}}
   catch(e:any){if(active)fail(e.message)}
  },30000);
  return ()=>{active=false;clearInterval(timer)};
 },[url,revision,poll]);
 return {data,error};
}

export function UploadQr({opts,supervisor,date,done,reloadPeople,minDate,maxDate}:any){
 const [busy,B]=useState(false),[error,E]=useState('');
 const [adding,add]=useState(false),[selected,choose]=useState('');
 const [token,T]=useState(()=>crypto.randomUUID());
 async function upload(e:React.FormEvent<HTMLFormElement>){
  e.preventDefault();e.stopPropagation();
  const form=e.currentTarget,body=new FormData(form);
  body.set('token',token);
  B(true);E('');
  try{
   const r=await api('qr-inbox',body);
   T(crypto.randomUUID());form.reset();done({...r,date:body.get('date'),supervisor:body.get('supervisor')});
  }catch(x:any){E(x.message)}finally{B(false)}
 }
 return <>{adding&&<PersonDialog kind="fs" close={()=>add(false)} saved={r=>{
   add(false);choose(String(r.id));void reloadPeople();
  }}/>}<form onSubmit={upload} className="qri-upload">
  {opts&&!supervisor?<label>Supervisor<select name="supervisor" required value={selected} onChange={e=>choose(e.target.value)}><option value="">Choose supervisor</option>
   {opts.supervisors.map(s=><option key={s.id} value={s.id}>{s.name} · {s.code} · {s.ulb}</option>)}</select></label>:<input type="hidden" name="supervisor" value={supervisor||0}/>}
  {opts&&!supervisor&&<button type="button" className="soft small" onClick={()=>add(true)}>+ New supervisor</button>}
  <label>Expense date<input type="date" required name="date" min={minDate} max={maxDate} defaultValue={date||dateStr()}/></label>
  <label>Merchant QR image<input required type="file" name="file" accept="image/png,image/jpeg,image/webp" onChange={()=>T(crypto.randomUUID())}/></label>
  <button disabled={busy} className="primary">{busy?'Reading…':'Send QR'}</button><ErrorText e={error}/>
 </form></>
}

export function QrInbox({opts,reloadPeople,canWrite,open,field=false}:any){
 const [filters,F]=useState({...range(dateStr(),opts),status:'',search:'',page:0});
 const [version,refresh]=useState(0),[upload,U]=useState(false),[message,M]=useState(''),[issue,E]=useState('');
 const [preview,view]=useState<any>(null);
 const [entries,set]=useState<any>({}),[busy,B]=useState(false);
 const edited=Object.keys(entries).some(id=>entries[id].amount||entries[id].reference||entries[id].bank||entries[id].selected);
 const {data,error}=useInbox(filters,version,!busy&&!edited&&!upload&&!preview);
 const items=data?.items||[],counts=data?.counts;
 const selected=items.filter(r=>entries[r.id]?.selected&&!r.paid);
 function change(patch:any){
  if(edited&&!window.confirm('Discard unconfirmed amounts on this page?'))return;
  set({});F({...filters,page:0,...patch});M('');E('');
 }
 function edit(id:number,patch:any){set(prev=>({...prev,[id]:{...prev[id],...patch}}))}
 async function confirm(list:any[]){
  const values=list.map(r=>({id:r.id,amount:entries[r.id]?.amount,reference:entries[r.id]?.reference,bank:entries[r.id]?.bank}));
  if(values.some(v=>!/^\d+(\.\d{1,2})?$/.test(v.amount)||!(Number(v.amount)>0)))return E('Enter a positive amount for each selected payment.');
  const total=values.reduce((a,v)=>a+Math.round(Number(v.amount)*100),0);
  if(!window.confirm('Record '+list.length+' completed payment(s) totalling '+rs(total)+'? No money will be transferred.'))return;
  B(true);E('');M('');
  try{
   const r=await api('qr-inbox/confirm',{items:values});
   const label=list.length===1?'QR #'+list[0].id+' · '+list[0].name:r.confirmed+' payments';
   view(null);M(label+' · '+rs(total)+' confirmed. '+r.confirmed+' awaiting allocation.');
   set(prev=>{const next={...prev};list.forEach(r=>delete next[r.id]);return next});
   if(filters.page&&list.length===items.length&&filters.status==='pending')F({...filters,page:filters.page-1});
   refresh(x=>x+1);
  }catch(x:any){E(x.message)}finally{B(false)}
 }
 async function dismiss(id:number){
  const reason=window.prompt('Why is QR #'+id+' not payable?');
  if(!reason)return;
  try{await api('qr-inbox/'+id+'/dismiss',{reason});edit(id,{amount:'',reference:'',bank:'',selected:false});refresh(x=>x+1)}
  catch(x:any){E(x.message)}
 }
 function adjacent(value:string,direction:number){
  const current=range(dateStr(),opts);
  return new Date(Date.parse(value||(direction<0?current.start:current.end))+direction*86400000).toISOString().slice(0,10);
 }
 const total=counts?.[filters.status||'total']||0;
 const same=(a:any,b:any)=>a.id!==b.id&&a.code===b.code&&a.expense_date===b.expense_date&&(a.vpa?a.vpa===b.vpa:!!a.merchant&&a.merchant===b.merchant);
 const repeatOf=(r:any)=>items.find((x:any)=>x.paid&&same(r,x))||items.find((x:any)=>x.id<r.id&&!x.paid&&same(r,x));
 return <Section title={field?'Merchant QR':'QR inbox'} sub={field?'Send the QR and the expense date. Accounts pays it and adds it to your sheet.':'Pay the shop first, then type the amount and press “Confirm paid”.'}
   actions={<>{canWrite&&<button className="primary" onClick={()=>U(!upload)}>{upload?'Close upload':'+ Upload QR'}</button>}<button className="soft" onClick={()=>refresh(x=>x+1)}>Refresh</button></>}>
  {upload&&<UploadQr opts={opts} reloadPeople={reloadPeople} done={r=>{M('QR #'+r.id+' received · '+(r.merchant||'Verify merchant from image')+' · pending confirmation');U(false);
    if(!edited)F(f=>({...f,...((f.start&&f.start>r.date)||(f.end&&f.end<r.date)?range(r.date,opts,r.supervisor):{}),status:'pending',search:'',page:0}));
    refresh(x=>x+1)}}/>}
  <div className="filterbar">
   <div className="stepper" role="group" aria-label="QR period">
    <button className="iconbtn" aria-label="Previous period" title="Previous period" onClick={()=>change(range(adjacent(filters.start,-1),opts))}><ChevronLeft size={16}/></button>
    <label className="field"><span>From</span><input aria-label="QR from" type="date" value={filters.start} onChange={e=>change({start:e.target.value})}/></label>
    <label className="field"><span>To</span><input aria-label="QR to" type="date" value={filters.end} onChange={e=>change({end:e.target.value})}/></label>
    <button className="iconbtn" aria-label="Next period" title="Next period" onClick={()=>change(range(adjacent(filters.end,1),opts))}><ChevronRight size={16}/></button>
   </div>
   <button className={'soft small'+(!filters.start&&!filters.end?' selected':'')} aria-pressed={!filters.start&&!filters.end} onClick={()=>change({start:'',end:''})}>All dates</button>
   <label className="field"><span>Search</span><input type="search" aria-label="Search QR inbox" placeholder="Supervisor, shop or UPI ID" value={filters.search} onChange={e=>change({search:e.target.value})}/></label>
  </div>
  <div className="qri-tools">
   {[['','All'],['pending','To pay'],['paid','Confirmed'],['unlinked','Not on a sheet yet']].map(([key,title])=><button key={key} className="soft small" aria-pressed={filters.status===key} onClick={()=>change({status:key})}>{title} {counts?.[key||'total']??'…'}</button>)}
   {counts&&<b>{field?'Your confirmed total':filters.search.trim()?'Confirmed total for search':'All supervisors'} · {counts.paid} confirmed · {rs(counts.total_paid)}</b>}
   {canWrite&&!field&&(busy||selected.length>0)&&<button className="primary small" aria-busy={busy} disabled={busy} onClick={()=>confirm(selected)}>{busy?'Confirming…':'Confirm selected ('+selected.length+')'}</button>}
  </div>
  {message&&<p role="status" className="wb-note">{message}</p>}<ErrorText e={issue||error}/>
  {data&&!items.length&&<p>No QR uploads for these filters.</p>}
  {items.length>0&&<div className="dt-wrap"><table className="dt qri-table" aria-label="Merchant QR uploads">
   <thead><tr><th>QR</th>{!field&&<th>Supervisor</th>}<th>Shop</th><th>Paid (₹)</th><th>Status</th></tr></thead>
   <tbody>{items.map(r=>{
    const entry=entries[r.id]||{},pending=!r.paid&&canWrite&&!field;
    return <tr key={r.id}>
     <td>{field?'#'+r.id:<button className="textbtn" onClick={()=>{E('');view(r)}}>View QR #{r.id}</button>}<small title={'Received '+new Date(r.created).toLocaleString('en-IN',{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'})}>{ddmmyyyy(r.expense_date)}</small></td>
     {!field&&<td><AccountLink id={r.supervisor} name={r.name}/><small title={r.code+(r.pc?', PC '+r.pc:'')}>{r.ulb||r.code}</small></td>}
     <td>{r.merchant||r.vpa||r.bank||'Open the QR to see the shop'}{r.links?.length?', for '+[...new Set(r.links.map(l=>l.category))].join(', '):''}<small>{[r.merchant&&(r.vpa||r.bank),r.suggested&&'QR says '+inr(r.suggested)].filter(Boolean).join(', ')}</small>{r.note&&r.note!=='None'&&<small><b>{r.note}</b></small>}{!r.paid&&repeatOf(r)&&<small className="fs-red">Same shop, supervisor and day as QR #{repeatOf(r).id}{repeatOf(r).paid?' ('+rs(repeatOf(r).paid)+', already recorded)':''}. Check it is not a repeat.</small>}</td>
     <td>{pending?<div className="row gap"><input type="checkbox" aria-label={'Select QR '+r.id} checked={!!entry.selected} onChange={e=>edit(r.id,{selected:e.target.checked})}/>
      <input className="qr-paid" disabled={busy} aria-label={'Paid for QR '+r.id} inputMode="decimal" value={entry.amount||''} placeholder="Amount" onChange={e=>edit(r.id,{amount:e.target.value,selected:!!e.target.value})}
       onKeyDown={e=>{if(e.key==='Enter'){e.preventDefault();const all=Array.from(e.currentTarget.closest('table')!.querySelectorAll<HTMLInputElement>('.qr-paid'));all[all.indexOf(e.currentTarget)+1]?.focus()}}}/></div>:r.paid?rs(r.paid):'—'}</td>
     <td>{pending?<div className="row gap"><button disabled={busy||!entry.amount} className="soft small" title="Records that this QR was paid. No money moves from here." onClick={()=>confirm([r])}>Confirm paid</button><button className="textbtn" disabled={busy} onClick={()=>dismiss(r.id)}>Dismiss</button></div>:
       !r.paid?'Not paid yet':field?'Paid':r.advance?<span className="pill good">Given as QR advance</span>:<>{r.available?<span className="pill amber">{rs(r.available)} not on a sheet yet</span>:null} {r.links.map((l,i)=><button key={i} className="textbtn" onClick={()=>open(l.sheet)}>On sheet #{l.sheet}: {rs(l.paise)}</button>)}</>}</td>
    </tr>
   })}</tbody></table></div>}
  {preview&&<Modal title={'QR #'+preview.id+' · '+preview.name+' · '+ddmmyyyy(preview.expense_date)} sub={[preview.ulb,preview.merchant,preview.vpa,preview.bank].filter(Boolean).join(' · ')} onClose={()=>view(null)}>
   <div className="pad">
    <img className="qri-image" src={'/api/qr-inbox/'+preview.id+'/image'} alt={'Merchant QR for '+preview.name}/>
    {preview.paid?<p>Confirmed {rs(preview.paid)}</p>:<>
     {preview.note&&preview.note!=='None'&&<p><b>{preview.note}</b></p>}
     <p>{preview.suggested?'QR shows '+inr(preview.suggested)+'. ':''}Check the merchant in your payment app. Confirm here only after the transfer succeeds.</p>
     {canWrite&&<div className="qri-upload">
      <label>Actual paid (₹)<input inputMode="decimal" value={entries[preview.id]?.amount||''} onChange={e=>edit(preview.id,{amount:e.target.value,selected:!!e.target.value})}/></label>
      {!preview.vpa&&!preview.bank&&<label>UPI ID or bank<input placeholder="Optional" maxLength={150} value={entries[preview.id]?.bank||''} onChange={e=>edit(preview.id,{bank:e.target.value})}/></label>}
      <button className="primary" disabled={busy||!entries[preview.id]?.amount} onClick={()=>confirm([preview])}>Confirm payment</button>
     </div>}
    </>}
    <ErrorText e={issue}/>
   </div>
  </Modal>}
  {(total>50||filters.page>0)&&<div className="qri-tools"><button className="soft" disabled={!filters.page} onClick={()=>change({page:filters.page-1})}>Previous</button>
   Page {filters.page+1} of {Math.ceil(total/50)}<button className="soft" disabled={(filters.page+1)*50>=total} onClick={()=>change({page:filters.page+1})}>Next</button></div>}
 </Section>
}


const cents=(s:any)=>Math.round(Number(s||0)*100);
const portion=(part:any)=>part?.amount??part;
const validMoney=(value:any)=>/^\d+(\.\d{1,2})?$/.test(String(value))&&cents(value)>0;
function partTotal(parts:any){return Object.values(parts).reduce<number>((n,v)=>n+cents(portion(v)),0)}
const paymentLimit=(q:any,info:any)=>q.paid!=null?q.available:validMoney(info?.amount)?cents(info.amount):0;
const payee=(q:any)=>[q.merchant,q.vpa,q.bank].filter(Boolean).join(' · ')||'No payee details · check image';

function PendingPayment({q,info={},edit,locked}:any){
 if(locked)return <span>Company paid {rs(cents(info.amount))} {info.bank||''}</span>;
 return <div className="qri-payment">
  <label>Actual paid (₹)<input aria-label={'Actual paid for QR '+q.id} inputMode="decimal" value={info.amount||''}
    placeholder="Amount" onChange={e=>edit({...info,amount:e.target.value})}/></label>
  {!q.vpa&&!q.bank&&<label>UPI ID or bank<input aria-label={'UPI ID or bank for QR '+q.id} maxLength={150} placeholder="Optional"
    value={info.bank||''} onChange={e=>edit({...info,bank:e.target.value})}/></label>}
 </div>
}

/** One window to say which QR the company paid for an expense. Quick entry and Full sheet both open it. */
export function PaymentPicker({supervisor,ulb,period,category,line,lines,apply,typed,close}:any){
 const [page,P]=useState(0),[revision,R]=useState(0),[msg,M]=useState(''),[problem,Problem]=useState(''),[search,S]=useState('');
 const [drafts,edit]=useState<any>({}),[more,showMore]=useState<any>({}),[zoom,Z]=useState<any>(null);
 const [selected,choose]=useState<any>(null),[reading,Reading]=useState(false),[plain,Plain]=useState<string|null>(null);
 const box=React.useRef<HTMLDialogElement>(null),offered=React.useRef<any>(null);
 useEffect(()=>{box.current?.showModal()},[]);
 // Escape closes this window only. Caught first, because the sheet behind also closes on Escape.
 const escape=React.useRef<any>(null);
 escape.current=()=>zoom?Z(null):close();
 useEffect(()=>{
  const fn=(e:KeyboardEvent)=>{if(e.key==='Escape'){e.preventDefault();e.stopImmediatePropagation();escape.current()}};
  window.addEventListener('keydown',fn,true);
  return ()=>window.removeEventListener('keydown',fn,true);
 },[]);
 const parts:any=line.qr_picks?.[category]||{};
 const saved:any[]=line.qr_links?.[category]||[];
 // A value typed on the line may describe the very payment being selected.
 // Preserve register entries and match unlinked amounts before adding new money.
 const registered=cents(line.qr_recorded?.[category]);
 const paidNow=cents(line.details?.category_qr?.[category]);
 const manual=line.qr_manual?.[category]?.amount??Math.max(0,paidNow-registered);
 const [separate,keepSeparate]=useState(!!line.qr_manual?.[category]?.separate);
 const sums=(chosen:any)=>{
  const picked=partTotal(chosen),unmatched=separate?manual:Math.max(0,manual-picked);
  return {picked,unmatched,total:registered+unmatched+picked};
 };
 const {picked,unmatched,total}=sums(parts);
 const held:Record<string,number>={},shared:Record<string,any>={};
 for(const l of lines){
  for(const [head,allocations] of Object.entries(l.qr_picks||{})){
   if(l===line&&head===category)continue;
   for(const [id,v] of Object.entries<any>(allocations||{})){
    held[id]=(held[id]||0)+cents(portion(v));
    if(v?.confirmation)shared[id]=v.confirmation;
   }
  }
 }
 const {data,error}=useInbox({supervisor,ulb:ulb||'',scoped:true,start:period[0],end:period[1],status:'remaining',search,page},revision);
 const count=data?data.counts.pending+data.counts.unlinked:0;
 const max=cents(line.amounts[category])-cents(line.details?.cuts?.[category]);
 const room=max-registered-picked-(separate?manual:0);
 const want=Math.max(0,Math.min(room,separate?room:unmatched||room));
 const invalid=!Number.isFinite(total)||total>max;
 /** What adding this QR would do. A payment larger than the expense keeps its remainder on the QR. */
 function row(q:any){
  const known=q.paid!=null||!!shared[q.id];
  const left=q.paid!=null?Math.max(0,q.available-(held[q.id]||0)):shared[q.id]?Math.max(0,cents(shared[q.id].amount)-(held[q.id]||0)):0;
  const draft=drafts[q.id]||{};
  const start=known?Math.min(left,want):validMoney(q.suggested)?cents(q.suggested):want;
  const amount=draft.amount??(start>0?String(start/100):'');
  const typedIn=validMoney(amount)?cents(amount):0;
  const use=Math.min(typedIn,known?left:typedIn,want,validMoney(draft.use)?cents(draft.use):Infinity);
  const problem=amount&&!typedIn?'Enter the amount in numbers, for example 20 or 20.50.'
   :known&&typedIn>left?'Only '+rs(left)+' is left on this QR.'
   :draft.use&&!validMoney(draft.use)?'Check the amount to use on this expense.':'';
  return {known,left,amount,typed:typedIn,use,problem,ready:!problem&&use>0};
 }
 const save=(next:any,done:boolean)=>{const paid=sums(next).total;apply(next,paid?String(paid/100):'',{amount:manual,separate},done)};
 function add(q:any){
  const r=row(q);
  if(!r.ready)return;
  const draft=drafts[q.id]||{},value=String(r.use/100);
  const confirmation=shared[q.id]||{amount:r.amount,reference:draft.reference||'',bank:draft.bank||'',verified:true};
  choose(null);offered.current=null;
  M('QR #'+q.id+' added.');
  save({...parts,[q.id]:q.paid==null?{amount:value,confirmation}:value},r.use>=want);
 }
 const remove=(id:any)=>{const next={...parts};delete next[id];M('');save(next,false)};
 const sameDay=(q:any)=>q.expense_date===line.date;
 const sameAmount=(q:any)=>want>0&&(q.paid!=null?row(q).left===want:cents(q.suggested)===want);
 const otherHead=(q:any)=>!!q.category&&q.category!==category;
 const score=(q:any)=>otherHead(q)?-1:Number(sameDay(q))+2*Number(sameAmount(q));
 const items=[...(data?.items||[])].filter(q=>!(q.id in parts)).sort((a,b)=>score(b)-score(a));
 // Only one QR with this date and this amount is safe to choose for the accountant. Anything else is their choice.
 const sure=items.filter(q=>score(q)===3),best=sure.length===1?sure[0]:null;
 useEffect(()=>{
  if(!data||offered.current===data)return;
  offered.current=data;
  if(selected==null&&best&&want>0)choose(best.id);
 },[data,best,want]);
 const q=items.find(x=>x.id===selected),r=q&&row(q),draft=q&&drafts[q.id]||{};
 const amountBox=React.useRef<HTMLInputElement>(null);
 useEffect(()=>{ // Ready to press Enter at once. On a phone this would only cover the window with the keyboard.
  if(selected==null||selected!==best?.id||matchMedia('(pointer:coarse)').matches)return;
  amountBox.current?.select();
 },[selected]);
 const set=(patch:any)=>edit({...drafts,[q.id]:{...draft,...patch}});
 const enter=(e:React.KeyboardEvent)=>{if(e.key==='Enter'&&!e.nativeEvent.isComposing){e.preventDefault();if(!e.repeat&&q)add(q)}};
 async function upload(e:React.ChangeEvent<HTMLInputElement>){
  const file=e.target.files?.[0];
  e.target.value='';
  if(!file||reading)return;
  const body=new FormData();
  body.set('file',file);body.set('supervisor',String(supervisor||0));body.set('date',line.date||dateStr());body.set('token',crypto.randomUUID());
  Reading(true);Problem('');M('');
  try{const x=await api('qr-inbox',body);S('');P(0);choose(x.id);M('QR #'+x.id+' uploaded. Check the amount the company paid, then add it.');R(n=>n+1)}
  catch(x:any){Problem(x.message)}finally{Reading(false)}
 }
 const covered=max>0&&room<=0&&(separate||!manual||picked>=manual);
 const noPhoto=!separate&&unmatched>0;
 return createPortal(<dialog className="dialog qr-pick" ref={box} aria-label={'Company QR for '+category} onCancel={e=>{e.preventDefault();escape.current()}} onClick={e=>{if(e.target===box.current)close()}}>
  <header><span className="qp-icon" aria-hidden="true"><QrCode size={20}/></span>
   <div><h2>Company QR for {category}</h2><p>{[ddmmyyyy(line.date),line.description!==category&&line.description,'Expense '+rs(max)].filter(Boolean).join(' · ')}</p></div>
   <button type="button" className="iconbtn" aria-label="Close" onClick={close}><X/></button></header>
  <div className="qp-body">
   {saved.map(x=><div className="qp-added" key={'s'+x.id}><Check size={18} aria-hidden="true"/><span><b>QR #{x.id}</b> paid {inr(x.amount)}</span><small>To remove it, open QR payments.</small></div>)}
   {Object.entries<any>(parts).map(([id,v])=><div className="qp-added" key={id}><Check size={18} aria-hidden="true"/>
    <span><b>QR #{id} added</b> · {rs(cents(portion(v)))} on this expense{v?.confirmation&&cents(v.confirmation.amount)>cents(portion(v))?' · company paid '+rs(cents(v.confirmation.amount)):''}</span>
    <button type="button" className="textbtn" aria-label={'Remove QR '+id} onClick={()=>remove(id)}>Remove</button></div>)}
   {manual>0&&<div className="qp-note"><span>{separate?rs(manual)+' was typed without a photo. It is kept as a separate payment.':noPhoto?rs(unmatched)+' was typed without a QR photo. Choose its QR below.':rs(manual)+' was typed first. It is matched to the QR you added.'}</span>
    <button className="textbtn" type="button" disabled={picked>0} onClick={()=>keepSeparate(!separate)}>{separate?'It is the same payment':'It is a different payment'}</button></div>}
   {msg&&<p className="qp-msg" role="status">{msg}</p>}<ErrorText e={problem||error}/>
   {invalid&&<p role="alert" className="fs-red">The company QR amount is more than this expense. Remove a QR or correct the amount.</p>}
   {!covered&&<>
    <div className="qp-head"><b>{items.length||search?'Which QR did the company pay?':'Add the shop’s QR photo'}</b>
     {(search||count>6)&&<input type="search" aria-label="Search remaining QRs" placeholder="Search shop, UPI ID or QR number" value={search} onChange={e=>{S(e.target.value);P(0)}}/>}</div>
    {data?.given_as_advance?.length>0&&<p className="small ap-warn">Already paid as a QR advance, so do not add it here again: {data.given_as_advance.map((g:any)=>`${g.merchant||'QR #'+g.id}, ${rs(g.paid)} (${ddmmyyyy(g.expense_date)})`).join('; ')}.</p>}
    <div className="qp-grid" role="radiogroup" aria-label="QRs of this supervisor">
     {items.map(x=>{const v=row(x);return <div className="qp-cardwrap" key={x.id}><label className={'qp-card'+(x.id===selected?' is-on':'')}>
       <input type="radio" name="company-qr" aria-label={'Choose QR '+x.id} checked={x.id===selected} onChange={()=>{choose(x.id);Plain(null);M('')}}
        onKeyDown={e=>{if(e.key==='Enter'&&x.id===selected)enter(e)}}/>
       <span className="qp-photo"><img src={'/api/qr-inbox/'+x.id+'/image'} alt="" loading="lazy"/></span>
       <b>{x.merchant||x.vpa||x.bank||'No shop name'}</b>
       <span className="qp-when">{ddmmyyyy(x.expense_date)}</span>
       <small>{x.paid!=null?rs(v.left)+' left of '+rs(x.paid):x.suggested?'Printed '+inr(x.suggested):'QR #'+x.id}</small>
       {score(x)===3?<em>Same date and amount</em>:sameDay(x)&&!otherHead(x)?<em className="quiet">Same date</em>:null}
      </label><button type="button" className="qp-zoom" aria-label={'View QR #'+x.id} title="See the photo larger" onClick={()=>Z(x)}><ZoomIn size={16}/></button></div>})}
     {!data&&!error&&<p className="muted">Loading QRs…</p>}
     <label className={'qp-card qp-upload'+(reading?' is-busy':'')}><input type="file" aria-label="Upload QR photo" accept="image/png,image/jpeg,image/webp" disabled={reading} onChange={upload}/>
      <span className="qp-plus" aria-hidden="true"><Upload size={22}/></span><b>{reading?'Reading the photo…':'Upload QR photo'}</b><small>If it is not shown here</small></label>
    </div>
    {data&&!items.length&&search&&<p>No matching QRs.</p>}
    {count>50&&<div className="row gap"><button type="button" className="textbtn" disabled={!page} onClick={()=>P(page-1)}>Previous</button>
     <button type="button" className="textbtn" disabled={(page+1)*50>=count} onClick={()=>P(page+1)}>Next</button></div>}
   </>}
  </div>
  <footer>
   {covered?<><span className="qp-say"><b>The company has paid all of this expense.</b>{!!Object.keys(parts).length&&' Save the lines to keep it.'}</span>
     {!registered&&!Object.keys(parts).length&&<button type="button" className="textbtn danger" onClick={()=>typed('')}>The company did not pay</button>}
     <button type="button" className="primary" onClick={close}>Done</button></>
   :plain!==null?<form onSubmit={e=>{e.preventDefault();e.stopPropagation();if(validMoney(plain)&&cents(plain)<=max){typed(plain);close()}}}>
     <label>Company paid (₹)<input autoFocus inputMode="decimal" aria-label="Company paid without a QR photo" value={plain} onChange={e=>Plain(e.target.value.trim())}/></label>
     <button className="primary" disabled={!validMoney(plain)||cents(plain)>max}>Use this amount</button>
     <button type="button" className="textbtn" onClick={()=>Plain(null)}>Back to QRs</button>
     {validMoney(plain)&&cents(plain)>max&&<small className="fs-red">This is more than the expense, {rs(max)}.</small>}</form>
   :q?<>
     <span className="qp-say"><b>{q.merchant||q.vpa||q.bank||'QR #'+q.id}</b><small>{[q.merchant&&q.vpa,'QR #'+q.id].filter(Boolean).join(' · ')}</small></span>
     <label>{r.known?'Use (₹)':'Company paid (₹)'}<input ref={amountBox} inputMode="decimal" aria-label={(r.known?'Amount to use from QR ':'Amount paid for QR ')+q.id} aria-invalid={!!r.problem} value={r.amount} onChange={e=>set({amount:e.target.value.trim()})} onKeyDown={enter}/></label>
     <button type="button" className="primary" aria-label={'Add QR '+q.id} disabled={!r.ready} onClick={()=>add(q)}>Add this QR <kbd aria-hidden="true">Enter</kbd></button>
     {(r.problem||r.ready&&(r.known?r.left:r.typed)>r.use)&&<small className={'qp-wide'+(r.problem?' fs-red':'')} role={r.problem?'alert':undefined}>{r.problem||rs(r.use)+' goes on this expense. '+rs((r.known?r.left:r.typed)-r.use)+' stays on the QR for another expense.'}</small>}
     {!r.known&&more[q.id]&&<div className="qp-wide qp-more">
      {!q.vpa&&!q.bank&&<label>UPI ID or bank<input aria-label={'UPI ID or bank for QR '+q.id} maxLength={150} placeholder="Optional" value={draft.bank||''} onChange={e=>set({bank:e.target.value})} onKeyDown={enter}/></label>}
      <label>Use on this expense (₹)<input aria-label={'Amount to use from QR '+q.id} inputMode="decimal" placeholder="All it needs" value={draft.use||''} onChange={e=>set({use:e.target.value.trim()})} onKeyDown={enter}/></label></div>}
     <small className="qp-wide qp-foot">Add it only after you see the payment in the company’s payment app. No money is sent from here.
      {!r.known&&!more[q.id]&&<button type="button" className="textbtn" aria-label={'Split QR '+q.id} onClick={()=>showMore({...more,[q.id]:true})}>One QR for two expenses?</button>}</small>
    </>
   :<><span className="qp-say">{max>0?'Choose a QR above, or upload its photo.':'Enter the expense amount first.'}</span>
     {max>0&&!registered&&!Object.keys(parts).length&&<button type="button" className="textbtn" onClick={()=>Plain(want?String(want/100):'')}>No photo? Type the amount</button>}
     {paidNow>0&&!registered&&!Object.keys(parts).length&&<button type="button" className="textbtn danger" onClick={()=>typed('')}>The company did not pay</button>}</>}
  </footer>
  {zoom&&<div className="qp-large" onClick={()=>Z(null)}><img src={'/api/qr-inbox/'+zoom.id+'/image'} alt={'Photo of QR '+zoom.id}/><button type="button" className="soft" autoFocus onClick={()=>Z(null)}>Back</button></div>}
 </dialog>,document.fullscreenElement||document.body);
}

/** Accountants match payments after deciding which claims belong on the final sheet. */
export function ComparisonQr({sheet,assignments,assign}:any){
 const [page,P]=useState(0),[revision,R]=useState(0),[search,S]=useState('');
 const {data,error}=useInbox({supervisor:sheet.supervisor,ulb:sheet.ulb||'',scoped:true,
  start:sheet.period_start,end:sheet.period_end,search,page},revision);
 const [drafts,edit]=useState<any>({});
 const selected=(id:number)=>assignments.find(a=>a.id===id)?.confirmation;
 const info=(id:number)=>selected(id)||drafts[id];
 const limit=(q:any)=>paymentLimit(q,info(q.id));
 const targets=sheet.rows.filter(r=>Number(r.qr_capacity)>0);
 const used=(key:'id'|'row',value:number)=>assignments.reduce((n,a)=>a[key]===value?n+cents(a.amount):n,0);
 const total=assignments.reduce((n,a)=>n+cents(a.amount),0);
 const invalid=assignments.some(a=>{
  const row=targets.find(t=>t.id===a.row),payment=data?.items.find(q=>q.id===a.id);
  return !row||!/^\d+(\.\d{1,2})?$/.test(a.amount)||!cents(a.amount)||used('row',a.row)>cents(row.qr_capacity)
    ||(payment&&used('id',a.id)>limit(payment));
 });
 function pick(q:any,row:number){
  const t=targets.find(r=>r.id===row);
  if(!t)return;
  const linked=used('row',row),manual=Math.max(0,cents(t.qr_manual)-linked);
  const capacity=cents(t.qr_capacity)-linked;
  const amount=Math.min(limit(q)-used('id',q.id),capacity,manual||capacity);
  if(amount>0)assign([...assignments,{id:q.id,row,amount:String(amount/100),
    ...(!q.paid?{confirmation:{...info(q.id),verified:true}}:{})}]);
 }
 const title=(t:any)=>ddmmyyyy(t.date)+' · '+t.category+' · '+(t.uploaded?.description||t.recorded?.description||'Line '+t.id);
 if(data&&!data.counts.total&&!search&&!assignments.length)return null;
 return <section className="qri-picker match-payments" aria-label="Match QR payments">
  <div className="qri-tools">
   <h3>Match QR payments</h3>
   <span>{ddmmyyyy(sheet.period_start)} – {ddmmyyyy(sheet.period_end)}</span>
   <input type="search" aria-label="Search period payments" placeholder="Merchant, UPI ID or bank" value={search} onChange={e=>{P(0);S(e.target.value)}}/>
   <button type="button" className="soft small" onClick={()=>R(x=>x+1)}>Refresh</button>
  </div>
  <p className="muted small">For pending QRs, enter the actual amount paid. Choosing an expense confirms you verified the payment. Adjust the allocation to split it. Save final sheet records selected payments without sending money.</p>
  <ErrorText e={error}/>
  {data&&<div className="dt-wrap"><table className="dt" aria-label="QR payments in expense period">
   <thead><tr><th>QR / date</th><th>Merchant</th><th>Paid</th><th>Available</th><th>Apply to expense</th></tr></thead>
   <tbody>{data.items.map(q=>{
    const left=limit(q)-used('id',q.id);
    const matches=q.paid&&left>0?targets.filter(t=>{
     const linked=used('row',t.id),manual=cents(t.qr_manual)-linked,capacity=cents(t.qr_capacity)-linked;
     return t.date===q.expense_date&&(!q.category||q.category===t.category)&&capacity>=left&&(manual>0?manual:capacity)===left&&!assignments.some(a=>a.row===t.id&&a.id===q.id);
    }):[];
    return <tr key={q.id}>
     <td><a target="_blank" rel="noreferrer" href={'/api/qr-inbox/'+q.id+'/image'}>View QR #{q.id}</a><small>{ddmmyyyy(q.expense_date)}</small></td>
     <td className="qri-payee">{payee(q)}{!q.paid&&q.suggested&&<small>Printed {inr(q.suggested)}</small>}</td>
     <td>{q.paid?rs(q.paid):<PendingPayment q={q} info={info(q.id)} locked={selected(q.id)} edit={v=>edit({...drafts,[q.id]:v})}/>}</td>
     <td>{(q.paid||limit(q))&&Number.isFinite(left)?rs(left):'—'}</td>
     <td>{!q.paid&&!limit(q)?'Enter paid amount':left>0?<>{matches.length===1&&<button type="button" className="soft small" onClick={()=>pick(q,matches[0].id)}>Suggested · {title(matches[0])}</button>}
      {matches.length>1&&<small>Multiple matches · check the receipt</small>}<select aria-label={'Expense for QR '+q.id} value="" disabled={!targets.length} onChange={e=>pick(q,Number(e.target.value))}>
       <option value="">{targets.length?'Choose expense…':'Include expenses above first'}</option>
       {targets.map(t=>{
        const capacity=cents(t.qr_capacity)-used('row',t.id),manual=cents(t.qr_manual)-used('row',t.id);
        return <option key={t.id} disabled={capacity<=0||assignments.some(a=>a.row===t.id&&a.id===q.id)} value={t.id}>{title(t)} · {manual>0?'Match '+rs(manual):rs(capacity)+' left'}</option>
       })}
     </select></>:limit(q)?'Selected':'Linked'}
     {q.links?.map((l,i)=><small key={i}>Sheet #{l.sheet} · {l.category} · {rs(l.paise)}</small>)}</td>
    </tr>
   })}</tbody>
  </table></div>}
  {data&&!data.items.length&&<p>No payments match this search.</p>}
  {data?.counts.total>50&&<div className="qri-tools"><button type="button" className="soft small" disabled={!page} onClick={()=>P(page-1)}>Previous</button>
   Page {page+1} of {Math.ceil(data.counts.total/50)}
   <button type="button" className="soft small" disabled={(page+1)*50>=data.counts.total} onClick={()=>P(page+1)}>Next</button></div>}
  {assignments.map(a=>{
   const t=targets.find(r=>r.id===a.row);
   return <div key={a.id+'-'+a.row} className="qri-option">
    <strong>QR #{a.id}</strong><span>{t?title(t):'Expense removed. Clear this selection.'}</span>
    <input aria-label={'QR '+a.id+' amount for row '+a.row} inputMode="decimal" value={a.amount}
     onChange={e=>assign(assignments.map(p=>p===a?{...a,amount:e.target.value}:p))}/>
    <button type="button" className="textbtn danger" onClick={()=>assign(assignments.filter(p=>p!==a))}>Remove</button>
   </div>
  })}
  {invalid?<p className="error" role="alert">Check the selected expenses and available QR amounts before saving.</p>
   :assignments.length>0&&<strong>Company QR selected {rs(total)}</strong>}
 </section>
}
