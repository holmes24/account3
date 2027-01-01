import {AccountLink} from './account-link';
import React,{useState} from 'react';
import {Modal,sum,FIN} from './lib';
import {PayPanel} from './supervisor-pay';
import {ChevronRight} from 'lucide-react';
import {DataTable,useLoad,Section,Note,inr,Signed,ddmmyyyy} from './workbench';
import {AdvancesSection} from './supervisor-settlement';
import {weekLabel} from './weekly-fooding';
import {OpenSheet} from './process';

// Wage sheets and field supervisor expense sheets are approved and paid on their own pages.
// These panels bring them onto Approvals and Payments so a first-time user finds them there too.
const period=(a:string,b:string)=>`${ddmmyyyy(a)} – ${ddmmyyyy(b)}`;
const WAITING:any={Submitted:'Being checked','Coordinator confirmed':'Waiting for project manager'};
/** Who has a sheet now, in the same words on every page. */
export const STAGE:any={'First check':'Waiting for first check','Second check':'Waiting for second check','Coordinator review':'Waiting for coordinator','Signatory approval':'Waiting for final approval'};
export const stageOf=(turns:any[],entity:string,id:any)=>turns.find((t:any)=>t.entity===entity&&t.id===id);
export function useWork(on=true,deps:any[]=[],finance=true,team=false){
 const [wc]=useLoad<any[]>(on&&finance?'wage-comparisons?status=':null,deps);
 const [wp,paymentError]=useLoad<any>(on&&finance?'wage-payments/status':null,deps);
 const [fs,,reloadSupervisors]=useLoad<any>(on?team?'team/expenses?summary=true':'supervisor-expenses?summary=true':null,deps);
 const [food]=useLoad<any>(on?'weekly-fooding/summary':null,deps);
 const [turns,,reloadTurns]=useLoad<any>(on?'review/waiting':null,deps);
 const [asks]=useLoad<any>(on?'advance-requests?all=1':null,deps);
 return {reload:async()=>{await Promise.all([reloadSupervisors(),reloadTurns()])},asks:asks?.items||[],turns:on?turns?.items||[]:[],reloadSupervisors,food:on?food?.weeks||[]:[],wc:on&&finance?wc||[]:[],wp:on&&finance?wp||{}:{},paymentError,hasPayments:on&&finance&&!!wp,fs:on?fs?.items||[]:[],ready:!!(wc&&fs&&food)};
}

/** Counts for the menu: sheets waiting for this person, and approved sheets not fully paid. */
export function workCounts(w:any,signatory=false){
 const approvals=(w.turns||[]).filter((t:any)=>t.mine).length+(signatory?w.food.filter((x:any)=>x.sign).length:0);
 const payments=(w.hasPayments?w.wc:[]).filter((c:any)=>c.status==='Approved'&&(w.wp[c.id]?.state||'Unpaid')!=='Paid'&&w.wp[c.id]?.state!=='Via claims').length+w.fs.filter((x:any)=>['Unpaid','Part paid'].includes(x.state)).length+w.food.filter((x:any)=>x.pay).length+(w.asks||[]).filter((x:any)=>x.status==='Approved').length;
 const checking=(w.turns||[]).filter((t:any)=>t.mine&&t.stage!=='Signatory approval').length;
 return {approvals,payments,checking};
}

const DONE:any={'Awaiting review':{title:'Sheets awaiting approval',empty:'Nothing is waiting for approval right now.'},
 Approved:{title:'Approved, still to pay',empty:'No approved sheet is waiting for payment.'},
 Paid:{title:'Paid sheets',empty:'No sheet is fully paid yet.'},Rejected:{title:'Rejected sheets',empty:'No sheet is rejected.'}};
