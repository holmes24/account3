import React,{useEffect,useState} from 'react';
import {Download,FileText} from 'lucide-react';
import {api,Modal,sum} from './lib';
import {PolicyEditor,BLANK,describePolicy} from './policy-editor';
import {DataTable,Pill,useLoad,Section,Note,ErrorText,Busy,Reload,L,ddmmyyyy,inr,stamp,SAY} from './workbench';
import {AUDIT_TYPES,ENTITY,recordLabel,plainDetail,eventText} from './plain';

// ---------------- Rate master ----------------
const RULE_STATUS:any={'Pending confirmation':['Awaiting approval','amber'],Confirmed:['In use','good'],Retired:['No longer used','grey'],Rejected:['Rejected','red']};
const RuleStatus=({s}:any)=>{const [t,c]=RULE_STATUS[s]||[s,'grey'];return <span className={'pill '+c}>{t}</span>};
export function RateMaster({user}:any){
 const [data,err,load]=useLoad<any>('policies');const [open,O]=useState<any>(null),[adding,A]=useState(false);
 const sign=user?.role==='Signatory',reads=!!user?.duties?.only_approves;
 if(err)return <ErrorText e={err}/>;if(!data)return <p className="muted">Loading…</p>;
 const loadSamples=<Busy label="Load the sample rules" run={async()=>{await api('policies',{load_reference:true});load()}}/>;
 return <div className="wb-grid"><Section title="Expense rules" sub="Click a rule to see or change it." how={<>Expenses above a limit are marked for you to check. Nothing is cut by itself. A new limit is used from its start date, once the project manager approves it. Earlier dates keep the old limit.</>}
  actions={!reads&&<>{data.policies.length>0&&<Busy cls="soft" label="Add missing sample rules" run={async()=>{await api('policies',{load_reference:true});load()}}/>}<button className="primary" onClick={()=>A(true)}>Add a rule</button></>}>
  {data.policies.length?<DataTable rows={data.policies} onRow={r=>O(r)} cols={[{key:'label',label:'Rule'},{key:'params',label:'Values',render:describePolicy},{key:'effective_from',label:'Starts',date:true},{key:'effective_to',label:'Ends',date:true},{key:'status',label:'Status',render:r=><><RuleStatus s={r.status}/>{r.requires_authorization?<small className="block warn">Needs special approval each time</small>:null}</>},{key:'confirmed_name',label:'Approved by'}]}/>
   :<div className="empty"><strong>No expense rules yet</strong><p>Load the sample rules from your documents (auto chart from 1 Jan 2026, petrol ₹2.12 per km, room accessories list and others). You can change any value afterwards.</p>{loadSamples}</div>}
 </Section>
 {open&&<RuleDialog p={open} sign={sign} reads={reads} close={()=>O(null)} done={()=>{O(null);load()}}/>}
 {adding&&<NewRule codes={data.codes} close={()=>A(false)} done={()=>{A(false);load()}}/>}
 </div>
}
function RuleDialog({p,sign,reads,close,done}:any){
 const [edit,E]=useState(false),[vals,V]=useState<any>(p.params),[start,S]=useState(p.status==='Confirmed'?'':(p.effective_from||'')),[note,N]=useState('');
 const pending=p.status==='Pending confirmation';
 return <Modal title={p.label} sub={`${(RULE_STATUS[p.status]||[p.status])[0]}${p.effective_from?' · starts '+ddmmyyyy(p.effective_from):''}${p.effective_to?' · ends '+ddmmyyyy(p.effective_to):''}`} onClose={close} wide><div className="pad">
  <PolicyEditor code={p.code} value={edit?vals:p.params} onChange={V} edit={edit}/>
  <p className="muted small mt">Source: {p.source_note}</p>
  {edit?<div className="pe-actions"><h3>{pending?'Save the corrected values':'Save as a new version'}</h3>
   {!pending&&<p className="muted small">The values in use are not overwritten. The new values start on the date you choose, after the project manager approves them; claims before that date keep the old values.</p>}
   <div className="fields four"><L label={pending?'Starts on':'New values start on'}><input type="date" value={start} onChange={e=>S(e.target.value)}/></L><L label={pending?'Note (optional)':'Where do the new values come from?'} wide><input value={note} onChange={e=>N(e.target.value)} placeholder="e.g. Memo from HR dated 01/12/2026"/></L></div>
   <div className="row gap"><Busy label={pending?'Save changes':'Save new version for approval'} run={async()=>{await api(`policies/${p.id}/edit`,{params:vals,effective_from:start||undefined,note});done()}}/><button className="soft" onClick={()=>{E(false);V(p.params)}}>Cancel</button></div></div>
  :<>{!reads&&['Pending confirmation','Confirmed'].includes(p.status)&&<div className="row gap mt"><button className="soft" onClick={()=>E(true)}>Change values</button></div>}
   {sign&&pending&&<Decide p={p} done={done}/>}
   {sign&&p.status==='Confirmed'&&<Decide p={p} retire done={done}/>}
   {!sign&&pending&&<Note>The project manager approves this rule before it is used for payments.</Note>}</>}
 </div></Modal>
}
function NewRule({codes,close,done}:any){
 const [code,C]=useState('petrol_per_km'),[vals,V]=useState<any>(BLANK.petrol_per_km),[start,S]=useState(''),[src,R]=useState('');
 return <Modal title="Add a rule" sub="The new rule waits for the project manager's approval before it is used for payments." onClose={close} wide><div className="pad">
  <div className="fields four"><L label="Rule"><select value={code} onChange={e=>{C(e.target.value);V(BLANK[e.target.value])}}>{Object.entries(codes).map(([k,v]:any)=><option key={k} value={k}>{v}</option>)}</select></L>
   <L label="Starts on"><input type="date" value={start} onChange={e=>S(e.target.value)}/></L>
   <L label="Where does this come from?" wide><input value={src} onChange={e=>R(e.target.value)} placeholder="e.g. Work SOP section 4, or memo dated 01/12/2026"/></L></div>
  <PolicyEditor code={code} value={vals} onChange={V} edit/>
  <div className="row gap mt"><Busy label="Save rule for approval" run={async()=>{await api('policies',{code,params:vals,effective_from:start,source_note:src});done()}}/><button className="soft" onClick={close}>Cancel</button></div>
 </div></Modal>
}
function Decide({p,retire=false,done}:any){const [d,D]=useState(retire?'':(p.effective_from||'')),[n,N]=useState('');return <div className="pe-actions"><h3>{retire?'Stop using this rule':'Project manager approval'}</h3><div className="fields four"><L label={retire?'Last day it applies':'Use from'}><input type="date" value={d} onChange={e=>D(e.target.value)}/></L><L label={retire?'Reason':'Approval note (memo no. or who approved)'} wide><input value={n} onChange={e=>N(e.target.value)}/></L></div>
 <div className="row gap">{retire?<Busy cls="soft" label="Stop using from this date" run={async()=>{await api('policies/'+p.id,{decision:'Retire',effective_to:d,note:n});done()}}/>:<><Busy label="Approve and start using" run={async()=>{await api('policies/'+p.id,{decision:'Confirm',effective_from:d,note:n});done()}}/><Busy cls="soft" label="Reject" run={async()=>{await api('policies/'+p.id,{decision:'Reject',note:n});done()}}/></>}</div></div>}

