import React,{useEffect,useRef,useState} from 'react';
import {ChevronLeft,ChevronRight,Plus} from 'lucide-react';
import {AccountLink} from './account-link';
import {api,dateStr,Modal,isPayer} from './lib';
import {Busy,DataTable,ErrorText,L,Note,Section,ddmmyyyy,inr,useLoad} from './workbench';
import {PAY_MODES} from './supervisor-settlement';
import {UploadQr} from './qr-inbox';

/* QR advance: the supervisor sends a shop's QR and calls, the coordinator agrees on the call, and it is paid at once.
   No sheet and no first, second or final check (qr_advances.py). */

const num=(v:any)=>Number(String(v??'').replace(/[₹,\s]/g,''));
export const isMoney=(v:any)=>/^\d+(\.\d{1,2})?$/.test(String(v??'').replace(/[₹,\s]/g,''))&&num(v)>0;
const paise=(v:any)=>Math.round(num(v)*100);
const clock=(at:string)=>new Date(at).toLocaleTimeString('en-IN',{hour:'numeric',minute:'2-digit',timeZone:'Asia/Kolkata'});
const shop=(q:any)=>q.merchant||q.vpa||q.bank||'Shop name not in the QR';

/** Opens whenever the amount given is not the amount asked for. The reason is kept with the advance. */
export function Difference({who,asked,gives,reasons,button,save,close}:any){
 const [why,W]=useState(''),gap=(paise(gives)-paise(asked))/100,less=gap<0;
 return <Modal title={less?'Less than asked':'More than asked'} sub={who} onClose={close}><div className="pad">
  <div className="qa-diff"><div><span>Asked for</span><b>{inr(num(asked))}</b></div><div><span>Giving</span><b>{inr(num(gives))}</b></div><div className="gap"><span>{less?'Less by':'More by'}</span><b>{inr(Math.abs(gap))}</b></div></div>
  <div className="qa-why" role="group" aria-label="Common reasons">{reasons.map((r:string)=><button type="button" key={r} className="soft small" aria-pressed={why===r} onClick={()=>W(r)}>{r}</button>)}</div>
  <L label="Why" wide><input autoFocus value={why} maxLength={300} onChange={e=>W(e.target.value)} placeholder="Choose one above or type the reason"/></L></div>
  <footer><button type="button" className="soft" onClick={close}>Go back</button><Busy label={button} disabled={why.trim().length<3} run={()=>save(why.trim())}/></footer>
 </Modal>;
}

/** Best first: same amount, sent on this day, for this day's expense, then the newest. */
function ranked(items:any[],date:string,asked=''){
 const score=(q:any)=>(isMoney(asked)&&q.asked&&paise(q.asked)===paise(asked)?4:0)+(q.sent_on===date?2:0)+(q.expense_date===date?1:0);
 return items.map(q=>({...q,score:score(q)})).sort((a,b)=>b.score-a.score||b.id-a.id);
}
const whyShown=(q:any,date:string)=>q.sent_on===date?`Sent ${date===dateStr()?'today':ddmmyyyy(date)}, ${clock(q.created)}`:q.expense_date===date?`For ${ddmmyyyy(date)}, sent ${ddmmyyyy(q.sent_on)}`:`Sent ${ddmmyyyy(q.sent_on)}, for ${ddmmyyyy(q.expense_date)}`;

