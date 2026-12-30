import React from 'react';
import {ChevronRight} from 'lucide-react';
import {DataTable,Section,Signed,ddmmyyyy,useLoad} from './workbench';

/* Home, first block: what this login does in the office process, and the sheets waiting for that person now. */

const STEP:any={'First check':'First check','Second check':'Second check','Coordinator review':'Coordinator review','Signatory approval':'Approve'};
export const partOf=(u:any)=>{const d=u?.duties||{};
 if(d.coordinate)return 'You look over your supervisors’ expense sheets before the final approval, answer questions, and ask for advances.';
 if(d.approve&&!d.check)return 'You give the final approval. Send a sheet back with the reason, or ask the coordinator, when something is not clear.';
 if(d.verify&&!d.check)return 'You make the second check. When you are satisfied, an expense sheet goes to its coordinator, if it has one, then to the project manager. Wages and advances go straight to the project manager. You can also open and correct everything else.';
 if(d.check&&!d.approve)return d.verify?'You make the first and second check, then pay what is approved.':'You make the first check, then pay what is approved.';
 return ''};
const range=(r:any)=>r.entity==='fs_advance_ask'?`Needed by ${ddmmyyyy(r.period_from)}`:`${ddmmyyyy(r.period_from)} to ${ddmmyyyy(r.period_to)}`;

export function MyTurn({user,work,open}:any){
 const [notices]=useLoad<any>('review/notices',[user?.id,work.turns?.length]);
 const mine=(work.turns||[]).filter((t:any)=>t.mine).map((t:any)=>({...t,key:t.entity+t.id,amount:t.entity==='fs_expense_sheet'?work.fs?.find((x:any)=>x.id===t.id)?.net_payable??null:t.amount}));
 const asked=(notices?.items||[]).filter((n:any)=>n.type==='remark'&&n.mine);
 return <>
  <Section title="Your turn" sub={partOf(user)}>
   {!mine.length&&asked.length>0?<p>{asked.length===1?'One remark needs':asked.length+' remarks need'} your answer. See below.</p>:<DataTable search={false} rows={mine} onRow={(r:any)=>open(r.entity,r.id)} empty="No sheet is waiting for you." cols={[
    {key:'title',label:'Sheet',render:(r:any)=><><b>{r.title}</b><small>{range(r)}</small></>},
    {key:'amount',label:'Amount',num:true,render:(r:any)=>r.amount==null||r.amount===''?'—':<Signed v={r.amount} note="supervisor owes"/>},
    {key:'stage',label:'What to do',render:(r:any)=><><b>{STEP[r.stage]||r.stage}</b>{r.sent_back&&<small className="fs-red">{r.sent_back.text}</small>}</>},
    {key:'done',label:'Already done',render:(r:any)=>r.done.length?r.done.map((x:any)=><small key={x.stage}>{x.stage}: {x.by}</small>):<small>Nothing yet</small>},
    {key:'working_days',label:'Waiting',num:true,render:(r:any)=><span className={r.late?'fs-red':''}>{r.working_days} day{r.working_days===1?'':'s'}{r.late?', late':''}</span>},
    {key:'go',label:'',render:()=><span className="linklike">Open <ChevronRight size={13}/></span>}]}/>}
  </Section>
  {asked.length>0&&<Section title="Remarks for you" sub="Open one to answer it, or to close it when the answer is fine.">
   <DataTable search={false} rows={asked.map((n:any)=>({...n,key:n.remark}))} onRow={(r:any)=>open(r.entity,r.id)} cols={[
    {key:'title',label:'Sheet',render:(r:any)=><><b>{r.title}</b><small>{range(r)}</small></>},
    {key:'text',label:'Remark',render:(r:any)=><>{r.row_ref?<b>{r.row_ref}: </b>:null}{r.text}<small>{r.kind} · {r.by_name}</small>{r.reply&&<small><b>Answer:</b> {r.reply}</small>}</>},
    {key:'action',label:'What to do'},{key:'go',label:'',render:()=><span className="linklike">Open <ChevronRight size={13}/></span>}]}/>
  </Section>}
 </>;
}