// ---------------- Audit log ----------------
export function AuditLog(){
 const [q,Q]=useState({entity:'',start:'',end:'',search:''});const [data,err,load]=useLoad<any[]>('audit?'+new URLSearchParams(q),[JSON.stringify(q)]);
 return <Section title="All changes" sub="Nobody can edit this list." actions={<a className="soft small" href={'/api/reports/audit-exceptions?format=xlsx&start='+q.start+'&end='+q.end}><Download size={14}/>Download exceptions</a>}>
  <div className="filterbar"><L label="Record type"><select value={q.entity} onChange={e=>Q({...q,entity:e.target.value})}><option value="">All</option>{AUDIT_TYPES.map(x=><option key={x} value={x}>{ENTITY[x]||x}</option>)}</select></L>
  <L label="From"><input type="date" value={q.start} onChange={e=>Q({...q,start:e.target.value})}/></L><L label="To"><input type="date" value={q.end} onChange={e=>Q({...q,end:e.target.value})}/></L><L label="Search"><input value={q.search} onChange={e=>Q({...q,search:e.target.value})}/></L></div>
  <ErrorText e={err}/><DataTable key={JSON.stringify(q)} search={false} pageSize={30} rows={data||[]} cols={[{key:'time',label:'When',render:r=><span className="nowrap">{stamp(r.time)}</span>},{key:'actor',label:'Who'},{key:'event',label:'What',render:r=>eventText(r.event)},{key:'entity',label:'Record',render:r=>recordLabel(r.entity,r.entity_id)},{key:'detail',label:'Detail',render:r=><span className="wrapcell">{plainDetail(r.event==='QR payment confirmed'&&/^\d+$/.test(r.detail)?r.detail+'.00':r.detail)}</span>}]}/></Section>
}

