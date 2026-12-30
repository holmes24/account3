import React,{useState} from 'react';
import {Check,ChevronRight,MoreHorizontal} from 'lucide-react';
import {api} from './lib';
import {Busy,ErrorText,ddmmyyyy,useLoad} from './workbench';

/* One sheet, one process: the steps with the person at each step (top of the sheet), and one bar that stays in view
   at the bottom and says what to do now, or who has the sheet. Used by expense sheets, wage sheets and advances. */

export const OpenSheet=React.createContext<((entity:string,id:any)=>void)|null>(null);
export const STEP_NAME:any={'Signatory approval':'Final approval'};
const step=(s:string)=>STEP_NAME[s]||s;
const lower=(s:string)=>step(s).toLowerCase();
const either=(xs:string[]=[])=>xs.length>2?xs.slice(0,2).join(', ')+' or others':xs.join(' or ');
const day=(at?:string|null)=>at?ddmmyyyy(at.length>10?new Date(new Date(at).getTime()+330*60000).toISOString().slice(0,10):at):'';

/** Everything the steps, the bar and the remarks of one sheet share. */
export function useReview(entity:string,id:any,version:any){
 const [d,err,load]=useLoad<any>(id?`review/${entity}/${id}`:null,[id,version]);
 const [note,N]=useState(''),[e,E]=useState(''),[edits,edit]=useState<any>({}),[decision,decide]=useState(''),[editing,showEditor]=useState(false),[ask,Ask]=useState<any>(null),[said,Said]=useState('');
 const doStep=async(changed?:any)=>{E('');try{await api(`review/${entity}/${id}/step`,{stage:d.stage,note,version:d.sheet.version,edits,decision});N('');edit({});decide('');showEditor(false);Said(step(d.stage)+' done.');await load();if(changed)await changed()}catch(x:any){E(x.message)}};
 const sendBack=async(why:string,changed?:any)=>{E('');try{await api(`review/${entity}/${id}/back`,{note:why,version:d.sheet.version});Said('Sent back.');await load();if(changed)await changed();return true}catch(x:any){E(x.message);return false}};
 return {entity,id,d,err,load,note,N,e,E,edits,edit,decision,decide,editing,showEditor,ask,Ask,said,Said,doStep,sendBack};
}

/** The whole path of the sheet with names. `state` is Draft, Submitted, Approved, Paid or Rejected. */
export function Steps({rv,state,paid}:any){
 const d=rv.d;if(!d)return null;
 const names=d.people||{};
 const list=[...d.stages,{stage:'Payment',done:state==='Paid',current:state==='Approved',at:paid?.at,by:paid?.by}];
 return <ol className="steps" aria-label="Steps of this sheet">{list.map((s:any,i:number)=>{
  const done=s.done&&state!=='Draft'&&state!=='Rejected',now=!done&&state!=='Draft'&&state!=='Rejected'&&s.current;
  const who=s.stage==='Signatory approval'&&done?either(names[s.stage]):done?(s.by?s.by+(s.on_behalf?' for '+s.on_behalf:''):''):either(names[s.stage]);
  return <li key={s.stage} className={done?'done':now?'now':''} aria-current={now?'step':undefined}>
   <span className="dot">{done?<Check size={14}/>:i+1}</span><div><b>{step(s.stage)}</b><small>{who||(done?'':'Nobody chosen')}</small><small>{done?(day(s.at)||'Done'):now?'Now':''}</small>{done&&s.note&&s.stage!=='Signatory approval'&&<small className="said">“{s.note}”</small>}</div></li>})}</ol>;
}

