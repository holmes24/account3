import {AccountLink} from './account-link';
import {QrInbox,PaymentPicker,ComparisonQr} from './qr-inbox';
import {CompanyQrAmount,ReviewPanel,LineTools,SheetFacts} from './review-flow';
import {ActionBar,STEP_NAME,Steps,useReview} from './process';
import {STAGE} from './hub';
import React,{useEffect,useMemo,useState} from 'react';
import {plainText} from './plain';
import {ChevronLeft,ChevronRight,MessageCircle,Search,Plus,Check,QrCode,Download,Pencil,UsersRound,Smartphone,X,History,Upload,GitCompare,Printer} from 'lucide-react';
import {api,sum,Modal,FIN,isPayer} from './lib';
import {DataTable,useLoad,Section,Note,ErrorText,Busy,L,inr,Signed,stamp,ddmmyyyy,Pill} from './workbench';
import {FieldTeam} from './field-team';
import {SupervisorLinks,SendBack} from './supervisor-links';
import {WhatsAppInbox} from './whatsapp-inbox';
import {usable,PayPanel,StatePill,STATE_LABEL} from './supervisor-pay';
import {Settlement} from './supervisor-settlement';

/* Field supervisor expense sheets, entered by hand from the paper form. */
const today=()=>{const d=new Date();return [d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-')};
import {expensePeriod,configuredPeriod} from './periods';
const monthRange=()=>expensePeriod(today());
const blankLine=(date='')=>({key:Math.random(),date,description:'',amounts:{},payment_mode:'',note:''});
const DEC=/^\d+(\.\d+)?$/;
const lineTotal=(l:any)=>sum(Object.values(l.amounts||{}).filter(v=>DEC.test(String(v))) as string[]);
const invalidAmounts=(lines:any[])=>lines.some(l=>Object.values(l.amounts||{}).some(v=>v!==''&&!DEC.test(String(v))));
const KM_CATS=['Petrol','Auto'],QTY_CATS=['Room accessories'];
const cutTotal=(l:any)=>sum(Object.values(l.details?.cuts||{}).filter((v:any)=>DEC.test(v)) as any[]);
const BIG=10000;
/** Columns every sheet shows, used or not: the same set as the Excel sheet and print. */
const STD_CATS=['Xerox','Travelling','Petrol','Water bottle','Auto','Hotel / Lodge','Fooding','Other'];
const bigAmounts=(lines:any[])=>lines.flatMap((l:any)=>Object.entries(l.amounts||{}).filter(([_c,v]:any)=>DEC.test(v)&&Number(v)>BIG).map(([c,v]:any)=>`₹${Number(v).toLocaleString('en-IN')} under ${c}${l.date?' on '+ddmmyyyy(l.date):''}`));
const shortMode=(m:string)=>!m?'':/company/i.test(m)?'Paid by company QR':/^own/i.test(m)?'Paid by supervisor (QR/UPI)':m;


// Convert legacy line-wide choices only for categories already present at edit time.
function categoryPayments(line:any){
 if(!line.payment_mode)return line;
 const details={...line.details},qr={...details.category_qr},modes={...details.category_modes};
 for(const [name,value] of Object.entries(line.amounts)){
  if(!Number(value))continue;
  if(/company/i.test(line.payment_mode))qr[name]=value;
  else if(!qr[name])modes[name]=line.payment_mode;
 }
 return {...line,payment_mode:'',details:{...details,category_qr:qr,category_modes:modes}};
}

const validMoney=(v:any)=>DEC.test(String(v))?String(v):'0';
const qrTotal=(l:any)=>sum(Object.values(l.details?.category_qr||{}).map(validMoney));
// The whole line can be marked as paid by the company, or only some of its amounts.
const companyPart=(l:any)=>/company/i.test(l.payment_mode||'')?sum([lineTotal(l),'-'+cutTotal(l)]):qrTotal(l);
const balance=(amount:any,cut:any,qr:any)=>sum([validMoney(amount),'-'+validMoney(cut),'-'+validMoney(qr)]);

function paymentIssue(l:any,c:string){
 const amount=l.amounts[c],cut=l.details?.cuts?.[c],qr=l.details?.category_qr?.[c];
 if((cut&&!DEC.test(cut))||(qr&&!DEC.test(qr)))return 'Use digits and a decimal point.';
 if(Number(cut)>Number(amount))return 'Deduction exceeds the amount.';
 if(Number(balance(amount,cut,qr))<0)return 'Company QR exceeds the amount after deductions.';
 return '';
}
const paymentError=(lines:any[])=>lines.map((l,i)=>{
 const c=Object.keys(l.amounts).find(c=>paymentIssue(l,c));
 return c?'Line '+(i+1)+' · '+c+' · '+paymentIssue(l,c):'';
}).find(Boolean);
const invalidLines=(lines:any[])=>invalidAmounts(lines)||!!paymentError(lines);

function ExpensePicker({rows,groups,selected,onAdd}:any){
 const [term,setTerm]=useState('');
 const [browse,setBrowse]=useState(false);
 const q=term.trim().toLowerCase();
 const available=rows.filter(r=>!selected.includes(r.key));
 const matches=available.filter(r=>[r.key,r.label,r.hindi].join(' ').toLowerCase().includes(q))
  .sort((a,b)=>Number(b.key.toLowerCase()===q)-Number(a.key.toLowerCase()===q));
 const common=[...STD_CATS,'Medical','Train fare'].filter(c=>available.some(r=>r.key===c));
 function choose(c:string){
  setTerm('');setBrowse(false);onAdd(c);
 }
 const chip=(c:string)=><button key={c} type="button" aria-label={'Add '+c} onClick={()=>choose(c)}><Plus size={13}/>{c}</button>;
 if(!available.length)return null;
 return <div className="expense-picker">
  <div className="picker-bar">
   <label><Search size={15}/><input type="search" aria-label="Find expense head" placeholder="Search expenses to add" value={term}
    onChange={e=>setTerm(e.target.value)} onKeyDown={e=>{
     if(e.nativeEvent.isComposing)return;
     if(e.key==='Escape'&&(term||browse)){e.preventDefault();e.stopPropagation();setTerm('');setBrowse(false)}
     if(e.key==='Enter'){e.preventDefault();if(q&&matches.length)choose(matches[0].key)}
    }}/></label>
   <button type="button" className="textbtn" aria-expanded={browse} onClick={()=>{setTerm('');setBrowse(!browse)}}>{browse?'Show less':'Browse all'}</button>
  </div>
  {q?<div className="expense-chips">{matches.length?matches.map(r=>chip(r.key)):<span role="status">No more matching expenses. Check the rows above.</span>}</div>
   :browse||!common.length?<div className="picker-groups">{Object.keys(groups).map((start,i,keys)=>{
     const items=available.filter(r=>r.row>=Number(start)&&r.row<Number(keys[i+1]??Infinity));
     return items.length?<section key={start}><strong>{groups[start]}</strong><div className="expense-chips">{items.map(r=>chip(r.key))}</div></section>:null;
   })}</div>:<div className="expense-chips">{common.map(chip)}</div>}
 </div>;
}

/** The day's date over its column. A date another column already has is taken only when the box is left, so typing never joins two days by accident. */
function DayDate({value,taken,change,...rest}:any){
 const [text,T]=useState(value);
 useEffect(()=>T(value),[value]);
 const leave=()=>{if(text&&text!==value)change(text);else T(value)};
 return <input type="date" {...rest} value={text} onChange={e=>{const v=e.target.value;T(v);if(v&&!taken.includes(v))change(v)}} onBlur={leave} onKeyDown={e=>{if(e.key==='Enter'){e.preventDefault();leave()}}}/>;
}

function LinesGrid({supervisor,ulb,lines:sourceLines,set,categories,modes,period,suggest,heads,readonly=false}:any){
 const lines=readonly?sourceLines:sourceLines.map(categoryPayments);
 const [query,search]=useState('');
 const [filled,filter]=useState(readonly);
 const matrix=React.useRef<HTMLDivElement>(null);
 const [expanded,expand]=useState(false);
 useEffect(()=>{
  const sync=()=>expand(document.fullscreenElement===matrix.current);
  document.addEventListener('fullscreenchange',sync);
  return ()=>document.removeEventListener('fullscreenchange',sync);
 },[]);
 const [compact,setCompact]=useState(!readonly);
 const [selected,selectLine]=useState(0);
 const index=Math.min(selected,lines.length-1);
 const current=lines[index];
 const [legacy,showLegacy]=useState(false);
 const wrap=React.useRef<HTMLDivElement>(null);
 const rows=Object.entries(heads||{}).map(([row,values]:any)=>({row:Number(row),key:values[0],label:values[1],hindi:values[2]}));
 const groups:any={10:'Local travel',14:'Travelling',21:'Stay, water & logistics',32:'Labour',35:'Field supplies & auto',41:'Fooding',45:'Room & other expenses',61:'Additional expense heads'};
 for(const c of categories){
  if(!rows.some(r=>r.key===c)&&(compact||legacy||query||lines.some(l=>l.amounts[c])))rows.push({row:61,key:c,label:c,hindi:''});
 }
 const visible=rows.filter(r=>(!filled||lines.some(l=>Number(l.amounts[r.key])))&&[r.key,r.label,r.hindi].join(' ').toLowerCase().includes(query.trim().toLowerCase()));
 function add(){
  selectLine(lines.length);
  filter(false);search('');
  const last=lines.map(l=>l.date).sort().pop()||'';
  let date=(current||lines[lines.length-1])?.date||period?.[0]||'';
  if(!compact&&last){ // The full sheet has one column for each day, so a new column is the next day.
   const d=new Date(last+'T12:00:00Z');d.setUTCDate(d.getUTCDate()+1);date=d.toISOString().slice(0,10);
   if(period?.[1]&&date>period[1])date='';
  }
  set([...lines,blankLine(date)]);
  requestAnimationFrame(()=>{const el=wrap.current;if(el)el.scrollLeft=el.scrollWidth});
 }
 const sug=(l:any,c:string)=>l.id&&suggest?.[l.id]?.[c];
 const setCut=(i:number,l:any,c:string,v:string)=>{const cuts={...(l.details?.cuts||{}),[c]:v};if(!v)delete cuts[c];upd(i,{details:{...l.details,cuts}})};
 const order=categories;
 const upd=(i:number,patch:any)=>set(i===lines.length?[...lines,{...blankLine(patch.date),...patch}]:lines.map((l:any,j:number)=>j===i?{...l,...patch}:l));
 const totals=Object.fromEntries(order.map((c:string)=>[c,sum(lines.map((l:any)=>DEC.test(l.amounts?.[c]||'')?l.amounts[c]:'0'))]));
 const key=(l:any)=>l.id||l.key;
 /* One column for each day. Every expense stays its own line underneath, so its bill, payment and deduction stay with it. */
 const days:any[]=[];
 lines.forEach((l:any,i:number)=>{const day=l.date&&days.find(d=>d.date===l.date);if(day)day.items.push({l,i});else days.push({key:key(l),date:l.date,items:[{l,i}]})});
 const openDay=days.find(d=>d.items.some((x:any)=>x.i===index));
 const uses=(l:any,c:string)=>c in (l.amounts||{})||!!l.details?.cuts?.[c]||!!l.details?.category_qr?.[c]||(!KM_CATS.some(k=>l.amounts?.[k])&&c==='Auto'&&!!l.details?.km)||(c==='Room accessories'&&!!l.details?.qty);
 const hasBill=(l:any)=>!!(l.bill||l.bills?.length||l.details?.bill_received||l.details?.bill_photos?.length);
 function slots(day:any,c:string){
  const used=day.items.filter(({l}:any)=>uses(l,c));
  if(used.length||readonly)return used;
  // An empty box fills an entry without a bill. If every entry has a bill, it starts a new entry for that day.
  const free=day.items.find(({l}:any)=>!hasBill(l));
  return [free||{l:{...blankLine(day.date),key:'new'},i:lines.length}];
 }
 const nameOf=(l:any,i:number)=>l.description||'Expense '+(i+1);
 const each=(day:any,render:any)=>day.items.map(({l,i}:any)=><div className="day-entry" key={key(l)}>{day.items.length>1&&<small>{nameOf(l,i)}</small>}{render(l,i)}</div>);
 const [choosing,choose]=useState<any>(null);
 /* The QR is added: the next Enter saves the lines. A key held down from adding must not save by itself. */
 const chipOf=(c:string,of:any)=>Array.from(matrix.current?.querySelectorAll<HTMLElement>('.qr-chip')||[]).find(x=>x.dataset.head===c&&x.dataset.line===String(of));
 function afterQr(c:string,of:any){
  // The bar at the bottom stays in view, so saving from there does not lose the place on the sheet.
  const save=!expanded&&matrix.current?.closest('[role=dialog]')?.querySelector<HTMLButtonElement>('.actionbar button[data-save]:not(:disabled)');
  if(save){
   const held=(e:KeyboardEvent)=>{if(e.repeat)e.preventDefault()};
   save.addEventListener('keydown',held);save.addEventListener('blur',()=>save.removeEventListener('keydown',held),{once:true});
   save.focus({preventScroll:true});
  }else chipOf(c,of)?.focus();
 }
 /** The one QR button. It says "Add QR", or what the company already paid. Quick entry and Full sheet both use it. */
 function qrButton(l:any,c:string){
  if(!supervisor)return null;
  const paid=l.details?.category_qr?.[c],ids=[...(l.qr_links?.[c]||[]).map((r:any)=>r.id),...Object.keys(l.qr_picks?.[c]||{})],on=Number(paid)>0;
  const name=ids.length===1?'QR #'+ids[0]:ids.length?ids.length+' QRs':'No photo';
  return <button className={'qr-chip'+(on?ids.length?' is-paid':' is-plain':'')} type="button" data-head={c} data-line={key(l)} disabled={!(Number(l.amounts?.[c])>0)} title={on?'See or change what the company paid':'Choose or upload the QR the company paid'}
   aria-label={on?`Change QR for ${c}: ${inr(paid)}, ${name}`:undefined} onClick={()=>choose({line:key(l),head:c})}>
   {on&&ids.length?<Check size={14}/>:<QrCode size={14}/>}{on?<span>{inr(paid)} <small>{name}</small></span>:'Add QR'}</button>;
 }
 function setPaid(l:any,i:number,c:string,choice:string,value:string){
  const details=l.details||{},qr={...details.category_qr},by={...details.category_modes};
  if(value)qr[c]=value;else delete qr[c];
  if(choice&&!/company/i.test(choice))by[c]=choice;else delete by[c];
  const qr_picks={...l.qr_picks};
  delete qr_picks[c];
  upd(i,{qr_picks,qr_manual:{...l.qr_manual,[c]:undefined},details:{...details,category_qr:qr,category_modes:by}});
 }
 const picking=!readonly&&supervisor&&choosing?lines.findIndex((l:any)=>key(l)===choosing.line&&choosing.head in (l.amounts||{})):-1;
 function qrPicker(l:any,i:number,c:string){
  return <PaymentPicker key={key(l)+c} lines={lines} supervisor={supervisor} ulb={ulb} category={c} period={period} line={l}
   typed={(value:string)=>setPaid(l,i,c,'',value)}
   close={()=>{choose(null);requestAnimationFrame(()=>chipOf(c,key(l))?.focus())}} apply={(parts,paid,manual,done)=>{
    const qr_picks={...l.qr_picks},category_qr={...l.details?.category_qr},category_modes={...l.details?.category_modes};
    if(Object.keys(parts).length)qr_picks[c]=parts;else delete qr_picks[c];
    if(paid)category_qr[c]=paid;else delete category_qr[c];
    delete category_modes[c];
    upd(i,{qr_picks,qr_manual:{...l.qr_manual,[c]:manual},details:{...l.details,category_qr,category_modes}});
    if(done){choose(null);requestAnimationFrame(()=>afterQr(c,key(l)))}
   }}/>;
 }
 const chosen=current?Object.keys(current.amounts):[];
 function addHead(c:string){
  upd(index,{amounts:{...current.amounts,[c]:''}});
  requestAnimationFrame(()=>matrix.current?.querySelector<HTMLInputElement>('.quick-expense:last-child .claim-value')?.focus());
 }
 function removeHead(c:string){
  const amounts={...current.amounts},details={...current.details};
  delete amounts[c];
  for(const field of ['cuts','category_modes','category_qr']){
   details[field]={...details[field]};
   delete details[field][c];
  }
  if(c==='Room accessories')delete details.qty;
  if(c==='Auto')delete details.separate_auto;
  if(c==='Petrol')for(const field of ['pay_km','tracko_km','km_note'])delete details[field];
  if(KM_CATS.includes(c)&&!KM_CATS.some(k=>k in amounts))delete details.km;
  const qr_picks={...current.qr_picks};
  delete qr_picks[c];
  upd(index,{amounts,details,qr_picks,qr_manual:{...current.qr_manual,[c]:undefined}});
 }
 function deduction(l:any,i:number,c:string){
  return <label className="fs-sub fs-cut" title="Amount you cut from this claim (marked in red on paper)"><span>Less</span><input aria-label={c+' deduction, line '+(i+1)} className="num" inputMode="decimal" placeholder="0" value={l.details?.cuts?.[c]||''} onChange={e=>setCut(i,l,c,e.target.value.trim())}/>{Number(sug(l,c))>0&&!l.details?.cuts?.[c]&&<button type="button" className="textbtn small" title="Expense limits suggests this cut" onClick={()=>setCut(i,l,c,String(sug(l,c)))}>{sug(l,c)}?</button>}</label>;
 }
 function renderDetails(l:any,i:number,c:string){
  const fields=<>
    {KM_CATS.includes(c)&&(l.amounts?.[c]||(c==='Auto'&&l.details?.km&&!KM_CATS.some(k=>l.amounts?.[k])))&&<label className="fs-sub"><span>Km</span><input className={'num'+(!l.details?.km?' need':'')} inputMode="decimal" placeholder="km" value={l.details?.km||''} onChange={e=>upd(i,{details:{...l.details,km:e.target.value.trim()}})}/></label>}
    {c==='Petrol'&&l.amounts?.Petrol&&<><label className="fs-sub"><span>Tracko km</span><input className="num" inputMode="decimal" placeholder="Tracko" title="Distance shown in Tracko for this trip" value={l.details?.tracko_km||''} onChange={e=>upd(i,{details:{...l.details,tracko_km:e.target.value.trim()}})}/></label>
     <label className="fs-sub"><span>Km to pay</span><input className="num" inputMode="decimal" placeholder="if told" title="Only when you were told to pay on a different distance" value={l.details?.pay_km||''} onChange={e=>upd(i,{details:{...l.details,pay_km:e.target.value.trim()}})}/></label>
     {l.details?.pay_km&&<label className="fs-sub"><span>Who told</span><input placeholder="e.g. Nilesh sir, call 12/09" value={l.details?.km_note||''} onChange={e=>upd(i,{details:{...l.details,km_note:e.target.value}})}/></label>}</>}
    {QTY_CATS.includes(c)&&(l.amounts?.[c]||l.details?.qty)&&<label className="fs-sub"><span>Qty</span><input className="num" inputMode="decimal" placeholder="units" value={l.details?.qty||''} onChange={e=>upd(i,{details:{...l.details,qty:e.target.value.trim()}})}/></label>}
    {c==='Auto'&&l.amounts?.Auto&&<label className="fs-sub fs-tick"><input type="checkbox" checked={!!l.details?.separate_auto} onChange={e=>upd(i,{details:{...l.details,separate_auto:e.target.checked}})}/><span>Separate auto</span></label>}
    {!compact&&(l.amounts?.[c]||l.details?.cuts?.[c])&&deduction(l,i,c)}
  </>;
  return fields;
 }
 function paymentFields(l:any,i:number,c:string){
  const details=l.details||{}, paid=details.category_qr?.[c]||'';
  if(!compact&&!l.amounts[c]&&!paid)return null;
  const company=modes.find((m:string)=>/company/i.test(m));
  const mode=Number(paid)>0?company:details.category_modes?.[c]||'';
  const partial=Number(paid)>0&&Number(balance(l.amounts[c],details.cuts?.[c],paid))>0;
  const change=(choice:string,value:string)=>setPaid(l,i,c,choice===company?'':choice,value);
  // Full sheet has narrow boxes. Once the company paid, one button says it all.
  if(!compact&&supervisor&&Number(paid)>0)return <div className="cell-pay">{qrButton(l,c)}</div>;
  return <div className={'expense-payment'+(Number(paid)>0?' is-qr':'')}>
    <select title={c+" · Who paid"} aria-label={c+' who paid, line '+(i+1)} disabled={!l.amounts[c]&&!paid} value={partial?'split':mode} onChange={e=>{
     const m=e.target.value;
     const available=balance(l.amounts[c],details.cuts?.[c],0);
     change(m,m===company&&Number(available)>0?available:'');
    }}>
     <option value="">Supervisor</option>
     {partial&&<option value="split" disabled>Partial QR</option>}
     {modes.map((m:string)=><option key={m} value={m}>{m===company?'Company QR':/^own/i.test(m)?'Own QR / UPI':shortMode(m)}</option>)}
     {mode&&!modes.includes(mode)&&<option value={mode}>{mode}</option>}
    </select>
   {!compact&&supervisor?qrButton(l,c):<label title="Enter the amount paid by company QR. Leave blank for no QR payment."><span>{compact?'Company QR':'QR ₹'}</span><input disabled={!l.amounts[c]&&!paid} className="num" aria-label={c+' company QR, line '+(i+1)} inputMode="decimal" placeholder="0" value={paid} onChange={e=>change(mode,e.target.value.trim())}/></label>}
  </div>;
 }
 const [pasteNote,pasteMsg]=useState('');
 const [undoPaste,rememberPaste]=useState<any>(null);
 function pasteCells(e:React.ClipboardEvent,day:any,category:string){
  const raw=e.clipboardData.getData('text/plain').replace(/\r/g,'').replace(/\n+$/,'');
  if(!/[\t\n]/.test(raw))return;
  e.preventDefault();
  const grid=raw.split('\n').map(row=>row.split('\t'));
  const startRow=visible.findIndex(r=>r.key===category),startCol=days.indexOf(day);
  const next=lines.slice(),appended=new Map();
  let count=0;
  for(const [r,row] of grid.entries())for(const [col,cell] of row.entries()){
   const v=cell.trim();
   if(!v)continue;
   const d=days[startCol+col],k=visible[startRow+r]?.key;
   if(!k||!d?.date||!/^\d{1,8}(?:\.\d{1,2})?$/.test(v)){
    pasteMsg('Nothing pasted. Use numbers with up to two decimals within visible rows and dated columns.');return;
   }
   const choices=slots(d,k);
   if(choices.length!==1||choices[0].l.amounts[k]||choices[0].l.details?.category_qr?.[k]||choices[0].l.details?.cuts?.[k]){
    pasteMsg('Nothing pasted. Paste into blank amounts only. Check '+k+' on '+ddmmyyyy(d.date)+'.');return;
   }
   let i=choices[0].i;
   if(i===lines.length){
    if(!appended.has(d)){appended.set(d,next.length);next.push(blankLine(d.date))}
    i=appended.get(d);
   }
   next[i]={...next[i],amounts:{...next[i].amounts,[k]:v}};count++;
  }
  if(count){rememberPaste({before:sourceLines,after:next});set(next);pasteMsg(count+' amounts pasted. Check totals before saving.')}
 }
 function claim(l:any,i:number,c:string,day?:any){
  return <input placeholder="0" onPaste={day?e=>pasteCells(e,day,c):undefined}
    onKeyDown={e=>{if(day&&e.key==='Enter'){
     e.preventDefault();const fields=Array.from(wrap.current?.querySelectorAll<HTMLInputElement>('.claim-value')||[]);
     fields[fields.indexOf(e.currentTarget)+(e.shiftKey?-1:1)]?.focus()
    }}} aria-label={c+' amount, line ' +(i+1)} aria-invalid={!!l.amounts?.[c]&&!DEC.test(l.amounts[c])} className={'num claim-value'+(l.amounts?.[c]&&(!DEC.test(l.amounts[c])||Number(l.amounts[c])>BIG)?' bad':'')} title={DEC.test(l.amounts?.[c]||'')&&Number(l.amounts[c])>BIG?'Large amount: check it against the bill':undefined} inputMode="decimal" value={l.amounts?.[c]||''} onChange={e=>{
     const value=e.target.value.trim(),details={...l.details,category_modes:{...l.details?.category_modes},category_qr:{...l.details?.category_qr}};
     if(!value&&(!compact||!details.category_qr[c])){delete details.category_modes[c];delete details.category_qr[c]}
     upd(i,{date:l.date,amounts:{...l.amounts,[c]:value},details}); // The date matters when this starts a new entry.
    }}/>
 }
 const renderAmount=(day:any,c:string)=>{
  const cells=slots(day,c);
  return <td key={day.key} className={!readonly&&cells.some(({l}:any)=>Number(l.amounts[c]))?'has-value':''}>
   {!cells.length&&'—'}
   {cells.map(({l,i}:any,n:number)=><div className="day-entry" key={n}>
    {cells.length>1&&<small>{nameOf(l,i)}</small>}
    {readonly?<>{l.amounts[c]?inr(l.amounts[c]):'—'}{Number(l.details?.cuts?.[c])>0&&<small className="fs-red">− {inr(l.details.cuts[c])}</small>}<CompanyQrAmount line={l} category={c}/></>
     :<>{claim(l,i,c,day)}{paymentFields(l,i,c)}{renderDetails(l,i,c)}</>}
   </div>)}
  </td>;
 };
 const toPay=(set:any[])=>balance(sum(set.map(lineTotal)),sum(set.map(cutTotal)),sum(set.map(companyPart)));
 const lessens=lines.some((l:any)=>Number(cutTotal(l))>0||Number(companyPart(l))>0);
 const footer=(label:string,of:(set:any[])=>string,minus=false)=><tr><th>{label}</th>{[...days.map(day=>[day.key,day.items.map((x:any)=>x.l)]),['all',lines]].map(([k,set]:any)=><td key={k}>{minus?(Number(of(set))>0?'− '+inr(of(set)):'—'):inr(of(set))}</td>)}</tr>;
 return <div className="expense-matrix" ref={matrix}>
  <div className="row gap wrap matrix-tools">
   {!compact&&<strong>Expense lines</strong>}
   {compact&&document.fullscreenEnabled&&<button type="button" className="soft small" onClick={()=>expanded?document.exitFullscreen():matrix.current?.requestFullscreen()}>{expanded?'Back to bill':'Expand lines'}</button>}
   {!readonly&&!expanded&&<div className="entry-switch">{[true,false].map(mode=><button type="button" key={String(mode)} aria-pressed={compact===mode} onClick={()=>{setCompact(mode);search('');filter(false)}}>{mode?'Quick entry':'Full sheet'}</button>)}</div>}
   {!compact&&<><input aria-label="Find expense head" placeholder="Find an expense head…" value={query} onChange={e=>search(e.target.value)}/>
   <label><input type="checkbox" checked={filled} onChange={e=>filter(e.target.checked)}/> Filled only</label></>}
   {!readonly&&<>{!compact&&<label><input type="checkbox" checked={legacy} onChange={e=>showLegacy(e.target.checked)}/> Additional heads</label>}
    <button type="button" className="soft small" onClick={add}><Plus size={14}/>{compact?'Add line':'Add day'}</button></>}
   {(!compact||lines.length>1)&&<b>Sheet total {inr(sum(lines.map(lineTotal)))}{lessens&&<> · To pay supervisor {invalidLines(lines)?'—':inr(toPay(lines))}</>}</b>}
  </div>
  {!compact&&!readonly&&<div className="paste-info"><small>Paste Excel amounts into blank cells · Enter moves forward · Shift + Enter moves back</small>
    {pasteNote&&<span role="status">{pasteNote}</span>}
    {undoPaste?.after===sourceLines&&<button type="button" className="textbtn" onClick={()=>{set(undoPaste.before);rememberPaste(null);pasteMsg('Paste undone.')}}>Undo paste</button>}
  </div>}
  {compact?<div className="bill-entry">
   {lines.length>1&&<div className="bill-line-tabs" role="group" aria-label="Choose a date">
    {days.map(day=><button type="button" key={day.key} aria-pressed={day===openDay} onClick={()=>{if(day!==openDay)selectLine(day.items[0].i)}}>
     {day.date?ddmmyyyy(day.date):'No date'} · {inr(sum(day.items.map((x:any)=>lineTotal(x.l))))}
    </button>)}
   </div>}
   {openDay?.items.length>1&&<div className="bill-line-tabs day-expenses" role="group" aria-label="Expenses of this date">
    <span>{openDay.items.length} expenses on this date:</span>
    {openDay.items.map(({l,i}:any)=><button type="button" key={key(l)} aria-pressed={index===i} onClick={()=>selectLine(i)}>{nameOf(l,i)} · {inr(lineTotal(l))}</button>)}
   </div>}
   {current?<React.Fragment key={key(current)}>
    <div className="bill-meta">
     <label>Date<input type="date" aria-label={'Date, line '+(index+1)} min={period?.[0]} max={period?.[1]} value={current.date} onChange={e=>upd(index,{date:e.target.value})}/></label>
     <label>Description<input aria-label={'Description, line '+(index+1)} placeholder="Route or purpose" value={current.description} onChange={e=>upd(index,{description:e.target.value})}/></label>
     <label>Remarks<input value={current.note||''} onChange={e=>upd(index,{note:e.target.value})}/></label>
     <label>Narration<input value={current.details?.narration||''} onChange={e=>upd(index,{details:{...current.details,narration:e.target.value}})}/></label>
     {(Number(cutTotal(current))>0||current.details?.cut_reason)&&<label>Deduction reason<input value={current.details?.cut_reason||''} onChange={e=>upd(index,{details:{...current.details,cut_reason:e.target.value}})}/></label>}
     <label><input type="checkbox" checked={!!current.details?.bill_pending} onChange={e=>upd(index,{details:{...current.details,bill_pending:e.target.checked}})}/> Bill to come</label>
     {lines.length>1&&<button type="button" className="textbtn danger" onClick={()=>set(lines.filter((_,i)=>i!==index))}>Remove line</button>}
    </div>
    {chosen.length>0&&<div className="quick-list">
     <div className="quick-labels" aria-hidden="true"><span>Expense</span><span>Amount (₹)</span><span>Less (₹)</span><span>Who paid</span><span>Company QR (₹)</span><span>Balance</span></div>
     {chosen.map(c=>{
      const amount=current.amounts[c],cut=current.details?.cuts?.[c],qr=current.details?.category_qr?.[c];
      const net=balance(amount,cut,qr);
      const problem=paymentIssue(current,c);
      return <div className="quick-expense" key={c}>
       <div className="quick-fields">
        <div className="quick-name"><strong>{c}</strong>{qrButton(current,c)}</div>
        <label><span>Amount (₹)</span>{claim(current,index,c)}</label>
        {deduction(current,index,c)}
        {paymentFields(current,index,c)}
        <b className="quick-net"><span>Balance </span>{problem?'—':inr(net)}</b>
        <button type="button" className="remove-head" title={'Remove '+c} aria-label={'Remove '+c} onClick={()=>removeHead(c)}><X size={16}/></button>
       </div>

       {(KM_CATS.includes(c)||QTY_CATS.includes(c))&&<div className="quick-extra">{renderDetails(current,index,c)}</div>}
      </div>;
     })}
    </div>}
    <ExpensePicker rows={rows} groups={groups} selected={chosen} onAdd={addHead}/>
    <div className="bill-line">
     <span>Submitted <b>{inr(lineTotal(current))}</b></span>
     <span>Deductions <b>{inr(cutTotal(current))}</b></span>
     <span>Company QR <b>{inr(qrTotal(current))}</b></span>
     <span>Balance before advances <b>{invalidLines([current])?'—':inr(balance(lineTotal(current),cutTotal(current),qrTotal(current)))}</b></span>
    </div>
   </React.Fragment>:<p>Use Add line to enter an expense.</p>}
  </div>:<div className="matrix-scroll" ref={wrap}>
   <table aria-label="Expense sheet by date">
    <thead><tr><th scope="row">Date <small>तारीख</small></th>
     {days.map(day=><th key={day.key}>{readonly?ddmmyyyy(day.date):<DayDate aria-label={'Date, line '+(day.items[0].i+1)} value={day.date} min={period?.[0]} max={period?.[1]} taken={days.filter(d=>d!==day).map(d=>d.date)}
       change={(date:string)=>set(lines.map((l:any,j:number)=>day.items.some((x:any)=>x.i===j)?{...l,date}:l))}/>}</th>)}
     <th>Total (₹)</th></tr>
     <tr><th>Details of expenses <small>खर्चों का विवरण</small></th>{days.map(day=><th key={day.key}>{day.items.map(({l,i}:any)=><div className="day-entry day-what" key={key(l)}>
      {readonly?<span>{l.description}</span>:<textarea rows={day.items.length>1?1:2} aria-label={'Description, line '+(i+1)} value={l.description} placeholder="Route or purpose" onChange={e=>upd(i,{description:e.target.value})}/>}
      {day.items.length>1&&<b>{inr(lineTotal(l))}</b>}
      {!readonly&&<button type="button" className="textbtn danger" title={'Remove '+nameOf(l,i)} aria-label={'Remove line '+(i+1)} onClick={()=>set(lines.filter((_,j)=>i!==j))}><X size={14}/></button>}</div>)}</th>)}<th/></tr>
    </thead>
    <tbody>
    {visible.map(({row,key:c,label,hindi},index)=><React.Fragment key={c}>
     {!query&&!filled&&groups[row]&&visible[index-1]?.row!==row&&<tr className="matrix-group"><th>{groups[row]}</th><td colSpan={days.length+1}/></tr>}
     <tr><th scope="row">{label}<small lang="hi">{hindi}</small></th>{days.map(day=>renderAmount(day,c))}<td>{Number(totals[c])?inr(totals[c]):'—'}</td></tr>
    </React.Fragment>)}
    {!visible.length&&<tr><td colSpan={days.length+2}>No matching expense heads</td></tr>}
    <tr><th>Remarks <small>अन्य खर्चों के लिए टिप्पणी</small></th>{days.map(day=><td key={day.key}>{each(day,(l:any,i:number)=>readonly?l.note:<><input aria-label={'Notes, line '+(i+1)} value={l.note} onChange={e=>upd(i,{note:e.target.value})}/><label className="fs-sub fs-tick"><input type="checkbox" checked={!!l.details?.bill_pending} onChange={e=>upd(i,{details:{...l.details,bill_pending:e.target.checked}})}/>Bill to come</label></>)}</td>)}<td/></tr>
    {!readonly&&<tr><th>Narration</th>{days.map(day=><td key={day.key}>{each(day,(l:any,i:number)=><input aria-label={'Narration, line '+(i+1)} value={l.details?.narration||''} onChange={e=>upd(i,{details:{...l.details,narration:e.target.value}})}/>)}</td>)}<td/></tr>}
    <tr><th>Deductions</th>{days.map(day=><td key={day.key}>{day.items.filter(({l}:any)=>cutTotal(l)>0).map(({l,i}:any)=><div className="day-entry" key={key(l)}>{day.items.length>1&&<small>{nameOf(l,i)}</small>}<b className="fs-red">− {inr(cutTotal(l))}</b>{!readonly&&<input placeholder="Reason" value={l.details.cut_reason||''} onChange={e=>upd(i,{details:{...l.details,cut_reason:e.target.value}})}/>}</div>)}</td>)}<td>{inr(sum(lines.map(cutTotal)))}</td></tr>
    </tbody>
    <tfoot><tr><th>Total submitted</th>{days.map(day=><td key={day.key}>{inr(sum(day.items.map((x:any)=>lineTotal(x.l))))}</td>)}<td>{inr(sum(lines.map(lineTotal)))}</td></tr>
     {lessens&&!invalidLines(lines)&&<>
      {lines.some((l:any)=>Number(cutTotal(l))>0)&&footer('Less deductions',set=>sum(set.map(cutTotal)),true)}
      {lines.some((l:any)=>Number(companyPart(l))>0)&&footer('Paid by company QR',set=>sum(set.map(companyPart)),true)}
      {footer('To pay supervisor',toPay)}</>}</tfoot>
   </table>
  </div>}
  {picking>=0&&qrPicker(lines[picking],picking,choosing.head)}
  {!readonly&&<>
  {paymentError(lines)&&<p role="alert" className="error">{paymentError(lines)}</p>}
  {invalidAmounts(lines)&&<p role="alert" className="error">Enter amounts using digits and a decimal point, for example 35.50. Totals exclude entries marked invalid.</p>}
  <p className="muted small">Choose <b>Company QR</b> for full payment or enter the exact QR amount for a split. <b>Less</b> deducts from the claim. The sheet total stays the full bill amount; <b>To pay supervisor</b> is what is left, before advances. Select a suggested deduction to apply it.{!compact&&<> Expenses of the same date share one column. For a second bill of the same kind on one day, use <b>Quick entry</b>, then <b>Add line</b>.</>}</p>
  </>}
 </div>;
}

const cleanLines=(lines:any[])=>lines.filter(l=>l.date||l.description||Object.values(l.amounts||{}).some(Boolean)).map(l=>({id:l.id,qr_picks:l.qr_picks,date:l.date,description:l.description,payment_mode:l.payment_mode,note:l.note,details:Object.fromEntries(Object.entries(l.details||{}).filter(([,v])=>v!==''&&v!==false&&v!==undefined)),amounts:Object.fromEntries(Object.entries(l.amounts||{}).filter(([,v])=>v!==''&&v!==undefined))}));

/** Enter a bill. If the supervisor already has a sheet for the period, the lines are added to it. */
/** Typed names, as on the paper form. Matches a supervisor already saved (same name and PC), else a new one is added on save. */
function WhoFields({opts,who,set,withContact=true}:any){
 const matches=nameMatches(opts,who.name);
 const selected=opts.supervisors.find(s=>s.id===who.supervisor);
 const apply=(s:any)=>set({supervisor:s.id,name:s.name,phone:s.phone||'',ulb:s.ulb||'',pc_name:s.pc_name||''});
 const onName=(name:string)=>{
   const next=nameMatches(opts,name);
   const base=selected?{phone:'',ulb:'',pc_name:''}:who;
   if(next.length===1&&(!base.pc_name||sameName(base.pc_name,next[0].pc_name))){
     const s=next[0];
     set({name,supervisor:s.id,pc_name:s.pc_name||'',phone:s.phone||base.phone,ulb:s.ulb||base.ulb});
   }else set({...base,supervisor:undefined,name});
 };
 return <>
  <div className="fields six">
   <L label="Field supervisor name"><input list="fs-names" value={who.name} onChange={e=>onName(e.target.value)} placeholder="Type the name"/></L>
   {withContact&&<L label="Contact number (optional)"><input value={who.phone} onChange={e=>set({...who,phone:e.target.value})} inputMode="tel"/></L>}
   <L label="ULB"><input list="fs-ulbs" value={who.ulb} onChange={e=>set({...who,ulb:e.target.value})} placeholder="Type the ULB"/></L>
   <L label="Project Coordinator (PC)"><input list="fs-pcs" value={who.pc_name} onChange={e=>set({...who,supervisor:undefined,pc_name:e.target.value,...(selected?{phone:'',ulb:''}:{})})} placeholder="Type the PC's name"/></L>
  </div>
  <datalist id="fs-names">{[...new Set(opts.supervisors.map((x:any)=>x.name))].map((x:any)=><option key={x} value={x}/>)}</datalist>
  {matches.length>1&&<fieldset className="identityChoices"><legend>Supervisors named {who.name.trim()}</legend>
   {matches.map(s=><button type="button" key={s.id} aria-pressed={selected?.id===s.id} onClick={()=>apply(s)}>
    <strong>{s.code}</strong><span>{s.pc_name||'Unassigned coordinator'} · {s.ulb||'ULB unrecorded'}</span></button>)}
  </fieldset>}
  {selected&&<p className="muted small">Selected supervisor · {selected.code}</p>}
 </>;
}
const sameName=(a:string,b:string)=>(a||'').trim().toLowerCase()===(b||'').trim().toLowerCase();
const nameMatches=(opts:any,name:string)=>opts.supervisors.filter(s=>sameName(s.name,name));
const resolveWho=(who:any)=>api('supervisor-expenses/resolve',{supervisor:who.supervisor,fs_name:who.name,pc_name:who.pc_name,ulb:who.ulb,phone:who.phone});
const presetWho=(opts:any,preset:any)=>{
 const s=opts.supervisors.find(s=>s.id===Number(preset?.supervisor));
 return {supervisor:s?.id,name:s?.name||'',phone:s?.phone||'',ulb:s?.ulb||'',pc_name:s?.pc_name||''};
};

const dayMillis=86400000;
function expenseCycle(opts, supervisor, ulb){
 return configuredPeriod(today(),opts?.cycles,supervisor,ulb);
}

function BillForm({opts,close,saved,preset}:any){
 const [start0,end0]=monthRange();
 const [who,Who]=useState<any>(()=>presetWho(opts,preset));
 const [p,P]=useState({period_start:preset?.period_start||start0,period_end:preset?.period_end||end0,submitted_on:today(),bill:''});
 const [lines,setLines]=useState<any[]>([blankLine()]);
 const [existing,X]=useState<any>(null),[err,E]=useState(''),[busy,B]=useState(false);
 const [overlaps,O]=useState<any[]>([]),[into,Into]=useState<string>('');
 const candidates=nameMatches(opts,who.name).filter(s=>!who.pc_name||sameName(s.pc_name,who.pc_name));
 const sup=who.supervisor||(candidates.length===1?candidates[0].id:'');
 useEffect(()=>{
  if(preset?.period_start)return;
  const range=expenseCycle(opts,sup,who.ulb)||monthRange();
  P(prev=>({...prev,period_start:range[0],period_end:range[1]}));
 },[sup,who.ulb]);
 useEffect(()=>{
   let active=true; X(null);O([]);Into('');
   if(sup&&p.period_start&&p.period_end){
     api(`supervisor-expenses/find?supervisor=${sup}&start=${p.period_start}&end=${p.period_end}`).then(r=>{
       if(active){X(r.sheet);O(r.overlaps||[]);Into(r.overlaps?.length?String(r.overlaps[0].id):'')}
     }).catch(()=>{});
   }
   return ()=>{active=false};
 },[sup,p.period_start,p.period_end]);
 const save=async()=>{
  E('');const body:any={...p,lines:cleanLines(lines)};
  if(!who.name.trim()){E("Type the field supervisor's name.");return}
  if(existing)body.version=existing.version;
  else if(overlaps.length){if(into==='separate')body.overlap='separate';else body.into_sheet=Number(into)}
  B(true);try{const w=await resolveWho(who);body.supervisor=w.supervisor;const r=await api('supervisor-expenses',body);saved(r)}catch(x:any){E(x.message)}finally{B(false)}
 };
 return <Modal title="Enter supervisor bill" sub="A bill for the same supervisor and dates goes on the same sheet." onClose={close} wide>
  <div className="pad">
   <WhoFields opts={opts} who={who} set={Who}/>
   <div className="fields six">
    <L label="Expense period from"><input type="date" value={p.period_start} onChange={e=>P({...p,period_start:e.target.value,period_end:e.target.value?expensePeriod(e.target.value)[1]:p.period_end})}/></L>
    <L label="Expense period to"><input type="date" value={p.period_end} onChange={e=>P({...p,period_end:e.target.value})}/></L>
    <L label="Submitted on"><input type="date" value={p.submitted_on} onChange={e=>P({...p,submitted_on:e.target.value})}/></L>
    <L label="Bill reference (optional)"><input value={p.bill} onChange={e=>P({...p,bill:e.target.value})} placeholder="e.g. Bill 2, 15 Nov"/></L>
   </div>
   {existing?<Note kind="warn">This supervisor already has a sheet for this period. These lines will be added to it, and the change is kept in its history.</Note>:overlaps.length?<Note kind="warn"><b>{who.name} already has a sheet for {overlaps.map((o:any)=>`${ddmmyyyy(o.period_start)} to ${ddmmyyyy(o.period_end)}`).join(', ')}, which overlaps these dates.</b> Two sheets for the same days can lead to paying twice. What should happen to these lines?<div className="fs-choice">{overlaps.map((o:any)=><label key={o.id}><input type="radio" checked={into===String(o.id)} onChange={()=>Into(String(o.id))}/> Add them to the sheet for {ddmmyyyy(o.period_start)} to {ddmmyyyy(o.period_end)} (recommended)</label>)}<label><input type="radio" checked={into==='separate'} onChange={()=>Into('separate')}/> Keep a separate sheet for {ddmmyyyy(p.period_start)} to {ddmmyyyy(p.period_end)}</label></div></Note>:who.name.trim()&&<Note>A new sheet will be created for this period.</Note>}
   {bigAmounts(lines).length>0&&<Note kind="warn">Please check {bigAmounts(lines).length===1?'this large amount':'these large amounts'} against the bill: {bigAmounts(lines).join('; ')}. One extra zero is an easy slip (₹1,00,000 instead of ₹10,000).</Note>}
   <LinesGrid supervisor={sup} ulb={who.ulb} heads={opts.form_heads} lines={lines} set={setLines} categories={opts.categories} modes={opts.payment_modes} period={[p.period_start,p.period_end]}/>
   <ErrorText e={err}/>
  </div>
  <footer><button className="soft" onClick={close}>Cancel</button><button className="primary" disabled={busy||invalidLines(lines)} onClick={save}>{busy?'Saving…':existing||(overlaps.length&&into!=='separate')?'Add to existing sheet':'Save sheet'}</button></footer>
 </Modal>;
}

function HistoryList({items}:any){
 return <div>{items.map((h:any,i:number)=>{const d=h.detail||{};return <div key={i} className="history" style={{alignItems:'flex-start'}}><History size={15}/><div style={{flex:1}}>
  <b>{h.event}</b> <span className="muted small">{stamp(h.time)} · {h.actor||'—'}</span>
  {typeof d==='string'?<small>{plainText(d)}</small>:<>
   {d.reason&&<small>Reason: {plainText(d.reason)}</small>}
   {d.bill&&<small>Bill: {d.bill}</small>}
   {d.amount&&<small>{d.lines} line{d.lines>1?'s':''}, {inr(d.amount)}</small>}
   {d.total_before!==undefined&&<small>Total {inr(d.total_before)} → {inr(d.total_after)}</small>}
   {(d.header||[]).map((x:string,j:number)=><small key={'h'+j}>Changed {plainText(x)}</small>)}
   {(d.added||[]).map((x:string,j:number)=><small key={'a'+j}>Added: {plainText(x)}</small>)}
   {(d.changed||[]).map((x:any,j:number)=><small key={'c'+j}>Edited: {plainText(x.before)} → {plainText(x.after)}</small>)}
   {(d.removed||[]).map((x:string,j:number)=><small key={'r'+j}>Removed: {plainText(x)}</small>)}
  </>}
 </div></div>})}</div>;
}

/** Merge this sheet into another sheet of the same supervisor, or delete it (for a test or duplicate sheet). */
function MergeOrDelete({s,id,changed,close,open}:any){
 const [into,I]=useState<string>(s.overlaps?.[0]?String(s.overlaps[0].id):s.others?.[0]?String(s.others[0].id):'');
 const [err,E]=useState('');
 const target=(s.others||[]).find((o:any)=>String(o.id)===into);
 return <div className="panel pad mt">
  <h3>Merge or delete this sheet</h3>
  {s.others?.length>0?<div className="row gap" style={{alignItems:'end',flexWrap:'wrap'}}>
   <L label={`Move all ${s.lines.length} line${s.lines.length===1?'':'s'} of this sheet into`}><select value={into} onChange={e=>I(e.target.value)}>{s.others.map((o:any)=><option key={o.id} value={o.id}>{s.name}'s sheet for {ddmmyyyy(o.period_start)} to {ddmmyyyy(o.period_end)}</option>)}</select></L>
   <Busy cls="soft" label="Merge sheets" run={async()=>{E('');if(!window.confirm(`Move all lines of this sheet (${ddmmyyyy(s.period_start)} to ${ddmmyyyy(s.period_end)}, ${inr(s.total)}) into the sheet for ${ddmmyyyy(target.period_start)} to ${ddmmyyyy(target.period_end)}? This sheet is then removed; the move is kept in the other sheet's history.`))return;
    try{const r=await api(`supervisor-expenses/${id}/merge`,{into:Number(into),version:s.version,into_version:target.version});changed();open(r.id)}catch(x:any){E(x.message)}}}/>
  </div>:s.renamed_pairs?.length?<p className="muted small">Use the merge button at the top of this sheet.</p>:<p className="muted small">{s.name} has no other sheet to merge with.</p>}
  <ErrorText e={err}/>
  <div className="row gap mt"><Busy cls="textbtn danger" label="Delete this sheet" run={async()=>{const reason=window.prompt('Delete this sheet and all its lines? Type the reason (for example "test entry"). It is kept in the audit log.');if(!reason)return;await api(`supervisor-expenses/${id}/delete`,{reason});changed();close()}}/><span className="muted small">For a test or duplicate sheet. Uploaded supervisor sheets are kept.</span></div>
 </div>;
}

/** A line's bill: still to come (with buttons to mark it received), or received later (with the photo). Works on any sheet, even a paid one. */
function BillMark({l,canWrite,changed}:any){
 const d=l.details||{};const [err,E]=useState('');
 const go=async(action:string,ask?:string,need=false)=>{let note='';if(ask){const t=window.prompt(ask);if(t===null)return;note=t.trim();if(need&&note.length<3)return}E('');try{await api(`supervisor-expenses/lines/${l.id}/bill`,{action,note});await changed()}catch(x:any){E(x.message)}};
 const at=React.useContext(Bills);
 return <span className="fs-billmark">
  {d.bill_pending?<span className="pill amber">Bill to come{d.bill_note?': '+d.bill_note:''}</span>
   :d.bill_received?<small className="muted">{String(d.bill_received.note||'').startsWith('No bill:')?d.bill_received.note:<>Bill received later {ddmmyyyy(d.bill_received.date)}{d.bill_received.photo&&<> · <a href={`${at}${d.bill_received.photo}/file`} target="_blank" rel="noopener">photo</a></>}</>}</small>:null}
  {(d.bill_photos||[]).filter((b:any)=>b!==d.bill_received?.photo).map((b:any,i:number)=><small key={b}>{d.bill_received||i>0?' · ':''}<a href={`${at}${b}/file`} target="_blank" rel="noopener">bill photo{(d.bill_photos||[]).length>1?' '+(i+1):''}</a></small>)}
  {canWrite&&<label className="textbtn small fs-quiet" style={{cursor:'pointer'}} title="Upload the bill photo for this line. Amounts do not change."><input type="file" accept="image/*,.pdf" hidden onChange={async e=>{const file=e.target.files?.[0];e.target.value='';if(!file)return;E('');try{const fd=new FormData();fd.append('file',file);await api(`supervisor-expenses/lines/${l.id}/photo`,fd);await changed()}catch(x:any){E(x.message)}}}/>{d.bill_pending?'Upload bill photo':'Add bill photo'}</label>}
  {canWrite&&d.bill_pending&&!d.bill_note&&<button className="textbtn small" onClick={()=>go('pending','Why is the bill not submitted? e.g. hotel will send the GST bill on Monday',true)}>Write the reason</button>}
  {canWrite&&(d.bill_pending?<><button className="textbtn small" onClick={()=>go('received','Bill received. Add a note (optional), e.g. original bill in file 12.')}>Bill received</button><button className="textbtn small" onClick={()=>go('clear','Why will no bill come? e.g. auto, no bill given; PC confirmed.',true)}>No bill will come</button></>
   :!d.bill_received&&<button className="textbtn small fs-quiet" onClick={()=>go('pending','Why is the bill not submitted? e.g. hotel will send the GST bill on Monday',true)}>Bill to come?</button>)}
  {err&&<small className="error">{err}</small>}
 </span>;
}

function BillAmount({line}:any){
 const amount = inr(line.total);
 const bills = line.bills || [];
 const href = (id:number) => `/api/supervisor-expenses/bills/${id}/file`;
 if (!bills.length) return <b>{amount}</b>;
 if (bills.length === 1) return <a href={href(bills[0].id)} target="_blank" rel="noopener" title={`Open bill: ${bills[0].name}`} aria-label={`${amount}, open bill ${bills[0].name} in a new tab`}>{amount}</a>;
 return <details><summary title="Choose a bill" aria-label={`${amount}, choose from ${bills.length} bills`}>{amount}</summary>
  {bills.map((bill:any)=><small key={bill.id}><a href={href(bill.id)} target="_blank" rel="noopener">{bill.name}</a></small>)}
 </details>;
}

/** Advisory only. A paper receipt may already be with Accounts. */
function receiptNotes(lines:any[]){
  const amounts=new Map<string,number[]>(),notes:any[]=[];
  for(const l of lines)for(const [category,v] of Object.entries(l.amounts)){
   if(Number(v)>0)amounts.set(category,[...(amounts.get(category)||[]),Number(v)]);
  }
  const limits=new Map<string,number>();
  for(const [category,values] of amounts){
   if(values.length<5)continue;
   values.sort((a,b)=>a-b);
   const i=Math.floor(values.length/2);
   limits.set(category,(values[i]+values[values.length-1-i])/2);
  }
  for(const l of lines){
   const missing=!l.bills?.length&&!l.details?.bill_received&&!l.details?.bill_pending&&!l.details?.bill_photos?.length;
   const flags:string[]=[];
   for(const [category,v] of Object.entries(l.amounts)){
    const median=limits.get(category);
    if(median&&Number(v)>=3*median)flags.push(category+' '+inr(String(v))+' · typical '+inr(String(median)));
   }
   if(missing||flags.length)notes.push({id:l.id,date:l.date,description:l.description||Object.keys(l.amounts).join(', '),
    total:l.total,high:flags,reason:[...(missing?['No bill photo']:[]),...flags].join(' · ')});
  }
  return notes;
}
function ReceiptChecks({lines}:any){
 const items=useMemo(()=>receiptNotes(lines),[lines]);
 if(!items.length)return null;
 return <details className="ledger-more"><summary>Lines to look at: no bill photo or a high amount ({items.length})</summary>
 <p className="small muted">These lines have no bill photo, or are at least three times the usual amount for that expense on this sheet. The paper bill may already be with Accounts, so check there first. Nothing here changes the payment.</p>
 <DataTable rows={items} pageSize={15} cols={[{key:'date',label:'Date',date:true},{key:'description',label:'Expense'},{key:'total',label:'Claim',money:true},{key:'reason',label:'Check'}]}/></details>
}
/** One table for a sheet that is being checked or paid: every expense once, with its money, its bill and its check. */
function BillList({items,whole,status,edits,fix,changed,remark}:any){
 const can=!!fix,at=React.useContext(Bills);
 // The table looks the same as always. Only the row being changed shows boxes to type in.
 const editing=(id:any)=>can&&(open===id||!!fix.edits[id]);
 useEffect(()=>O(null),[fix?.closed||0]);
 const [open,O]=useState<any>(null);
 const notes=useMemo(()=>new Map<any,string[]>(receiptNotes(items.map((x:any)=>x.l)).map((n:any)=>[n.id,n.high])),[items]);
 items=can?items.map((x:any)=>({...x,saved:x.l,l:fixedLine(x.l,fix.edits[x.l.id])})):items;
 const lines=items.map((x:any)=>x.l);
 const cuts=items.some((x:any)=>editing(x.l.id))||lines.some((l:any)=>Number(cutTotal(l))>0),qrs=lines.some((l:any)=>Number(companyPart(l))>0),less=cuts||qrs;
 const net=(set:any[])=>balance(sum(set.map(lineTotal)),sum(set.map(cutTotal)),sum(set.map(companyPart)));
 const minus=(v:any)=>Number(v)>0?'− '+inr(v):'';
 const days:any[]=[];
 items.forEach((x:any)=>{const day=days.find(d=>d.date===x.l.date);if(day)day.items.push(x);else days.push({date:x.l.date,items:[x]})});
 days.sort((a,b)=>a.date<b.date?-1:a.date>b.date?1:0);
 const cols=5+Number(cuts)+Number(qrs)+Number(less)+Number(edits);
 return <div className="dt-wrap"><table className="dt bill-list" aria-label="Expense lines">
  <thead><tr><th>Date</th><th>Expense</th><th className="num">Claimed</th>{cuts&&<th className="num">Less</th>}{qrs&&<th className="num">Company QR</th>}{less&&<th className="num">To pay</th>}<th>Bill</th><th>Check</th>{edits&&<th aria-label="Bill options"/>}</tr></thead>
  <tbody>{days.map(day=><React.Fragment key={day.date}>{day.items.map(({l,saved,real,flags}:any,i:number)=>{
   const ed=editing(l.id),heads=ed?Object.keys(saved.amounts):Object.keys(l.amounts).filter(c=>Number(l.amounts[c])>0||Number(l.details?.cuts?.[c])>0),d=l.details||{};
   const patch=(x:any)=>fix.set(saved,{description:l.description,amounts:l.amounts,cuts:d.cuts||{},...x});
   const money=(c:string,kind:string,value:any,set:any,first=false)=><label key={c} className="bill-edit">{heads.length>1&&<span>{c}</span>}<input inputMode="decimal" autoFocus={first} aria-label={c+' '+kind+', '+ddmmyyyy(l.date)} value={value??''} placeholder="0" onFocus={e=>e.target.select()} onChange={e=>set(e.target.value.trim())} onKeyDown={e=>{if(e.key==='Enter')fix.save()}}/></label>;
   const extra=[!ed&&l.description,shortMode(l.payment_mode),d.km&&d.km+' km'+(d.tracko_km?` (Tracko ${d.tracko_km} km${d.pay_km?`, paid on ${d.pay_km} km`:''})`:''),d.qty&&'qty '+d.qty,d.separate_auto&&'separate auto',l.note]
    .filter((x,k,all)=>x&&all.indexOf(x)===k&&!(heads.length===1&&x===heads[0])).join(' · ');
   const photos=(l.bills||[]).filter((b:any)=>!(d.bill_photos||[]).includes(b.id)&&b.id!==d.bill_received?.photo);
   const noPhoto=!l.bills?.length&&!d.bill_received&&!d.bill_pending&&!d.bill_photos?.length;
   const links=heads.flatMap(c=>(l.qr_links?.[c]||[]).map((q:any)=>'QR #'+q.id));
   const checks=[...real.map((f:string)=>heads.length===1&&f.startsWith(heads[0]+': ')?f.slice(heads[0].length+2).replace(/^./,c=>c.toUpperCase()):f),...(notes.get(l.id)||[]).map(h=>'High amount: '+h)];
   const on=open===l.id;
   return <React.Fragment key={l.id}><tr className={(checks.length?'fs-flagged':'')+(i?'':' day-start')}>
    {!i&&<td className="bill-day" rowSpan={day.items.length+(day.items.some((x:any)=>x.l.id===open)?1:0)}>{ddmmyyyy(day.date)}{whole&&day.items.length>1&&<small>{day.items.length} bills · {inr(sum(day.items.map((x:any)=>lineTotal(x.l))))}</small>}</td>}
    <td><b>{heads.map(c=>c+(heads.length>1&&!ed?' '+inr(l.amounts[c]):'')).join(', ')||l.description||'—'}</b>{ed&&<input className="bill-desc" aria-label={'Description, '+heads.join(', ')+', '+ddmmyyyy(l.date)} placeholder="Description" value={l.description} onChange={e=>patch({description:e.target.value})} onKeyDown={e=>{if(e.key==='Enter')fix.save()}}/>}{extra&&<small>{extra}</small>}</td>
    <td className="num">{ed?heads.map((c,k)=>money(c,'claimed',l.amounts[c],(v:any)=>patch({amounts:{...l.amounts,[c]:v}}),!k)):can?<button type="button" className="bill-amount" title="Click to change" aria-label={'Change amount '+inr(lineTotal(l))+' of '+heads.join(', ')+', '+ddmmyyyy(l.date)} onClick={()=>O(l.id)}>{inr(lineTotal(l))}</button>:inr(lineTotal(l))}</td>
    {cuts&&<td className="num fs-red" data-label="Less">{ed?heads.map(c=>money(c,'deduction',d.cuts?.[c],(v:any)=>patch({cuts:{...d.cuts,[c]:v}}))):minus(cutTotal(l))}{d.cut_reason&&<small>{d.cut_reason}</small>}</td>}
    {qrs&&<td className="num bill-qr" data-label="Company QR">{minus(companyPart(l))}{links.length>0&&<small>{links.join(', ')}</small>}</td>}
    {less&&<td className="num" data-label="To pay"><b>{inr(net([l]))}</b></td>}
    <td>{photos.map((b:any,k:number)=><a className="bill-open" key={b.id} href={`${at}${b.id}/file`} target="_blank" rel="noopener">Open bill{photos.length>1?' '+(k+1):''}</a>)}{noPhoto&&<span className="bill-none">No photo</span>}
     {!on&&<><BillMark l={l} canWrite={false} changed={changed}/><LineTools l={l} status={status} canWrite={false} changed={changed}/>{remark&&<button type="button" className="textbtn small" onClick={()=>remark(ddmmyyyy(l.date)+' '+(heads.join(', ')||l.description))}>Write remark</button>}</>}</td>
    <td className="fs-check">{checks.length?checks.map((t:string,k:number)=><span key={k} className="fs-flag">⚠ {t}</span>):<span className="fs-ok">✓ OK</span>}{flags.length>real.length&&<small className="muted">Paid in cash, not QR</small>}</td>
    {edits&&<td className="bill-act"><button type="button" className="textbtn small" aria-expanded={on} aria-label={(on?'Close':'Change')+' bill of '+(heads.join(', ')||l.description)+', '+ddmmyyyy(l.date)} onClick={()=>O(on?null:l.id)}>{on?'Close':'Change'}</button></td>}
   </tr>{on&&<tr className="bill-tools"><td colSpan={cols-1}><BillMark l={l} canWrite={edits} changed={changed}/><LineTools l={l} status={status} canWrite={edits} changed={changed}/></td></tr>}</React.Fragment>;
  })}</React.Fragment>)}</tbody>
  {whole&&<tfoot><tr><td colSpan={2}>Sheet total</td><td className="num">{inr(sum(lines.map(lineTotal)))}</td>{cuts&&<td className="num" data-label="Less">{minus(sum(lines.map(cutTotal)))}</td>}{qrs&&<td className="num" data-label="Company QR">{minus(sum(lines.map(companyPart)))}</td>}{less&&<td className="num" data-label="To pay">{inr(net(lines))}</td>}<td colSpan={2+Number(edits)}>{less?'To pay is before advances and holds':''}</td></tr></tfoot>}
 </table></div>;
}
/** One bill with the corrections typed so far. */
const fixedLine=(l:any,p:any)=>p?{...l,description:p.description,amounts:p.amounts,details:{...l.details,cuts:p.cuts}}:l;

/** Where bill photos open from: a coordinator reads them through their own address. */
const Bills=React.createContext('/api/supervisor-expenses/bills/');
export function SheetView({id,initialLines="all",opts,close,changed,addBill,canWrite,upload,compare,reopen,user,team=false}:any){
 const from=team?'team/expenses/':'supervisor-expenses/';
 const [s,err,load]=useLoad<any>(from+id);
 const [ups]=useLoad<any>(team?null:'supervisor-expenses/uploads?sheet='+id);
 const [edit,Ed]=useState<any>(null);
 // While a sheet is with this person for checking, its bills are corrected in the Checking part of the sheet.
 const rv=useReview('expense',id,s?.version),review=s?.pay?.status==='Submitted'?rv.d:null;
 const proposed=Object.keys(review?.proposal||{}).length>0;
 const canCorrect=canWrite&&!!review?.can?.correct&&(review.turn||user?.role==='Verifier')&&review.editable?.length>0&&!proposed;
 const [fixes,Fixes]=useState<any>({}),[fixError,FixError]=useState(''),[fixing,Fixing]=useState(false),[closed,Closed]=useState(0);
 const same=(a:any,b:any)=>[...new Set([...Object.keys(a||{}),...Object.keys(b||{})])].every(c=>String(a?.[c]||'')===String(b?.[c]||''));
 const setFix=(l:any,p:any)=>{FixError('');Fixes((all:any)=>{const next={...all};
  if(p.description===l.description&&same(p.amounts,l.amounts)&&same(p.cuts,l.details?.cuts))delete next[l.id];else next[l.id]=p;return next})};
 const fixCount=canCorrect?Object.keys(fixes).length:0;
 const saveFixes=async()=>{if(!fixCount||fixing)return;
  const bad=s.lines.filter((l:any)=>fixes[l.id]).map((l:any)=>fixedLine(l,fixes[l.id]));
  if(invalidLines(bad)){FixError(paymentError(bad)||'Type amounts with digits only, for example 150 or 150.50.');return}
  FixError('');Fixing(true);
  try{const tidy=(m:any)=>Object.fromEntries(Object.entries(m||{}).filter(([,v])=>String(v)!==''));
   await api(`review/expense/${id}/lines`,{version:s.version,edits:Object.fromEntries(Object.entries(fixes).map(([k,p]:any)=>[k,{description:p.description,amounts:tidy(p.amounts),cuts:tidy(p.cuts)}]))});
   Fixes({});Closed(n=>n+1);await load();changed()}catch(x:any){FixError(x.message)}finally{Fixing(false)}};
 const leave=()=>{if(!fixCount||window.confirm('Your bill changes are not saved. Close without saving?'))close()};
 const [draftLines,DraftLines]=useState<any[]|null>(null),[lineError,LineError]=useState('');
 useEffect(()=>{if(s?.pay?.status==='Draft')DraftLines(s.lines.map((l:any)=>({...l,amounts:{...l.amounts},details:{...l.details,cuts:{...l.details?.cuts}}})))},[s]);
 // Keep unfinished edits in this tab only. A new server version must never inherit an old draft.
 const draftKey=s&&user?.id?'fl-edit:'+user.id+':'+s.supervisor+':'+id+':'+s.version:'';
 const [backup,Backup]=useState<any>(null),[cached,Cached]=useState(false);
 useEffect(()=>{
  Backup(null);Cached(false);
  if(!draftKey||!canWrite||s?.pay?.status!=='Draft')return;
  try{const copy=JSON.parse(sessionStorage.getItem(draftKey)||'null');
   if(copy?.modified===s.modified&&Array.isArray(copy.lines))Backup(copy.lines);
  }catch{}
 },[draftKey,s,canWrite]);
 function updateLines(next:any[]){
  setDirty(true);DraftLines(next);Backup(null);
  if(draftKey)try{
   sessionStorage.setItem(draftKey,JSON.stringify({modified:s.modified,lines:next}));Cached(true)
  }catch{Cached(false)}
 }
 function forgetDraft(){Backup(null);Cached(false);try{sessionStorage.removeItem(draftKey)}catch{}}
 const [lineFilter,setLineFilter]=useState(initialLines);
 const billPicker=React.useRef<HTMLInputElement>(null);
 const [billActive,setBillActive]=useState(false),[saving,Saving]=useState(false),[dirty,setDirty]=useState(false);
 const [notice,notify]=useState('');
 useEffect(()=>setDirty(false),[s]);
 const [e2,E2]=useState('');
 if(!s)return <Modal title="Supervisor expense sheet" onClose={close} wide><div className="pad">{err?<ErrorText e={err}/>:'Loading…'}</div></Modal>;
 const used=opts.categories.filter((c:string)=>STD_CATS.includes(c)||Number(s.category_totals[c])>0);
 const suggest:any={};Object.entries(s.checks?.lines||{}).forEach(([lid,rs]:any)=>rs.forEach((r:any)=>{if(Number(r.over)>0){(suggest[lid]=suggest[lid]||{})[r.category]=r.over}}));
 const ADV='Auto was not paid by QR (QR is preferred).';
 const reviewedLines=s.lines.map((l:any)=>{
   const ck=s.checks?.lines?.[l.id]||[];
   const flags=ck.flatMap((c:any)=>[...(Number(c.over)>0&&!l.details?.cuts?.[c.category]?[`${c.category}: the limit allows ${inr(c.eligible)}, so cut ${inr(c.over)} unless there is a reason.`]:[]),...c.issues]);
   return {l,flags,real:flags.filter((f:string)=>f!==ADV)};
 });
 const exceptions=reviewedLines.filter(item=>item.real.length);
 const pendingBills=reviewedLines.filter(item=>item.l.details?.bill_pending);
 const drafting=canWrite&&s.pay?.status==='Draft';
 const visibleLines=lineFilter==='flagged'?exceptions:lineFilter==='bills_awaited'?pendingBills:reviewedLines;
 const startEdit=()=>Ed({h:{period_start:s.period_start,period_end:s.period_end,submitted_on:s.submitted_on,name:s.name,phone:s.phone,ulb:s.ulb,pc_name:s.pc_name,note:s.note,reason:''},lines:s.lines.map((l:any)=>({...l,key:l.id}))});
 const saveEdit=async()=>{E2('');try{await api('supervisor-expenses/'+id,{...edit.h,version:s.version,lines:cleanLines(edit.lines)});Ed(null);await load();changed()}catch(x:any){E2(x.message)}};
 const undoLines=()=>{forgetDraft();DraftLines(s.lines);setDirty(false);LineError('')};
 const saveLines=async()=>{if(saving)return;LineError('');Saving(true);try{await api('supervisor-expenses/'+id,{period_start:s.period_start,period_end:s.period_end,submitted_on:s.submitted_on,name:s.name,phone:s.phone,ulb:s.ulb,pc_name:s.pc_name,note:s.note,reason:'Edited expense lines directly',version:s.version,lines:cleanLines(draftLines||s.lines)});forgetDraft();await load();changed()}catch(x:any){LineError(x.message)}finally{Saving(false)}};
 // The steps at the top and the bar at the bottom: where the sheet is, and the one thing to do now.
 const again=async()=>{await load();changed()};
 const act=(action:string)=>async(note='')=>{await api(`supervisor-expenses/${id}/action`,{action,note,version:s.version});await again()};
 const settled=s.pay?.status==='Approved'&&!Number(s.pay.approved_amount)&&!Number(s.pay.paid);
 const state=s.pay?.status==='Approved'&&(s.pay.state==='Paid'||settled)?'Paid':s.pay?.status||'Draft';
 const minus=Number(s.settlement?.excess)>0,payer=canWrite&&isPayer(user),toPay=()=>document.getElementById('sheet-pay')?.scrollIntoView({behavior:'smooth',block:'start'});
 const lastPaid=(s.pay?.payments||[]).filter((x:any)=>!x.reversed).slice(-1)[0];
 const actions=<ActionBar fix={canCorrect?{count:fixCount,text:review.turn?undefined:'Save the changes. The sheet stays with junior accounts for the first check, then it comes to you.',error:fixError,busy:fixing,save:saveFixes,undo:()=>{Fixes({});FixError('');Closed(n=>n+1)}}
   :drafting&&dirty&&!edit?{count:1,title:'Your changes are not saved yet',text:cached?'They are kept in this tab. Save them to update the sheet.':'Save them to update the sheet.',label:'Save now',error:lineError,busy:saving||invalidLines(draftLines||s.lines),working:saving,save:saveLines,undo:undoLines}:null} rv={rv} user={user} state={state} changed={again}
  send={canWrite&&state==='Draft'?{why:dirty?'Press “Save expense lines” first.':s.pay.blockers.join(' '),bank:!usable(s.pay.bank)&&Number(s.checks?.payable_total)>0?{text:`No bank account is chosen for ${s.name}.`,go:payer?()=>{const x=document.getElementById('sheet-pay');x?.scrollIntoView({behavior:'smooth',block:'center'});(x?.querySelector('select[data-nobank]') as HTMLElement|null)?.focus({preventScroll:true})}:null}:null,
   run:async(bank_note='')=>{await api(`supervisor-expenses/${id}/action`,{action:'Submit',bank_note,version:s.version});await again()}}:null}
  approve={user?.role==='Signatory'?{label:minus?`Approve (nothing to pay, supervisor owes ${inr(s.settlement.excess)})`:`Approve ${inr(s.checks?.payable_total)}`,run:act('Approve')}:null}
  pay={payer&&user?.duties?.pay&&state==='Approved'?{amount:inr(s.pay.balance),run:toPay}:null}
  menu={canWrite?[
   state==='Submitted'&&{label:'Return to draft',help:'To add or remove a bill, or change a date. All checks start again.',ask:'Why is it going back to draft?',run:act('Return')},
   state==='Rejected'&&{label:'Return to draft',help:'Open this sheet again.',ask:'Why is this sheet being reopened?',run:act('Return')},
   payer&&s.pay?.status==='Approved'&&!Number(s.pay.paid)&&{label:'Cancel approval and return to draft',help:'All checks start again.',ask:'Why is it going back to draft?',run:act('Return')},
   state==='Submitted'&&{label:'Reject this sheet',help:'Nothing is paid.',danger:true,ask:'Why is it rejected?',run:act('Reject')}]:[]}/>;
 return <Modal title={`${s.name} · ${ddmmyyyy(s.period_start)} to ${ddmmyyyy(s.period_end)}`} sub={[`Supervisor ID ${s.supervisor_code}`,s.ulb||'No ULB',s.pc_name?'PC '+s.pc_name:'No PC',s.phone||'No contact number',s.submitted_on?'Form submitted '+ddmmyyyy(s.submitted_on):''].filter(Boolean).join(' · ')} onClose={leave} wide>
  <Bills.Provider value={team?'/api/team/bills/':'/api/supervisor-expenses/bills/'}><div className="pad">
   {edit?<>
    <div className="fields six">
     <L label="Name"><input value={edit.h.name} onChange={e=>Ed({...edit,h:{...edit.h,name:e.target.value}})}/></L>
     <L label="Contact"><input value={edit.h.phone} onChange={e=>Ed({...edit,h:{...edit.h,phone:e.target.value}})}/></L>
     <L label="ULB"><input list="fs-ulbs" value={edit.h.ulb} onChange={e=>Ed({...edit,h:{...edit.h,ulb:e.target.value}})}/></L>
     <L label="Project Coordinator (PC)"><input list="fs-pcs" value={edit.h.pc_name} onChange={e=>Ed({...edit,h:{...edit.h,pc_name:e.target.value}})}/></L>
     <L label="Submitted on"><input type="date" value={edit.h.submitted_on} onChange={e=>Ed({...edit,h:{...edit.h,submitted_on:e.target.value}})}/></L>
     <L label="Period from"><input type="date" value={edit.h.period_start} onChange={e=>Ed({...edit,h:{...edit.h,period_start:e.target.value}})}/></L>
     <L label="Period to"><input type="date" value={edit.h.period_end} onChange={e=>Ed({...edit,h:{...edit.h,period_end:e.target.value}})}/></L>
     <L label="Sheet note"><input value={edit.h.note} onChange={e=>Ed({...edit,h:{...edit.h,note:e.target.value}})}/></L>
     <L label="Reason for change"><input value={edit.h.reason} onChange={e=>Ed({...edit,h:{...edit.h,reason:e.target.value}})} placeholder="e.g. bill amount corrected"/></L>
    </div>
    <p className="muted small">Name, contact, ULB and PC here change this sheet only. To change the supervisor everywhere, use “PCs and field supervisors”.</p>
    <LinesGrid supervisor={s.supervisor} ulb={edit.h.ulb} heads={opts.form_heads} lines={edit.lines} set={(l:any)=>Ed({...edit,lines:l})} categories={opts.categories} modes={opts.payment_modes} period={[edit.h.period_start,edit.h.period_end]} suggest={suggest}/>
    {Object.keys(suggest).length>0&&<button className="soft small" onClick={()=>Ed({...edit,lines:edit.lines.map((l:any)=>{const g=suggest[l.id];if(!g)return l;const cuts={...(l.details?.cuts||{})};Object.entries(g).forEach(([c,v]:any)=>{if(!cuts[c])cuts[c]=String(v)});return {...l,details:{...l.details,cuts,cut_reason:l.details?.cut_reason||'As per expense limits'}}})})}>Use all suggested cuts</button>}
    <ErrorText e={e2}/>
    <div className="row gap mt"><button className="primary" disabled={invalidLines(edit.lines)} onClick={saveEdit}>Save changes</button><button className="soft" onClick={()=>{Ed(null);E2('')}}>Cancel</button></div>
   </>:<>
    <Steps rv={rv} state={state} paid={lastPaid&&{at:lastPaid.paid_on,by:lastPaid.author_name}}/>
    {s.pay?.status==='Rejected'&&<Note kind="warn">Rejected: {s.pay.status_note}</Note>}
    {s.pay?.status==='Draft'&&s.pay.status_note&&<Note kind="warn">Returned to draft: {s.pay.status_note}</Note>}
    <div className="sheetbar"><span>Claimed <b>{inr(s.total)}</b></span>{Number(s.settlement?.deductions)>0&&<span>Cut <b>{inr(s.settlement.deductions)}</b></span>}<span>To pay <b><Signed v={minus?'-'+s.settlement.excess:s.checks?.payable_total}/></b></span>
     {s.pay?.status!=='Draft'&&<span className="tools"><a className="soft small" href={`/api/${from}${id}/xlsx`}><Download size={14}/>Excel</a><a className="soft small" target="_blank" rel="noopener" href={`/api/${from}${id}/print`}><Printer size={14}/>Print</a></span>}</div>
    {canCorrect&&<p className="muted small">To correct a bill, press Change beside it or click its amount.</p>}
    {canWrite&&proposed&&<Note>The coordinator proposed deductions. Decide them under Remarks below.</Note>}
    {canWrite&&s.pay?.status==='Draft'&&<div className="row gap" style={{marginBottom:12}}>
     <button className="soft" onClick={()=>addBill({supervisor:s.supervisor,period_start:s.period_start,period_end:s.period_end})}><Plus size={14}/>Add another bill</button>
     <button className="soft" onClick={()=>upload({supervisor:s.supervisor,period_start:s.period_start,period_end:s.period_end})}><Upload size={14}/>Compare with supervisor's sheet</button>
     <details className="menu"><summary className="soft">More actions</summary><div><button onClick={startEdit}><Pencil size={14}/>Edit sheet details</button><a href={`/api/supervisor-expenses/${id}/xlsx`}><Download size={14}/>Download Excel</a><a target="_blank" rel="noopener" href={`/api/supervisor-expenses/${id}/print`}><Printer size={14}/>Print sheet</a></div></details>
    </div>}
    {canWrite&&s.renamed_pairs?.map((pair:any)=><Note key={pair.source+'-'+pair.target} kind="warn">
     <b>Two drafts for {s.name} in this period.</b> The sheet for {pair.source_code} still belongs to {pair.original}. Check both drafts for duplicate bills before merging.
     <Busy cls="soft small" label={`Merge ${pair.source_code} into ${pair.target_code}`}
      confirm={`Confirm these expenses belong to ${s.name} (${pair.target_code}). Move all saved bills and deductions from ${pair.original} (${pair.source_code}) and remove the empty draft? Both supervisor profiles will remain.`}
      run={async()=>{const r=await api(`supervisor-expenses/${pair.source}/merge`,{into:pair.target,version:pair.version,into_version:pair.into_version,confirm_move:pair});changed();if(Number(id)===r.id)load();else reopen(r.id)}}/>
    </Note>)}
    {drafting&&exceptions.length>0&&<div className="wb-note warn checkbox-list" role="note"><b>{exceptions.length} line{exceptions.length===1?' needs':'s need'} checking</b><ul>{exceptions.map(({l,real}:any)=><li key={l.id}><b>{ddmmyyyy(l.date)} · {Object.entries(l.amounts).map(([c,v]:any)=>`${c} ${inr(v)}`).join(', ')}</b>{l.description?` (${l.description})`:''}: {real.map((f:string)=>{const only=Object.keys(l.amounts);return only.length===1&&f.startsWith(only[0]+': ')?f.slice(only[0].length+2).replace(/^./,c=>c.toUpperCase()):f}).join(' ')}</li>)}</ul>Nothing is cut by itself. To cut an amount, type it in the Less box under that amount.{s.checks.provisional?' Some limits are still waiting for the project manager under Expense limits.':''}</div>}
    {s.overlaps?.length>0&&<Note kind="warn"><b>{s.name} has another sheet for overlapping dates: {s.overlaps.map((o:any)=>`${ddmmyyyy(o.period_start)} to ${ddmmyyyy(o.period_end)}`).join(', ')}.</b> Merge them below so the same expenses are not paid twice.</Note>}
    {s.note&&<Note>{s.note}</Note>}
    {!team&&(drafting||(['Accounts','Verifier'].includes(user?.role)&&s.pay?.status==='Submitted'))&&!!(s.qr_inbox?.pending||s.qr_inbox?.unallocated)&&<Note kind="warn">{[s.qr_inbox.pending&&`${s.qr_inbox.pending} shop QR${s.qr_inbox.pending===1?' is':'s are'} not paid yet`,s.qr_inbox.unallocated&&`${inr((s.qr_inbox.unallocated/100).toFixed(2))} paid by QR is not on a sheet yet`].filter(Boolean).join(', and ')} for these dates. {drafting?'Press “Add QR” beside the expense it was for.':'Open QR payments to link them.'}</Note>}
    {drafting&&<ReceiptChecks lines={s.lines}/>}
    <div className="auditFilter"><h3>Expense lines</h3><div role="group" aria-label="Filter expense lines">{[['all','All lines',reviewedLines.length],['flagged','To check',exceptions.length],['bills_awaited','Bills to come',pendingBills.length]].map(([key,label,count])=><button key={key} className="soft" aria-pressed={lineFilter===key} onClick={()=>setLineFilter(key)}>{label} ({count})</button>)}
      {canWrite&&s.pay?.status==='Draft'&&<button type="button" className="soft" disabled={billActive} onClick={()=>dirty?notify("Save expense lines before uploading a bill."):billPicker.current?.click()}><Upload size={14}/>Upload bill</button>}
    </div></div>
    {notice&&<p role="status" className="wb-note">{notice}</p>}
    {canWrite&&s.pay?.status==='Draft'&&<DraftBill sheet={s} opts={opts} picker={billPicker} active={setBillActive} clear={()=>notify('')} done={async message=>{
      notify(message);setLineFilter('all');await load();changed();
    }}/>}
    {lineFilter!=='all'&&!visibleLines.length&&<p role="status">No lines match this filter.</p>}
    {canWrite&&s.pay?.status==='Draft'&&lineFilter==='all'?<>
     <div inert={billActive}>
     {backup&&<div className="paste-info">Unfinished edits from this tab
       <button className="soft small" onClick={()=>updateLines(backup)}>Restore edits</button>
       <button className="textbtn" onClick={forgetDraft}>Discard backup</button></div>}
     <LinesGrid supervisor={s.supervisor} ulb={s.ulb} heads={opts.form_heads} lines={draftLines||s.lines} set={updateLines} categories={opts.categories} modes={opts.payment_modes} period={[s.period_start,s.period_end]} suggest={suggest}/>
     <div className="row gap mt"><button className="primary" disabled={saving||invalidLines(draftLines||s.lines)} onClick={saveLines}>Save expense lines</button>{dirty&&<><small role="status">{cached?'Draft kept in this tab · Save to update the sheet':'Unsaved edits'}</small>
     <button type="button" className="textbtn" onClick={undoLines}>Undo unsaved edits</button></>}</div></div>
     {(s.lines||[]).length>0&&<details className="mt" open={(s.lines||[]).some((l:any)=>l.details?.bill_faulty||l.details?.narration)}><summary><b>Bill checks: mark a bill faulty or add a narration</b> <span className="muted small">(saved lines only: press Save expense lines first if you changed anything above; amounts are not changed here)</span></summary>
      <div className="dt-wrap"><table className="dt"><thead><tr><th>Date</th><th>Description</th><th className="num">Total</th><th>Bill check</th></tr></thead><tbody>
       {(s.lines||[]).map((l:any)=><tr key={l.id}><td>{ddmmyyyy(l.date)}</td><td>{l.description||'—'}</td><td className="num">{inr(l.total)}</td><td><LineTools l={l} status={s.pay?.status||s.status} canWrite={canWrite} changed={async()=>{await load();changed()}}/></td></tr>)}
      </tbody></table></div></details>}
    </>:visibleLines.length>0&&<>
     <BillList key={lineFilter} items={visibleLines} whole={lineFilter==='all'} status={s.pay?.status||s.status} remark={s.pay?.status==='Submitted'&&rv.d?.can?.remark?(row:string)=>{rv.Ask({kind:rv.d.kinds[0],text:'',row_ref:row});setTimeout(()=>document.getElementById('sheet-remarks')?.scrollIntoView({behavior:'smooth',block:'center'}),50)}:null} edits={canWrite&&s.pay?.status!=='Rejected'} fix={canCorrect?{edits:fixes,set:setFix,save:saveFixes,closed}:null} changed={async()=>{await load();changed()}}/>
     {exceptions.length>0&&<p className="muted small">⚠ lines are above a limit or need a look. Nothing is cut by itself.{s.checks.provisional?' Some limits are still waiting for the project manager under Expense limits.':''}</p>}</>}
    <div id="sheet-money" className="sheetmoney">
    <Settlement s={s} id={id} canWrite={canWrite} team={team} holds={!!rv.d?.can?.hold} user={user} changed={async()=>{await load();changed()}}/>
    {s.pay?.status!=='Draft'&&<ReviewPanel rv={rv} user={user} changed={again}/>}
    {!team&&(s.pay?.status==='Approved'||(payer&&(s.pay?.status!=='Submitted'||['Accounts','Verifier'].includes(user?.role))))&&<div id="sheet-pay"><PayPanel s={s} id={id} user={user} canWrite={canWrite} compare={compare} changed={again}/></div>}
    </div>
    <SheetFacts s={s} id={id} canWrite={canWrite} changed={async()=>{await load();changed()}}/>
    <details className="fold"><summary>Category totals</summary>
    <div className="fs-cats">{used.map((c:string)=><div key={c} className={Number(s.category_totals[c])>0?'':'muted'}><span>{c}</span><b>{inr(s.category_totals[c])}</b></div>)}<div className="fs-grand"><span>Grand total</span><b>{inr(s.total)}</b></div></div></details>
    {canWrite&&s.pay?.status==='Draft'&&<MergeOrDelete s={s} id={id} changed={changed} close={close} open={reopen}/>}
    {ups?.items?.length>0&&(()=>{const row=(x:any)=><div key={x.id} className="history"><GitCompare size={15}/><div style={{flex:1}}><b>{x.file_name}</b> <span className="muted small">uploaded {stamp(x.received)}{x.settled_at?' · final sheet saved '+stamp(x.settled_at):''}</span></div>{upPill(x.status)}<button className="textbtn small" onClick={()=>compare(x.id)}>Open comparison</button></div>;
     const [latest,...older]=ups.items;return <><h3 className="mt">Supervisor's uploaded sheet</h3>{row(latest)}{older.length>0&&<details className="mt"><summary className="muted small">Earlier uploads ({older.length}) — kept for reference</summary>{older.map(row)}</details>}</>})()}
    <details className="fold"><summary>History</summary><HistoryList items={s.history}/></details>
    {actions}
   </>}
  </div></Bills.Provider>
 </Modal>;
}

/** Upload the supervisor's own Excel sheet. It is kept as received and compared with what is recorded. */
function UploadForm({opts,preset,close,saved}:any){
 const [who,Who]=useState<any>(()=>presetWho(opts,preset));
 // No dates are filled in: the current cycle is easily left as it is for an older sheet.
 const [p,P]=useState({period_start:preset?.period_start||'',period_end:preset?.period_end||''});
 const [file,F]=useState<File|null>(null),[err,E]=useState(''),[busy,B]=useState(false);
 const go=async()=>{E('');if(!who.name.trim()||!file){E("Type the field supervisor's name and choose the file.");return}
  if(!p.period_start||!p.period_end){E('Choose the first and the last date written on the sheet.');return}
  B(true);let sup='';try{sup=String((await resolveWho(who)).supervisor)}catch(x:any){E(x.message);B(false);return}
  const fd=new FormData();fd.append('supervisor',sup);fd.append('period_start',p.period_start);fd.append('period_end',p.period_end);fd.append('file',file);
  B(true);try{const r=await api('supervisor-expenses/uploads',fd);saved(r.id,r.photo&&{id:r.photo,sup_name:who.name,guess:{period_start:p.period_start,period_end:p.period_end}})}catch(x:any){E(x.message)}finally{B(false)}};
 return <Modal title="Upload supervisor's expense sheet" sub="Choose the dates written on the sheet. It is then compared with our record." onClose={close} wide>
  <div className="pad">
   <WhoFields opts={opts} who={who} set={Who} withContact={false}/>
   <div className="fields six">
    <L label="Expense period from"><input type="date" value={p.period_start} onChange={e=>P({...p,period_start:e.target.value,period_end:e.target.value?expensePeriod(e.target.value)[1]:p.period_end})}/></L>
    <L label="Expense period to"><input type="date" value={p.period_end} onChange={e=>P({...p,period_end:e.target.value})}/></L>
    <L label="Photo, PDF or Excel of the sheet" wide><input type="file" accept="image/jpeg,image/png,image/webp,.pdf,.xlsx,.xls,.csv" onChange={e=>F(e.target.files?.[0]||null)}/></L>
   </div>
   <p className="muted small">Photo or PDF: it is read in the background, then the comparison opens. Excel: compared at once. It needs a Date column, and either a column for each expense or Category and Amount columns.</p>
   <ErrorText e={err}/>
  </div>
  <footer><button className="soft" onClick={close}>Cancel</button><button className="primary" disabled={busy} onClick={go}>{busy?'Uploading…':'Upload and compare'}</button></footer>
 </Modal>;
}

const UP_PILL:any={Settled:['good','Final sheet saved'],Replaced:['grey','Replaced by a later upload'],Returned:['red','Sent back to supervisor'],Open:['amber','To decide'],Reading:['blue','Reading the photo…'],Photo:['amber','Photo to check']};
const upPill=(st:string)=>{const [t,l]=UP_PILL[st]||['grey',st];return <span className={'pill '+t}>{l}</span>};
const KIND_TONE:any={'Likely':'blue','Match':'good','Amount differs':'amber','Only in upload':'blue','Only in records':'red','Outside period':'grey'};
const KIND_LABEL:any={'Likely':'Probably the same','Match':'Same','Amount differs':'Different amount','Only in upload':'Only on supervisor\'s sheet','Only in records':'Not on supervisor\'s sheet','Outside period':'Outside the period'};
const CHOICE_LABEL:any={keep:'Keep',exclude:'Leave out',recorded:'Use our amount',uploaded:'Use supervisor\'s amount',custom:'Type the amount',include:'Add to final sheet'};
const CHOICES:any={'Match':['keep','exclude'],'Amount differs':['recorded','uploaded','custom','exclude'],'Only in upload':['include','exclude'],'Only in records':['include','exclude'],'Outside period':['exclude']};

function CompareView({id,close,changed,canWrite,openSheet,fixPhoto}:any){
 const [allocations,assign]=useState<any[]>([]);
 const [d,err,load]=useLoad<any>('supervisor-expenses/uploads/'+id);
 const [x,X]=useState<any>(null);const data=x||d;
 const [kind,K]=useState(''),[e2,E2]=useState(''),[reason,R]=useState(''),[draft,Dr]=useState<any>({});
 const send=async(body:any)=>{E2('');try{X(await api(`supervisor-expenses/uploads/${id}/decide`,body))}catch(e:any){E2(e.message)}};
 const decide=(decisions:any)=>send({decisions});
 if(!data)return <Modal title="Compare supervisor sheet" onClose={close} wide><div className="pad">{err?<ErrorText e={err}/>:'Loading…'}</div></Modal>;
 const open=data.status==='Open'&&canWrite,paper=data.sheet_photo;
 // Rows that are probably one expense are shown, counted and confirmed as one row.
 const joined=(r:any)=>r.group&&!r.apart;
 const units=data.rows.filter((r:any,i:number)=>!joined(r)||data.rows.findIndex((o:any)=>o.group===r.group)===i)
  .map((r:any)=>{if(!joined(r))return {...r,show:r.kind};const all=data.rows.filter((o:any)=>o.group===r.group);
   const done=all.every((o:any)=>o.decision);
   return {...r,show:done?'Match':'Likely',decision:done,ours:all.filter((o:any)=>o.recorded),theirs:all.filter((o:any)=>o.uploaded)}});
 const undecided=units.filter((r:any)=>!r.decision).length;
 const likely=units.filter((r:any)=>r.show==='Likely');
 const rowsShown=units.filter((r:any)=>!kind||r.show===kind||(kind==='Undecided'&&!r.decision));
 const used=data.categories.filter((c:string)=>(!paper&&STD_CATS.includes(c))||Number(data.recorded_totals[c])||Number(data.uploaded_totals[c])||Number(data.final_totals[c]));
 const pending=(k:string)=>data.rows.filter((r:any)=>r.kind===k&&!r.decision&&!joined(r));
 // An amount the reader was not sure of is never accepted in bulk. A person compares it with the photo first.
 const clear=(k:string)=>pending(k).filter((r:any)=>!r.uploaded?.unsure);
 const unsure=data.rows.filter((r:any)=>r.uploaded?.unsure&&r.kind!=='Match'&&!r.decision&&!joined(r)).length;
 const bulk=(k:string,choice:string)=>decide(Object.fromEntries((choice==='recorded'?pending(k):clear(k)).map((r:any)=>[r.id,{choice}])));
 const diff=(r:any)=>r.recorded&&r.uploaded?sum([r.uploaded.amount,'-'+r.recorded.amount]):'';
 return <Modal title={`${data.supervisor_name} · ${ddmmyyyy(data.period_start)} to ${ddmmyyyy(data.period_end)}`} sub={`${data.from_link?`Supervisor's sheet received ${stamp(data.received)}`:`Supervisor's file ${data.file_name}, uploaded ${stamp(data.received)} by ${data.uploader_name||'—'}`} · ${data.status==='Settled'?'Final sheet saved':data.status==='Replaced'?'Replaced by a later upload':data.status==='Returned'?'Sent back to supervisor':'Waiting for your decisions'}`} onClose={close} wide>
  <div className={paper?'photosheet ps-compare':'pad'}>{paper&&<PaperPhoto bill={paper}/>}<div className="ps-side">
   {data.stale&&<Note kind="warn">The recorded expenses changed after this sheet was uploaded. Compare again before settling (this clears the decisions). {open&&<Busy cls="textbtn" label="Compare again" run={async()=>{X(await api(`supervisor-expenses/uploads/${id}/recompare`,{}));assign([])}}/>}</Note>}
   <div className="comparisonHead"><div><h3>Comparison progress</h3><p role="status">{units.length-undecided} of {units.length} rows decided · {inr(data.final_total)} {undecided?'in decided rows':'final sheet total'}</p></div>
    {paper?open&&fixPhoto&&<button className="soft" onClick={()=>fixPhoto({id:paper,sup_name:data.supervisor_name,guess:{period_start:data.period_start,period_end:data.period_end}})}><Pencil size={14}/>Correct what was read</button>
     :<a className="soft" href={`/api/supervisor-expenses/uploads/${id}/file`}><Download size={14}/>Supervisor’s original file</a>}</div>
   {open&&(data.photo_notes||[]).map((n:string)=><Note key={n} kind="warn">{n}</Note>)}
   {open&&unsure>0&&<Note kind="warn">{unsure} amount{unsure===1?' was':'s were'} not read clearly from the photo. Compare {unsure===1?'it':'them'} with the photo before you decide. If one is wrong, press “Correct what was read”.</Note>}
   <div className="row gap" style={{marginBottom:10}}>
    {[['','All',units.length],...Object.keys(KIND_LABEL).map(k=>[k,KIND_LABEL[k],units.filter((r:any)=>r.show===k).length]).filter(x=>x[2]>0),['Undecided','Still to decide',undecided]].map(([k,l,n]:any)=><button key={l} className={'soft small'+(kind===k?' selected':'')} onClick={()=>K(k)}>{l} <b>{n}</b></button>)}
   </div>
   {open&&likely.length>0&&<div className="likely"><div><b>{likely.length} {likely.length===1?'difference is':'differences are'} probably the same expense, written differently</b><small>Check the rows marked “Probably the same”. If you agree, our bill is kept and the supervisor's amount is not added again.</small></div>
    {likely.length>1&&<Busy cls="primary" label={`All ${likely.length} are the same`} run={()=>send({same:likely.map((r:any)=>r.group)})}/>}</div>}
   <div className="dt-wrap dt-cards fs-sheet"><table className="dt"><thead><tr><th>Date</th><th>Result</th><th>Our records (bills)</th><th className="num">Our amount</th>{!paper&&<th>Supervisor's sheet</th>}<th className="num">Supervisor's amount</th><th className="num">Difference</th><th>Final decision</th></tr></thead>
    <tbody>{rowsShown.map((r:any)=>{const dec=r.decision||{};const dd=draft[r.id]??dec.amount??'';
     if(r.ours){
      const days=(l:any[])=>[...new Set(l.map((o:any)=>o.date))].map(ddmmyyyy).join(', '),heads=(l:any[])=>[...new Set(l.map((o:any)=>o.category))].join(', ');
      const d1=days(r.ours),d2=days(r.theirs),h1=heads(r.ours),h2=heads(r.theirs),amounts=(l:any[],k:string)=>l.length>1?<>{inr(sum(l.map((o:any)=>o[k].amount)))}<small>{l.map((o:any)=>inr(o[k].amount)).join(' + ')}</small></>:inr(l[0][k].amount);
      const done=!!r.decision,name=h1+' on '+d1;
      return <tr key={'g'+r.group} className={done?'':'fs-undecided'}>
       <td data-label="Date">{d1}<small>{h1}</small></td>
       <td data-label="Result"><span className={'pill '+(done?'good':'blue')}>{done?'Same':KIND_LABEL.Likely}</span><small className="why">{r.why}</small></td>
       <td data-label="Our records">{r.ours.map((o:any)=>o.recorded.description).filter(Boolean).join(' + ')||'—'}{r.ours.some((o:any)=>o.recorded.protected)&&<small>Already on another sheet</small>}</td>
       <td data-label="Our amount" className="num">{amounts(r.ours,'recorded')}</td>
       {!paper&&<td data-label="Supervisor’s sheet">{r.theirs.map((o:any)=>o.uploaded.description).filter(Boolean).join(' + ')||'—'}{(d2!==d1||h2!==h1)&&<small>{[d2!==d1&&d2,h2!==h1&&h2].filter(Boolean).join(' · ')}</small>}
        {r.theirs.flatMap((o:any)=>o.uploaded.photos||[]).map((p:number)=><a key={p} className="linklike small" style={{marginRight:8}} href={`/api/supervisor-expenses/bills/${p}/file`} target="_blank" rel="noopener">See bill</a>)}</td>}
       <td data-label="Supervisor’s amount" className="num">{amounts(r.theirs,'uploaded')}{paper&&(d2!==d1||h2!==h1)&&<small>{[d2!==d1&&d2,h2!==h1&&h2].filter(Boolean).join(' · ')}</small>}</td>
       <td data-label="Difference" className="num">{inr('0')}</td>
       <td data-label="Final decision">{!open?(done?'Our record kept':'—'):done?<span className="row gap">Our record kept <button className="textbtn small" aria-label={'Undo: '+name} onClick={()=>send({undo:[r.group]})}>Undo</button></span>
        :<span className="row gap"><button className="primary small" aria-label={'Same: '+name} onClick={()=>send({same:[r.group]})}>Same</button><button className="soft small" aria-label={'Not the same: '+name} onClick={()=>send({apart:[r.group]})}>Not the same</button></span>}</td>
      </tr>}
     return <tr key={r.id} className={!r.decision?'fs-undecided':''}>
     <td data-label="Date">{ddmmyyyy(r.date)}<small>{r.category}</small></td><td data-label="Result"><span className={'pill '+KIND_TONE[r.kind]}>{KIND_LABEL[r.kind]}</span>{open&&r.apart&&<Busy cls="textbtn small" label="Join again" run={()=>send({undo:[r.group]})}/>}</td>
     <td data-label="Our records">{r.recorded?<>{r.recorded.description||'—'}<small>{r.recorded.source&&('Sheet #'+r.recorded.source+' ('+r.recorded.source_status+') ')}{r.recorded.payment_mode}</small></>:'—'}</td><td data-label="Our amount" className="num">{r.recorded?inr(r.recorded.amount):'—'}</td>
     {!paper&&<td data-label="Supervisor’s sheet">{r.uploaded?<>{r.uploaded.description||'—'}<small>{[data.from_link?'':'Excel row '+r.uploaded.row,r.uploaded.payment_mode,r.uploaded.details?.km&&r.uploaded.details.km+' km',r.uploaded.details?.bill_pending?'Bill will come later':r.uploaded.note].filter(Boolean).join(' · ')}</small>{(r.uploaded.photos||[]).map((p:number,i:number)=><a key={p} className="linklike small" style={{marginRight:8}} href={`/api/supervisor-expenses/bills/${p}/file`} target="_blank" rel="noopener">See bill{r.uploaded.photos.length>1?' '+(i+1):''}</a>)}</>:'—'}</td>}<td data-label="Supervisor’s amount" className="num">{r.uploaded?inr(r.uploaded.amount):'—'}{paper&&r.uploaded?.payment_mode&&<small>{r.uploaded.payment_mode}</small>}{r.uploaded?.unsure&&r.kind!=='Match'&&<small className="warn">Check with the photo</small>}</td>
     <td data-label="Difference" className="num">{diff(r)?inr(diff(r)):''}</td>
     <td data-label="Final decision">{r.recorded?.protected?'Accounted for on original sheet':open?<span className="row gap"><select aria-label={'Decision for '+r.category+' on '+ddmmyyyy(r.date)} value={dec.choice||''} onChange={e=>decide({[r.id]:e.target.value?{choice:e.target.value,amount:e.target.value==='custom'?(dd||r.uploaded?.amount):undefined}:null})}>{!r.decision&&<option value="">Choose…</option>}{CHOICES[r.kind].map((c:string)=><option key={c} value={c}>{CHOICE_LABEL[c]}</option>)}</select>
      {dec.choice==='custom'&&<input aria-label="Custom final amount" className="fs-amt" inputMode="decimal" value={dd} onChange={e=>Dr({...draft,[r.id]:e.target.value})} onBlur={()=>draft[r.id]!==undefined&&decide({[r.id]:{choice:'custom',amount:draft[r.id],note:dec.note}})}/>}</span>
      :<span>{r.decision?CHOICE_LABEL[r.decision.choice]+(r.decision.choice==='custom'?' '+inr(r.decision.amount):''):'—'}</span>}</td>
    </tr>})}</tbody></table></div>
   {open&&<div className="row gap mt"><span className="muted small">Apply to remaining undecided rows:</span>
    {pending('Amount differs').length>0&&<><button className="soft small" onClick={()=>bulk('Amount differs','recorded')}>Different amounts: use ours</button>
    {clear('Amount differs').length>0&&<button className="soft small" onClick={()=>bulk('Amount differs','uploaded')}>Different amounts: use supervisor's</button>}</>}
    {clear('Only in upload').length>0&&<button className="soft small" onClick={()=>bulk('Only in upload','include')}>Add remaining supervisor-only lines</button>}
    {pending('Only in records').length>0&&<button className="soft small" onClick={()=>bulk('Only in records','include')}>Keep remaining records missing from their sheet</button>}</div>}
   {open&&!data.stale&&<ComparisonQr sheet={data} assignments={allocations} assign={assign}/>}
   <ErrorText e={e2}/>
   <h3 className="mt">Totals by category</h3>
   <div className="dt-wrap"><table className="dt"><thead><tr><th></th>{used.map((c:string)=><th key={c} className="num">{c}</th>)}<th className="num">Total</th></tr></thead><tbody>
    <tr><td>Our records (bills)</td>{used.map((c:string)=><td key={c} className="num">{inr(data.recorded_totals[c])}</td>)}<td className="num"><b>{inr(data.recorded_total)}</b></td></tr>
    <tr><td>Supervisor's sheet</td>{used.map((c:string)=><td key={c} className="num">{inr(data.uploaded_totals[c])}</td>)}<td className="num"><b>{inr(data.uploaded_total)}</b></td></tr>
    <tr className="fs-final"><td><b>Final sheet{undecided?' (so far)':''}</b></td>{used.map((c:string)=><td key={c} className="num"><b>{inr(data.final_totals[c])}</b></td>)}<td className="num"><b>{inr(data.final_total)}</b></td></tr>
   </tbody></table></div>
   <div className="row gap mt">
    {open&&<><input aria-label="Final sheet note" placeholder="Note (optional), e.g. checked with PC" value={reason} onChange={e=>R(e.target.value)} style={{minWidth:260}}/>
     <Busy label={data.stale?'Compare again first (see the top)':undecided?`Decide ${undecided} more row${undecided>1?'s':''} first`:'Save final sheet'} disabled={!!undecided||data.stale} run={async()=>{await api(`supervisor-expenses/uploads/${id}/settle`,{reason,qr_allocations:allocations});await load();X(null);changed()}}/></>}
    {data.status==='Settled'&&!data.sheet&&<Note>Comparison complete. These bills are accounted for on their original sheets. Additional payable: {inr(0)}.</Note>}
    {data.status==='Settled'&&data.sheet&&<div className="fs-next"><div><b>✓ Comparison done.</b> Final sheet saved on {stamp(data.settled_at)}: {inr(data.final?.total)}. The supervisor's expense sheet now shows these final lines.<small>Next step: open the expense sheet and press <b>Send for approval</b>.</small></div>{data.sheet&&openSheet&&<button className="primary" onClick={()=>openSheet(data.sheet)}>Go to the expense sheet →</button>}</div>}
    {open&&data.from_link&&<SendBack path={`supervisor-submissions/expenses/${id}/return`} done={async()=>{await load();X(null);changed()}}/>}
    {data.status==='Returned'&&<Note kind="warn">Sent back to the supervisor{data.returned_note?': “'+data.returned_note+'”':''}. Their corrected sheet will come as a new one.</Note>}
    {data.status==='Replaced'&&<Note kind="warn">A later upload of this sheet replaced this one, so nothing needs deciding here. It is kept for reference.</Note>}
   </div>
  </div></div>
 </Modal>;
}

const REVIEW_QUEUES=[
 {key:'mine',label:'Your turn'},
 {key:'all', label:'All sheets'}, {key:'flagged', label:'To check'},
 {key:'bills_awaited', label:'Bills to come'}, {key:'open_uploads', label:'To compare'},
 {key:'overlaps', label:'Dates overlap'}
];
export function SupervisorExpenses({user,initialOpen,onInitialOpenHandled}:any){
 const canWrite=FIN.includes(user?.role);
 const [opts,_e,loadOpts]=useLoad<any>('supervisor-expenses/options');
 const [pc,Pc]=useState('');
 const [st,St]=useState('');
 const [scope,Scope]=useState('accounts'),[range,Range]=useState(['','']);
 const [allDates,setAllDates]=useState(true);
 const [cycleMessage,setCycleMessage]=useState('');
 function editPeriod(next:string[]){
  Range(next);
  setAllDates(!next.some(Boolean));
  setCycleMessage('');
 }
 const supervisor=scope.startsWith('sup:')?scope.slice(4):'';
 const [ulb,setUlb]=useState('');
 const [includeArchived,setIncludeArchived]=useState(false);
 const [lookup,setLookup]=useState('');
 const viewKey='fl-view-expenses:'+user?.id;
 const [savedView,saveView]=useState<any>(()=>{try{return JSON.parse(localStorage.getItem(viewKey)||'null')}catch{return null}});
 function pinView(){
  const v={pc,st,scope,range,allDates,ulb,lookup};
  try{localStorage.setItem(viewKey,JSON.stringify(v));saveView(v);setCycleMessage('Filters saved in this browser. Press “Use saved filters” here to bring them back.')}catch{setCycleMessage('This browser cannot save filters.')}
 }
 function applyView(){
  if(savedView.scope.startsWith('sup:')&&!opts.supervisors.some(x=>'sup:'+x.id===savedView.scope)){
   setCycleMessage('The saved supervisor is no longer available.');return;
  }
  Pc(savedView.pc);St(savedView.st);Scope(savedView.scope);Range(savedView.range);
  setAllDates(savedView.allDates);setUlb(savedView.ulb);setLookup(savedView.lookup);setQueue('all');setCycleMessage('');
 }
 const [cursor,move]=useState({scope:'',page:0});
 const filters=new URLSearchParams({pc,supervisor,ulb,search:lookup,archived:String(includeArchived),start:allDates?'':range[0],end:allDates?'':range[1]}).toString();
 const query=filters+'&page='+(cursor.scope===filters?cursor.page:0);
 const [list,err,load]=useLoad<any>('supervisor-expenses?'+query,[query]);
 function selectCycle(value,options){
  Scope(value);
  const person=options.supervisors.find(x=>'sup:'+x.id===value);
  editPeriod(expenseCycle(options,person?.id,person?.ulb||(value.startsWith('ulb:')?value.slice(4):''))||['','']);
 }
 useEffect(()=>{if(opts)selectCycle('accounts',opts)},[!!opts]);
 const validPeriod=!!range[0]&&!!range[1]&&range[0]<=range[1];
 function shiftPeriod(direction){
  if(expensePeriod(range[0]).join()===range.join()){
   const adjacent=Date.parse(direction>0?range[1]:range[0])+direction*dayMillis;
   editPeriod(expensePeriod(new Date(adjacent).toISOString().slice(0,10)));
   return;
  }
  const span=Date.parse(range[1])-Date.parse(range[0])+dayMillis;
  editPeriod(range.map(d=>new Date(Date.parse(d)+direction*span).toISOString().slice(0,10)));
 }
 const [m,M]=useState<any>(null);
 const [ups,_u,loadUps]=useLoad<any>('supervisor-expenses/uploads');
 const [showHistory,setShowHistory]=useState(false);
 const uploads=ups?.items||[];
 const openUploads=uploads.filter((row:any)=>row.status==='Open');
 const historyCount=uploads.length-openUploads.length;
 const pendingUploads=[...(ups?.photos||[]).map((x:any)=>({...x,id:'photo-'+x.id,bill:x.id})),...openUploads];
 // A sheet photo is read in the background. When it is ready the comparison opens, unless something else is open by then.
 const [reading,Reading]=useState<any>(null);
 const dialog=React.useRef<any>(null);dialog.current=m;
 useEffect(()=>{
  if(!reading||reading.ready)return;
  let stop=false;
  const t=setInterval(async()=>{
   try{
    const r=await api('supervisor-submissions/photo-sheet/'+reading.b.id+'/state');
    if(stop||r.reading)return;
    stop=true;clearInterval(t);await loadUps();
    const next=r.upload?{type:'compare',id:r.upload}:{type:'photo',b:reading.b};
    if(dialog.current)Reading({...reading,ready:next});else{Reading(null);M(next)}
   }catch{}
  },2000);
  return()=>{stop=true;clearInterval(t)};
 },[reading]);
 const openUpload=(r:any)=>M(r.photo?{type:'photo',b:{id:r.bill,sup_name:r.supervisor_name,guess:{period_start:r.period_start,period_end:r.period_end}}}:{type:'compare',id:r.id});
 const [every,_v,loadEvery]=useLoad<any>('supervisor-expenses?summary=true',[]);
 const refresh=async()=>{await Promise.all([load(),loadOpts(),loadUps(),loadEvery(),loadTurns()])};
 const missed=allDates||!validPeriod?0:(every?.items||[]).filter((x:any)=>x.state==='Draft'&&(x.period_end<range[0]||x.period_start>range[1])).length;
 const [queue,setQueue]=useState('all');
 const [turns,,loadTurns]=useLoad<any>('review/waiting',[]);
 const turnOf=(id:any)=>(turns?.items||[]).find((t:any)=>t.entity==='fs_expense_sheet'&&t.id===id);
 const base=(list?.items||[]).map((x:any)=>({...x,turn:turnOf(x.id),mine:turnOf(x.id)?.mine?1:0})).filter((x:any)=>(includeArchived||!x.archived_in_register)&&(!st||x.state===st));
 const queueRows=(key:string)=>key==='all'?base:base.filter(x=>x[key]>0);
 const items=queueRows(queue);
 const openReview=(r:any)=>M({type:'sheet',id:r.id,initialLines:['flagged','bills_awaited'].includes(queue)?queue:'all'});
 useEffect(()=>{if(initialOpen){openReview({id:initialOpen});onInitialOpenHandled&&onInitialOpenHandled()}},[initialOpen]);
 const total=useMemo(()=>sum(items.map((x:any)=>x.total)),[items]);
 const payable=useMemo(()=>sum(items.map((x:any)=>x.payable||'0')),[items]);
 if(!opts)return <Section title="Supervisor expenses"><ErrorText e={_e}/>{!_e&&'Loading…'}</Section>;
 return <>
  {reading&&<div className="bill-save" role="status" style={{position:'static',margin:'0 0 12px'}}>{reading.ready
   ?<><b>{reading.b.sup_name}'s sheet photo is read.</b><button className="primary small" onClick={()=>{M(reading.ready);Reading(null)}}>{reading.ready.type==='compare'?'Open comparison':'Check the sheet'}</button></>
   :<span><b>Reading {reading.b.sup_name}'s sheet photo.</b> You can carry on working. The comparison opens here when it is ready.</span>}</div>}
  <datalist id="fs-pcs">{opts.pcs.map((x:string)=><option key={x} value={x}/>)}</datalist>
  <datalist id="fs-ulbs">{opts.ulbs.map((x:string)=><option key={x} value={x}/>)}</datalist>
  <Section title="Expense sheets"
   actions={<><details className="menu"><summary className="soft"><UsersRound size={15}/>Supervisors</summary><div>
     <button onClick={()=>M({type:'sups'})}><UsersRound size={15}/>PCs and field supervisors</button>
     {canWrite&&<button onClick={()=>M({type:'links'})}><Smartphone size={15}/>Supervisor links</button>}
     {canWrite&&<button onClick={()=>M({type:'whatsapp'})}><MessageCircle size={15}/>WhatsApp</button>}</div></details>
    {canWrite&&<button className="soft" onClick={()=>M({type:'upload'})}><Upload size={15}/>Upload supervisor sheet</button>}
    {canWrite&&<button className="primary" onClick={()=>M({type:'bill'})}><Plus size={15}/>Enter bill</button>}</>}>
   <div className="filterbar">
    <div className="stepper" role="group" aria-label="Expense period">
     <button className="iconbtn" aria-label="Previous period" title="Previous period" disabled={!validPeriod} onClick={()=>shiftPeriod(-1)}><ChevronLeft size={16}/></button>
     <L label="Period from"><input id="cycle-from" type="date" value={range[0]} onChange={e=>editPeriod([e.target.value,range[1]])}/></L>
     <L label="Period to"><input id="cycle-to" type="date" value={range[1]} onChange={e=>editPeriod([range[0],e.target.value])}/></L>
     <button className="iconbtn" aria-label="Next period" title="Next period" disabled={!validPeriod} onClick={()=>shiftPeriod(1)}><ChevronRight size={16}/></button>
    </div>
    <button className={'soft small'+(allDates?' selected':'')} aria-pressed={allDates} onClick={()=>{setAllDates(true);setCycleMessage('')}}>All dates</button>
    {allDates&&validPeriod&&<button className="textbtn small" onClick={()=>setAllDates(false)}>Show selected period</button>}
    <L label="Supervisor"><select aria-label="Supervisor for expense cycle" value={supervisor} onChange={e=>{
      const id=e.target.value;
      selectCycle(id?'sup:'+id:ulb?'ulb:'+ulb:'accounts',opts);
     }}><option value="">All supervisors</option>{opts.supervisors.filter(x=>!ulb||x.ulb===ulb).map(x=><option key={x.id} value={x.id}>{x.name} · {x.code}</option>)}</select></L>
    <L label="Status"><select value={st} onChange={e=>St(e.target.value)}><option value="">All</option>{['Draft','Waiting for approval','Unpaid','Part paid','Paid','Rejected'].map(x=><option key={x} value={x}>{STATE_LABEL[x]}</option>)}</select></L>
    <L label="Search"><input type="search" placeholder="Name, code, ULB or PC" value={lookup} onChange={e=>setLookup(e.target.value)}/></L>
   </div>
   <details className="morefilters"><summary>More filters{(ulb||pc||includeArchived)?' (in use)':''}</summary>
    <div className="filterbar">
     <L label="ULB"><select aria-label="ULB" value={ulb} onChange={e=>{
       const next=e.target.value;
       setUlb(next);
       selectCycle(next?'ulb:'+next:'accounts',opts);
      }}><option value="">All ULBs</option>{opts.ulbs.map(x=><option key={x} value={x}>{x}</option>)}</select></L>
     <L label="Project Coordinator (PC)"><input list="fs-pcs" value={pc} onChange={e=>Pc(e.target.value)} placeholder="All PCs — type a name"/></L>
     {list&&<label className="tick"><input type="checkbox" checked={includeArchived} onChange={e=>setIncludeArchived(e.target.checked)}/> Show archived sheets</label>}
     <button className="soft" onClick={pinView}>Save these filters</button>
     {savedView&&<button className="soft" onClick={applyView}>Use saved filters</button>}
     {canWrite&&<Busy cls="soft" label="Use as repeating cycle" run={async()=>{
      if(!validPeriod){
       setCycleMessage(range[0]&&range[1]?'Period to must be on or after Period from.':'Choose a start and end date for the repeating cycle.');
       document.getElementById(range[0]?'cycle-to':'cycle-from')?.focus();
       return;
      }
      await api('supervisor-expenses/cycle',{scope,period_start:range[0],period_end:range[1]});
      await loadOpts();
      setCycleMessage('Repeating cycle saved.');
     }}/>}
     {canWrite&&opts.cycles?.[scope]&&<Busy cls="soft" label="Reset cycle" run={async()=>{
      await api('supervisor-expenses/cycle',{scope,reset:true});
      const cycles={...opts.cycles};delete cycles[scope];
      selectCycle(scope,{...opts,cycles});
      await loadOpts();setCycleMessage('Cycle reset to inherited default.');
     }}/>}
    </div>
    <p className="muted small">{opts.cycles?.[scope]||opts.cycles?.['ulb:'+ulb]||opts.cycles?.accounts?'Custom repeating cycle':'Monthly cycle · 1–10, 11–20, 21–month end'}</p>
   </details>
   <div className="muted small" role="status">{cycleMessage}</div>
   {list?.count>50&&<div className="row gap wrap">
    <button className="soft small" disabled={!list.page} onClick={()=>move({scope:filters,page:list.page-1})}>Previous 50</button>
    <strong>{list.page*50+1}–{list.page*50+list.items.length} of {list.count}</strong>
    <button className="soft small" disabled={(list.page+1)*50>=list.count} onClick={()=>move({scope:filters,page:list.page+1})}>Next 50</button>
    <small>Approval filter, review queues and totals apply to this page.</small>
   </div>}
   {missed>0&&<p className="muted small" role="status">{missed} more draft sheet{missed===1?'':'s'} outside these dates. <button className="textbtn small" onClick={()=>setAllDates(true)}>Show all dates</button></p>}
   <div className="reviewQueue" role="group" aria-label="Expense review queues">{REVIEW_QUEUES.filter(({key})=>key==='all'||queue===key||(list&&queueRows(key).length>0)).map(({key,label})=><button key={key} aria-pressed={queue===key} onClick={()=>setQueue(key)}><span>{label}</span><strong>{list?queueRows(key).length:'…'}</strong></button>)}<span className="listtotal">Claimed <b>{list?inr(total):'…'}</b> · To pay <b>{list?inr(payable):'…'}</b></span></div>
   <ErrorText e={err}/>
   <DataTable search={false} rows={items} onRow={openReview} initialSort="period_start" cols={[
    {key:'name',label:'Supervisor',render:(r:any)=><span className="fs-who"><AccountLink id={r.supervisor} name={r.name}/><small><button type="button" className="textbtn small" onClick={e=>{e.stopPropagation();openReview(r)}} title={r.supervisor_code}>Open sheet</button></small></span>},{key:'ulb',label:'ULB / PC',render:(r:any)=><span className="fs-who">{r.ulb||'—'}<small>{r.pc_name?'PC '+r.pc_name:'No PC'}</small></span>},
    {key:'period_start',label:'Period',render:(r:any)=><span className="nowrap">{ddmmyyyy(r.period_start)}<small>to {ddmmyyyy(r.period_end)}</small></span>},
    {key:'total',label:'Claimed',money:true},{key:'less',label:'Less',render:(r:any)=>{const why=[Number(r.deductions)>0&&'cuts '+inr(r.deductions),Number(r.company_paid)>0&&'company QR '+inr(r.company_paid),Number(r.advance)>0&&'advance '+inr(r.advance),Number(r.held)>0&&'held '+inr(r.held),Number(r.old_balance)>0&&'old balance '+inr(r.old_balance),Number(r.released)>0&&'held amount released + '+inr(r.released)].filter(Boolean);return why.length?<span className="nowrap">{Number(r.less)<0?'+ ':'− '}{inr(String(r.less).replace('-',''))}<small>{why.join(' · ')}</small></span>:'—'},num:true},{key:'net_payable',label:'Payable',num:true,render:(r:any)=><Signed v={r.net_payable} note="supervisor owes"/>},
    {key:'state',label:'Status',render:(r:any)=><>{r.state==='Paid'&&!Number(r.approved_amount)&&!Number(r.paid)?<span className={'pill '+(Number(r.owes)>0?'red':'good')}>Nothing to pay</span>:r.state==='Waiting for approval'&&r.turn?<span className={'pill '+(r.mine?'amber':'blue')}>{r.mine?'Your turn: '+(STEP_NAME[r.turn.stage]||r.turn.stage).toLowerCase():STAGE[r.turn.stage]}</span>:<StatePill state={r.state}/>}{r.state==='Part paid'&&<small>{inr(r.balance)} still to pay</small>}</>},
    {key:'flagged',label:'To check',render:(r:any)=><>{r.flagged>0?<span className="pill amber">{r.flagged} line{r.flagged===1?'':'s'}</span>:!r.bills_awaited&&!r.open_uploads&&!r.overlaps&&<span className="muted">—</span>}{r.bills_awaited>0&&<small className="warn">{r.bills_awaited} missing {r.bills_awaited===1?'bill':'bills'}</small>}{r.open_uploads>0&&<small className="warn">Supervisor's sheet to compare</small>}{r.overlaps>0&&<small className="warn">Dates overlap another sheet: open to merge</small>}</>}]}
    empty={!list?(err?'The sheets could not be loaded. Press F5 to try again.':'Loading the sheets…'):!allDates&&list.any_dates?`No sheets in these dates. ${list.any_dates} ${list.any_dates===1?'sheet is':'sheets are'} outside them: press “All dates” to see ${list.any_dates===1?'it':'them'}.`:queue!=='all'||st||pc?'No sheets match these filters.':canWrite?'No expense sheets yet. Press “Enter bill” to type in a supervisor’s paper form; the supervisor is added the first time.':'No expense sheets yet.'}/>
  </Section>
  {(uploads.length>0||pendingUploads.length>0)&&<Section title="Uploaded supervisor sheets" sub="Compare each one with our record." actions={historyCount>0&&<button className="soft small" aria-expanded={showHistory} onClick={()=>setShowHistory(!showHistory)}>{showHistory?'Hide history':'Show history ('+historyCount+')'}</button>}>
   {!showHistory&&!pendingUploads.length?<span className="muted small">Nothing to compare.</span>:
   <DataTable key={String(showHistory)} rows={showHistory?uploads:pendingUploads} onRow={openUpload} cols={[{key:'supervisor_name',label:'Supervisor',render:(r:any)=><>{r.supervisor_name}<small className="block muted">{r.supervisor_code}</small></>},
    {key:'period_start',label:'Period',render:(r:any)=>`${ddmmyyyy(r.period_start)} – ${ddmmyyyy(r.period_end)}`},{key:'file_name',label:'Supervisor\'s file'},{key:'received',label:'Uploaded',render:(r:any)=>stamp(r.received)},
    {key:'status',label:'Status',render:(r:any)=>upPill(r.status)}]}/>}
  </Section>}
  {m?.type==='bill'&&<BillForm opts={opts} preset={m.preset} close={()=>M(null)} saved={async(r:any)=>{await refresh();M({type:'sheet',id:r.id})}}/>}
  {m?.type==='sheet'&&<SheetView key={m.id} id={m.id} initialLines={m.initialLines} opts={opts} user={user} canWrite={canWrite} close={()=>M(null)} changed={refresh} addBill={(preset:any)=>M({type:'bill',preset})} upload={(preset:any)=>M({type:'upload',preset})} compare={(cid:number)=>M({type:'compare',id:cid})} reopen={(sid:number)=>M({type:'sheet',id:sid})}/>}
  {m?.type==='upload'&&<UploadForm opts={opts} preset={m.preset} close={()=>M(null)} saved={async(uid:number,photo:any)=>{if(photo){Reading({b:photo});M(null);await loadUps();return}await loadUps();M({type:'compare',id:uid})}}/>}
  {m?.type==='photo'&&<PhotoSheet b={m.b} opts={opts} close={()=>{M(null);refresh()}} changed={async(uid:number)=>{await loadUps();M({type:'compare',id:uid})}}/>}
  {m?.type==='compare'&&<CompareView key={m.id} id={m.id} canWrite={canWrite} close={()=>M(null)} changed={refresh} fixPhoto={(b:any)=>M({type:'photo',b})} openSheet={(sid:number)=>M({type:'sheet',id:sid})}/>}
  {m?.type==='links'&&<SupervisorLinks close={()=>M(null)}/>}
  {m?.type==='whatsapp'&&<WhatsAppInbox close={()=>M(null)} changed={refresh}/>}
  {m?.type==='sups'&&<FieldTeam canWrite={canWrite} close={()=>M(null)} changed={()=>{refresh();loadOpts()}}/>}
 </>;
}

// ---------------- Bill photos sent by supervisors (WhatsApp photos, app screenshots) ----------------
// The accountant uploads them; FieldLedger suggests date / category / amount where the print is readable.
export function FieldSubmissions(){
 const [busy,setBusy]=useState(false), [results,setResults]=useState<string[]>([]);
 const [sheet,setSheet]=useState(false);
 async function send(e:React.FormEvent<HTMLFormElement>){
  e.preventDefault();
  const form=e.currentTarget, data=new FormData(form), messages:string[]=[];
  setBusy(true);setResults([]);
  try{
   for(const file of data.getAll('file') as File[]){
    const body=new FormData();
    body.set('file',file);body.set('supervisor','0');body.set('auto','true');
    if(sheet)for(const key of ['period_start','period_end'])body.set(key,String(data.get(key)));
    try{
     const r=await api('supervisor-expenses/'+(sheet?'uploads':'bills'),body);
     const a=r.added;
     messages.push(file.name+' — '+(sheet?'Sent to Accounts for comparison':r.duplicate?'Already received':a?inr(a.amount)+' '+a.category+' added to draft for '+ddmmyyyy(a.date):'Received for Accounts review'));
    }catch(x:any){messages.push(file.name+' — '+x.message)}
    setResults([...messages]);
   }
   form.reset();
  }finally{setBusy(false)}
 }
 return <><QrInbox field canWrite/><Section title="My expenses" sub="Upload daily receipts or send the final Excel sheet for your expense period.">
  <form className="pad" onSubmit={send}>
   <div className="row gap"><label>Upload <select disabled={busy} value={sheet?'sheet':'bill'} onChange={e=>setSheet(e.target.value==='sheet')}><option value="bill">Bill photos</option><option value="sheet">Final expense sheet</option></select></label>
   {sheet&&<><label>From <input required type="date" name="period_start"/></label><label>To <input required type="date" name="period_end"/></label></>}
   <input key={String(sheet)} aria-label="Expense files" type="file" required name="file" multiple={!sheet} accept={sheet?'.xlsx':'image/jpeg,image/png,image/webp,.pdf'}/>
   <button disabled={busy} className="primary">{busy?'Uploading…':'Submit expenses'}</button></div>
   <div role="status">{results.map((x,i)=><p key={i}>{x}</p>)}</div>
  </form>
 </Section></>
}
function BillUpload({opts,close,saved,current}:any){
 const [auto,setAuto]=useState(true);
 const pre=(opts.supervisors||[]).find((x:any)=>x.id===current);
 const [who,Who]=useState<any>({name:pre?.name||'',phone:'',ulb:pre?.ulb||'',pc_name:pre?.pc_name||''});
 const [files,F]=useState<File[]>([]),[err,E]=useState(''),[done,D]=useState(0),[busy,B]=useState(false);
 const go=async()=>{E('');if(!who.name.trim()){E("Type the field supervisor's name (or pick a supervisor in the list beside “Upload bill photos” first).");return}if(!files.length){E('Choose the bill photos.');return}
  B(true);let sup='';try{sup=String((await resolveWho(who)).supervisor)}catch(x:any){E(x.message);B(false);return}
  let n=0,dup=0,added=0;const destinations=new Map<number,any>();const dups:string[]=[],failures:string[]=[];for(const f of files){const fd=new FormData();fd.append('supervisor',sup);fd.append('auto',String(auto));fd.append('file',f);
   try{const r=await api('supervisor-expenses/bills',fd);if(r.added){added++;destinations.set(r.added.sheet,r.added)}if(r.duplicate){dup++;dups.push(r.where||f.name)}}catch(x:any){failures.push(`${f.name}: ${x.message}`)}n++;D(n)}
  B(false);saved(Number(sup),dup,dups,added,n-dup-added-failures.length,failures,auto,Array.from(destinations.values()))};
 return <Modal title="Upload bill photos" sub="Photos from one supervisor at a time." onClose={close} wide>
  <div className="pad">
   <WhoFields opts={opts} who={who} set={Who} withContact={false}/>
   <div style={{margin:"12px 0"}}>
    <label><input type="checkbox" disabled={busy} checked={auto} onChange={e=>setAuto(e.target.checked)}/> Add bills directly to Supervisor expenses</label>
    <div className="muted small" style={{marginLeft:22}}>{auto?'Clear bills update the matching draft or create a new one. Only uncertain bills need review.':'All bills wait for you to click Add to sheet.'}</div>
   </div>
   <div className="fields six">
   <L label="Bill photos (you can choose many at once)" wide><input type="file" multiple accept="image/*,.pdf" onChange={e=>F(Array.from(e.target.files||[]))}/></L></div>
   {busy&&<Note>Reading photo {Math.min(done+1,files.length)} of {files.length}… each takes a few seconds.</Note>}
   <ErrorText e={err}/>
  </div>
  <footer><button className="soft" onClick={close}>Cancel</button><button className="primary" disabled={busy} onClick={go}><Upload size={14}/>Upload {files.length||''} photo{files.length===1?'':'s'}</button></footer>
 </Modal>;
}

function DraftBill({sheet,opts,picker,active,clear,done}:any){
 const [review,setReview]=useState<any>(null),[busy,setBusy]=useState(false),[error,fail]=useState('');
 async function upload(file:File){
  clear();active(true);setBusy(true);fail('');
  const body=new FormData();
  body.set('supervisor',sheet.supervisor);body.set('draft',sheet.id);body.set('auto','true');body.set('file',file);
  try{
   const r=await api('supervisor-expenses/bills',body);
   if(r.duplicate)fail(r.where);
   else if(r.added)await done(inr(r.added.amount)+' '+r.added.category+' added to this sheet.');
   else{
    setReview({...r,name:file.name,sup_name:sheet.name,readable:!!r.guess?.amount});
    return;
   }
  }catch(e:any){fail(e.message)}finally{setBusy(false)}
  active(false);
 }
 function finish(message:string){
  setReview(null);active(false);void done(message);
 }
 return <>
  <input ref={picker} hidden aria-label="Bill photo or PDF" type="file" accept="image/png,image/jpeg,image/webp,.pdf" onChange={e=>{
   const file=e.target.files?.[0];e.target.value='';if(file)void upload(file);
  }}/>
  {busy&&<p role="status">Reading bill…</p>}
  {review&&<>
   <BillCard b={review} opts={opts} drafts={[sheet]} locked awaited={[]} changed={()=>finish('Bill review saved.')}/>
   <button className="textbtn small" onClick={()=>finish('Saved in Bill photos for later review.')}>Review later</button>
  </>}
  <ErrorText e={error}/>
 </>
}

/** A photo of a paper sheet beside the lines read from it and our own record. Nothing is used until a person has checked it. */
/** The photo of a paper sheet, kept in view beside the lines read from it. */
function PaperPhoto({bill}:any){
 const [zoom,Z]=useState(100),[turn,T]=useState(0);
 const src=`/api/supervisor-expenses/bills/${bill}/file`;
 return <div className="ps-photo"><div className="row gap"><button className="soft small" onClick={()=>Z(Math.max(100,zoom-50))}>Smaller</button><button className="soft small" onClick={()=>Z(Math.min(400,zoom+50))}>Larger</button><button className="soft small" onClick={()=>T((turn+90)%360)}>Turn</button><a className="soft small" href={src} target="_blank" rel="noopener">Open photo</a></div>
  <div className="ps-scroll"><img src={src} alt="Hand-filled expense sheet" style={{width:zoom+'%',transform:`rotate(${turn}deg)`}}/></div></div>;
}
function PhotoSheet({b,opts,changed,close}:any){
 const [d,D]=useState<any>(null),[err,E]=useState('');
 const [entries,set]=useState<any[]>([]);
 const [dates,Dates]=useState([b.guess.period_start,b.guess.period_end]);
 const read=async(again=false)=>{E('');D(null);try{const x=await api(`supervisor-submissions/photo-sheet/${b.id}${again?'?again=true':''}`);D(x);Dates([x.start,x.end]);set(x.rows.length?x.rows.map((r:any)=>({paid:'me',...r})):[{date:'',category:'',amount:'',paid:'me'}])}catch(x:any){E(x.message)}};
 useEffect(()=>{void read()},[]);
 const update=(i:number,p:any)=>set(entries.map((x,j)=>i===j?{...x,agrees:false,seen:true,...p}:x));
 const ours=(x:any)=>d.recorded.find((r:any)=>r.date===x.date&&r.category===x.category);
 const same=(x:any,o:any)=>o&&Number(entries.filter(e=>e.date===x.date&&e.category===x.category).reduce((n,e)=>n+Number(e.amount||0),0))===Number(o.amount);
 const missing=d?d.recorded.filter((r:any)=>!entries.some(x=>x.date===r.date&&x.category===r.category)):[];
 const total=entries.reduce((n,x)=>n+Number(x.amount||0),0);
 const bad=entries.filter(x=>!x.date||!x.category||!(Number(x.amount)>0)).length;
 return <Modal wide title={`Check this sheet: ${b.sup_name}`} sub={`${ddmmyyyy(d?.start||dates[0])} to ${ddmmyyyy(d?.end||dates[1])}. Compare every line with the photo and correct it. Handwriting is often misread.`} onClose={close}>
  <div className="photosheet">
   <PaperPhoto bill={b.id}/>
   <div className="ps-lines">{!d&&!err&&<p role="status">Reading the sheet. You can close this and carry on. It will be under “Uploaded supervisor sheets”.</p>}<ErrorText e={err}/>
    {d&&<>{d.notes.map((n:string)=><Note key={n} kind="warn">{n}</Note>)}
    {b.status!=='With sheet'&&<div className="row gap wrap"><L label="Sheet from"><input type="date" value={dates[0]} onChange={e=>Dates([e.target.value,dates[1]])}/></L><L label="Sheet to"><input type="date" min={dates[0]} value={dates[1]} onChange={e=>Dates([dates[0],e.target.value])}/></L>
     {(dates[0]!==d.start||dates[1]!==d.end)&&<Busy label="Use these dates" disabled={!dates[0]||!dates[1]||dates[1]<dates[0]} confirm="Use these dates? The photo is read again, which takes about a minute. Your corrections here are replaced." run={async()=>{await api('supervisor-submissions/photo-sheet/'+b.id+'/dates',{period_start:dates[0],period_end:dates[1]});await read()}}/>}</div>}
    <div className="dt-wrap"><table className="dt"><thead><tr><th>Date</th><th>Expense</th><th>On the sheet ₹</th><th className="num">Our record</th><th>Paid by</th><th></th></tr></thead><tbody>{entries.map((x,i)=>{const o=ours(x);return <tr key={i}>
     <td><input aria-label="Expense date" type="date" min={d.start} max={d.end} value={x.date} onChange={e=>update(i,{date:e.target.value})}/></td>
     <td><select aria-label="Expense category" value={x.category} onChange={e=>update(i,{category:e.target.value})}><option value="">Choose…</option>{opts.categories.map((c:string)=><option key={c}>{c}</option>)}</select></td>
     <td><input aria-label="Expense amount" className={!x.amount?'ps-empty':''} inputMode="decimal" placeholder="Type it" value={x.amount} onChange={e=>update(i,{amount:e.target.value})}/><small className={x.agrees?'':'warn'}>{x.agrees?'Fits the total':x.seen?'':!x.amount?'Could not read':'Check with the photo'}</small></td>
     <td className="num">{o?<>{inr(o.amount)}<small className={same(x,o)?'':'fs-red'}>{same(x,o)?'Same':'Different'}</small></>:<small>Not recorded</small>}</td>
     <td><select aria-label="Paid by" value={x.paid||'me'} onChange={e=>update(i,{paid:e.target.value})}><option value="me">Supervisor</option><option value="company">Company QR</option></select></td>
     <td><button className="textbtn small" aria-label={'Remove line '+(i+1)} title="Remove this line" onClick={()=>set(entries.filter((_,j)=>i!==j))}>✕</button></td></tr>})}
     <tr><td colSpan={2}><b>Total</b></td><td><b>{inr(String(total))}</b></td><td className="num"><b>{inr(String(d.recorded.reduce((n:number,r:any)=>n+Number(r.amount),0)))}</b></td><td colSpan={2}></td></tr></tbody></table></div>
    {missing.length>0&&<Note>In our record but not on the sheet: {missing.map((r:any)=>`${ddmmyyyy(r.date)} ${r.category} ${inr(r.amount)}`).join('; ')}. You decide on these in the next step.</Note>}
    <div className="row gap wrap mt"><button className="soft small" onClick={()=>set([...entries,{date:'',category:'',amount:'',paid:'me',seen:true}])}><Plus size={13}/>Add a line</button><Busy cls="soft small" label="Read the photo again" confirm="Read the photo again? Your corrections here are replaced." run={()=>read(true)}/>
     <Busy label="Compare with our record" disabled={!entries.length||bad>0} run={async()=>{const r=await api('supervisor-submissions/photo-sheet/'+b.id,{entries:entries.map(({date,category,amount,paid})=>({date,category,amount:String(amount),paid}))});await changed(r.upload)}}/>{bad>0&&<small className="warn">{bad} line{bad===1?'':'s'} still need a date, expense or amount.</small>}</div></>}
   </div></div></Modal>;
}

/** Accounts add the photo of a sheet filled by hand. */
function PaperUpload({opts,current,close,saved}:any){
 const [f,F]=useState<any>({supervisor:current||'',period_start:'',period_end:''}),[file,Fi]=useState<File|null>(null);
 const set=(k:string)=>(e:any)=>F({...f,[k]:e.target.value});
 return <Modal title="Upload hand-filled sheet" sub="A photo of the paper expense sheet, taken from straight above in good light." onClose={close}><div className="pad"><div className="fields">
  <L label="Supervisor"><select value={f.supervisor} onChange={set('supervisor')}><option value="">Choose…</option>{opts.supervisors.map((x:any)=><option key={x.id} value={x.id}>{x.name}</option>)}</select></L>
  <L label="From"><input type="date" value={f.period_start} onChange={set('period_start')}/></L><L label="To"><input type="date" value={f.period_end} onChange={set('period_end')}/></L>
  <L label="Photo of the sheet"><input type="file" accept="image/jpeg,image/png,image/webp" onChange={e=>Fi(e.target.files?.[0]||null)}/></L></div>
  <Busy label="Upload sheet" disabled={!file||!f.supervisor||!f.period_start||!f.period_end} run={async()=>{const d=new FormData();for(const k in f)d.set(k,f[k]);d.set('file',file!);await api('supervisor-submissions/paper-expense',d);await saved(Number(f.supervisor))}}/></div></Modal>;
}

/** The short reasons the reader stores, as a sentence that says what to do. */
const BILL_WHY:any={'Check total.':'The total was not clear. Compare the amount with the photo.','Check receipt details.':'Some details were not clear. Compare the boxes with the photo.','Check receipt date.':'The date was not clear. Compare it with the photo.','Check category.':'Choose what this bill was for.','Check payment.':'Was this paid by the supervisor or by the company? Choose “Paid by” below.','Check date and supervisor.':'Check the date and who sent it.','Check overlapping periods.':'This supervisor has two sheets for this date. Choose one.','Check the supervisor.':'Check who sent it.','Check the destination sheet.':'Choose the sheet to add it to.','Check the suggested amount against the receipt total.':'Compare the amount with the photo.'};
function BillCard({b,opts,drafts,awaited,changed,locked=false,focus=false,cache,loading=false,batch}:any){
 const g=b.guess||{};
 const unsure=/does not match/.test(g.review_reason||'');
 const why=unsure&&g.amount?`We read ${inr(g.amount)}, but the prices on the bill do not add up to that. Type the total from the photo.`:BILL_WHY[g.review_reason]??g.review_reason;
 const cacheKey=b.id+":"+JSON.stringify(g);
 const [f,F]=useState<any>(()=>cache?.get(cacheKey)??({date:g.date||'',category:g.category||'',amount:unsure?'':g.amount||'',description:'',payment_mode:'',into_sheet:''}));
 const lastBatch=React.useRef(batch);
 useEffect(()=>{
  if(batch!==lastBatch.current&&batch?.ids.includes(b.id)&&!g.whole_sheet&&!g.sheet_form)
   F(old=>old.category?old:{...old,category:batch.category});
  lastBatch.current=batch;
 },[batch]);
 useEffect(()=>{cache?.set(cacheKey,f)},[cache,cacheKey,f]);
 const [err,E]=useState(''),[skip,S]=useState<string|null>(null),[big,Big]=useState(false),[check,Check]=useState(false);
 const fit=drafts.find((d:any)=>f.date&&d.period_start<=f.date&&f.date<=d.period_end);
 const asked=awaited.some((a:any)=>a.id===g.for_line)?'line:'+g.for_line:'';
 const target=locked?String(drafts[0].id):f.into_sheet===''?asked||(fit?String(fit.id):'new'):f.into_sheet;
 const late=target.startsWith('line:');
 const [saving,save]=useState(false);
 const add=async()=>{if(saving||loading)return;E('');if(locked&&!fit){E('Choose a date within this sheet period.');return}save(true);try{if(late)await api(`supervisor-expenses/bills/${b.id}/attach`,{line:Number(target.slice(5))});else await api(`supervisor-expenses/bills/${b.id}/add`,{...f,standard_period:target==='new'&&!fit,into_sheet:target==='new'?'':target});await changed()}catch(x:any){E(x.message)}finally{save(false)}};
 const src=`/api/supervisor-expenses/bills/${b.id}/file`;
 return <div className="billcard" onKeyDown={e=>{
   if(focus&&!g.sheet_form&&skip===null&&!big&&e.ctrlKey&&e.key==='Enter'){e.preventDefault();void add()}
 }}>
  <button className="billthumb" onClick={()=>Big(true)} title="Open the photo large">{/\.pdf$/i.test(b.name)?<span>PDF</span>:<img src={src} alt={b.name} loading="lazy"/>}</button>
  <div className="billform">
   <div className="billhead"><AccountLink id={b.supervisor} name={b.sup_name}/>{b.name!=='WhatsApp.jpg'&&<small>{b.name}</small>}{g.whole_sheet?<span className="pill amber">This is a whole expense sheet</span>:unsure?<span className="pill amber">Amount does not match</span>:!g.amount?<span className="pill amber">Check amount</span>:b.readable?<span className="pill good">Please check</span>:<span className="pill amber">Could not read</span>}{why&&<span className="why">{why}</span>}</div>
   {g.sheet_form?<><p>Hand-filled sheet for {ddmmyyyy(g.period_start)} to {ddmmyyyy(g.period_end)}.</p>{check&&<PhotoSheet b={b} opts={opts} close={()=>Check(false)} changed={async()=>{Check(false);await changed(b.sup_name)}}/>}</>:<>
   {g.whole_sheet&&<Note>This photo is a filled-in expense form with many lines. Type it in with “Enter bill” on the Supervisor expenses tab, then press “Don't add” here and write “typed in with Enter bill”.</Note>}
   <div className="fields billfields">
    <L label="Date on bill"><input type="date" value={f.date} onChange={e=>F({...f,date:e.target.value})}/></L>
    <L label="Category"><select value={f.category} onChange={e=>F({...f,category:e.target.value})}><option value="">Choose…</option>{opts.categories.map((c:string)=><option key={c}>{c}</option>)}</select></L>
    <L label="Amount (₹)"><input inputMode="decimal" value={f.amount} onChange={e=>F({...f,amount:e.target.value})} placeholder="0"/></L>
    <L label="Add to sheet"><select disabled={locked} value={target} onChange={e=>F({...f,into_sheet:e.target.value})}>{drafts.map((d:any)=><option key={d.id} value={d.id}>Draft {ddmmyyyy(d.period_start)} – {ddmmyyyy(d.period_end)}</option>)}<option value="new">New sheet</option>
     {awaited.length>0&&<optgroup label="Bill for an expense already entered (waiting for its bill)">{awaited.map((a:any)=><option key={a.id} value={'line:'+a.id}>{ddmmyyyy(a.date)} · {a.description||a.categories} · {inr(a.total)} ({a.state})</option>)}</optgroup>}</select></L>
   </div>
   <details className="billmore"><summary>What for, and who paid</summary><div className="fields billfields">
    <L label="What for (optional)"><input value={f.description} onChange={e=>F({...f,description:e.target.value})} placeholder="e.g. Sanpada to Panvel"/></L>
    <L label="Paid by (optional)"><select value={f.payment_mode} onChange={e=>F({...f,payment_mode:e.target.value})}><option value="">Supervisor (own money)</option>{opts.payment_modes.map((c:string)=><option key={c}>{c}</option>)}</select></L>
   </div></details>
   </>}
   {late&&<Note>This photo is filed as the bill for that expense. Its amount and any approval or payment stay as they are; the fields above are not used.</Note>}
   <ErrorText e={err}/>
   {skip===null?<div className="row gap">{g.sheet_form&&<button className="primary small" onClick={()=>Check(true)}>Check this sheet</button>}{!g.sheet_form&&<button className="primary small" disabled={saving||loading} onClick={add}><Plus size={13}/>{loading?'Loading drafts…':saving?'Saving…':focus&&!late?'Save & next':late?'File as its bill':'Add to sheet'}</button>}<button className="soft small" onClick={()=>S('')}>Don't add</button></div>
    :<div className="row gap"><input className="grow" autoFocus value={skip} onChange={e=>S(e.target.value)} placeholder="Why? e.g. duplicate, already on the paper sheet, not a bill"/><button className="soft small" onClick={async()=>{E('');try{await api(`supervisor-expenses/bills/${b.id}/skip`,{note:skip});changed()}catch(x:any){E(x.message)}}}>Confirm</button><button className="textbtn small" onClick={()=>S(null)}>Back</button></div>}
  </div>
  {big&&<Modal title={b.name} sub={b.sup_name} onClose={()=>Big(false)} wide><div className="pad billbig">{/\.pdf$/i.test(b.name)?<iframe src={src} title={b.name}/>:<img src={src} alt={b.name}/>}</div></Modal>}
 </div>;
}

/** Expenses → Bill photos: everything supervisors sent that a person still has to look at. */
export function BillPhotosPage({canWrite,open,changed}:any){
 const [opts,err]=useLoad<any>('supervisor-expenses/options');
 const [inbox,Inbox]=useState(false),[round,Round]=useState(0);
 if(!opts)return err?<ErrorText e={err}/>:<p role="status">Loading bill photos…</p>;
 return <>
  <datalist id="fs-pcs">{opts.pcs.map((x:string)=><option key={x} value={x}/>)}</datalist>
  <datalist id="fs-ulbs">{opts.ulbs.map((x:string)=><option key={x} value={x}/>)}</datalist>
  <BillPhotos key={round} opts={opts} canWrite={canWrite} open={open} changed={changed} whatsapp={canWrite&&(()=>Inbox(true))}/>
  {inbox&&<WhatsAppInbox close={()=>{Inbox(false);Round(n=>n+1)}} changed={changed}/>}
 </>;
}

export function BillPhotos({opts,canWrite,changed,open,whatsapp}:any){
 const [destinations,setDestinations]=useState<any[]>([]);
 const [sup,Sup]=useState(0),[up,Up]=useState(false),[paper,Paper]=useState(false),[note,N]=useState('');
 const [offset,setOffset]=useState(0);
 const [list,err,load]=useLoad<any>('supervisor-expenses/bills?supervisor='+sup+'&offset='+offset,[sup,offset]);
 useEffect(()=>{if(list&&!list.items.length&&offset)setOffset(n=>Math.max(0,n-500))},[list,offset]);
 const [aw,,loadAw]=useLoad<any>('supervisor-expenses/bills-awaited'+(sup?'?supervisor='+sup:''),[sup]);
 const awaited=aw?.items||[];
 const items=list?.items||[];
 const todo=items.filter((x:any)=>x.status==='To check');
 const done=items.filter((x:any)=>x.status!=='To check');
 const edits=React.useRef(new Map());
 const [focus,focusMode]=useState(false),[active,pick]=useState(0),[filter,show]=useState('All');
 const groups=['All','Check amount','Missing details','Sheet photos'];
 const group=(b:any)=>b.guess?.whole_sheet||b.guess?.sheet_form?'Sheet photos':
  !b.guess?.amount||b.guess.review_amount||/amount|total/i.test(b.guess.review_reason||'')?'Check amount':
  !b.guess.date||!b.guess.category?'Missing details':'Ready to review';
 const visible=todo.filter(b=>filter==='All'||group(b)===filter);
 const current=visible.find(b=>b.id===active)||visible[0],pos=visible.indexOf(current);
 const reviewed=done.map(b=>b.guess?.reviewed_matches).filter(Boolean);
 const [pageSize,more]=useState(20);
 const shown=focus?visible:visible.slice(0,pageSize);
 const [batch,applyBatch]=useState<any>(null);
 const [bulk,bulkCategory]=useState('');
 const nav=(i:number)=>{if(visible[i])pick(visible[i].id)};
 const verify=React.useRef<HTMLDivElement>(null);
 useEffect(()=>{if(focus&&current)verify.current?.querySelector<HTMLInputElement>('.billcard input[inputmode="decimal"]')?.focus({preventScroll:true})},[focus,current?.id]);
 const sups=[...new Set((focus?(current?[current]:[]):shown).map((x:any)=>x.supervisor))] as number[];
 const [drafts,setDrafts]=useState<any>({});
 const [failed,failedDraft]=useState(false);
 useEffect(()=>{sups.forEach(s=>{if(!drafts[s])api(`supervisor-expenses/bills/drafts?supervisor=${s}`).then(r=>setDrafts((d:any)=>({...d,[s]:r.items}))).catch(()=>failedDraft(true))})},[list,sups.join()]);
 const refresh=async()=>{setDrafts({});await Promise.all([load(),loadAw()]);changed&&changed()};
 return <Section title="Photos to check" sub="Clear bills are added by themselves. Only these need you."
  actions={<><select value={sup} onChange={e=>{Sup(Number(e.target.value));setOffset(0);N("");setDestinations([]);show("All");more(20)}} aria-label="Supervisor"><option value={0}>All supervisors</option>{opts.supervisors.map((x:any)=><option key={x.id} value={x.id}>{x.name}</option>)}</select>{whatsapp&&<button className="soft" onClick={whatsapp}><MessageCircle size={15}/>WhatsApp messages</button>}{canWrite&&<button className="soft" onClick={()=>Paper(true)}><Upload size={15}/>Upload hand-filled sheet</button>}{canWrite&&<button className="primary" onClick={()=>Up(true)}><Upload size={15}/>Upload bill photos</button>}</>}>
  <ErrorText e={err}/>{note&&<Note>{note}</Note>}
  {open&&destinations.map(d=><button key={d.sheet} type="button" className="soft small" onClick={()=>open(d.sheet)}>Open expense sheet · {ddmmyyyy(d.start)} – {ddmmyyyy(d.end)}</button>)}
  {failed&&<p role="alert">Could not load matching drafts. <button className="soft small" onClick={()=>{failedDraft(false);refresh()}}>Retry</button></p>}
  {(offset>0||list?.more)&&<div className="review-nav"><button className="soft" disabled={!offset} onClick={()=>{setOffset(offset-500);show('All')}}>Previous records</button>
  <span>{offset+1}–{offset+items.length} · filters apply to this page</span><button className="soft" disabled={!list?.more} onClick={()=>{setOffset(offset+500);show('All')}}>Next records</button></div>}
  {todo.length>0&&<div className="review-nav">
   <select aria-label="Filter receipts" value={filter} onChange={e=>{show(e.target.value);more(20)}}>{[...groups,'Ready to review'].map(g=><option key={g} value={g}>{g} ({g==='All'?todo.length:todo.filter(b=>group(b)===g).length})</option>)}</select>
   <button className="soft" onClick={()=>focusMode(!focus)}>{focus?'List view':'Review one by one'}</button>
   {!focus&&canWrite&&shown.length>1&&<details>
    <summary>Fill blank categories</summary>
    <p>Only the {shown.length} bills shown below. Categories already chosen do not change.</p>
    <select aria-label="Category for blank receipts" value={bulk} onChange={e=>bulkCategory(e.target.value)}><option value="">Choose category</option>
    {opts.categories.map(c=><option key={c}>{c}</option>)}</select>
    <button type="button" className="soft" disabled={!bulk} onClick={()=>{applyBatch({ids:shown.map(x=>x.id),category:bulk});bulkCategory('')}}>Fill blanks</button>
   </details>}
   {focus&&visible.length>0&&<><button className="soft" disabled={pos<=0} onClick={()=>nav(pos-1)}>Previous</button><b aria-live="polite">{pos+1} / {visible.length}</b>
   <button className="soft" disabled={pos===visible.length-1} onClick={()=>nav(pos+1)}>Next</button><small>Ctrl + Enter saves the current bill</small></>}
  </div>}
  {!list&&!err?<p role="status">Loading receipts…</p>:todo.length?<div ref={verify} className={'billlist'+(focus?' verify-focus':'')}>
  {!visible.length&&<p>No more receipts in this filter. <button className="textbtn" onClick={()=>show('All')}>Show all</button></p>}
  {(focus?(current?[current]:[]):shown).map((b:any)=><div key={b.id+":"+JSON.stringify(b.guess)}><BillCard batch={batch} loading={!drafts[b.supervisor]} cache={edits.current} focus={focus} b={b} opts={opts} drafts={drafts[b.supervisor]||[]} awaited={awaited.filter((a:any)=>a.supervisor===b.supervisor)} changed={async(who?:string)=>{await refresh();edits.current.delete(b.id+":"+JSON.stringify(b.guess));if(focus)nav(pos+1<visible.length?pos+1:pos-1);if(who)N(`Sheet of ${who} is ready to compare. Open it on the Supervisor expenses tab, under “Uploaded supervisor sheets”, settle each difference, then press “Save final sheet”.`)}}/></div>)}{!focus&&visible.length>pageSize&&<button className="soft" onClick={()=>more(pageSize+20)}>Show 20 more</button>}</div>
   :<p className="muted">{items.length?'All photos are dealt with.':'No bill photos yet. Press “Upload bill photos” when a supervisor sends photos instead of a filled paper form.'}</p>}
  {awaited.length>0&&<details className="billdone"><summary><b>Bills still to come ({awaited.length})</b></summary>
   <DataTable search={false} rows={awaited} onRow={open?(r:any)=>open(r.sheet):undefined} cols={[{key:'name',label:'Supervisor',render:(r:any)=><><AccountLink id={r.supervisor} name={r.name}/><small>{r.supervisor_code}</small></>},{key:'date',label:'Expense date',date:true},
    {key:'description',label:'For',render:(r:any)=><>{r.description||'—'}<small>{r.categories}{r.note?' · '+r.note:''}</small></>},{key:'total',label:'Amount',money:true},{key:'state',label:'Sheet',render:(r:any)=><>{r.state}<small>{ddmmyyyy(r.period_start)} – {ddmmyyyy(r.period_end)}</small></>},
    {key:'days',label:'Waiting',render:(r:any)=><span className={r.days>7?'warn':''}>{r.days} day{r.days===1?'':'s'}</span>,num:true}]}/>
   <p className="muted small">When the bill comes, upload its photo and choose the expense under “Bill for an expense already entered”, or open the sheet and press “Bill received” on the line.</p></details>}
  {done.length>0&&<details className="billdone"><summary>{done.length} photo{done.length===1?'':'s'} already dealt with</summary>
   <DataTable search={false} rows={done} cols={[{key:'sup_name',label:'Supervisor',render:(r:any)=><AccountLink id={r.supervisor} name={r.sup_name}/>},{key:'name',label:'Photo',render:(r:any)=><a href={`/api/supervisor-expenses/bills/${r.id}/file`} target="_blank" rel="noopener">{r.name}</a>},
    {key:'status',label:'What happened',render:(r:any)=>r.status==='Added'?<span>Added to sheet {ddmmyyyy(r.period_start)} – {ddmmyyyy(r.period_end)}</span>:<span>Not added: {r.note}{canWrite&&<button className="textbtn small" onClick={async()=>{await api(`supervisor-expenses/bills/${r.id}/reopen`,{});refresh()}}>Check again</button>}</span>},
    {key:'done_at',label:'When',render:(r:any)=>stamp(r.done_at)}]}/></details>}
  {reviewed.length>0&&<details className="ledger-more"><summary>How well photos were read · {reviewed.length} checked {reviewed.length===1?'bill':'bills'}</summary>
   <p>How often the figure read from the photo was right and needed no change. Bills added by themselves are not counted.</p>
   <div className="account-strip">{['amount','date','category'].map(k=><div key={k}><small>{k[0].toUpperCase()+k.slice(1)}</small><b>{Math.round(100*reviewed.filter(m=>m[k]).length/reviewed.length)}%</b></div>)}</div>
  </details>}
  {paper&&<PaperUpload opts={opts} current={sup} close={()=>Paper(false)} saved={async(s:number)=>{Paper(false);Sup(s);N('Sheet photo uploaded. Press “Check this sheet” to read it.');await refresh()}}/>}
  {up&&<BillUpload opts={opts} current={sup} close={()=>Up(false)} saved={(s:number,dup:number,dups:string[]=[],added:number,pending:number,failures:string[],automatic:boolean,targets:any[])=>{setDestinations(targets);Up(false);Sup(s);setOffset(0);show("All");N(`${automatic?"Automatic entry":"Manual review"} · ${added} added to Supervisor expenses · ${pending} to check. `+failures.join(' ')+(dup?`${dup===1?'This photo was':dup+' photos were'} not uploaded again, because FieldLedger already has ${dup===1?'it':'them'}. `+dups.join(' '):''));refresh()}}/>}
 </Section>;
}
