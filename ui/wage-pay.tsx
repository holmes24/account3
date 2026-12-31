import {wageWeek} from './periods';
import React,{useState} from 'react';
import {ChevronLeft,ChevronRight} from 'lucide-react';
import {api,sum,Modal} from './lib';
import {useLoad,Section,Note,ErrorText,Busy,Reload,L,inr,ddmmyyyy} from './workbench';

/* Wages → Pay wages: who is to be paid. The same steps as Expenses → Pay supervisors. */

const today=()=>{const d=new Date();return [d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-')};
const total=(l:any[])=>inr(sum(l.map(x=>String(x.amount))));
const people=(n:number)=>`${n} worker${n===1?'':'s'}`;
const from=()=>localStorage.getItem('fl-paid-from')||'YES BANK';
async function save(path:string,fallback:string){
 const r=await fetch('/api/'+path);
 if(!r.ok)throw Error((await r.json().catch(()=>({}))).detail||'Could not prepare the Excel.');
 const a=document.createElement('a');a.href=URL.createObjectURL(await r.blob());a.download=/filename="(.+?)"/.exec(r.headers.get('content-disposition')||'')?.[1]||fallback;a.click();URL.revokeObjectURL(a.href)}

export function WagesToPay({open,openLate,done}:any){
 const [data,err,load]=useLoad<any>('wage-payments/due',[]);
 const [sel,Sel]=useState<string[]>([]),[dates,Dates]=useState<string[]|null>(null),[every,Ev]=useState(false),[asking,Ask]=useState(false),[filled,Filled]=useState('');
 const items:any[]=data?.items||[];
 // This week, or the latest week with wages to pay when this one has none yet.
 const inside=(x:any,[a,b]:string[])=>(!a||x.start>=a)&&(!b||x.end<=b);
 const now=wageWeek(),last=items.find(x=>x.sheet)||items[0];
 const span=dates||(!last||items.some(x=>inside(x,now))?now:[last.start,last.end]);
 const recent=items.filter(x=>inside(x,span)),shown=every?items:recent,can=shown.filter(x=>x.ready),chosen=can.filter(x=>sel.includes(x.id));
 const show=(d:string[])=>{Filled('');Dates(d);Ev(false);Sel([])};
 const step=(n:number)=>show(span.map(x=>{const d=new Date(x+'T00:00:00Z');d.setUTCDate(d.getUTCDate()+7*n);return d.toISOString().slice(0,10)}));
 const hidden=items.filter(x=>!shown.includes(x)),valid=!!span[0]&&!!span[1]&&span[0]<=span[1],noBank=shown.length-can.length;
 const lacking=[...new Set(shown.filter(x=>!x.ready&&x.sheet).map(x=>x.sheet))];
 const groups:any[][]=[];
 for(const x of shown){const g=groups.find(g=>g[0].sheet===x.sheet&&(x.sheet||g[0].ulb===x.ulb));if(g)g.push(x);else groups.push([x])}
 const tick=(xs:any[],on:boolean)=>{const ids=xs.filter(x=>x.ready).map(x=>x.id);Sel(on?[...new Set([...sel,...ids])]:sel.filter(i=>!ids.includes(i)))};
 const all=(xs:any[])=>{const c=xs.filter(x=>x.ready);return c.length>0&&c.every(x=>sel.includes(x.id))};
 const excel=()=>save(`wage-payments/chosen-sheet?payees=${chosen.map(x=>x.id).join(',')}&paid_from=${encodeURIComponent(from())}`,'Wage-bank-payments.xlsx');
 // The office's own report: those not paid yet, or everyone once the week is paid.
 const report=(kind:string)=>()=>{
  const xs=(every?items:recent).filter(x=>x.sheet&&(x.wage_type==='FE wages')===(kind==='fe'));
  const d=every&&items.length?[items.map(x=>x.start).sort()[0],items.map(x=>x.end).sort().pop()]:span;
  return save(`wage-reports/${kind}?start=${d[0]}&end=${d[1]}&rows=${xs.length?'unpaid':'all'}&paid_from=${encodeURIComponent(from())}`,'Wages.xlsx')};
 return <Section title="Workers to pay" sub="Pay them from your bank, tick their names and press “Mark paid”. No money is sent from here." actions={<Reload load={load}/>}>
  <ErrorText e={err}/>
  {!data&&!err&&<p className="muted">Loading…</p>}
  {data&&<>
   <div className="filterbar">
    <div className="stepper" role="group" aria-label="Wage dates">
     <button className="iconbtn" aria-label="Previous week" title="Previous week" disabled={!valid} onClick={()=>step(-1)}><ChevronLeft size={16}/></button>
     <L label="Work period from"><input type="date" value={span[0]} onChange={e=>show([e.target.value,span[1]])}/></L>
     <L label="Work period to"><input type="date" value={span[1]} onChange={e=>show([span[0],e.target.value])}/></L>
     <button className="iconbtn" aria-label="Next week" title="Next week" disabled={!valid} onClick={()=>step(1)}><ChevronRight size={16}/></button></div>
    <button className={'soft small'+(every?' selected':'')} aria-pressed={every} onClick={()=>{Dates(span);Ev(true);Sel([])}}>All dates</button>
    <div className="row gap" style={{alignItems:'center',flexWrap:'wrap',marginLeft:'auto'}}><span role="status"><b>{chosen.length?`${people(chosen.length)} ticked, ${total(chosen)}`:`${total(shown)} to pay`}</b></span>
     <Busy cls="soft" label="Excel for the bank" disabled={!chosen.length} run={excel}/>
     <button className="primary" disabled={!chosen.length} onClick={()=>Ask(true)}>Mark paid</button></div></div>
   {!items.length&&<p>No worker is waiting for payment.{data.waiting>0&&` ${data.waiting} wage sheet${data.waiting===1?' is':'s are'} still being checked.`}</p>}
   {hidden.length>0&&<p className="muted small">{shown.length?'':'Nothing to pay in these dates. '}{people(hidden.length)} more, {total(hidden)}, in other dates. Press “All dates” to see {hidden.length===1?'this worker':'them'}.</p>}
   {noBank>0&&<><Note kind="warn">{people(noBank)} without a bank account cannot be ticked. Press “Add it” in the list, or fill the accounts used last time.</Note>
    {lacking.length>0&&<div className="row gap" style={{margin:'10px 0'}}><Busy cls="soft small" label="Use last time’s accounts" run={async()=>{let n=0;for(const id of [...lacking].reverse())try{n+=(await api('wage-comparisons/'+id+'/last-accounts',{})).filled}catch(x:any){if(!/^No account from an earlier/.test(x.message))throw x}Dates(span);await load();Filled(n?`Filled the account of ${people(n)}. Check the names in the list before paying.`:'No earlier account was found for these workers. Press “Add it” in the list.')}}/></div>}</>}
   {filled&&<Note>{filled}</Note>}
   {data.held>0&&<p className="muted small">{people(data.held)} on hold {data.held===1?'is':'are'} not in this list.</p>}
   {shown.length>0&&<div className="dt-wrap dt-cards"><table className="dt"><thead><tr><th style={{width:34}}><input type="checkbox" aria-label="Tick all" disabled={!can.length} checked={all(shown)} onChange={e=>tick(shown,e.target.checked)}/></th><th>Worker</th><th>Bank account</th><th className="num">To pay</th></tr></thead><tbody>
    {groups.map(g=><React.Fragment key={g[0].id}>
     <tr className="paygroup"><td data-label="I paid all of these"><input type="checkbox" aria-label={`Tick everyone in ${g[0].ulb}`} disabled={!g.some(x=>x.ready)} checked={all(g)} onChange={e=>tick(g,e.target.checked)}/></td>
      <td colSpan={2} data-label="Wage sheet"><button className="textbtn" onClick={()=>g[0].sheet?open(g[0].sheet):openLate()}><b>{g[0].ulb}</b></button> <span className="muted small">{g[0].wage_type}{g[0].sheet?<>, <span className="nowrap">{ddmmyyyy(g[0].period_from)} – {ddmmyyyy(g[0].period_to)}</span>{g[0].pc?', PC '+g[0].pc:''}</>:''}</span></td>
      <td data-label="Total" className="num"><b>{total(g)}</b></td></tr>
     {g.map(x=><tr key={x.id} className={chosen.includes(x)?'selected':''}>
      <td data-label="I paid this"><input type="checkbox" aria-label={`Paid ${x.name}, ${inr(x.amount)}`} disabled={!x.ready} checked={chosen.includes(x)} onChange={e=>tick([x],e.target.checked)}/></td>
      <td data-label="Worker"><b>{x.name}</b>{x.sheet?x.team&&x.team!==x.name&&<small className="block muted">{x.team}</small>:<small className="block muted">Work of {ddmmyyyy(x.period_from)}{x.period_to!==x.period_from&&' – '+ddmmyyyy(x.period_to)}</small>}</td>
      <td data-label="Bank account">{x.ready?<>{x.holder}<small className="block muted">····{x.last4}{x.bank?' · '+x.bank:''}</small></>:<span className="fs-red">No account. <button className="textbtn" onClick={()=>x.sheet?open(x.sheet):openLate()}>Add it</button></span>}</td>
      <td data-label="To pay" className="num">{inr(x.amount)}</td></tr>)}
    </React.Fragment>)}
   </tbody></table></div>}
   <div className="row gap wrap" style={{alignItems:'center',marginTop:14}}><span className="muted small">Wage reports in your office format, for these dates:</span>
    <Busy cls="soft small" label="Regular wages report" disabled={!valid} run={report('regular')}/>
    <Busy cls="soft small" label="FE wages report" disabled={!valid} run={report('fe')}/></div></>}
  {asking&&<PaidDialog items={chosen} close={()=>Ask(false)} done={(x:string)=>{Ask(false);Sel([]);Dates(span);load();done(x)}}/>}
 </Section>;
}

/** Asked once, after the workers are ticked: when and from which bank they were paid. */
function PaidDialog({items,close,done}:any){
 const [paidOn,PO]=useState(today()),[bank,B]=useState(from()),all=total(items);
 return <Modal title={`Mark ${all} as paid`} sub={`${people(items.length)}. Only after you have paid them.`} onClose={close}><div className="pad">
  <div className="dt-wrap" style={{maxHeight:320,overflowY:'auto'}}><table className="dt"><tbody>{items.map((x:any)=><tr key={x.id}><td><b>{x.name}</b><small className="block muted">{x.holder} ····{x.last4}</small></td><td className="num"><b>{inr(x.amount)}</b></td></tr>)}</tbody></table></div>
  <div className="fields" style={{margin:'14px 0'}}>
   <L label="Paid on"><input type="date" value={paidOn} max={today()} onChange={e=>PO(e.target.value)}/></L>
   <L label="Paid from"><input value={bank} onChange={e=>{B(e.target.value);localStorage.setItem('fl-paid-from',e.target.value)}} placeholder="YES BANK / GPay"/></L></div>
  <div className="row gap" style={{justifyContent:'flex-end'}}><button className="soft" onClick={close}>Cancel</button>
   <Busy label={`Yes, ${all} is paid`} disabled={!paidOn} run={async()=>{
    const r=await api('wage-payments',{paid_on:paidOn,paid_from:bank,items:items.map((x:any)=>({payee:x.id}))});
    done(`Marked ${people(r.count)} paid, ${inr(r.total)}.`)}}/></div>
 </div></Modal>;
}