/** The bar at the bottom of a sheet. */
export function ActionBar({rv,user,state,changed,unsaved,unsavedText,send,approve,pay,menu:own=[],waitingText,fix}:any){
 const d=rv.d,[back,Back]=useState<string|null>(null),[why,Why]=useState<any>(null),[record,Record]=useState(false);
 const openNext=React.useContext(OpenSheet);
 const turn=!!d?.turn&&state==='Submitted';
 const mineNow=turn||(state==='Approved'&&pay)||(state==='Draft'&&send);
 const [w]=useLoad<any>(d&&!mineNow&&openNext?'review/waiting':null,[d?.stage,state,rv.id]);
 if(rv.err)return <div className="actionbar"><ErrorText e={rv.err}/></div>;
 // Just after sending, the sheet is already submitted but its steps are still being fetched.
 if(!d||(state==='Submitted'&&!d.stage))return <div className="actionbar"><p>Loading…</p></div>;
 if(fix&&(fix.count>0||fix.error))return <div className="actionbar mine" role="region" aria-label="What to do now">
  <div className="say"><b>{fix.title||`${fix.count} bill${fix.count===1?'':'s'} changed`}</b><span>{fix.text||'Save the changes. Then you can finish your check.'}</span></div>
  <div className="do"><button type="button" className="primary" data-save disabled={fix.busy} onClick={fix.save}>{(fix.working??fix.busy)?'Saving…':fix.label||'Save changes'}</button><button type="button" className="soft" onClick={fix.undo}>Undo</button></div>
  <ErrorText e={fix.error}/>
 </div>;
 const at=d.stage,pcs=user?.role==='PCS',kind=d.sheet.entity,coord=d.sheet.coordinator_name||'the coordinator',who=either(d.people?.[at]);
 const next=(w?.items||[]).find((x:any)=>x.mine&&!(x.id===rv.id&&x.entity===d.sheet.entity));
 const remarks=d.open_remarks>0;
 let title='',text='',main:any=null,asked=false;
 const cont=!!d.can.coordinator,writing=cont&&(turn||record),noBank=state==='Draft'&&send&&!send.why&&send.bank;
 if(state==='Draft'){title=send?'Your turn: finish the sheet and send it':'This sheet is not sent for checking yet';text=send?(send.why||(noBank?`${noBank.text} Add it, then send the sheet for checking.`:'When every bill is entered, send it for the first check.')):'Accounts is still entering the bills.';
  if(noBank)title='Your turn: add the bank account';
  main=noBank?<>{noBank.go&&<button className="primary" onClick={noBank.go}>Add bank account</button>}<button className="soft" onClick={()=>Why({label:'Send for checking',text:'',ask:'Why is there no bank account? e.g. paid in cash',send:true})}>Send without it</button></>:send&&<Busy label="Send for checking" disabled={!!send.why} run={()=>send.run('')}/>}
 else if(state==='Rejected'){title='This sheet is rejected';text='Nothing is paid. The reason is written above.'}
 else if(state==='Paid'){title='Finished: this is paid';text='Nothing more to do.'}
 else if(state==='Approved'){title=pay?`Your turn: pay ${pay.amount}`:'Approved, waiting for payment';text=pay?'It is approved. Pay it, then record the payment.':`${either(d.people?.Payment)||'Accounts'} pays it now.`;
  main=pay&&pay.run&&<button className="primary" onClick={pay.run}>{pay.label||'Go to payment'}</button>}
 else if(turn){title=`Your turn: ${lower(at)}`;
  text=at==='First check'?(kind==='fs_advance_ask'?'Check the reason, the amount and any earlier advance not yet settled.':kind==='wage_comparison'?'Check the plate counts and the rates, and correct what is wrong. Then press the button.':'Look at every bill and amount, and correct what is wrong. Then press the button.')
   :at==='Second check'?`${kind==='fs_advance_ask'?'Confirm the amount.':'Verify the figures once more and correct them.'} After you, it goes to ${d.stages.some((s:any)=>s.stage==='Coordinator review')?either(d.people['Coordinator review'])||'the coordinator':either(d.people['Signatory approval'])||'the final approver'}.`
   :at==='Coordinator review'?(pcs?'These are your supervisor’s expenses. Write what you checked, and the reason for any bill not submitted.':`${coord} has no login. Ask on a call and write the answer here.`)
   :remarks?`${d.open_remarks} remark${d.open_remarks===1?'':'s'} must be answered and closed before you can approve.`:'Both checks are done. Approve it, or send it back with the reason.'}
 else{title=who?`Now with ${who}: ${lower(at)}`:`Waiting for the ${lower(at)}`;
  text=waitingText||(d.can.correct&&!d.can.check&&Object.keys(d.proposal||{}).length>0?'The coordinator proposed deductions. Junior accounts decides them at the first check, then the sheet comes to you.':d.can.correct&&user?.role==='Verifier'?'You can already open and correct this sheet. It comes to you after the first check.':user?.duties?.pay?'Nothing for you to do now. It comes back to you for payment after the final approval.':'Nothing for you to do now.');
  if(d.to_do&&state==='Submitted'){const answer=d.to_do.action==='Answer it';asked=true;title=answer?`Your turn: answer ${d.to_do.by||'the remark'}`:'Your turn: read the answer and close the remark';
   text=`“${d.to_do.text}”`+(who?` The sheet is with ${who} (${lower(at)}).`:'');
   main=<button className="primary" onClick={()=>document.getElementById('sheet-remarks')?.scrollIntoView({behavior:'smooth',block:'center'})}>{answer?'Go to the question':'Go to the remark'}</button>}
  else if(!who&&at==='Second check')text='No other login can do the second check. Add an accountant in Settings, Team.'}
 const stepLabel=(Object.keys(rv.edits).length?'Save edits and mark ':'Mark ')+String(at).toLowerCase()+' done';
 const run=()=>rv.doStep(changed);
 // The final approver can do a check when the checker is away. Until then it is not offered as a step for them.
 const menu=[state==='Submitted'&&!turn&&d.can.check&&{label:`Do the ${String(at).toLowerCase()} yourself`,help:`Only when ${who||'the checker'} is away. It is recorded in your name.`,run},...own];
 return <div className={'actionbar'+(mineNow||asked?' mine':'')} role="region" aria-label="What to do now">
  <div className="say" role="status">{rv.said&&<span className="said"><Check size={14}/>{rv.said}</span>}<b>{title}</b><span>{turn&&unsaved?<b>{unsavedText||'Save or undo your bill changes first.'}</b>:text}</span>
   {d.sent_back&&state==='Submitted'&&<span className="fs-red">{d.sent_back.text}</span>}</div>
  <div className="do">
   {why&&(!why.send||noBank)?<><input className="grow" autoFocus value={why.text} onChange={x=>Why({...why,text:x.target.value})} placeholder={why.ask} aria-label={why.label+': reason'}/>
     <button className={why.danger?'danger':'primary'} disabled={why.text.trim().length<3} onClick={async()=>{rv.E('');try{await (why.send?send.run:why.run)(why.text.trim());rv.Said('');Why(null)}catch(x:any){rv.E(x.message)}}}>{why.label}</button><button className="textbtn" onClick={()=>Why(null)}>Cancel</button></>
   :back!==null?<><input className="grow" autoFocus value={back} onChange={x=>Back(x.target.value)} placeholder="What must be corrected?" aria-label="Reason for sending back"/>
     <button className="primary" disabled={back.trim().length<3} onClick={async()=>{if(await rv.sendBack(back,changed))Back(null)}}>Send back</button><button className="textbtn" onClick={()=>Back(null)}>Cancel</button></>
   :<>
    {main}
    {turn&&d.can.check&&<button className="primary" disabled={unsaved} onClick={run}><Check size={15}/>{stepLabel}</button>}
    {state==='Submitted'&&writing&&<><input className="grow" value={rv.note} onChange={x=>rv.N(x.target.value)} placeholder={pcs?'What you checked, e.g. all bills seen, hotel bill lost':`What ${coord} said, e.g. checked on call, OK`} aria-label="Coordinator's review"/>
      <button className="primary" disabled={rv.note.trim().length<3} onClick={run}>{pcs?'Mark coordinator review done':`Record ${coord}'s review`}</button></>}
    {state==='Submitted'&&cont&&!writing&&<button className="soft" onClick={()=>Record(true)}>{coord} answered on a call</button>}
    {state==='Submitted'&&at==='Signatory approval'&&approve&&<Busy label={approve.label} disabled={remarks} run={async()=>{await approve.run();rv.Said('Approved.')}}/>}
    {turn&&d.can.back&&<button className="soft" onClick={()=>Back('')}>Send back<span className="long-word"> to {String(d.can.back).toLowerCase()}</span></button>}
    {turn&&!pcs&&at!=='Coordinator review'&&d.sheet.coordinator_name&&<button className="soft" onClick={()=>{rv.Ask({kind:'Question for coordinator',text:'',row_ref:''});setTimeout(()=>document.getElementById('sheet-remarks')?.scrollIntoView({behavior:'smooth',block:'center'}),50)}} aria-label={'Ask '+d.sheet.coordinator_name}>Ask <span className="long-word">{d.sheet.coordinator_name}</span><span className="short-word">coordinator</span></button>}
    {!mineNow&&!asked&&next&&<button className="primary next-one" onClick={()=>openNext!(next.entity,next.id)}><span>Next for you: {next.title}</span><ChevronRight size={15}/></button>}
    {menu.filter(Boolean).length>0&&<details className="menu up"><summary className="soft" aria-label="More actions for this sheet"><MoreHorizontal size={16}/>More</summary><div>{menu.filter(Boolean).map((m:any)=><button key={m.label} className={m.danger?'danger':''} onClick={async()=>{rv.E('');if(m.ask){Why({...m,text:''});return}try{await m.run('')}catch(x:any){rv.E(x.message)}}}><span>{m.label}{m.help&&<small>{m.help}</small>}</span></button>)}</div></details>}
   </>}
  </div>
  <ErrorText e={rv.e}/>
 </div>;
}