// ---------------- Report centre ----------------
const reportNames:any={'payment-comparison':'Payment comparison','advance-reconciliation':'Advance reconciliation','open-balances':'Open balances','payment-checks':'Payment checks','recorded-payments':'Recorded payments by source','ulb-wage-summary':'ULB-wise wage summary','employee-wage-report':'Employee-wise wage report','field-vs-scanify':'Field versus Scanify comparison','fe-work-summary':'FE work summary','fe-wage-register':'FE wage register','expense-register':'Expense register','category-expense-summary':'Category-wise expense summary','deduction-report':'Deduction report','fooding-roster-report':'Weekly fooding roster','advance-register':'Advance request and issue register','outstanding-advances':'Outstanding advances (other claims)','supervisor-advances-by-pc':'Supervisor advances by PC','supervisor-advances':'Supervisor advances still to adjust','payment-register':'Actual payment register','allocation-report':'Payment allocation report','outstanding-payables':'Outstanding payable report','audit-exceptions':'Audit and exception report'};
const groups:any={Wages:['ulb-wage-summary','employee-wage-report','field-vs-scanify','fe-work-summary','fe-wage-register'],Expenses:['expense-register','category-expense-summary','deduction-report'],Fooding:['fooding-roster-report'],Advances:['advance-reconciliation','supervisor-advances-by-pc','supervisor-advances','advance-register','outstanding-advances'],Payments:['payment-comparison','open-balances','payment-checks','recorded-payments','payment-register','allocation-report','outstanding-payables'],Audit:['audit-exceptions']};
export function ReportCenter({s}:any){
 const [name,N]=useState('ulb-wage-summary'),[f,F]=useState({ulb:'',person:'',pcs:'',start:'',end:'',status:''});
 const expenses=['expense-register','deduction-report','category-expense-summary'];
 const claims=[...expenses,'fooding-roster-report'];
 const supports={
  ulb:!['audit-exceptions','payment-checks'].includes(name),
  person:[...claims,'employee-wage-report','fe-wage-register','advance-register','outstanding-advances','payment-register','allocation-report','outstanding-payables'].includes(name),
  pcs:claims.includes(name),
  status:[...claims,'ulb-wage-summary','employee-wage-report','fe-wage-register'].includes(name),
  dates:!['outstanding-payables','payment-checks'].includes(name)
 };
 const qs=new URLSearchParams(Object.entries(f).filter(([k,v])=>v&&supports[k==='start'||k==='end'?'dates':k])).toString();
 const ulbs=[...new Set([...(s.people||[]).map(p=>p.ulb),...(s.claims||[]).map(c=>c.ulb)].filter(Boolean))];
 return <div className="wb-grid"><Section title="Reports to download" sub="Choose a report, set the dates, then press Excel or PDF below.">
  <div className="reportnav">{Object.entries(groups).map(([g,xs]:any)=><div key={g}><small>{g}</small>{xs.map(x=><button key={x} className={name===x?'active':''} onClick={()=>{N(x);F({...f,person:'',pcs:'',status:''})}}>{reportNames[x]}</button>)}</div>)}</div>
  <div className="fields six">
  {supports.ulb&&<L label="ULB"><input list="admin-ulbs" placeholder="Type or select a ULB" value={f.ulb} onChange={e=>F({...f,ulb:e.target.value})}/><datalist id="admin-ulbs">{ulbs.map((name:string)=><option key={name} value={name}/>)}</datalist></L>}
  {supports.person&&<><L label="Employee"><select value={f.person} onChange={e=>F({...f,person:e.target.value})}><option value="">All</option>{(s.people||[]).map(p=><option key={p.id} value={p.id}>{p.name}</option>)}</select></L></>}
  {supports.pcs&&<><L label="Coordinator"><select value={f.pcs} onChange={e=>F({...f,pcs:e.target.value})}><option value="">All</option>{(s.people||[]).filter(p=>p.role==='PCS').map(p=><option key={p.id} value={p.id}>{p.name}</option>)}</select></L></>}
  {supports.dates&&<><L label="From"><input type="date" value={f.start} onChange={e=>F({...f,start:e.target.value})}/></L><L label="To"><input type="date" value={f.end} onChange={e=>F({...f,end:e.target.value})}/></L></>}
  {supports.status&&<><L label="Status">{claims.includes(name)?<input value={f.status} onChange={e=>F({...f,status:e.target.value})} placeholder="e.g. Approved"/>:<select value={f.status} onChange={e=>F({...f,status:e.target.value})}><option value="">All</option>{['Draft','Submitted','Coordinator confirmed','Approved','Rejected','Revised'].map(x=><option key={x} value={x}>{SAY[x]||x}</option>)}</select>}</L></>}
  </div>
  <button className="soft small" onClick={()=>F({ulb:'',person:'',pcs:'',start:'',end:'',status:''})}>Clear filters</button>
  {expenses.includes(name)&&<p className="muted">Dates apply to expense lines. Status applies to {name==='deduction-report'?'deductions':'claims'}.</p>}
  {name==='advance-reconciliation'&&<p className="muted">Dates are the day the advance was given. An advance stays outstanding until the sheet that uses it is approved, or the money is returned.</p>}
  {name==='payment-comparison'&&<p className="muted">These dates compared with the same number of days before them. Without dates: the last 30 days.</p>}
  {name==='open-balances'&&<p className="muted">What is still to pay today on everything approved. Dates are the work dates. Advances are in their own report.</p>}
  {name==='payment-checks'&&<p className="muted">Payments that may be recorded twice, for all dates and ULBs.</p>}
  {name==='recorded-payments'&&<p className="muted">All payments by payment date. Cancelled payments are left out.</p>}
 </Section>
 <ReportResults key={name+'?'+qs} name={name} qs={qs}/></div>
}