export function ApprovalHub({openWage,openExpense,openFooding,openAdvance,signatory=false,stage='Awaiting review'}:any){
 const {wc,wp,fs,food,ready,turns,asks}=useWork();
 if(!ready)return null;
 const now=(entity:string,x:any,other:string)=>STAGE[stageOf(turns,entity,x.id)?.stage]||other;
 const turn=(entity:string,x:any)=>{const t=stageOf(turns,entity,x.id);return t?{mine:t.mine,days:t.working_days,late:t.late,remarks:t.open_remarks}:{}};
 const text=DONE[stage]||DONE['Awaiting review'];
 const waiting=stage==='Awaiting review';
 const wageRow=(c:any,state:string)=>({id:'w'+c.id,recordId:c.id,type:'wage',what:c.wage_type+' sheet',who:c.ulb,period:period(c.period_from,c.period_to),amount:c.total,state,sort:c.period_from});
 const sheetRow=(x:any,state:string)=>({id:'f'+x.id,recordId:x.id,supervisor:x.supervisor,type:'expense',what:'Supervisor expense sheet',who:x.name+(x.ulb?' · '+x.ulb:''),period:period(x.period_start,x.period_end),amount:x.net_payable??x.approved_amount??x.payable,state,sort:x.period_start});
 const foodRow=(w:any,n:number,amount:string,state:string)=>({id:'m'+w.week_start,recordId:w.week_start,type:'fooding',what:'Weekly fooding list',who:`${n} ${n===1?'person':'people'}`,period:weekLabel(w.week_start),amount,state,sort:w.week_start});
 const askRow=(a:any,state:string)=>({id:'a'+a.id,recordId:a.id,type:'advance',what:'Advance',who:a.name+(a.ulb?' · '+a.ulb:''),period:'For '+ddmmyyyy(a.needed_on),amount:a.amount,state,sort:a.needed_on});
 const asked=(status:string,state:string)=>asks.filter((a:any)=>a.status===status).map((a:any)=>askRow(a,state));
 const wagePaid=(c:any)=>['Paid','Via claims'].includes(wp[c.id]?.state);
 const rows=stage==='Approved'?[...wc.filter(c=>c.status==='Approved'&&!wagePaid(c)).map(c=>wageRow(c,wp[c.id]?.state==='Part paid'?'Approved, part paid':'Approved, not paid')),...fs.filter((x:any)=>['Unpaid','Part paid'].includes(x.state)).map((x:any)=>sheetRow(x,x.state==='Part paid'?'Approved, part paid':'Approved, not paid')),...food.filter((w:any)=>w.pay).map((w:any)=>foodRow(w,w.pay,w.pay_amount,'Approved, not paid')),...asked('Approved','Approved, not paid')]
  :stage==='Paid'?[...wc.filter(c=>c.status==='Approved'&&wagePaid(c)).map(c=>wageRow(c,wp[c.id]?.state==='Via claims'?'Paid through claims':'Paid')),...fs.filter((x:any)=>x.state==='Paid').map((x:any)=>sheetRow(x,'Paid')),...food.filter((w:any)=>w.paid).map((w:any)=>foodRow(w,w.paid,w.paid_amount,'Paid')),...asked('Paid','Paid')]
  :stage==='Rejected'?[...wc.filter(c=>c.status==='Rejected').map(c=>wageRow(c,'Rejected')),...fs.filter((x:any)=>x.state==='Rejected').map((x:any)=>sheetRow(x,'Rejected')),...asked('Rejected','Rejected')]:[
  ...wc.filter(c=>WAITING[c.status]).map(c=>({...wageRow(c,now('wage_comparison',c,WAITING[c.status])),...turn('wage_comparison',c)})),
  ...fs.filter((x:any)=>x.state==='Waiting for approval').map((x:any)=>({...sheetRow(x,now('fs_expense_sheet',x,'Being checked')),...turn('fs_expense_sheet',x)})),
  ...food.filter((w:any)=>w.sign).map((w:any)=>({...foodRow(w,w.sign,w.sign_amount,'Waiting for project manager'),mine:signatory})),
  ...asks.filter((a:any)=>a.status==='Submitted').map((a:any)=>({...askRow(a,now('fs_advance_ask',a,'Being checked')),...turn('fs_advance_ask',a)})),
 ];
 const drafts=wc.filter(c=>c.status==='Draft').length+fs.filter((x:any)=>x.state==='Draft').length;
 return <Section title={text.title} how={waiting&&<>Advances and wages: first check, second check, then the project manager. Expenses also go to the coordinator before the project manager. Each step should take no more than 3 working days. Sundays and holidays are not counted.</>}>
  <DataTable search={rows.length>0} rows={waiting?[...rows].sort((a:any,b:any)=>Number(!!b.mine)-Number(!!a.mine)):rows} onRow={(r:any)=>r.type==='advance'?openAdvance(r.recordId):r.type==='fooding'?openFooding(r.recordId):r.type==='wage'?openWage(r.recordId):openExpense(r.recordId)} initialSort={waiting?undefined:'sort'} cols={[{key:'what',label:'What'},{key:'who',label:'ULB / supervisor',render:(r:any)=><AccountLink id={r.supervisor} name={r.who}/>},{key:'period',label:'Period',sortBy:'sort'},{key:'amount',label:'Amount',num:true,render:(r:any)=><Signed v={r.amount} note="supervisor owes"/>},{key:'state',label:waiting?'Now with':'Status',render:(r:any)=><>{waiting?r.state.replace(/^Waiting for /,'').replace(/^./,(c:string)=>c.toUpperCase()):r.state}{r.mine&&<> <span className="pill amber">Your turn</span></>}{r.remarks>0&&<> <span className="pill red">{r.remarks} remark{r.remarks===1?'':'s'}</span></>}</>},...(waiting?[{key:'days',label:'Waiting',num:true,render:(r:any)=>r.days==null?'—':<span className={r.late?'fs-red':''}>{r.days} day{r.days===1?'':'s'}{r.late?', late':''}</span>}]:[]),{key:'go',label:'',render:(r:any)=><span className="linklike">{r.type==='fooding'?'Open list':r.type==='advance'?'Open request':'Open sheet'} <ChevronRight size={13}/></span>}]}
   empty={text.empty}/>
  {stage!=='Rejected'&&rows.length>1&&<p className="listsum">Total of {rows.length}: <b><Signed v={sum(rows.map(r=>String(r.amount||'0')))}/></b></p>}
  {stage==='Awaiting review'&&drafts>0&&<Note>{drafts} draft sheet{drafts===1?' is':'s are'} not sent yet. Finish {drafts===1?'it':'them'} on Wages or Expenses.</Note>}
 </Section>;
}

