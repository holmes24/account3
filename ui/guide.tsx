import React from 'react';
import {ChevronRight} from 'lucide-react';

// Getting-started guide shown on the Help page: the weekly flow, who does what, and the words used.
type Step={title:string,text:string,go:[string,string?],label:string};
const FLOW:{h:string,when:string,steps:Step[]}[]=[
 {h:'1. Set up once',when:'First day',steps:[
  {title:'Add your team',text:'Add the people who sign in. Supervisor and PC names for expenses are added as you type them on a bill.',go:['Workspace setup'],label:'Settings'},
  {title:'Check the expense limits',text:'Auto chart, petrol per km, room items and water. The project manager approves each limit.',go:['Rate master'],label:'Settings → Expense limits'},
  {title:'Save bank accounts',text:'One entry per account. The account holder may be a relative of the worker.',go:['Wages','Bank details'],label:'Wages → Bank details'},
 ]},
 {h:'2. Field supervisor expenses',when:'As bills arrive',steps:[
  {title:'Type in the paper bill',text:'Press “Enter bill”. Type the supervisor and PC names; new names are added for you.',go:['Expenses','Supervisor expenses'],label:'Expenses → Supervisor expenses'},
  {title:'Compare with the supervisor’s Excel',text:'Upload their sheet; each line is matched by date, category and amount.',go:['Expenses','Supervisor expenses'],label:'Expenses → Supervisor expenses'},
  {title:'Settle and send for checking',text:'Open the sheet, enter cuts and advances, choose the bank account, then press “Send for checking”.',go:['Expenses','Supervisor expenses'],label:'Expenses → Supervisor expenses'},
  {title:'Check, review and approve',text:'Expenses: first check, second check, coordinator, then project manager. Wages and advances skip the coordinator. Each should take no more than 3 working days.',go:['Approvals'],label:'Approvals'},
 ]},
 {h:'3. Wages',when:'Weekly, usually Wednesday',steps:[
  {title:'Get counts from Scanify',text:'Choose the ULB and the dates.',go:['Scanify Data'],label:'Scanify counts'},
  {title:'Make the wage sheet',text:'Press “New regular wage sheet” (or FE wages), check the counts and rates, then send it.',go:['Wages','Scanify wages'],label:'Wages'},
 ]},
 {h:'4. Approve',when:'Project manager',steps:[
  {title:'The final approver decides',text:'Checked sheets go to the project manager by themselves. Approvals shows where each sheet is.',go:['Approvals'],label:'Approvals'},
 ]},
 {h:'5. Pay',when:'After approval',steps:[
  {title:'Pay and mark paid',text:'Pay the supervisors from your bank, tick their names and press “Mark paid”. “Excel for the bank” gives the ticked names in one list.',go:['Expenses','Pay supervisors'],label:'Expenses → Pay supervisors'},
  {title:'Mark payments paid',text:'Pay the workers from your bank, tick their names and press “Mark paid”. “Excel for the bank” gives the ticked names in one list.',go:['Wages','Paid wages'],label:'Wages → Pay wages'},
  {title:'Check what is still to pay',text:'Approved, paid and still-to-pay amounts in one table.',go:['Payments'],label:'Payments'},
 ]},
 {h:'6. Report and check',when:'Any time',steps:[
  {title:'Download reports',text:'Excel and PDF reports for wages, expenses, advances and payments.',go:['Report centre'],label:'Reports'},
  {title:'See who did what',text:'Every change is recorded with the person and time.',go:['Audit log'],label:'Who did what'},
 ]},
];
const ROLES=[
 ['Junior accounts','Types in bills, makes wage sheets and asks for advances. Chooses the bank account before sending a sheet for checking. Makes the first check. After approval, pays (bank transfer, UPI, cash) and records it.'],
 ['Accountant','Makes the second check. Opens and corrects everything: drafts, bills, QR payments, bank details, payments and reports. When satisfied, passes the sheet on; otherwise sends it back with the reason.'],
 ['Coordinator (PC)','Sees only their own team. Reviews the expense sheets of their own supervisors, answers questions on wage sheets, approves weekly fooding and asks for advances.'],
 ['Project manager','Gives the final approval for expenses, wages, fooding and advances. Sees only sheets waiting for that approval and approved sheets. Can hold an amount or a person, ask a question, or send a sheet back with the reason. Does not pay.'],
 ['Analyser / auditor','Reads reports on the Reports page and checks “Who did what”. Can download Excel and PDF but cannot change records.'],
];
const WORDS=[
 ['ULB','The town or city body the work is for, for example Panvel Mahanagar Palika.'],
 ['PC','Project Coordinator: the person responsible for a group of field supervisors.'],
 ['Field supervisor (FS)','Works in the field and claims expenses. Each gets a fixed code such as FS-0001.'],
 ['Project manager','The person who gives the final approval.'],
 ['Settlement','The final payable on an expense sheet after cuts, advances and company-paid amounts.'],
 ['Expense limits','The most allowed for each expense. Flags never change an amount by themselves.'],
 ['Scanify','The scanning app the plate counts and FE work come from.'],
];
// How to record each way a supervisor's expense gets paid. Shown on the Help page.
const CASES=[
 ['Advance before the work','Advances → “Record advance” (how paid and its reference). When the sheet comes: Settlement → “Less advance”. Money not spent and given back: “Money returned”. Over 7 days unsettled shows as overdue.'],
 ['Paid straight away, sheet later','“Pay now, bill later” in the same box. It waits like an advance and is taken off the sheet when it comes.'],
 ['Bill comes days after payment','Tick “Bill to come” on the line (or press “Bill to come?” on a sent, approved or paid sheet). When it arrives, upload the photo and choose the expense under “Bill for an expense already entered”. Amounts and payments do not change. “Bills still to come” lists what is missing.'],
 ['Cash','Who paid on the line: “Cash”. Paying the supervisor in cash: “How paid: Cash” when you mark paid; the voucher number is optional.'],
 ['QR / UPI','Company paid the shop by QR: line “Company QR” or Settlement → “Less company QR payment”. Supervisor used their own UPI: “Own QR / UPI”, reimbursed as normal. Paying the supervisor by UPI: “How paid: UPI”; no bank account needed.'],
 ['Part payment','Mark paid with a smaller amount. The sheet shows “Part paid” and what is still due; record the rest later.'],
 ['Deductions','Type the cut in the “Less” box under the amount, with the reason. To keep money back until something is checked, use “Hold an amount” and release it on a later sheet.'],
];
/** One closed row for reading more; the weekly steps stay open above it. */
function More({title,sub,rows,children}:any){return <details className="panel fold"><summary>{title}</summary><div className="wb-body">{sub&&<p className="muted">{sub}</p>}<dl className="guideList">{rows.map(([k,v]:any)=><div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>{children}</div></details>}
const TEAM_FLOW=[
 {title:'Look over expense sheets',text:'After the second check a sheet comes to you. Open it, see every bill, write a remark for any bill not submitted, then finish your review.',go:['Expenses'],label:'Expenses'},
 {title:'Answer questions',text:'The accounts team or the project manager can ask you about a sheet. The question is on your Home page.',go:['Overview'],label:'Home'},
 {title:'Approve weekly fooding',text:'Tick your people, then approve or hold them for the week.',go:['Fooding'],label:'Fooding'},
 {title:'Fill an advance form',text:'The same form as on paper: who, where, which days, and the items with their value. You can follow it until it is paid.',go:['Advances'],label:'Advances'},
 {title:'See wage sheets',text:'Wage sheets of your ULBs, and where each one is now. They do not wait for you.',go:['Wages'],label:'Wages'},
];
const CHECK_FLOW=[
 {title:'Open a sheet from “Your turn”',text:'Home lists the sheets that finished the first check and now wait for you. You can also open and correct a sheet before that.',go:['Overview'],label:'Home'},
 {title:'Check expenses',text:'Compare each bill with its line. Correct an amount in the line, or send the sheet back with the reason.',go:['Expenses'],label:'Expenses'},
 {title:'Check wages',text:'Look at the counts that differ, the rate and the amount of each worker.',go:['Wages'],label:'Wages'},
 {title:'Check advances',text:'Look at the amount, the reason and any earlier advance that is still open.',go:['Advances'],label:'Advances'},
 {title:'Finish',text:'Press “Mark second check done”. An expense sheet goes to its coordinator, if it has one, then to the project manager. Wages and advances go straight to the project manager.',go:['Overview'],label:'Home'},
];
export function GettingStarted({go,role}:any){
 const own=role==='PCS'?TEAM_FLOW:role==='Verifier'?CHECK_FLOW:null;
 const mine=own&&<section className="panel wb-section"><header className="wb-head"><div><h2>{role==='PCS'?'Your work as a coordinator':'Your work as the accountant'}</h2><p className="muted">Click a step to open its page.</p></div></header>
  <div className="guideFlow">{own.map(st=><button key={st.title} className="guideStep" onClick={()=>go(...st.go)}><b>{st.title}</b><small>{st.text}</small><span className="linklike">{st.label} <ChevronRight size={13}/></span></button>)}</div></section>;
 if(role==='PCS')return mine;
 return <>
  {mine}
  <section className="panel wb-section"><header className="wb-head"><div><h2>Your week in FieldLedger</h2><p className="muted">Follow the steps in order. Click a step to open its page.</p></div></header>
   <div className="guideFlow">{FLOW.map(g=><div className="guideCol" key={g.h}><div className="guideHead"><b>{g.h}</b><small>{g.when}</small></div>
    {g.steps.map(st=><button key={st.title} className="guideStep" onClick={()=>go(...st.go)}><b>{st.title}</b><small>{st.text}</small><span className="linklike">{st.label} <ChevronRight size={13}/></span></button>)}</div>)}</div>
  </section>
  <More title="How to record cash, QR, advances and part payments" rows={CASES}><button className="soft small" onClick={()=>go('Expenses','Supervisor expenses')}>Open Supervisor expenses <ChevronRight size={13}/></button></More>
  <More title="Who does what" sub={role&&`You are signed in as ${({Accounts:'junior accounts',Verifier:'the accountant',Signatory:'the project manager'} as any)[role]||role}.`} rows={ROLES}/>
  <More title="Words used in FieldLedger" rows={WORDS}/>
 </>;
}