function ReportResults({name,qs}:{name:string,qs:string}){
 const [data,err]=useLoad<any>(`reports/${name}?format=json&${qs}`,[name,qs]);
 if(err)return <ErrorText e={err}/>;
 if(!data)return <p role="status">Loading report…</p>;
 const columnTotal=(i:number)=>inr(sum(data.rows.map(r=>r[i])));
 const summary=name==='advance-reconciliation'?columnTotal(12)+' outstanding · '+columnTotal(9)+' pending approval':
  name==='payment-comparison'?columnTotal(6)+' current · '+columnTotal(5)+' previous':
  name==='recorded-payments'?columnTotal(7)+' recorded':
  name==='open-balances'?columnTotal(8)+' payable · '+columnTotal(9)+' to recover':'';

 return  <Section title={data.title} sub={data.rows.length+" rows"+(summary?" · "+summary:"")+""} actions={<><a className="soft small" href={`/api/reports/${name}?format=xlsx&${qs}`}><Download size={14}/>Excel</a><a className="soft small" href={`/api/reports/${name}?format=pdf&${qs}`}><FileText size={14}/>PDF</a></>}>
  <DataTable rows={data.rows.map((r,i)=>Object.fromEntries([['id',i],...r.map((v,j)=>[String(j),v])]))} cols={data.headers.map((h,j)=>({key:String(j),label:h,num:/wage|amount|claimed|approved|deduct|payable|applied|recovery|outstanding|^settled$|^change$|^pending$|^unassigned$|^returned$|allocated|paid|balance|hold|total|plate|workers|₹/i.test(h)&&data.rows.length>0&&data.rows.every(r=>r[j]===null||r[j]===''||!isNaN(Number(r[j]))),render:(r:any)=>{const v=r[String(j)];if(/date|from|to|issued|due|time/i.test(h)&&/^\d{4}-\d{2}-\d{2}/.test(String(v??'')))return stamp(v);if(/wage|amount|claimed|approved|deduct|payable|applied|recovery|outstanding|^settled$|^change$|^pending$|^unassigned$|^returned$|allocated|paid|balance|hold|rate|total|₹/i.test(h)&&!/plate|count|workers|status|by$/i.test(h)&&v!==null&&v!==''&&!isNaN(Number(v)))return inr(v);return /status/i.test(h)&&SAY[v]||(v??'—')}}))}/></Section>
}