function SupervisorPaymentDialog({id,user,close,onChanged}:any){
 const [sheet,error,reload]=useLoad<any>('supervisor-expenses/'+id,[id]);
 const openSheet=React.useContext(OpenSheet);
 return <Modal title={sheet?'Supervisor payment · '+sheet.name:'Supervisor payment'} sub={sheet&&`Expenses from ${ddmmyyyy(sheet.period_start)} to ${ddmmyyyy(sheet.period_end)}${sheet.ulb?' · '+sheet.ulb:''}`} onClose={close} wide>
  {sheet&&openSheet&&<div className="pad" style={{paddingBottom:0}}><button className="soft" onClick={()=>{close();openSheet('fs_expense_sheet',id)}}>Open the full sheet with its bills</button></div>}
  {sheet?<PayPanel s={sheet} id={id} user={user} canWrite={FIN.includes(user?.role)} changed={async()=>{await Promise.all([reload(),onChanged()])}}/>:<p className="pad">{error||'Loading expense sheet…'}</p>}
 </Modal>;
}

export function PaymentHub({go,user,openWage,openFooding,openAdvance}:any){
 const [selected,select]=useState<number|null>(null);
 const [status,setStatus]=useState('Still to pay');
 const {wc,wp,fs,food,asks,ready,reloadSupervisors,paymentError,hasPayments}=useWork();
 if(paymentError)return <p role="alert" className="error">{paymentError}</p>;
 if(!hasPayments)return <p role="status">Checking wage payments…</p>;
 if(!ready)return null;
 const wages=wc.filter(c=>c.status==='Approved'&&wp[c.id]?.state!=='Via claims').map(c=>{const p=wp[c.id]||{};const paid=String(p.paid_amount||0),approved=String(p.direct_amount??c.total);return {id:'w'+c.id,recordId:c.id,type:'wage',what:c.wage_type,who:c.ulb,period:period(c.period_from,c.period_to),approved,paid,left:sum([approved,"-"+paid]),held:p.held||0,state:p.state||'Unpaid',sort:c.period_from}});
 const sups=fs.filter((x:any)=>['Unpaid','Part paid','Paid'].includes(x.state)).map((x:any)=>({sheet:x.id,id:'f'+x.id,recordId:x.id,supervisor:x.supervisor,type:'expense',what:'Supervisor expenses',who:x.name+(x.ulb?' · '+x.ulb:''),period:period(x.period_start,x.period_end),approved:x.approved_amount||x.payable,paid:x.paid||'0',left:x.balance||'0',owes:x.status==='Approved'&&!Number(x.approved_amount)?x.owes:'0',sort:x.period_start,
  // Approved with nothing to pay (the advance covered it, or more): settled, not "paid".
  state:x.state==='Paid'&&!Number(x.approved_amount)&&!Number(x.paid)?(Number(x.owes)>0?`Nothing to pay · supervisor owes ${inr(x.owes)}`:'Nothing to pay (advance covered it)'):x.state}));
 const meals=food.filter((w:any)=>w.pay||w.paid).map((w:any)=>({id:'m'+w.week_start,recordId:w.week_start,type:'fooding',what:'Weekly fooding',who:`${w.pay+w.paid} ${w.pay+w.paid===1?'person':'people'}`,period:weekLabel(w.week_start),approved:w.approved_amount,paid:w.paid_amount,left:w.pay_amount,state:!w.pay?'Paid':w.paid?'Part paid':'Unpaid',sort:w.week_start}));
 const advances=asks.filter((a:any)=>['Approved','Paid'].includes(a.status)).map((a:any)=>({id:'a'+a.id,recordId:a.id,type:'advance',what:'Advance',who:a.name+(a.ulb?' · '+a.ulb:''),period:'For '+ddmmyyyy(a.needed_on),approved:a.amount,paid:a.status==='Paid'?a.amount:'0',left:a.status==='Paid'?'0':a.amount,state:a.status==='Paid'?'Paid':'Unpaid',sort:a.needed_on}));
 const rows=[...wages,...sups,...meals,...advances].sort((a:any,b:any)=>Number(Number(b.left)>0)-Number(Number(a.left)>0)||String(b.sort).localeCompare(String(a.sort)));
 const tot=(k:string)=>sum(rows.map(r=>r[k]||'0'));
 const visible=rows.filter(r=>status==='All sheets'||(status==='Still to pay'?Number(r.left)>0:r.state===status));
 return <Section title="Wages, supervisor expenses, fooding and advances">
  <div className="kpis three"><div className="kpi"><small>Approved</small><b>{inr(tot('approved'))}</b></div><div className="kpi"><small>Paid</small><b>{inr(tot('paid'))}</b></div><div className="kpi"><small>Still to pay</small><b>{inr(tot('left'))}</b></div></div>
  <DataTable search={rows.length>0} rows={visible} toolbar={rows.length>0&&<select aria-label="Sheet payment status" value={status} onChange={e=>setStatus(e.target.value)}>
    {['Still to pay','Unpaid','Part paid','Paid','All sheets'].map(s=><option key={s}>{s}</option>)}
   </select>} onRow={(r:any)=>r.type==='advance'?openAdvance(r.recordId):r.type==='fooding'?openFooding(r.recordId):r.type==='wage'?openWage(r.recordId):select(r.sheet)} cols={[{key:'what',label:'What'},{key:'who',label:'ULB / supervisor',render:(r:any)=><AccountLink id={r.supervisor} name={r.who}/>},{key:'period',label:'Period',sortBy:'sort'},{key:'approved',label:'Approved',money:true},{key:'paid',label:'Paid',money:true},{key:'left',label:'Still to pay',num:true,render:(r:any)=>Number(r.owes)>0?<b style={{color:'#b42318'}} title="The supervisor owes this. It stays on Advances and is not counted in the totals above.">− {inr(r.owes)}</b>:inr(r.left)},{key:'state',label:'Payment',render:(r:any)=><><span className={'pill '+(/^Paid/.test(r.state)?'good':/Unpaid|Part/.test(r.state)?'amber':'grey')}>{r.state}</span>{r.held>0&&Number(r.left)>0&&<small className="fs-red">{r.held} on hold</small>}</>},{key:'go',label:'',render:(r:any)=><span className="linklike">{r.type==='fooding'?'Open fooding list':r.type==='wage'?'Open wage sheet':r.type==='advance'?'Open request':'Open payment'} <ChevronRight size={13}/></span>}]}
   empty={!rows.length?'Nothing is approved for payment yet.':status==='Still to pay'?'Everything approved is paid.':'No sheets match this choice.'}/>
  {selected&&<SupervisorPaymentDialog key={selected} id={selected} user={user} close={()=>select(null)} onChanged={reloadSupervisors}/>}
 </Section>;
}