function Give({waiting,first,day,opts,close,saved,reload}:any){
 const [who,Who]=useState<string>(first?String(first.supervisor):''),[f,F]=useState<any>({upload:first?.id||0,asked:first?.asked||'',amount:null,confirmed:false,confirmed_with:first?.pc||'',purpose:'',mode:'UPI',date:dateStr(),paid_from:localStorage.getItem('fl-paid-from')||''});
 const [diff,D]=useState(false),[e,E]=useState(''),[add,A]=useState(false);
 const typed=useRef(!!first?.asked);
 const people=[...(opts?.supervisors||[])].filter((s:any)=>!s.archived).sort((a:any,b:any)=>Number(waiting.some((q:any)=>q.supervisor===b.id))-Number(waiting.some((q:any)=>q.supervisor===a.id))||a.name.localeCompare(b.name));
 const mine=ranked(waiting.filter((q:any)=>String(q.supervisor)===who),day,typed.current?f.asked:'');
 const q=mine.find((x:any)=>x.id===f.upload),amount=f.amount??f.asked;
 const choose=(x:any)=>F((o:any)=>({...o,upload:x.id,asked:typed.current&&o.asked?o.asked:x.asked,confirmed_with:o.confirmed_with||x.pc}));
 const person=(id:string)=>{typed.current=false;Who(id);const list=ranked(waiting.filter((x:any)=>String(x.supervisor)===id),day),good=list.filter((x:any)=>x.score);const one=good.length===1?good[0]:list.length===1?list[0]:null;
  F((o:any)=>({...o,upload:one?.id||0,asked:one?.asked||'',amount:null,confirmed:false,confirmed_with:one?.pc||opts?.supervisors.find((s:any)=>String(s.id)===id)?.pc_name||''}))};
 const ready=q&&isMoney(f.asked)&&isMoney(amount)&&f.confirmed&&f.confirmed_with.trim().length>1;
 const save=async(reason='')=>{const r=await api('qr-advances',{...f,amount,reason});await saved(r)};
 const press=async()=>{E('');if(paise(amount)!==paise(f.asked)){D(true);return}try{await save()}catch(x:any){E(x.message)}};
 const shut=()=>diff?D(false):close();
 const missing=!who?'Choose the supervisor who called.':!q?'Choose the QR they sent.':!isMoney(f.asked)?'Type the amount they asked for.':!isMoney(amount)?'Type the amount to give.':!f.confirmed?'Confirm with the coordinator, then tick the box.':f.confirmed_with.trim().length<2?'Write the coordinator’s name.':'';
 return <><Modal wide title="Give a QR advance" sub="Pay the shop’s QR in your payment app, then record it here. No money moves from here." onClose={shut}><div className="pad qa-give">
  <div><L label="Supervisor who called" wide><select autoFocus={!first} value={who} onChange={x=>person(x.target.value)}><option value="">Choose…</option>{people.map((s:any)=>{const n=waiting.filter((w:any)=>w.supervisor===s.id).length;return <option key={s.id} value={s.id}>{s.name} · {s.code}{n?` · ${n} QR waiting`:''}</option>})}</select></L>
   {who&&<><h3>{mine.length?`QR they sent (${mine.length})`:'No QR is waiting from this supervisor'}</h3>
    <div className="qa-list" role="radiogroup" aria-label="QR photos from this supervisor">{mine.map((x:any)=><label key={x.id} className={'qa-card'+(x.id===f.upload?' on':'')}><input type="radio" name="qr" aria-label={'Choose QR '+x.id} checked={x.id===f.upload} onChange={()=>choose(x)}/>
     <img src={`/api/qr-inbox/${x.id}/image`} alt="" loading="lazy"/><span><b>{shop(x)}</b><small>{whyShown(x,day)}</small>{x.asked&&<small>Asks for {inr(x.asked)}</small>}{x.note&&x.note!=='None'&&!/^Supervisor asks for ₹[\d,.]+$/.test(x.note)&&<small>“{x.note}”</small>}
      {x.score>0&&(x.score>=4||mine.some((y:any)=>y.score<x.score))&&<em className="pill good">{x.score>=4?'Same amount':'Suggested'}</em>}{x.repeat&&<small className="fs-red">Same shop and day as QR #{x.repeat.id}, already paid {inr(x.repeat.amount)}. Check it is not a repeat.</small>}</span></label>)}</div>
    {!add?<button type="button" className="textbtn small" onClick={()=>A(true)}>The QR came another way? Add its photo</button>
     :<UploadQr supervisor={Number(who)} opts={opts} date={day} done={async(r:any)=>{A(false);await reload();typed.current=!!f.asked;F((o:any)=>({...o,upload:r.id,asked:o.asked||r.suggested||''}))}}/>}</>}
  </div>
  <div>{q?<img className="qri-image" src={`/api/qr-inbox/${q.id}/image`} alt={'QR of '+shop(q)}/>:<p className="muted">The QR shows here after you choose it.</p>}
   <div className="fields"><L label="Asked for (₹)"><input inputMode="decimal" value={f.asked} onChange={x=>{typed.current=true;F({...f,asked:x.target.value})}} placeholder="e.g. 50"/></L>
    <L label="Amount to give (₹)"><input inputMode="decimal" value={amount} onChange={x=>F({...f,amount:x.target.value})} placeholder="e.g. 30"/></L>
    <L label="What it is for (optional)" wide><input value={f.purpose} maxLength={200} onChange={x=>F({...f,purpose:x.target.value})} placeholder="e.g. xerox, auto"/></L></div>
   {isMoney(f.asked)&&isMoney(amount)&&paise(amount)!==paise(f.asked)&&<p className="qa-gap">{inr(Math.abs(paise(amount)-paise(f.asked))/100)} {paise(amount)<paise(f.asked)?'less':'more'} than asked. You will be asked why.</p>}
   <div className="qa-agree"><label className="row gap"><input type="checkbox" checked={f.confirmed} onChange={x=>F({...f,confirmed:x.target.checked})}/><b>Confirmed on the call with the coordinator</b></label><L label="Coordinator’s name"><input value={f.confirmed_with} onChange={x=>F({...f,confirmed_with:x.target.value})} placeholder="Who agreed on the call"/></L></div>
   <div className="fields"><L label="How paid"><select value={f.mode} onChange={x=>F({...f,mode:x.target.value})}>{PAY_MODES.map(m=><option key={m}>{m}</option>)}</select></L>
    <L label="Paid on"><input type="date" max={dateStr()} value={f.date} onChange={x=>F({...f,date:x.target.value})}/></L></div><ErrorText e={e}/></div>
 </div><footer>{missing&&<span className="muted small grow">{missing}</span>}<button type="button" className="soft" onClick={close}>Cancel</button><button type="button" className="primary" disabled={!ready} onClick={press}>{isMoney(amount)?`Record ${inr(num(amount))} given`:'Record advance'}</button></footer></Modal>
 {diff&&<Difference who={q?.name} asked={f.asked} gives={amount} button={`Record ${inr(num(amount))} given`} close={()=>D(false)} save={save}
   reasons={paise(amount)<paise(f.asked)?['Coordinator agreed to this much only','Part now, rest with the bill','Asked more than the usual rate']:['Coordinator agreed to more','Two bills paid together']}/>}</>;
}

export function QrAdvances({user,open}:any){
 const [day,Day]=useState(dateStr()),[show,Show]=useState<'sent'|'for'|'all'>('sent'),[past,Past]=useState(false);
 const [d,err,load]=useLoad<any>('qr-advances'+(past?'':`?start=${day}&end=${day}`),[day,past]),[opts]=useLoad<any>('supervisor-expenses/options');
 const [give,Give_]=useState<any>(null),[look,Look]=useState<any>(null),[said,Said]=useState<any>(null);
 useEffect(()=>{const t=setInterval(()=>{if(!document.hidden&&!give)void load()},30000);return()=>clearInterval(t)},[load,give]);
 const pays=isPayer(user),all:any[]=d?.waiting||[],lists:any={sent:all.filter(q=>q.sent_on===day),for:all.filter(q=>q.expense_date===day),all};
 const today=day===dateStr(),move=(n:number)=>{const t=new Date(Date.parse(day)+n*86400000).toISOString().slice(0,10);if(t<=dateStr())Day(t)};
 const cancel=async(r:any)=>{const why=window.prompt(`Cancel this ${inr(r.amount)} QR advance for ${r.name}? The QR will wait for payment again. Write why.`);if(!why)return;await api(`supervisor-expenses/advances/${r.id}/cancel`,{reason:why});Said({text:'Cancelled. The QR is waiting again.'});await load()};
 const rows=ranked(lists[show],day);
 return <><Section title="QR photos waiting" sub="The supervisor sends the QR and calls. Agree the amount with the coordinator, pay it, and record it here."
   actions={pays&&<button className="primary" onClick={()=>{Said(null);Give_({})}}><Plus size={15}/>Give a QR advance</button>}>
   {said&&<Note kind="good">{said.text}{said.sheet&&<> <button className="textbtn" onClick={()=>open(said.sheet)}>Open expense sheet #{said.sheet}</button></>}</Note>}
   <div className="filterbar"><div className="stepper" role="group" aria-label="Day"><button className="iconbtn" aria-label="Previous day" onClick={()=>move(-1)}><ChevronLeft size={16}/></button>
     <label className="field"><span>Day</span><input type="date" aria-label="Day" max={dateStr()} value={day} onChange={x=>x.target.value&&Day(x.target.value)}/></label><button className="iconbtn" aria-label="Next day" disabled={today} onClick={()=>move(1)}><ChevronRight size={16}/></button></div>
    {([['sent',today?'Sent today':'Sent on this day'],['for',today?'For today’s expense':'For this day’s expense'],['all','All not paid']] as const).map(([k,t])=><button key={k} className="soft small" aria-pressed={show===k} onClick={()=>Show(k)}>{t} {d?lists[k].length:'…'}</button>)}</div>
   <ErrorText e={err}/>
   {d&&<DataTable rows={rows} empty={show!=='all'&&all.length?`No QR here. ${all.length} from other days ${all.length===1?'is':'are'} under “All not paid”.`:'No QR is waiting.'} cols={[
    {key:'id',label:'QR',render:(r:any)=><button className="qa-thumb" aria-label={'View QR '+r.id} onClick={()=>Look(r)}><img src={`/api/qr-inbox/${r.id}/image`} alt="" loading="lazy"/></button>},
    {key:'name',label:'Supervisor',render:(r:any)=><><AccountLink id={r.supervisor} name={r.name}/><small>{r.ulb||r.code}{r.pc?' · PC '+r.pc:''}</small></>},
    {key:'merchant',label:'Shop',render:(r:any)=><>{shop(r)}{r.note&&r.note!=='None'&&<small>{r.note}</small>}{r.repeat&&<small className="fs-red">Same shop and day as QR #{r.repeat.id}, already paid {inr(r.repeat.amount)}</small>}</>},
    {key:'sent_on',label:'Sent',render:(r:any)=><>{r.sent_on===dateStr()?'Today':ddmmyyyy(r.sent_on)}, {clock(r.created)}{r.expense_date!==r.sent_on&&<small>for {ddmmyyyy(r.expense_date)}</small>}</>},
    {key:'asked',label:'Asked for',num:true,render:(r:any)=>r.asked?inr(r.asked):'—'},
    ...(pays?[{key:'go',label:'',render:(r:any)=><button className="soft small" onClick={()=>{Said(null);Give_({first:r})}}>Give advance</button>}]:[])]}/>}
  </Section>
  <Section title={past?'QR advances given':`QR advances given ${today?'today':'on '+ddmmyyyy(day)}`} sub="Each one is taken off the supervisor’s expense sheet once, as an advance." actions={<label className="small"><input type="checkbox" checked={past} onChange={x=>Past(x.target.checked)}/> All days</label>}>
   {d?.given.length>0&&<p className="small">Given: <b>{inr(d.given.filter((r:any)=>!r.cancelled).reduce((t:number,r:any)=>t+paise(r.amount),0)/100)}</b></p>}
   {d&&<DataTable rows={d.given} empty="No QR advance given." cols={[{key:'date',label:'Given on',date:true},{key:'name',label:'Supervisor',render:(r:any)=><><AccountLink id={r.supervisor} name={r.name}/><small>{r.ulb||r.code}</small></>},
    {key:'merchant',label:'Shop',render:(r:any)=><button className="textbtn" onClick={()=>Look({...r,id:r.upload})}>{shop(r)}</button>},
    {key:'asked',label:'Asked for',money:true},{key:'amount',label:'Given',money:true},
    {key:'less',label:'Difference',num:true,render:(r:any)=>Number(r.less)?<>{inr(Math.abs(Number(r.less)))} {Number(r.less)>0?'less':'more'}<small>{r.reason}</small></>:'—'},
    {key:'confirmed_with',label:'Agreed with'},
    {key:'left',label:'Settled',render:(r:any)=>r.cancelled?<><span className="pill grey">Cancelled</span><small>{r.cancel_reason}</small></>:r.sheets.length?<>{r.sheets.map((s:any)=><button key={s.sheet} className="textbtn" onClick={()=>open(s.sheet)}>On sheet #{s.sheet}</button>)}</>:<span className="pill amber">Not on a sheet yet</span>},
    ...(pays?[{key:'x',label:'',render:(r:any)=>r.cancelled?null:<Busy cls="textbtn danger small" label="Cancel" run={()=>cancel(r)}/>}]:[])]}/>}
  </Section>
  {give&&<Give {...give} waiting={all} day={day} opts={opts} reload={load} close={()=>Give_(null)} saved={async(r:any)=>{Give_(null);Said({text:`${inr(r.amount)} given to ${r.name} as a QR advance.${r.sheet?' It is already taken off the expense sheet for that date.':' It will come off the next expense sheet.'}`,sheet:r.sheet});await load()}}/>}
  {look&&<Modal title={look.name} sub={shop(look)} onClose={()=>Look(null)}><div className="pad"><img className="qri-image" src={`/api/qr-inbox/${look.id}/image`} alt={'QR of '+shop(look)}/></div></Modal>}
 </>;
}