// ---------------- Registers ----------------
export function AdvanceRegister(){
 const [data,err,load]=useLoad<any>('registers/advances');
 if(err)return <ErrorText e={err}/>;if(!data)return <p className="muted">Loading…</p>;
 return <div className="wb-grid"><div className="summary4"><div><small>Advances issued</small><b>{inr(data.totals.issued)}</b></div><div><small>Outstanding (not yet settled)</small><b>{inr(data.totals.outstanding)}</b></div><div><small>Overdue expense submissions</small><b className={data.totals.overdue?'warn':''}>{data.totals.overdue}</b></div><div><small>Salary deductions</small><b>Never automatic</b></div></div>
 <Section title="Issued advances" sub="An advance exists only once an actual payment is recorded. Expenses are due seven days after issue." actions={<Reload load={load}/>}>
  <DataTable rows={data.advances} cols={[{key:'ref',label:'Reference'},{key:'employee',label:'Employee'},{key:'ulb',label:'ULB'},{key:'issued',label:'Issued',date:true},{key:'amount',label:'Amount',money:true},{key:'settled',label:'Settled',money:true},{key:'outstanding',label:'Outstanding',money:true},{key:'due',label:'Expenses due',date:true},{key:'expense_submitted',label:'Expenses submitted',date:true},{key:'status',label:'Status',render:r=><Pill v={r.status}/>}]}/></Section>
 <Section title="Advance requests" sub="Recording or approving a request does not issue money.">
  <DataTable rows={data.requests} cols={[{key:'claim',label:'Request',render:r=>'FL-'+String(r.claim).padStart(5,'0')},{key:'employee',label:'Employee'},{key:'ulb',label:'ULB'},{key:'title',label:'Purpose'},{key:'requested',label:'Requested',money:true},{key:'approved',label:'Approved',money:true},{key:'stage',label:'Status',render:r=><Pill v={r.stage}/>},{key:'issued_ref',label:'Issued by payment',render:r=>r.issued_ref?`${r.issued_ref} · ${ddmmyyyy(r.issued_on)}`:'Not issued'}]}/></Section></div>
}

export function Reconciliation(){
 const [pays,e1,l1]=useLoad<any[]>('registers/payments');const [due,e2]=useLoad<any[]>('registers/payables');
 return <div className="wb-grid"><Section title="Company payments" sub="Which claim each payment was used for." actions={<Reload load={l1}/>}>
  <ErrorText e={e1}/><DataTable rows={pays||[]} empty="No company payments recorded under Other payments yet." cols={[{key:'date',label:'Date',date:true},{key:'ref',label:'Reference'},{key:'type',label:'How paid'},{key:'employee',label:'Paid to'},{key:'ulb',label:'ULB'},{key:'amount',label:'Amount',money:true},{key:'allocated',label:'Used',money:true},{key:'unallocated',label:'Not used yet',money:true},{key:'status',label:'Status',render:r=><Pill v={r.status}/>},{key:'recorded_by',label:'Recorded by'}]}/></Section>
 <Section title="Claims still to pay">
  <ErrorText e={e2}/><DataTable rows={due||[]} empty="No claim is waiting for payment." cols={[{key:'claim',label:'Claim',render:r=>'FL-'+String(r.claim).padStart(5,'0')},{key:'kind',label:'Register'},{key:'employee',label:'Employee'},{key:'ulb',label:'ULB'},{key:'claimed',label:'Claimed',money:true},{key:'approved_deductions',label:'Cut',money:true},{key:'hold',label:'On hold',money:true},{key:'advance_adjusted',label:'Advance',money:true},{key:'company_paid',label:'Paid',money:true},{key:'remaining',label:'Still to pay',money:true},{key:'recoverable',label:'To get back',money:true}]}/></Section></div>
}