/** Advances page, first tab: the field supervisor advance list (same list as on Expenses) with totals by PC. */
export function SupervisorAdvances({canWrite,open}:any){
 const [opts]=useLoad<any>('supervisor-expenses/options',[]);
 const [rep]=useLoad<any>('reports/supervisor-advances-by-pc?format=json',[]);
 return <>
  {opts&&<AdvancesSection canWrite={canWrite} supervisors={opts.supervisors} open={open}/>}
  {rep?.rows?.length>0&&<details className="panel fold"><summary>Still to adjust, by PC</summary><div className="wb-body"><p className="row gap"><a className="textbtn small" href="/api/reports/supervisor-advances-by-pc?format=xlsx">Download Excel</a><a className="textbtn small" href="/api/reports/supervisor-advances?format=xlsx">Download Excel, one row per advance</a></p>
   <DataTable search={false} rows={(rep?.rows||[]).map((r:any,i:number)=>({id:i,pc:r[0],sups:r[1],n:r[2],given:r[3],left:r[4],oldest:r[5]}))} cols={[{key:'pc',label:'PC',render:(r:any)=>r.pc==='Total'?<b>Total</b>:r.pc},{key:'sups',label:'Supervisors',num:true},{key:'n',label:'Advances',num:true},{key:'given',label:'Amount given',money:true},{key:'left',label:'Still to adjust',money:true},{key:'oldest',label:'Oldest given on',render:(r:any)=>r.oldest?ddmmyyyy(r.oldest):''}]}
    empty="No supervisor advances are waiting to be adjusted."/>
  </div></details>}
 </>;
}

