import {AccountLink} from './account-link';
import {configuredPeriod} from './periods';
import {PersonDialog} from './field-team';
import React,{useEffect,useState} from 'react';
import {ChevronLeft,ChevronRight} from 'lucide-react';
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
   <thead><tr><th>QR</th>{!field&&<th>Supervisor</th>}<th>Shop</th><th>Paid (₹)</th>{!field&&<th>UTR</th>}<th>Status</th></tr></thead>
   <tbody>{items.map(r=>{
    const entry=entries[r.id]||{},pending=!r.paid&&canWrite&&!field;
    return <tr key={r.id}>
     <td>{field?'#'+r.id:<button className="textbtn" onClick={()=>{E('');view(r)}}>View QR #{r.id}</button>}<small title={'Received '+new Date(r.created).toLocaleString('en-IN',{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'})}>{ddmmyyyy(r.expense_date)}</small></td>
     {!field&&<td><AccountLink id={r.supervisor} name={r.name}/><small title={r.code+(r.pc?', PC '+r.pc:'')}>{r.ulb||r.code}</small></td>}
     <td>{r.merchant||r.vpa||r.bank||'Open the QR to see the shop'}{r.links?.length?', for '+[...new Set(r.links.map(l=>l.category))].join(', '):''}<small>{[r.merchant&&(r.vpa||r.bank),r.suggested&&'QR says '+inr(r.suggested)].filter(Boolean).join(', ')}</small>{r.note&&r.note!=='None'&&<small><b>{r.note}</b></small>}{!r.paid&&repeatOf(r)&&<small className="fs-red">Same shop, supervisor and day as QR #{repeatOf(r).id}{repeatOf(r).paid?' ('+rs(repeatOf(r).paid)+', already recorded)':''}. Check it is not a repeat.</small>}</td>
     <td>{pending?<div className="row gap"><input type="checkbox" aria-label={'Select QR '+r.id} checked={!!entry.selected} onChange={e=>edit(r.id,{selected:e.target.checked})}/>
      <input className="qr-paid" disabled={busy} aria-label={'Paid for QR '+r.id} inputMode="decimal" value={entry.amount||''} placeholder="Amount" onChange={e=>edit(r.id,{amount:e.target.value,selected:!!e.target.value})}
       onKeyDown={e=>{if(e.key==='Enter'){e.preventDefault();const all=Array.from(e.currentTarget.closest('table')!.querySelectorAll<HTMLInputElement>('.qr-paid'));all[all.indexOf(e.currentTarget)+1]?.focus()}}}/></div>:r.paid?rs(r.paid):'—'}</td>
     {!field&&<td>{pending?<input aria-label={'Reference for QR '+r.id} placeholder="Optional" value={entry.reference||''} onChange={e=>edit(r.id,{reference:e.target.value})}/>:r.reference||'—'}</td>}
     <td>{pending?<div className="row gap"><button disabled={busy||!entry.amount} className="soft small" title="Records that this QR was paid. No money moves from here." onClick={()=>confirm([r])}>Confirm paid</button><button className="textbtn" disabled={busy} onClick={()=>dismiss(r.id)}>Dismiss</button></div>:
       !r.paid?'Not paid yet':field?'Paid':<>{r.available?<span className="pill amber">{rs(r.available)} not on a sheet yet</span>:null} {r.links.map((l,i)=><button key={i} className="textbtn" onClick={()=>open(l.sheet)}>On sheet #{l.sheet}: {rs(l.paise)}</button>)}</>}</td>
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
      <label>UTR / reference<input value={entries[preview.id]?.reference||''} placeholder="Optional" onChange={e=>edit(preview.id,{reference:e.target.value})}/></label>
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
const payee=(q:any)=>[q.merchant,q.vpa,q.bank,q.reference].filter(Boolean).join(' · ')||'No payee details · check image';

function PendingPayment({q,info={},edit,locked}:any){
 if(locked)return <span>Company paid {rs(cents(info.amount))} {[info.bank,info.reference].filter(Boolean).join(' · ')}</span>;
 return <div className="qri-payment">
  <label>Actual paid (₹)<input aria-label={'Actual paid for QR '+q.id} inputMode="decimal" value={info.amount||''}
    placeholder="Amount" onChange={e=>edit({...info,amount:e.target.value})}/></label>
  {!q.vpa&&!q.bank&&<label>UPI ID or bank<input aria-label={'UPI ID or bank for QR '+q.id} maxLength={150} placeholder="Optional"
    value={info.bank||''} onChange={e=>edit({...info,bank:e.target.value})}/></label>}
  <label>UTR / reference<input aria-label={'UTR for QR '+q.id} maxLength={100} placeholder="Optional"
    value={info.reference||''} onChange={e=>edit({...info,reference:e.target.value})}/></label>
 </div>
}

export function PaymentPicker({supervisor,ulb,period,category,line,lines,apply,close}:any){
 const [page,P]=useState(0),[revision,R]=useState(0),[upload,U]=useState(false),[msg,M]=useState(''),[search,S]=useState('');
 const [drafts,edit]=useState<any>({}),[more,showMore]=useState<any>({}),[zoom,Z]=useState<any>(null);
 const box=React.useRef<HTMLDivElement>(null),focused=React.useRef(false);
 const parts:any=line.qr_picks?.[category]||{};
 // A value typed on the line may describe the very payment being selected.
 // Preserve register entries and match unlinked amounts before adding new money.
 const registered=cents(line.qr_recorded?.[category]);
 const manual=line.qr_manual?.[category]?.amount??Math.max(0,cents(line.details?.category_qr?.[category])-registered);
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
 /** What pressing Enter on this QR would add. A payment larger than the expense keeps its remainder on the QR. */
 function row(q:any){
  const known=q.paid!=null||!!shared[q.id];
  const left=q.paid!=null?Math.max(0,q.available-(held[q.id]||0)):shared[q.id]?Math.max(0,cents(shared[q.id].amount)-(held[q.id]||0)):0;
  const draft=drafts[q.id]||{};
  const start=known?Math.min(left,want):validMoney(q.suggested)?cents(q.suggested):want;
  const amount=draft.amount??(start>0?String(start/100):'');
  const typed=validMoney(amount)?cents(amount):0;
  const use=Math.min(typed,known?left:typed,want,validMoney(draft.use)?cents(draft.use):Infinity);
  const problem=amount&&!typed?'Enter the amount in numbers, for example 20 or 20.50.'
   :known&&typed>left?'Only '+rs(left)+' is left on this QR.'
   :draft.use&&!validMoney(draft.use)?'Check the amount to use on this expense.':'';
  return {known,left,amount,typed,use,problem,ready:!problem&&use>0};
 }
 const save=(next:any,done:boolean)=>{const paid=sums(next).total;apply(next,paid?String(paid/100):'',{amount:manual,separate},done)};
 function add(q:any){
  const r=row(q);
  if(!r.ready)return;
  const draft=drafts[q.id]||{},value=String(r.use/100);
  const confirmation=shared[q.id]||{amount:r.amount,reference:draft.reference||'',bank:draft.bank||'',verified:true};
  save({...parts,[q.id]:q.paid==null?{amount:value,confirmation}:value},r.use>=want);
  M('QR #'+q.id+' added.');
 }
 const remove=(id:any)=>{const next={...parts};delete next[id];M('');save(next,false)};
 const score=(q:any)=>{const r=row(q);return (q.category&&q.category!==category)?-1:Number(q.expense_date===line.date)+2*Number(q.paid!=null?r.left===want:cents(q.suggested)===want)};
 const items=[...(data?.items||[])].filter(q=>!(q.id in parts)).sort((a,b)=>score(b)-score(a));
 useEffect(()=>{ // Ready to press Enter at once. On a phone this would only cover the list with the keyboard.
  if(focused.current||!data||!items.length||matchMedia('(pointer:coarse)').matches)return;
  focused.current=true;
  box.current?.querySelector<HTMLInputElement>('.qrp-amount input')?.select();
 },[data]);
 const enter=(q:any)=>(e:React.KeyboardEvent)=>{if(e.key==='Enter'&&!e.nativeEvent.isComposing){e.preventDefault();if(!e.repeat)add(q)}};
 return <div className="qri-picker qrp" ref={box} role="group" aria-label={'Company QR for '+category}>
  <div className="qrp-head">
   <div><b>Which QR did the company pay for {category}?</b>
    <small>{max>0?room>0?rs(want)+' left to match. Check the amount, then press Enter.':'This expense is fully covered.':'Enter the expense amount first.'}</small></div>
   <button type="button" className="soft small" onClick={()=>U(!upload)}>{upload?'Hide upload':'+ Upload QR'}</button>
   <button type="button" className="textbtn" onClick={()=>R(x=>x+1)}>Refresh</button>
   <button type="button" className="textbtn" onClick={close}>Close</button>
  </div>
  {upload&&<UploadQr supervisor={supervisor} date={line.date} done={r=>{M('QR #'+r.id+' uploaded. '+(r.date<period[0]||r.date>period[1]?'Its date is outside this period.':'Enter the amount after the company pays.'));U(false);S('');P(0);R(x=>x+1)}}/>}
  {msg&&<p role="status">{msg}</p>}<ErrorText e={error}/>
  {invalid&&<p role="alert" className="fs-red">The company QR amount is more than this expense. Remove a QR or correct the amount.</p>}
  {(search||count>5)&&<input className="qrp-search" type="search" aria-label="Search remaining QRs" placeholder="Search by shop, UPI ID, QR number or reference" value={search} onChange={e=>{S(e.target.value);P(0)}}/>}
  {manual>0&&<div className="qri-tools">
   <span>{separate?'Keeping the '+rs(manual)+' already entered as a separate payment.':'The '+rs(manual)+' already entered on this expense is matched first.'}</span>
   <button className="textbtn" type="button" disabled={picked>0} onClick={()=>keepSeparate(!separate)}>{separate?'Match the entered amount':'This is an additional payment'}</button>
  </div>}
  {Object.entries<any>(parts).map(([id,v])=><div className="qrp-row is-added" key={id}>
   <span className="qrp-tick" aria-hidden="true">✓</span>
   <div className="qrp-payee"><b>QR #{id} added</b><small>{rs(cents(portion(v)))} on this expense{v?.confirmation&&cents(v.confirmation.amount)>cents(portion(v))?' · company paid '+rs(cents(v.confirmation.amount)):''}</small></div>
   <button type="button" className="textbtn" aria-label={'Remove QR '+id} onClick={()=>remove(id)}>Remove</button>
  </div>)}
  {data&&!items.length&&<p>{search?'No matching QRs.':Object.keys(parts).length?'No other QRs left for this period.':'No QRs remaining for this period. You can still type the company QR amount on the expense.'}</p>}
  {items.map(q=>{
   const r=row(q),draft=drafts[q.id]||{},set=(patch:any)=>edit({...drafts,[q.id]:{...draft,...patch}});
   const src='/api/qr-inbox/'+q.id+'/image';
   return <div className="qrp-row" key={q.id}>
    <button type="button" className="qrp-photo" aria-label={'View QR #'+q.id} aria-expanded={zoom===q.id} onClick={()=>Z(zoom===q.id?null:q.id)}><img src={src} alt="" loading="lazy"/></button>
    <div className="qrp-payee"><b>{q.merchant||q.vpa||q.bank||'No shop name · check the photo'}</b>
     <small>{[q.merchant&&q.vpa,'QR #'+q.id].filter(Boolean).join(' · ')}</small>
     <small>{ddmmyyyy(q.expense_date)}{q.expense_date===line.date?<em> Same date</em>:''}{q.paid!=null?' · '+rs(r.left)+' left of '+rs(q.paid)+' paid':q.suggested?' · printed '+inr(q.suggested):''}</small></div>
    <label className="qrp-amount"><span>{r.known?'Use (₹)':'Company paid (₹)'}</span>
     <input inputMode="decimal" aria-label={(r.known?'Amount to use from QR ':'Amount paid for QR ')+q.id} aria-invalid={!!r.problem} placeholder="Amount" value={r.amount} onFocus={e=>e.target.select()}
      onChange={e=>set({amount:e.target.value.trim()})} onKeyDown={enter(q)}/></label>
    <button type="button" className="primary small" aria-label={'Add QR '+q.id} disabled={!r.ready} onClick={()=>add(q)}>Add <kbd aria-hidden="true">Enter</kbd></button>
    {(r.problem||r.ready&&(r.known?r.left:r.typed)>r.use)&&<small className={'qrp-note'+(r.problem?' fs-red':'')} role={r.problem?'alert':undefined}>{r.problem||rs(r.use)+' goes on this expense. '+rs((r.known?r.left:r.typed)-r.use)+' stays on the QR for another expense.'}</small>}
    {!r.known&&(more[q.id]?<div className="qrp-more">
      <label>UTR / reference<input aria-label={'UTR for QR '+q.id} maxLength={100} placeholder="Optional" value={draft.reference||''} onChange={e=>set({reference:e.target.value})} onKeyDown={enter(q)}/></label>
      {!q.vpa&&!q.bank&&<label>UPI ID or bank<input aria-label={'UPI ID or bank for QR '+q.id} maxLength={150} placeholder="Optional" value={draft.bank||''} onChange={e=>set({bank:e.target.value})} onKeyDown={enter(q)}/></label>}
      <label>Use on this expense (₹)<input aria-label={'Amount to use from QR '+q.id} inputMode="decimal" placeholder="All it needs" value={draft.use||''} onChange={e=>set({use:e.target.value.trim()})} onKeyDown={enter(q)}/></label>
     </div>:<button type="button" className="textbtn qrp-addmore" aria-label={'Add UTR or split QR '+q.id} onClick={()=>showMore({...more,[q.id]:true})}>Add UTR or split</button>)}
    {zoom===q.id&&<img className="qrp-zoom" src={src} alt={'Photo of QR '+q.id}/>}
   </div>
  })}
  {count>50&&<div className="qri-tools"><button type="button" className="textbtn" disabled={!page} onClick={()=>P(page-1)}>Previous</button>
   <button type="button" className="textbtn" disabled={(page+1)*50>=count} onClick={()=>P(page+1)}>Next</button></div>}
  <small className="qrp-foot">Add only payments you have seen in the company payment app. No money is sent from here. The payment is recorded when you press “Save expense lines”.</small>
 </div>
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
   <input type="search" aria-label="Search period payments" placeholder="Merchant, UPI ID, bank or reference" value={search} onChange={e=>{P(0);S(e.target.value)}}/>
   <button type="button" className="soft small" onClick={()=>R(x=>x+1)}>Refresh</button>
  </div>
  <p className="muted small">For pending QRs, enter the actual amount paid. Choosing an expense confirms you verified the payment. Adjust the allocation to split it. Save final sheet records selected payments without sending money.</p>
  <ErrorText e={error}/>
  {data&&<div className="dt-wrap"><table className="dt" aria-label="QR payments in expense period">
   <thead><tr><th>QR / date</th><th>Merchant / reference</th><th>Paid</th><th>Available</th><th>Apply to expense</th></tr></thead>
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