// ---------------- Dashboard metrics ----------------
// Tiles someone has to act on: shown in amber when they are not zero.
export function DashboardMetrics({go,range,next,version,dates}:any){
 const [ulb,U]=useState('');
 const path='dashboard?'+new URLSearchParams({start:range.from||'',end:range.to||'',ulb});
 const [result,err,reload]=useLoad<any>(path,[version]);
 const [search,S]=useState('');
 const [open,Open]=useState(false);
 const header=<header className="wb-head"><p className="muted">Choose dates or one ULB to see what was paid.</p>
  <form className="row gap" onSubmit={e=>{e.preventDefault();U(search.trim())}}>{dates}
   <label>ULB <input placeholder="Exact ULB name" value={search} onChange={e=>S(e.target.value)}/></label>
   <button className="soft small">Apply</button>
   {ulb&&<button type="button" className="soft small" onClick={()=>{S('');U('')}}>Clear {ulb}</button>}
  </form></header>;
 const d=result;
 if(err||!d)return <>{next(null)}<details className="panel fold wb-section financeOverview" open={!!err||open} onToggle={e=>Open(e.currentTarget.open)}><summary><h2>Financial overview</h2> <small>by date and ULB</small></summary>{header}
  {err?<><ErrorText e={err}/><Reload load={reload}/></>:<p role="status">Loading figures…</p>}</details></>;
 const target:any={documents:'Document inbox',unverified_expenses:'Expenses',pending_wage:'Wages',pending_pcs:'Approvals',pending_sign:'Approvals',approved_payable:'Payments',paid:'Payments',advances:'Advances',overdue:'Advances',unallocated:'Reconciliation',sync_failures:'Integrations'};
 const hint:any={documents:'Files to check under Uploaded files',unverified_expenses:'Expense claims not yet verified',pending_wage:'Draft or sent wage sheets',pending_pcs:'Wage sheets or rosters a PC must confirm',pending_sign:'Wage sheets, supervisor expense sheets, rosters and cuts waiting for the project manager',approved_payable:'Approved wages, supervisor expenses and claims still to pay',paid:'Payment register, wages, back-dated plates and supervisor expenses by payment date',advances:'Advances given and not yet adjusted',overdue:'Advances whose bills are late',unallocated:'Company payments not yet matched to a claim',sync_failures:'Scanify fetches that need a retry'};
 const exTarget=(l:string)=>String(l||'').startsWith('wage_comparison')?'Wages':String(l||'').startsWith('payment')?'Advances':'Approvals';
 const balances=d.metrics.filter(m=>m.kind==='money');
 const params=new URLSearchParams({start:range.from||'',end:range.to||'',ulb});
 const biggest=Math.max(1,...d.weekly_payments.map(x=>Number(x.amount)));
 return <>{next(d)}
 {d.exceptions.length>0&&<section className="panel wb-section"><header className="wb-head"><div><h2>Problems found</h2><p className="muted">Click one to open the page where it is fixed.</p></div></header><div className="wb-body"><ul className="exlist">{d.exceptions.map((x,i)=><li key={i}><button className="linklike" onClick={()=>go(exTarget(x.link))}><Pill v={x.kind}/> {x.text}</button></li>)}</ul></div></section>}
 {Number(d.recovery_due)>0&&<p className="wb-note warn"><strong>{inr(d.recovery_due)} to recover separately</strong></p>}
 <details className="panel fold wb-section financeOverview" open={open} onToggle={e=>Open(e.currentTarget.open)}><summary><h2>Financial overview</h2> <small>by date and ULB</small></summary>{header}
 <div className="balanceCards">{balances.map(m=><button key={m.key} onClick={()=>go(target[m.key])} title={hint[m.key]}><span>{m.key==='advances'?'Advances not settled':m.key==='paid'?'Paid':m.label}</span><strong>{inr(m.value)}</strong></button>)}</div>
 <div className="paymentInsights">
 <section><h3>Paid, by type</h3>{d.payment_sources?.length?d.payment_sources.map(p=><div className="sourceAmount" key={p.label}><span>{p.label}</span><b>{inr(p.amount)}</b></div>):<p className="muted">No recorded payments in this selection.</p>}</section>
 <section><h3>Paid, week by week</h3>{d.weekly_payments.length?d.weekly_payments.map(w=><div className="weekAmount" key={w.week}><time dateTime={w.week}>{ddmmyyyy(w.week)}</time><span aria-hidden="true"><i style={{width:100*Number(w.amount)/biggest+'%'}}/></span><b>{inr(w.amount)}</b></div>):<p className="muted">No weekly payments in this selection.</p>}</section></div>
 <div className="panelfoot"><a className="textbtn small" href={'/api/reports/open-balances?format=xlsx&'+params}><Download size={14}/>Download open balances</a>
  <a className="textbtn small" href={'/api/reports/recorded-payments?format=xlsx&'+params}><Download size={14}/>Download payment details</a></div></details>
 {d.recent.length>0&&<details className="panel fold"><summary>Recent activity</summary><ul className="activity">{d.recent.map((a,i)=><li key={i}><b>{a.event}</b><small>{a.name||'System'} · {recordLabel(a.entity,a.entity_id)} · {stamp(a.time)}</small></li>)}</ul></details>}</>
}