/** Home page: a short "what to do next" list for the signed-in person, each with a button to the right page. */
export function NextSteps({go,role,duties={},claimsToReview=0,work,dash,openFooding}:any){
 const {wc,wp,fs,hasPayments,turns=[]}=work;
 const [meals]=useLoad<any>(['Accounts','Verifier','Signatory','PCS'].includes(role)?'weekly-fooding/summary':null,[role,work.food?.length]);
 const food:any[]=meals?.weeks||[];
 const docsToCheck=Number(dash?.metrics?.find((m:any)=>m.key==='documents')?.value||0);
 const n=(x:number,one:string,many:string)=>`${x} ${x===1?one:many}`;
 // Entry work belongs to the junior accounts team, payments to them and the accountant. The project manager sees it only while nobody else can do it.
 const accounts=!!duties.check,pays=!!duties.pay;
 const [exceptions,issue]=useLoad<any>(accounts?'expense-exceptions':null,[role]);
 const tasks:{area:string,text:string,where?:[string,string?],week?:string,button:string}[]=[];
 const pp=(x:number)=>n(x,'person','people');
 const count=(key:string)=>Number(exceptions?.[key]||0);
 const metric=(key:string)=>Number(dash?.metrics?.find((m:any)=>m.key===key)?.value||0);
 const fsDraft=fs.filter((x:any)=>x.state==='Draft').length;
 const wcDraft=wc.filter((c:any)=>c.status==='Draft').length;
 const fsPay=fs.filter((x:any)=>['Unpaid','Part paid'].includes(x.state)),fsToPay=fsPay.length;
 const wcToPay=hasPayments?wc.filter((c:any)=>c.status==='Approved'&&!['Paid','Via claims'].includes(wp[c.id]?.state)).length:0;
 const toPay=(work.asks||[]).filter((a:any)=>a.status==='Approved');
 if(role==='Signatory'&&claimsToReview)tasks.push({area:'Approvals',text:`Approve ${n(claimsToReview,'claim','claims')} waiting for you`,where:['Approvals'],button:'Open approvals'});
 if(role==='Signatory')for(const w of food)if(w.sign)tasks.push({area:'Fooding',text:`Approve fooding for ${pp(w.sign)}, ${inr(w.sign_amount)}, week of ${ddmmyyyy(w.week_start)}`,week:w.week_start,button:'Open fooding list'});
 if(accounts){
  if(count('bills'))tasks.push({area:'Expenses',text:`Check ${n(count('bills'),'bill photo','bill photos')}`,where:['Expenses','Bill photos'],button:'Open bill photos'});
  if(count('pending'))tasks.push({area:'Expenses',text:`Confirm ${n(count('pending'),'QR payment','QR payments')}`,where:['Expenses','QR payments'],button:'Open QR payments'});
  if(count('unmatched'))tasks.push({area:'Expenses',text:`Add ${n(count('unmatched'),'QR payment','QR payments')} to an expense`,where:['Expenses','QR payments'],button:'Open QR payments'});
  if(count('comparisons'))tasks.push({area:'Expenses',text:`Compare ${n(count('comparisons'),'sheet','sheets')} a supervisor sent with our record`,where:['Expenses','Supervisor expenses'],button:'Open supervisor expenses'});
  if(count('holds'))tasks.push({area:'Expenses',text:`Decide ${n(count('holds'),'amount on hold','amounts on hold')}`,where:['Expenses','Supervisor expenses'],button:'Open supervisor expenses'});
  if(fsDraft)tasks.push({area:'Expenses',text:`Finish ${n(fsDraft,'expense sheet','expense sheets')}`,where:['Expenses','Supervisor expenses'],button:'Open supervisor expenses'});
  if(count('wages'))tasks.push({area:'Wages',text:`Check ${n(count('wages'),'new wage sheet','new wage sheets')} from supervisors`,where:['Wages','Scanify wages'],button:'Open wage sheets'});
  if(wcDraft)tasks.push({area:'Wages',text:`Finish ${n(wcDraft,'wage sheet','wage sheets')}`,where:['Wages','Scanify wages'],button:'Open wage sheets'});
  for(const w of food)if(w.draft)tasks.push({area:'Fooding',text:`Check fooding for ${pp(w.draft)}, week of ${ddmmyyyy(w.week_start)}`,week:w.week_start,button:'Open fooding list'});
  }
 if(pays){
  if(fsToPay)tasks.push({area:'Pay',text:`Pay ${n(fsToPay,'supervisor','supervisors')}, ${inr(sum(fsPay.map((x:any)=>String(x.balance||'0'))))}`,where:['Expenses','Pay supervisors'],button:'Open pay supervisors'});
  if(wcToPay)tasks.push({area:'Pay',text:`Pay ${n(wcToPay,'wage sheet','wage sheets')}`,where:['Wages','Paid wages'],button:'Open pay wages'});
  for(const w of food)if(w.pay)tasks.push({area:'Pay',text:`Pay fooding for ${pp(w.pay)}, ${inr(w.pay_amount)}, week of ${ddmmyyyy(w.week_start)}`,week:w.week_start,button:'Open fooding list'});
  if(toPay.length)tasks.push({area:'Pay',text:`Pay ${n(toPay.length,'advance','advances')}, ${inr(sum(toPay.map((a:any)=>String(a.amount))))}`,where:['Advances','Advance requests'],button:'Open advance requests'});
  }
 if(accounts){
  if(docsToCheck)tasks.push({area:'Files',text:`Check ${n(docsToCheck,'uploaded file','uploaded files')}`,where:['Document inbox'],button:'Open uploaded files'});
  if(metric('overdue'))tasks.push({area:'Advances',text:`Follow up ${n(metric('overdue'),'advance','advances')} with late bills`,where:['Advances'],button:'Open advances'});
  if(metric('unallocated'))tasks.push({area:'Payments',text:`Match ${n(metric('unallocated'),'company payment','company payments')} to a claim`,where:['Payments','Match payments'],button:'Open match payments'});
  if(metric('sync_failures'))tasks.push({area:'Scanify',text:`Retry ${n(metric('sync_failures'),'Scanify fetch','Scanify fetches')} that failed`,where:['Scanify Data'],button:'Open Scanify counts'});
 }
 if(role==='PCS')for(const w of food)if(w.coordinator)tasks.push({area:'Fooding',text:`Approve or hold weekly fooding for ${pp(w.coordinator)} (${weekLabel(w.week_start)})`,week:w.week_start,button:'Open fooding list'});
 if(role==='Auditor')tasks.push({area:'Reports',text:'Download the reports you need, or see who changed what',where:['Reports'],button:'Open reports'});
 const quick:[string,[string,string?]][]=accounts?[['Enter a supervisor bill',['Expenses','Supervisor expenses']],['Make a wage sheet',['Wages','Scanify wages']],['Prepare weekly fooding',['Fooding','Weekly list']],['Give a QR advance',['Advances','QR advances']],['Fill an advance form',['Advances','Advance requests']]]:[];
 const stages=[
  {label:'Supervisor expenses',to:['Expenses','Supervisor expenses'],draft:fsDraft,checking:fs.filter(x=>x.state==='Waiting for approval').length,
   due:sum(fsPay.map(x=>String(x.balance||0))),paid:sum(fs.map(x=>String(x.paid||0)))},
  {label:'Wages',to:['Wages','Scanify wages'],draft:wcDraft,checking:wc.filter(c=>['Submitted','Coordinator confirmed'].includes(c.status)).length,
   due:hasPayments?sum(wc.filter(c=>c.status==='Approved'&&!['Via claims','Paid'].includes(wp[c.id]?.state)).flatMap(c=>[String(wp[c.id]?.direct_amount??c.total),'-'+String(wp[c.id]?.paid_amount||0)])):null,
   paid:hasPayments?sum(wc.filter(c=>c.status==='Approved'&&wp[c.id]?.state!=='Via claims').map(c=>String(wp[c.id]?.paid_amount||0))):null},
  {label:'Weekly fooding',to:['Fooding','Weekly list'],draft:food.reduce((n,x)=>n+x.draft,0),checking:food.reduce((n,x)=>n+x.coordinator+x.sign,0),
   due:meals?sum(food.map(x=>String(x.pay_amount||0))):null,paid:meals?sum(food.map(x=>String(x.paid_amount||0))):null},
  {label:'Advances',to:['Advances','Advance requests'],draft:0,checking:(work.asks||[]).filter((a:any)=>a.status==='Submitted').length,
   due:sum(toPay.map((a:any)=>String(a.amount))),paid:sum((work.asks||[]).filter((a:any)=>a.status==='Paid').map((a:any)=>String(a.amount)))}
 ];
 const position=(accounts||pays||role==='Signatory')&&work.ready;
 if(!accounts&&!tasks.length&&['Verifier','Signatory','PCS'].includes(role)&&!position)return null;
 return <>{position&&<section className="panel position"><h2>Work and payments</h2>
 <table><thead><tr><th>Work</th><th>To finish</th><th>Being checked</th><th>Still to pay</th><th>Paid</th></tr></thead>
 <tbody>{stages.map(s=><tr key={s.label}><th><button className="textbtn" onClick={()=>go(...s.to)}>{s.label}</button></th>
 <td>{s.draft}</td><td>{s.checking}</td><td>{s.due==null?'—':inr(s.due)}</td><td>{s.paid==null?'—':inr(s.paid)}</td></tr>)}</tbody></table></section>}
 {(accounts||tasks.length>0||!['Verifier','Signatory','PCS'].includes(role))&&<section className="panel wb-section nextsteps"><header className="wb-head"><div><h2>What to do next</h2></div>{role&&<strong className="task-count">{tasks.length} {tasks.length===1?'task':'tasks'}</strong>}</header>
  <div className="wb-body">{role&&(tasks.length?<ul className="todo">{Array.from(new Set(tasks.map(x=>x.area))).map(area=><li key={area}><span className={'area area-'+area.toLowerCase()}>{area}</span><span className="grow todolinks">{tasks.filter(x=>x.area===area).map(x=><button className="soft small" key={x.text} title={x.button} onClick={()=>x.week?openFooding(x.week):go(...x.where!)}>{x.text} <ChevronRight size={14}/></button>)}</span></li>)}</ul>:<p className="alldone">Nothing is waiting for you right now.</p>)}
   {accounts&&issue&&<p role="alert">Could not load expense exceptions. {issue}</p>}
   {quick.length>0&&<div className="quick"><small className="muted">Start something new:</small>{quick.map(([t,w])=><button key={t} className="textbtn small" onClick={()=>go(...w)}>{t}</button>)}</div>}</div>
 </section>}</>;
}