// ---------------- Expense policy check ----------------
export function PolicyCheck({c,close,updated}:any){
 const [data,err,load]=useLoad<any>(`claims/${c.id}/policy-check`,[c.id]);const [doc,D]=useState('');
 return <Modal title="Expense verification" sub={`FL-${String(c.id).padStart(5,'0')} · ${c.title}`} onClose={close} wide><div className="pad">
  <ErrorText e={err}/>{data&&<><div className="summary4"><div><small>Claimed</small><b>{inr(data.summary.claimed)}</b></div><div><small>Policy shortfall (would be proposed)</small><b>{inr(data.summary.policy_deductions)}</b></div><div><small>Proposed (awaiting project manager)</small><b>{inr(data.summary.proposed_pending)}</b></div><div><small>Approved deductions</small><b>{inr(data.summary.approved_deductions)}</b></div><div><small>Advance adjusted</small><b>{inr(data.summary.advances)}</b></div><div><small>Company payments</small><b>{inr(data.summary.company_payments)}</b></div><div><small>Hold</small><b>{inr(data.summary.hold)}</b></div><div><small>Remaining balance</small><b>{inr(data.summary.balance)}</b></div></div>
  <div className="dt-wrap"><table className="dt"><thead><tr><th>Date</th><th>Category</th><th>Rule</th><th className="num">Claimed</th><th className="num">Eligible</th><th className="num">Proposed deduction</th><th>Explanation and issues</th></tr></thead><tbody>{data.lines.map(l=><tr key={l.line}><td>{ddmmyyyy(l.date)}</td><td>{l.category}<small className="block">{l.description}</small></td><td>{l.rule_label}{l.manual_review&&<small className="block warn">Manual review</small>}</td><td className="num">{inr(l.claimed)}</td><td className="num">{inr(l.eligible)}</td><td className={'num '+(Number(l.proposed_deduction)>0?'diff':'')}>{inr(l.proposed_deduction)}{l.existing_deductions.map(d=><small key={d.id} className="block">{d.status} {inr(d.amount)}</small>)}</td><td>{l.explanation.map((e,i)=><small key={i} className="block">{e}</small>)}{l.issues.map((e,i)=><small key={'i'+i} className="block warn">{e}</small>)}</td></tr>)}</tbody></table></div>
  <Note>Eligible amounts use only confirmed, dated policies. Proposing deductions does not reduce the balance; the project manager approves or declines each one in the claim.</Note>
  {['Submitted','Verified','On hold'].includes(data.stage)&&<div className="row gap"><select value={doc} onChange={e=>D(e.target.value)} aria-label="Verification evidence"><option value="">Verification evidence (e.g. Tracko-field report)…</option>{c.evidence.map(e=><option key={e.id} value={e.id}>{e.name}</option>)}</select>
   <Busy label="Propose policy deductions" disabled={!doc} run={async()=>{await api(`claims/${c.id}/policy-deductions`,{version:data.version,source:Number(doc)});await load();updated&&updated()}}/></div>}</>}
 </div></Modal>
}

// ---------------- Document intake review ----------------
/** A wage sheet from a supervisor: what was read, and the one next step. */
function WageSheetRead({id,sheet,start,open}:any){
 const [d,err]=useLoad<any>('wages/field-source?doc='+id,[id]);
 const days=[...new Set((d?.records||[]).flatMap((r:any)=>r.daily.map((x:any)=>x.date)))].sort() as string[];
 const plates=(x:any)=>x?.total??(x?['h','s','l','d','m'].reduce((n,k)=>n+Number(x[k]||0),0):'—');
 const each=(d?.records||[]).map((r:any)=>Number(r.total_plates??r.daily.reduce((n:number,x:any)=>n+Number(plates(x)),0)));
 return <section className="docreview"><h3>Wage sheet of {sheet.supervisor}</h3><p className="muted small">{sheet.ulb||'ULB not given'} · {ddmmyyyy(sheet.start)} to {ddmmyyyy(sheet.end)}</p>
  {!d&&!err&&<p role="status">Reading the workers and counts…</p>}
  {err&&<Note kind="warn">{err}</Note>}
  {d&&!d.records.length&&<Note kind="warn">The counts could not be read from this photo. You can still start the wage sheet and type them.</Note>}
  {d?.warnings?.map((w:string)=><Note key={w} kind={/Check this row/.test(w)?'warn':undefined}>{w}</Note>)}
  {d?.records.length>0&&!d.ocr&&<div className="dt-wrap"><table className="dt"><thead><tr><th>Worker</th>{days.map(x=><th key={x} className="num">{ddmmyyyy(x).slice(0,5)}</th>)}<th className="num">Plates</th></tr></thead>
   <tbody>{d.records.map((r:any,i:number)=><tr key={r.key}><td>{r.identity}</td>{days.map(x=><td key={x} className="num">{plates(r.daily.find((y:any)=>y.date===x))}</td>)}<td className="num"><b>{each[i]}</b></td></tr>)}
   <tr><td><b>Total</b></td>{days.map(x=><td key={x}></td>)}<td className="num"><b>{each.reduce((a:number,b:number)=>a+b,0)}</b></td></tr></tbody></table></div>}
  {sheet.other&&<Note kind="warn">This ULB already has a wage sheet for these dates. Open it first, so nobody is paid twice.</Note>}
  <div className="row gap mt">{sheet.used?<button className="primary" onClick={()=>open(sheet.used)}>Open its wage sheet</button>:<>
   {sheet.other&&<button className="primary" onClick={()=>open(sheet.other)}>Open the wage sheet for these dates</button>}
   {sheet.waiting?start&&<button className={sheet.other?'soft':'primary'} onClick={()=>start({ulb_name:sheet.ulb,from_date:sheet.start,to_date:sheet.end,field_doc:String(id)})}>Compare with Scanify</button>:<span className="muted">This sheet is not waiting any more.</span>}</>}</div>
 </section>;
}

export function DocumentReview({id,people,startWage,openWage,onSheet}:any){
 const [r,err,load]=useLoad<any>(`documents/${id}/review`,[id]);const [f,F]=useState<any>(null),[vals,V]=useState('');
 useEffect(()=>{if(r?.sheet)onSheet?.(true)},[r]);
 if(err)return <ErrorText e={err}/>;if(!r)return null;
 const m=f||{...r.meta,person:r.meta.person||''};
 const save=(action:string)=>async()=>{let values=r.meta.values;if(vals.trim()){values=Object.fromEntries(vals.split('\n').filter(x=>x.includes('=')).map(x=>[x.split('=')[0].trim(),x.split('=').slice(1).join('=').trim()]))}await api(`documents/${id}/review`,{...m,person:m.person?Number(m.person):null,values,action});F(null);V('');load()};
 const details=<div className="docreview">{!r.sheet&&<><div className="row spread"><h3>About this file</h3><Pill v={r.meta.status}/></div>
  <p className="muted small">{r.confidence_note} Nothing here is paid or approved.</p></>}
  {r.duplicates.length>0&&<Note kind="warn">The same file was also received as document {r.duplicates.map(d=>'#'+d.id+(d.owner?' from '+d.owner:'')).join(', ')}.</Note>}
  {!r.sheet&&r.warnings.map((w,i)=><Note key={i} kind="warn">{w}</Note>)}
  <div className="fields four"><L label="Sender"><input value={m.sender||''} onChange={e=>F({...m,sender:e.target.value})} disabled={r.meta.status==='Verified'}/></L>
  <L label="Received (date and time)"><input type="datetime-local" value={m.received_at||''} onChange={e=>F({...m,received_at:e.target.value})} disabled={r.meta.status==='Verified'}/></L>
  <L label="Came by"><select value={m.source_channel||''} onChange={e=>F({...m,source_channel:e.target.value})} disabled={r.meta.status==='Verified'}><option value="">Select…</option>{r.channels.map(x=><option key={x}>{x}</option>)}</select></L>
  <L label="Document type"><select value={m.doc_type||''} onChange={e=>F({...m,doc_type:e.target.value})} disabled={r.meta.status==='Verified'}><option value="">Select…</option>{r.doc_types.map(x=><option key={x}>{x}</option>)}</select></L>
  <L label="ULB"><input value={m.ulb||''} onChange={e=>F({...m,ulb:e.target.value})} disabled={r.meta.status==='Verified'}/></L>
  <L label="Employee"><select value={m.person||''} onChange={e=>F({...m,person:e.target.value})} disabled={r.meta.status==='Verified'}><option value="">Not identified</option>{people.map(p=><option key={p.id} value={p.id}>{p.name}</option>)}</select></L>
  <L label="Period from"><input type="date" value={m.period_from||''} onChange={e=>F({...m,period_from:e.target.value})} disabled={r.meta.status==='Verified'}/></L>
  <L label="Period to"><input type="date" value={m.period_to||''} onChange={e=>F({...m,period_to:e.target.value})} disabled={r.meta.status==='Verified'}/></L>
  <L label="Checked totals, one per line, e.g. total = 3328 (optional: only if you want to record a figure you checked)" wide><textarea rows={3} placeholder={Object.entries(r.meta.values||{}).map(([k,v])=>`${k} = ${v}`).join('\n')||'total = 3328'} value={vals} onChange={e=>V(e.target.value)} disabled={r.meta.status==='Verified'}/></L></div>
  {r.meta.status!=='Verified'?<div className="row gap"><Busy cls="soft" label="Save details" run={save('Save')}/><Busy label="Mark verified by me" run={save('Verify')}/></div>:<Busy cls="soft" label="Reopen for correction" run={async()=>{const note=prompt('Reason for reopening');if(note){await api(`documents/${id}/review`,{action:'Reopen',note});load()}}}/>}
  {r.history.length>0&&<details><summary>Correction history ({r.history.length})</summary><ul className="activity">{r.history.map((h,i)=><li key={i}><b>{h.field}</b><small>{String(h.old??'—')} → {String(h.new??'—')} · {h.name} · {stamp(h.time)}</small></li>)}</ul></details>}
 </div>;
 if(!r.sheet)return details;
 return <><WageSheetRead id={id} sheet={r.sheet} start={startWage} open={openWage}/><details><summary>File details and history</summary>{details}</details></>;
}
