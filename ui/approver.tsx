import React,{useEffect,useState} from 'react';
import {ArrowLeft,BookOpen,Check,CheckCheck,ChevronRight,ClipboardCheck,Download,Grid3X3,HandCoins,Layers3,ListFilter,LogOut,Menu,MoreHorizontal,Plus,Printer,ReceiptText,Search,Settings2,UsersRound,Utensils} from 'lucide-react';
import {api,Modal,sum} from './lib';
import {Busy,DataTable,ErrorText,L,Note,Section,ddmmyyyy,inr,useLoad} from './workbench';
import {DemoSwitch} from './demo-switch';
import {Entry} from './forms';
import {RateMaster} from './admin';
import {Integrations} from './scanify';
import {Connection} from './whatsapp-inbox';
import {describePolicy} from './policy-editor';
import {when} from './review-flow';

/* The final approver's own screens. Two lists, "To approve" and "Approved", and one page for the sheet itself.
   No drafts, no sheets still being checked, no bill or QR photos, no bank accounts and no payments: the server refuses those too. */

const TEAM:any={PCS:'Project coordinator',FS:'Field supervisor',LS:'LSS',Accounts:'Junior accounts (first check)',Verifier:'Accountant (second check, full access)',Signatory:'Project manager (final approval)'};
const ONE:any={Expenses:'expense sheet',Wages:'wage sheet',Fooding:'week of fooding',Advances:'advance',Others:'request'};
const MANY:any={Expenses:'expense sheets',Wages:'wage sheets',Fooding:'weeks of fooding',Advances:'advances',Others:'requests'};
const count=(n:number,kind:string)=>`${n} ${n===1?ONE[kind]:MANY[kind]}`;
const span=(r:any)=>!r.period_from?'—':!r.period_to||r.period_from===r.period_to?ddmmyyyy(r.period_from):`${ddmmyyyy(r.period_from)} to ${ddmmyyyy(r.period_to)}`;
const day=(at?:string)=>at?when(at).slice(0,10):'—';
const sub=(r:any)=>[r.about,r.ulb].filter(Boolean).join(', ');
const paidTone=(s:string)=>s==='Paid'?'good':s==='Part paid'?'amber':'grey';
const read=()=>{const [name,kind,ref]=decodeURIComponent(location.hash.slice(1)).split('/');
 return name==='sheet'&&kind&&ref?{page:'sheet',kind,ref}:{page:['approved','help','settings','expenses','wages','fooding','advances'].includes(name.toLowerCase())?name.toLowerCase():'approve',kind:'',ref:''}};

export function Approver({user,s,demo,refresh,moved,signOut}:any){
 const [at,At]=useState(read),[side,Side]=useState(false),[me,Me]=useState(false),[from,From]=useState('approve'),[views,Views]=useState<any>({});
 useEffect(()=>{const h=()=>{At(read());Side(false);window.scrollTo(0,0)};addEventListener('hashchange',h);return()=>removeEventListener('hashchange',h)},[]);
 const go=(hash:string)=>{if(decodeURIComponent(location.hash.slice(1))===hash)window.scrollTo(0,0);location.hash=encodeURI(hash);Side(false)};
 const [wait,err,reload]=useLoad<any>('approver',[at.page,at.ref,user.id]);
 useEffect(()=>{const t=setInterval(reload,60000);return()=>clearInterval(t)},[]);
 useEffect(()=>{if(!['sheet','help','settings'].includes(at.page))From(at.page)},[at.page]);
 useEffect(()=>{document.title=(at.page==='sheet'?'Sheet':at.page==='settings'?'Logins and settings':NAMES[at.page])+' · FieldLedger'},[at.page]);
 const pages=[['approve','To approve',ClipboardCheck],['approved','Approved',CheckCheck],['help','Help',BookOpen]] as const;
 const kinds=[['expenses','Expenses',ReceiptText],['wages','Wages',Grid3X3],['fooding','Fooding',Utensils],['advances','Advances',HandCoins]] as const;
 const ready=(k:string)=>wait?.tiles?.find((t:any)=>t.kind===k)?.count||0;
 const link=([k,name,I]:any,badge:number)=><button key={k} className={here===k?'active':''} aria-current={here===k?'page':undefined} onClick={()=>go(k)}><I size={18}/><span>{name}</span>{badge>0&&<small className="navcount" title="Waiting for you">{badge}</small>}</button>;
 const here=at.page==='sheet'?from:at.page,n=wait?.waiting||0;
 const open=(r:any)=>go('sheet/'+r.ref);
 return <div className="shell approver">{side&&<button className="scrim" aria-label="Close navigation" onClick={()=>Side(false)}/>}
  <aside className={side?'shown':''} aria-label="Main navigation"><div className="brand"><div className="brandmark"><Layers3 size={25}/></div><div>FieldLedger<small>Field operations finance</small></div></div>
   <nav aria-label="Pages">{pages.slice(0,2).map(p=>link(p,p[0]==='approve'?n:0))}<div className="navsection">Sheets</div>{kinds.map(p=>link(p,ready(p[1])))}<div className="navsection">More</div>{link(pages[2],0)}</nav>
   <div className="navbottom"><button className="profile" onClick={()=>Me(true)}><div className="avatar">{user.name.slice(0,2).toUpperCase()}</div><div><b>{user.name}</b><small>Final approval</small></div><ChevronRight size={15}/></button></div></aside>
  <main><header className="top"><div className="crumb"><button className="mobile iconbtn" aria-label="Open navigation" onClick={()=>Side(true)}><Menu/></button><b>{at.page==='settings'?'Logins and settings':NAMES[here]}</b></div><div className="row">{demo&&<DemoSwitch user={user} moved={async()=>{location.hash='';await moved()}}/>}</div></header>
   <div className="content">
    {at.page==='sheet'?<Sheet key={at.kind+at.ref} kind={at.kind} refr={at.ref} user={user} back={()=>go(from)} list={wait} reload={reload} open={open} from={from}/>
          :at.page==='help'?<Help/>
     :at.page==='settings'?<Settings user={user} s={s} refresh={refresh}/>
     :<Sheets key={at.page} name={at.page} home={wait} err={err} open={open} view={views[at.page]||{}} View={(change:(v:any)=>any)=>Views((all:any)=>({...all,[at.page]:change({...EMPTY,...all[at.page]})}))} user={user}/>}
   </div>
   <nav className="quickNav three" aria-label="Frequent pages">{pages.slice(0,2).map(([k,name,I])=><button key={k} aria-current={here===k?'page':undefined} onClick={()=>go(k)}><I size={19}/>{name}{k==='approve'&&n>0?` (${n})`:''}</button>)}<button onClick={()=>Side(true)} aria-current={here in SUBS&&here!=='approved'?'page':undefined}><Grid3X3 size={19}/>All sheets</button></nav>
  </main>
  {me&&<Modal title={user.name} sub="Final approval" onClose={()=>Me(false)}><div className="pad row gap wrap"><button className="soft" onClick={()=>{Me(false);go('settings')}}><Settings2 size={16}/>Logins and settings</button><button className="soft" onClick={async()=>{location.hash='';await signOut()}}><LogOut size={16}/>Sign out</button></div></Modal>}
 </div>;
}

function Tiles({tiles,kind,Kind}:any){
 return <div className="ap-tiles" role="group" aria-label="Show">{tiles.map((t:any)=><button key={t.kind} className={t.count?'':'none'} aria-pressed={kind===t.kind} onClick={()=>Kind(kind===t.kind?'':t.kind)}>
  <span>{t.kind}</span><b>{t.count}</b><small>{t.count?inr(t.amount):'Nothing waiting'}</small></button>)}</div>;
}

const NAMES:any={approve:'To approve',approved:'Approved',expenses:'Expenses',wages:'Wages',fooding:'Fooding',advances:'Advances',help:'Help'};
const SUBS:any={approved:'Every sheet with the final approval, newest first. Accounts pays them.',expenses:"Field supervisors' expense sheets that wait for you or are approved.",
 wages:'Wage sheets that wait for you or are approved.',fooding:'Weekly fooding lists that wait for you or are approved.',advances:'Advance requests that wait for you or are approved.'};
const stateTone=(v:string)=>v==='To approve'?'amber':paidTone(v);
const EMPTY={kind:'',state:'',ulb:'',coordinator:'',when:'',start:'',end:'',search:'',sort:'',desc:false,page:0};
const iso=(d:Date)=>`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;
const month=(back:number)=>{const t=new Date();return {start:iso(new Date(t.getFullYear(),t.getMonth()-back,1)),end:iso(new Date(t.getFullYear(),t.getMonth()-back+1,0))}};

/* One list for every page: the same filters, the same Excel. Only which sheets it starts from differs. */
function Sheets({name,home,err,open,view,View,user}:any){
 const set=(v:any)=>View((now:any)=>({...now,page:0,...v})),first=name==='approve',one=!first&&name!=='approved'?NAMES[name]:'';
 const f={...EMPTY,...view};
 if(first&&home&&!home.tiles.some((t:any)=>t.kind===f.kind))f.kind='';  // the last sheet of that kind was decided
 const [q,Q]=useState(f.search),[show,Show]=useState(false),[e,E]=useState(''),[busy,B]=useState(false);
 useEffect(()=>{if(q.trim()===f.search)return;const t=setTimeout(()=>set({search:q.trim()}),250);return()=>clearTimeout(t)},[q]);
 const filters=new URLSearchParams({view:first?'waiting':one?'all':'approved',kind:one||f.kind,state:f.state,ulb:f.ulb,coordinator:f.coordinator,start:f.start,end:f.end,search:f.search,sort:f.sort,desc:String(f.desc)});
 const [d,problem]=useLoad<any>(`approver?${filters}&page=${f.page}`,[filters.toString(),f.page,home?.waiting]);
 const used=['state','ulb','coordinator','when'].filter(k=>f[k]).length,any=used>0||!!f.search||!!f.kind;
 const clear=()=>{Q('');View(()=>EMPTY)};
 const excel=async()=>{B(true);E('');try{await save('approver/list.xlsx?'+filters)}catch(x:any){E(x.message)}finally{B(false)}};
 const pickWhen=(v:string)=>set({when:v,...(v==='this'?month(0):v==='last'?month(1):{start:'',end:''})});
 if(first&&err&&!home)return <><h1>To approve</h1><ErrorText e={err}/></>;
 return <><div className="titleRow"><div><h1>{NAMES[name]}</h1><p>{first?!home?'Loading…':home.waiting?`${home.waiting} waiting for you, ${inr(home.waiting_amount)} in all.`:'Nothing is waiting for you.':SUBS[name]}</p></div>
   <div className="row"><button className="soft" disabled={busy||!d?.count} onClick={excel}><Download size={16}/>{busy?'Preparing…':'Download Excel'}</button></div></div>
  {first&&home&&<Tiles tiles={home.tiles} kind={f.kind} Kind={(k:string)=>set({kind:k,ulb:'',coordinator:''})}/>}
  {first&&home?.waiting===0?<section className="panel empty"><div className="emptyIcon"><Check size={25}/></div><strong>All done, {String(user.name).split(' ')[0]}</strong><p>A sheet comes here after both checks are finished.</p></section>
  :<section className="panel wb-section"><div className="wb-body">
   {one&&<div className="ap-chips ap-state" role="group" aria-label="Status">{['','To approve','Not paid yet','Paid'].map(k=><button key={k} aria-pressed={f.state===k} onClick={()=>set({state:k})}>{k||'All'}</button>)}</div>}
   {name==='approved'&&<div className="ap-chips ap-state" role="group" aria-label="Kind of sheet">{['',...(d?.kinds||['Expenses','Wages','Fooding','Advances'])].map((k:string)=><button key={k} aria-pressed={f.kind===k} onClick={()=>set({kind:k,ulb:'',coordinator:''})}>{k||'All'}</button>)}</div>}
   <div className="ap-find"><label className="dt-search"><Search size={14}/><input value={q} onChange={x=>Q(x.target.value)} placeholder="Search name or ULB" aria-label="Search sheets"/></label>
    <button className="soft ap-more" aria-expanded={show} onClick={()=>Show(!show)}><ListFilter size={15}/>Filters{used?` (${used})`:''}</button>
    <div className={'ap-fields'+(show?' open':'')}>
     <L label="Dates"><select value={f.when} onChange={x=>pickWhen(x.target.value)}><option value="">Any dates</option><option value="this">This month</option><option value="last">Last month</option><option value="own">Choose dates</option></select></L>
     {f.when==='own'&&<><L label="From"><input type="date" value={f.start} onChange={x=>set({start:x.target.value})}/></L><L label="To"><input type="date" value={f.end} onChange={x=>set({end:x.target.value})}/></L></>}
     <L label="ULB"><select value={f.ulb} onChange={x=>set({ulb:x.target.value})}><option value="">All ULBs</option>{(d?.ulbs||[]).map((x:string)=><option key={x}>{x}</option>)}</select></L>
     <L label="Coordinator"><select value={f.coordinator} onChange={x=>set({coordinator:x.target.value})}><option value="">All coordinators</option>{(d?.coordinators||[]).map((x:string)=><option key={x}>{x}</option>)}</select></L>
     {name==='approved'&&<L label="Payment"><select value={f.state} onChange={x=>set({state:x.target.value})}><option value="">Paid and not paid</option><option>Not paid yet</option><option>Paid</option></select></L>}
     {any&&<button className="textbtn ap-clear" onClick={clear}>Clear filters</button>}</div></div>
   <ErrorText e={problem||e}/>
   {!d?problem?null:<p className="muted">Loading…</p>:<>
    {d.count>0&&<p className="ap-total" role="status"><b>{d.count} {d.count===1?'sheet':'sheets'}</b>{Number(d.to_approve)>0&&<span>To approve <b>{inr(d.to_approve)}</b></span>}{Number(d.approved)>0&&<><span>Approved <b>{inr(d.approved)}</b></span><span>Paid <b>{inr(d.paid)}</b></span></>}</p>}
    <DataTable search={false} order={{by:f.sort,desc:f.desc,set:(sort,desc)=>set({sort,desc})}} rows={d.items.map((r:any)=>({...r,id:r.key+r.state}))} onRow={open} empty={any?'No sheet matches. Change or clear the filters.':'No sheets here yet.'} cols={[
    {key:'who',label:'Sheet',render:(r:any)=><>{!one&&<b className="ap-kind">{r.kind}</b>}<button className="recordBtn" onClick={x=>{x.stopPropagation();open(r)}}>{r.kind==='Fooding'?'Weekly fooding, '+r.who:r.who}</button>{r.about&&<small className="block muted">{r.about}</small>}{r.asked&&<small className="block"><span className={'pill '+(r.asked.status==='Answered'?'good':'amber')}>{r.asked.status==='Answered'?'Your question is answered':'Question not answered yet'}</span></small>}</>},
    ...(one==='Wages'?[]:[{key:'place',label:'ULB',render:(r:any)=>r.place&&r.place!==r.who?r.place:'—'}]),
    {key:'coordinator',label:'Coordinator',render:(r:any)=>r.coordinator||'—'},{key:'period_from',label:one==='Advances'?'Needed on':'Period',render:span},
    {key:'claimed',label:'Claimed',num:true,render:(r:any)=>r.claimed===''?'—':inr(r.claimed)},{key:'less',label:'Taken off',num:true,render:(r:any)=>Number(r.less)?inr(r.less):'—'},
    {key:'amount',label:first?'To pay':'Amount',num:true,render:(r:any)=>r.amount===''?'—':<b>{inr(r.amount)}</b>},
    first?{key:'since',label:'Waiting since',render:(r:any)=><>{day(r.since)}{r.late&&<> <span className="pill red">Late</span></>}</>}
     :{key:'state',label:'Status',render:(r:any)=><><span className={'pill '+stateTone(r.state)}>{r.state}</span><small className="block muted">{r.state==='To approve'?`Waiting since ${day(r.since)}`:`Approved ${day(r.approved_at)}${r.by?' by '+r.by:''}`}</small></>}]}/>
    <Pages d={d} page={d.page} Page={(n:number)=>set({page:n})}/></>}
  </div></section>}</>;
}

const Pages=({d,page,Page}:any)=>d.pages>1?<div className="row gap mt ap-pages"><button className="soft small" disabled={d.page<1} onClick={()=>Page(d.page-1)}>Previous</button><span className="small">Page {d.page+1} of {d.pages}, {d.count} sheets</span><button className="soft small" disabled={d.page+1>=d.pages} onClick={()=>Page(d.page+1)}>Next</button></div>:null;

/* Fetches a file and saves it, so that a refusal shows as a message here instead of a page of code. */
async function save(path:string){
 const r=await fetch('/api/'+path);
 if(!r.ok)throw Error((await r.json().catch(()=>({}))).detail||'The file could not be made. Try again.');
 const name=/filename\*=UTF-8''([^;]+)/.exec(r.headers.get('content-disposition')||'')?.[1],a=document.createElement('a');
 a.href=URL.createObjectURL(await r.blob());a.download=name?decodeURIComponent(name):'Sheet.xlsx';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
}

const Facts=({items}:any)=><dl className="ap-facts">{items.map(([a,b]:any)=><div key={a}><dt>{a}</dt><dd>{b}</dd></div>)}</dl>;

/* The expense sheet as the office fills it: one row for each expense, one column for each head. */
function ExpenseSheet({d}:any){
 const g=d.grid,cut=d.items.some((x:any)=>Number(x.cut)),cuts=sum(d.items.map((x:any)=>x.cut||'0'));
 return <><Facts items={g.facts}/><div className="ap-scroll" tabIndex={0} role="region" aria-label="Full expense sheet"><table className="ap-sheet"><thead><tr><th>Date</th><th className="l">Details</th>{g.heads.map((h:string)=><th key={h}>{h}</th>)}<th>Total</th>{cut&&<th>Cut</th>}<th className="l">Paid by</th><th className="l">Bill</th><th className="l">Remark</th></tr></thead>
  <tbody>{d.items.map((x:any)=><tr key={x.id}><td className="d">{ddmmyyyy(x.date)}</td><td className="l">{x.description||'—'}</td>{g.heads.map((h:string)=><td key={h}>{x.heads[h]?inr(x.heads[h]):''}{x.cuts[h]&&<small className="cut">less {inr(x.cuts[h])}</small>}</td>)}<td><b>{inr(x.amount)}</b></td>{cut&&<td>{Number(x.cut)?<span className="cut">{inr(x.cut)}</span>:''}</td>}
   <td className="l">{x.paid_by||'—'}</td><td className="l">{x.bill==='No'?'No photo':x.bill}</td><td className="l wide">{[x.faulty&&'Faulty bill: '+x.faulty,x.reason,x.remark,x.note!==x.remark&&x.note,x.bill_note].filter(Boolean).join('. ')}{(x.checks||[]).map((c:string,i:number)=><small key={i} className="block ap-warn">{c}</small>)}</td></tr>)}</tbody>
  <tfoot><tr><td/><td className="l">Total</td>{g.heads.map((h:string)=><td key={h}>{inr(g.totals[h])}</td>)}<td>{inr(g.total)}</td>{cut&&<td>{inr(cuts)}</td>}<td/><td/><td/></tr></tfoot></table></div></>;
}

/* The wage sheet: the supervisor's counts, the office counts and what was accepted, side by side. */
const CATS=[['h','H','Houses'],['s','S','Streets'],['l','L','Liquid'],['d','D','Dump yards'],['m','M','Master plates']];
function WageSheet({d,hold}:any){
 const g=d.grid,people=(l:any)=>d.items.filter((i:any)=>l.payees.includes(i.id)),plates=g.lines.some((l:any)=>CATS.some(([k])=>l['accepted_'+k]!=null));
 const sides=[['field','Supervisor'],['acct','Accounts'],['accepted','Accepted']],n=(v:any)=>v??'';
 return <><Facts items={g.facts}/><div className="ap-scroll" tabIndex={0} role="region" aria-label="Full wage sheet"><table className="ap-sheet"><thead>
   {plates&&<tr><th rowSpan={2} className="l">Team</th>{sides.map(([k,t])=><th key={k} colSpan={5} className="g">{t}</th>)}<th rowSpan={2}>Plates</th><th rowSpan={2}>Rate</th><th rowSpan={2}>Wages</th><th rowSpan={2} className="l">Workers</th><th rowSpan={2} className="l">Remark</th></tr>}
   {plates?<tr>{sides.map(([s])=>CATS.map(([k,t,full],i)=><th key={s+k} title={full} className={i?'':'g'}>{t}</th>))}</tr>:<tr><th className="l">Team</th><th className="l">Paid</th><th>Days</th><th>Rate</th><th>Wages</th><th className="l">Workers</th><th className="l">Remark</th></tr>}</thead>
  <tbody>{g.lines.map((l:any)=><tr key={l.id}><td className="l"><b>{l.label}</b></td>
   {plates?<>{l.basis==='Per plate'?sides.map(([s])=>CATS.map(([k],i)=><td key={s+k} className={(i?'':'g ')+(l.differ.includes(k)?'differ':'')}>{n(l[s+'_'+k])}</td>)):<td colSpan={15} className="g l">{l.basis}{l.days?`, ${l.days} days`:''}</td>}<td><b>{l.basis==='Per plate'?n(l.plates):''}</b></td></>:<><td className="l">{l.basis}</td><td>{n(l.days)}</td></>}
   <td>{l.team_rate?inr(l.team_rate):l.rates.map((r:string)=>inr(r)).join(' / ')}</td><td><b>{inr(l.wage)}</b></td>
   <td className="l wide">{people(l).map((p:any)=><div key={p.id} className="ap-worker"><span>{p.name} <span className="muted">{inr(p.amount)}</span>{p.held&&<small className="block ap-warn">On hold: {p.held}</small>}</span>{hold(p)}</div>)}</td><td className="l wide">{l.remark}</td></tr>)}</tbody>
  <tfoot><tr><td className="l">Total</td><td colSpan={plates?15:2}/>{plates&&<td>{n(g.plates)}</td>}<td/><td>{inr(g.total)}</td><td/><td/></tr></tfoot></table></div>{plates&&<p className="small muted ap-key">H houses, S streets, L liquid, D dump yards, M master plates. Coloured counts differ between the supervisor and Accounts.</p>}</>;
}

/* The weekly fooding list with every meal: days, rate and amount. */
function FoodingSheet({d,tick,hold}:any){
 const add=(f:(x:any)=>string)=>inr(sum(d.items.map(f)));
 return <div className="ap-scroll" tabIndex={0} role="region" aria-label="Full fooding list"><table className="ap-sheet"><thead><tr>{tick&&<th rowSpan={2}><span className="sr">Approve</span></th>}<th rowSpan={2} className="l">Name</th><th rowSpan={2} className="l">ULB</th><th rowSpan={2} className="l">Coordinator</th>{['Breakfast','Lunch','Dinner'].map(m=><th key={m} colSpan={3} className="g">{m}</th>)}<th rowSpan={2}>Week total</th><th rowSpan={2}>Last leave</th><th rowSpan={2}>Other cut</th><th rowSpan={2}>Payable</th><th rowSpan={2} className="l">Remark</th><th rowSpan={2} className="l">Status</th></tr>
   <tr>{[0,1,2].map(i=><React.Fragment key={i}><th className="g">Days</th><th>Rate</th><th>Amount</th></React.Fragment>)}</tr></thead>
  <tbody>{d.items.map((x:any)=><tr key={x.id}>{tick&&<td className="c">{tick(x)}</td>}<td className="l"><b>{x.name}</b>{tick&&<div>{hold(x)}</div>}</td><td className="l">{x.ulb}</td><td className="l">{x.coordinator}</td>{x.meals.map((m:any,i:number)=><React.Fragment key={i}><td className="g">{Number(m.rate)?m.days:''}</td><td>{Number(m.rate)?inr(m.rate):''}</td><td>{Number(m.total)?inr(m.total):''}</td></React.Fragment>)}
   <td>{inr(x.gross)}</td><td>{Number(x.leave_cut)?<span className="cut">{inr(x.leave_cut)}</span>:''}</td><td>{Number(x.other_cut)?<span className="cut">{inr(x.other_cut)}</span>:''}</td><td><b>{inr(x.amount)}</b></td><td className="l wide">{x.remark}</td><td className="l"><span className={'pill '+(x.state==='To approve'?'amber':'good')}>{x.state}</span></td></tr>)}</tbody>
  <tfoot><tr>{tick&&<td/>}<td className="l">Total</td><td/><td/>{[0,1,2].map(i=><React.Fragment key={i}><td className="g"/><td/><td>{add((x:any)=>x.meals[i].total)}</td></React.Fragment>)}<td>{add((x:any)=>x.gross)}</td><td>{add((x:any)=>x.leave_cut)}</td><td>{add((x:any)=>x.other_cut)}</td><td>{add((x:any)=>x.amount)}</td><td/><td/></tr></tfoot></table></div>;
}

const GRIDS=['expenses','wages','fooding'];

/* What each kind of sheet needs to be approved, sent back or rejected. */
const acts:any={
 expenses:{path:(d:any)=>`supervisor-expenses/${d.id}/action`,yes:{action:'Approve',note:''},no:(note:string)=>({action:'Reject',note})},
 wages:{path:(d:any)=>`wage-comparisons/${d.id}/action`,yes:{action:'Approve'},no:(note:string)=>({action:'Reject',note})},
 advances:{path:(d:any)=>`advance-requests/${d.id}/action`,yes:{action:'approve'},no:(note:string)=>({action:'reject',note})},
 claim:{path:(d:any)=>`claims/${d.id}/action`,yes:{action:'Approve'},no:(note:string)=>({action:'Reject',note})},
 plates:{path:(d:any)=>`wage-registers/backdated/${d.id}`,yes:{action:'approve'},no:(note:string)=>({action:'reject',note})},
 roster:{path:(d:any)=>`fooding-rosters/${d.id}/action`,yes:{action:'Approve'},no:(note:string)=>({action:'Reject',note})},
 book:{path:(d:any)=>`wage-approval-sheets/${d.id}/approve`,yes:{}},
 limit:{path:(d:any)=>`policies/${d.id}`,yes:{decision:'Confirm'},no:(note:string)=>({decision:'Reject',note})}};

function Sheet({kind,refr,user,back,list,reload,open,from}:any){
 const [d,err,load]=useLoad<any>(`approver/${kind}/${refr}`,[kind,refr]);
 const hasReview=['expenses','wages','advances'].includes(kind);
 const [rv,,loadRv]=useLoad<any>(hasReview&&d?`review/${kind}/${refr}`:null,[d]);
 const [done,Done]=useState(''),[ask,Ask]=useState<any>(null),[e,E]=useState(''),[busy,B]=useState(false),[ticked,Tick]=useState<any>(null);
 const again=async()=>{await load();await loadRv();await reload()};
 const run=async(f:()=>Promise<any>,said='',gone=false)=>{if(busy)return;B(true);E('');try{await f();Ask(null);if(said)Done(said);if(gone){Gone(true);await reload()}else await again()}catch(x:any){E(/reload|refresh/i.test(x.message)?'This changed while it was open. You see the latest now. Check it again.':x.message);await again()}finally{B(false)}};
 const [gone,Gone]=useState(false),ask0=React.useRef<any>(null);ask0.current=ask;
 const next=(list?.items||[]).find((r:any)=>r.ref!==`${kind}/${refr}`);
 const forward=<>{next&&<button className="primary" onClick={()=>open(next)}>Next: {next.who}, {next.kind.toLowerCase()}<ChevronRight size={15}/></button>}<button className="soft" onClick={back}>Back to the list</button></>;
 const [full,Full]=useState(()=>{try{return (localStorage.getItem('fl-approver-view')||(innerWidth>=1000?'full':'list'))==='full'}catch{return innerWidth>=1000}});
 const look=(v:boolean)=>{Full(v);try{localStorage.setItem('fl-approver-view',v?'full':'list')}catch{}};
 const file=async(what:string)=>{E('');try{await save(`approver/${kind}/${refr}/${what}`)}catch(x:any){E(x.message)}};
 const top=<button className="textbtn ap-back" onClick={back}><ArrowLeft size={15}/>{NAMES[from]||'To approve'}</button>;
 if(gone)return <>{top}<section className="panel empty"><div className="emptyIcon"><Check size={25}/></div><strong>{done}</strong><p>{list?.waiting?`${list.waiting} still waiting for you.`:'Nothing else is waiting for you.'}</p><div className="row gap wrap ap-center">{forward}</div></section></>;
 if(err)return <>{top}<section className="panel pad"><p>{err}</p><div className="row gap wrap">{forward}</div></section></>;
 if(!d)return <>{top}<p>Loading…</p></>;
 const act=acts[kind],send=(body:any)=>api(act.path(d),{...body,version:d.version});
 const remarks=(rv?.remarks||[]).filter((r:any)=>!['Closed','Note'].includes(r.status)),old=(rv?.remarks||[]).filter((r:any)=>['Closed','Note'].includes(r.status));
 const food=kind==='fooding',can=d.waiting,sheets=hasReview;
 const pick=food?d.items.filter((i:any)=>i.state==='To approve'&&(ticked===null||ticked[i.id])):[];
 const total=food?sum(pick.map((i:any)=>i.amount)):'0';
 const tick=(id:any)=>{const now=ticked===null?Object.fromEntries(d.items.map((i:any)=>[i.id,true])):ticked;Tick({...now,[id]:!now[id]})};
 const others=d.coordinator||'Accounts';
 const word=(label:string,button:string,go:(t:string)=>Promise<any>,said:string,left=true,amount=false,danger=false,date=false)=>Ask({label,button,go,said,left,amount,danger,date,text:'',n:'',from:''});
 const holdWorker=(r:any)=>word(`Why is ${r.name} not to be paid now?`,'Hold '+r.name,t=>api(`wage-comparisons/payees/${r.id}/hold`,{hold:true,note:t}),`${r.name} is on hold.`,false);
 const holdFood=(r:any)=>word(`Why is ${r.name} not to be paid now?`,'Hold '+r.name,t=>api('weekly-fooding/action',{action:'Hold',note:t,items:[{id:r.id,version:r.version}]}),`${r.name} is on hold with Accounts.`,d.items.length===1);
 const actCol=(render:any)=>({key:'act',label:'',render});
 const checks=(r:any)=>[...(r.checks||[])].map((c:string,i:number)=><small key={i} className="block ap-warn">{c}</small>);
 const workerHold=(r:any)=>r.paid?<span className="pill good">Paid</span>:r.held?<Busy cls="soft small" label="Release" run={async()=>{await api(`wage-comparisons/payees/${r.id}/hold`,{hold:false});await again()}}/>:<button className="textbtn small" onClick={()=>holdWorker(r)} aria-label={'Hold '+r.name}>Hold</button>;
 const foodTick=(r:any)=>r.state==='To approve'?<input type="checkbox" checked={ticked===null||!!ticked[r.id]} onChange={()=>tick(r.id)} aria-label={'Approve '+r.name}/>:<Check size={15} aria-label="Approved"/>;
 const foodHold=(r:any)=>r.state==='To approve'?<button className="textbtn small" onClick={()=>holdFood(r)} aria-label={'Hold '+r.name}>Hold</button>:null;
 const cols:any={
  expenses:[{key:'date',label:'Date',date:true},{key:'description',label:'What for',render:(r:any)=><><b>{r.description||Object.keys(r.heads).join(', ')}</b>{((r.description&&r.description.toLowerCase()!==Object.keys(r.heads)[0]?.toLowerCase())||Object.keys(r.heads).length>1)&&<small className="block muted">{Object.entries(r.heads).map(([k,v]:any)=>k+(Object.keys(r.heads).length>1?' '+inr(v):'')).join(', ')}</small>}{r.remark&&<small className="block muted">{r.remark}</small>}{checks(r)}</>},
   {key:'amount',label:'Claimed',num:true,render:(r:any)=><>{inr(r.amount)}{Number(r.company)>0&&<small className="block muted">Company paid {inr(r.company)}</small>}</>},
   ...(d.items.some((x:any)=>Number(x.cut))?[{key:'cut',label:'Cut',num:true,render:(r:any)=>Number(r.cut)?<>{inr(r.cut)}{r.reason&&<small className="block muted">{r.reason}</small>}</>:'—'}]:[]),
   {key:'bill',label:'Bill',render:(r:any)=>r.bill==='Yes'?'Yes':<><span className={'pill '+(r.bill==='Faulty'?'red':r.bill==='To come'?'amber':'grey')}>{r.bill==='No'?'No photo':r.bill}</span>{(r.faulty||r.bill_note)&&<small className="block">{r.faulty||r.bill_note}</small>}</>}],
  wages:[{key:'team',label:'Team'},{key:'name',label:'Worker',render:(r:any)=><><b>{r.name}</b>{r.held&&<small className="block ap-warn">On hold: {r.held}</small>}{r.remark&&<small className="block muted">{r.remark}</small>}{checks(r)}</>},{key:'work',label:'Work'},{key:'rate',label:'Rate',money:true},{key:'amount',label:'Wages',money:true},
   actCol(workerHold)],
  fooding:[...(can?[actCol(foodTick)]:[]),
   {key:'name',label:'Person',render:(r:any)=><><b>{r.name}</b>{r.remark&&<small className="block muted">{r.remark}</small>}</>},{key:'coordinator',label:'Coordinator'},{key:'days',label:'Days'},{key:'per_day',label:'A day',money:true},
   {key:'less',label:'Taken off',num:true,render:(r:any)=>Number(r.less)?inr(r.less):'—'},{key:'amount',label:'To pay',money:true},{key:'state',label:'Status',render:(r:any)=><span className={'pill '+(r.state==='To approve'?'amber':'good')}>{r.state}</span>},
   ...(can?[{...actCol(foodHold),key:'hold'}]:[])],
  advances:[{key:'date',label:'Given on',date:true},{key:'amount',label:'Advance',money:true},{key:'left',label:'Bills still to come',num:true,render:(r:any)=><>{inr(r.left)}{r.overdue&&<> <span className="pill red">Late</span></>}</>}],
  others:[{key:'date',label:'Date',date:true},{key:'description',label:kind==='book'?'Worker':'What for',render:(r:any)=><><b>{r.description}</b>{r.note&&<small className={'block '+(r.refused?'ap-warn':'muted')}>{r.note}</small>}</>},{key:'amount',label:'Amount',num:true,render:(r:any)=>r.refused?<><s>{inr(r.amount)}</s><small className="block ap-warn">Not paid</small></>:inr(r.amount)}].filter(c=>c.key!=='date'||kind!=='book')};
 const paid=can||!d.paid_state?'':d.paid_state==='Paid'?`Paid${d.paid_on?' on '+ddmmyyyy(d.paid_on):''}`:d.paid_state==='Part paid'?'Part of it is paid':d.paid_state==='Nothing to pay'?'Nothing to pay':'Accounts pays it next';
 const more=[can&&kind==='expenses'&&{label:'Hold an amount',help:'Approve the rest now. The held amount is paid later.',run:()=>word('Why is this amount held?','Hold this amount',(t:any)=>api(`supervisor-expenses/${d.id}/adjust`,{kind:'hold',amount:ask0.current.n,note:t,version:d.version}),'Amount held.',false,true)},
  can&&kind==='advances'&&{label:'Approve a smaller amount',help:'The reason goes to Accounts.',run:()=>word('Why is less given?','Approve this amount',t=>send({...act.yes,amount:ask0.current.n,note:t}),'Approved with a smaller amount. Accounts has it now.',true,true)},
  can&&act?.no&&{label:'Reject',help:'Nothing is paid.',danger:true,run:()=>word('Why is it rejected?','Reject',t=>send(act.no(t)),'Rejected. Nothing is paid.',true,false,true)},
  !can&&kind==='advances'&&!d.paid_on&&{label:'Cancel this advance',help:'It is approved but not paid yet.',danger:true,run:()=>word('Why is it cancelled?','Cancel the advance',t=>send(act.no(t)),'The advance is cancelled.',true,false,true)}].filter(Boolean) as any[];
 const stop=remarks.length?(remarks.some((r:any)=>r.status==='Answered')?'Read the answer and close the question. Then you can approve.':'Wait for the answer to the question, or close it. Then you can approve.'):d.cannot;
 const approve=()=>food?run(()=>api('weekly-fooding/action',{action:'Approve',items:pick.map((i:any)=>({id:i.id,version:i.version}))}),`Fooding approved for ${pick.length} ${pick.length===1?'person':'people'}, ${inr(total)}.`,pick.length===d.items.filter((i:any)=>i.state==='To approve').length)
  :kind==='limit'||(kind==='claim'&&d.facts?.length)?word(kind==='limit'?'Who agreed to this limit, or the memo number?':'How were the points above settled?','Approve',t=>send({...act.yes,note:t,...(ask0.current.date?{effective_from:ask0.current.from}:{})}),'Approved.',true,false,false,kind==='limit'&&!d.period_from)
  :run(()=>send(act.yes),`Approved${d.amount?`: ${inr(d.amount)}`:''}. Accounts has it now.`,true);
 const ready=!!ask&&!busy&&ask.text.trim().length>=3&&(!ask.amount||Number(ask.n.replace(/[,₹\s]/g,''))>0)&&(!ask.date||!!ask.from);
 return <><div className="ap-topline">{top}<div className="row gap">{kind!=='limit'&&<><Busy cls="soft small" label="Excel" run={()=>file('xlsx')}/>{kind==='wages'&&<Busy cls="soft small" label="Count comparison" run={()=>file('counts')}/>}<a className="soft small" target="_blank" rel="noopener" href={`/api/approver/${kind}/${refr}/print`}><Printer size={14}/>Print</a></>}</div></div>
  <div className="ap-head"><div><h1>{d.who}</h1><p>{[d.kind,d.about,d.ulb===d.who?'':d.ulb].filter(Boolean).join(', ')}{d.period_from?<><br/>{span(d)}</>:null}{d.coordinator?<><br/>Coordinator: {d.coordinator}</>:null}</p></div>
   {(d.amount!==''&&d.amount!=null)&&<div className="ap-amount"><span>{can?food?'To approve':'To pay':'Approved'}</span><b>{inr(food&&!can?d.approved_amount:d.amount)}</b>{Number(d.owes)>0&&<small>The supervisor owes {inr(d.owes)}</small>}{!can&&d.approved_at&&<small>On {day(d.approved_at)}{paid&&'. '+paid}</small>}</div>}</div>
  <div className="ap-grid">
   {d.sums.length>1&&<section className="panel ap-sums"><h2>How the amount is reached</h2><dl>{d.sums.map((x:any)=><div key={x.label}><dt>{x.label}</dt><dd>{x.sign==='-'?'− ':x.sign==='+'?'+ ':''}{inr(x.amount)}</dd></div>)}{kind==='wages'&&<div className="total"><dt>To pay now</dt><dd>{inr(d.to_pay)}</dd></div>}{kind==='expenses'&&<div className="total"><dt>{Number(d.owes)>0?'Supervisor owes':can?'To pay':'Approved'}</dt><dd>{inr(Number(d.owes)>0?d.owes:d.amount)}</dd></div>}</dl>
    {d.holds.map((h:any)=><p key={h.id} className="small ap-hold">Held {inr(h.amount)} by {h.by}: {h.note}{can&&<Busy cls="textbtn small" label="Remove hold" run={async()=>{await api(`supervisor-expenses/adjustments/${h.id}/remove`,{version:d.version});await again()}}/>}</p>)}</section>}
   {d.facts?.length>0&&<section className="panel ap-sums"><h2>Details</h2>{kind==='limit'?<p>{describePolicy(d.policy)}</p>:<dl>{d.facts.filter((f:any)=>f[1]).map(([a,b]:any)=><div key={a+b}><dt>{a}</dt><dd>{/^\d{4}-\d\d-\d\d$/.test(b)?ddmmyyyy(b):b}</dd></div>)}</dl>}</section>}
   {d.checked?.length>0&&<section className="panel ap-sums"><h2>Who checked it</h2><ul className="ap-checked">{d.checked.map((c:any)=><li key={c.stage}><Check size={15}/><span><b>{c.on_behalf||c.by}</b><small>{c.stage==='Coordinator review'?'Coordinator':c.stage}, {day(c.at)}{c.on_behalf&&`, written down by ${c.by}`}</small>{c.note&&<small>“{c.note}”</small>}</span></li>)}</ul></section>}
  </div>
  {d.form&&<section className="panel wb-section"><header className="wb-head"><div><h2>Advance request form</h2><p className="muted">{d.form.previous?`Last advance ${inr(d.form.previous.amount)} on ${ddmmyyyy(d.form.previous.date)}. ${d.form.previous.sent_on?`Expenses of ${inr(d.form.previous.sent_amount)} sent on ${ddmmyyyy(d.form.previous.sent_on)}.`:'Its expenses are not sent yet.'}`:'No earlier advance is recorded.'}</p></div>{d.form.late>0&&<span className="pill red">Late by {d.form.late} {d.form.late===1?'day':'days'}</span>}</header>
   <div className="wb-body"><div className="af-scroll"><table className="af-rows read" aria-label="Items of the form"><thead><tr><th>Sr.</th><th>Item or service</th><th>Particulars / purpose</th><th>Quantity</th><th>Approx. value</th></tr></thead><tbody>{d.form.rows.map((r:any,i:number)=><tr key={i}><td>{i+1}</td><td>{r.item}</td><td>{r.purpose}</td><td>{r.quantity}</td><td className="num">{r.value?inr(r.value):''}</td></tr>)}</tbody>
    <tfoot><tr><td/><td/><td/><th>Total</th><th className="num">{inr(d.form.total)}</th></tr></tfoot></table></div></div></section>}
  {(kind==='advances'||d.items.length>0)&&<section className="panel wb-section"><header className="wb-head"><div><h2>{kind==='advances'?'Earlier advances not settled':food?count(d.items.length,'').split(' ')[0]+(d.items.length===1?' person':' people'):kind==='wages'?'Wage sheet':kind==='expenses'?'Expense sheet':'Details of the request'}</h2>{kind==='advances'&&<p className="muted">{d.items.length?`${inr(d.still_owed)} still to be settled with bills.`:'None. Every earlier advance is settled.'}</p>}</div>
    {GRIDS.includes(kind)&&<div className="ap-chips" role="group" aria-label="How to show it"><button aria-pressed={full} onClick={()=>look(true)}>Full sheet</button><button aria-pressed={!full} onClick={()=>look(false)}>Short list</button></div>}</header>
   {d.items.length>0&&<div className="wb-body">{full&&kind==='expenses'?<ExpenseSheet d={d}/>:full&&kind==='wages'?<WageSheet d={d} hold={workerHold}/>:full&&food?<FoodingSheet d={d} tick={can?foodTick:null} hold={foodHold}/>:<DataTable search={d.items.length>15} pageSize={200} rows={d.items} cols={cols[d.columns]}/>}</div>}</section>}
  {d.note&&<Note><b>Note from the checkers:</b> {d.note}</Note>}
  {d.cuts?.length>0&&<section className="panel pad"><h2>Cuts to decide</h2>{d.cuts.map((c:any)=><div className="row gap wrap mt" key={c.id}><b>{inr(c.amount)}</b><span className="grow">{c.reason} ({c.by})</span><Busy cls="primary small" label="Agree to cut" run={async()=>{await send({action:'Approve deduction',deduction:c.id});await again()}}/><Busy cls="soft small" label="Do not cut" run={async()=>{await send({action:'Decline deduction',deduction:c.id});await again()}}/></div>)}</section>}
  {sheets&&(remarks.length>0||old.length>0)&&<section className="panel pad ap-talk"><h2>Questions and remarks</h2>{remarks.map((r:any)=><article key={r.id}><p><b>{r.by_name}</b> <span className="muted small">{when(r.at)}</span></p><p>{r.text}</p>{r.reply?<p className="ap-reply"><b>{r.reply_name}:</b> {r.reply}</p>:<p className="small ap-warn">Not answered yet</p>}<Busy cls="soft small" label={r.reply?'Close, the answer is fine':'Close without an answer'} run={async()=>{await api(`review/remarks/${r.id}/close`,{});await again()}}/></article>)}
   {old.length>0&&<details><summary>{old.length} earlier</summary>{old.map((r:any)=><article key={r.id}><p><b>{r.by_name}</b> <span className="muted small">{when(r.at)}</span></p><p>{r.text}</p>{r.reply&&<p className="ap-reply"><b>{r.reply_name}:</b> {r.reply}</p>}</article>)}</details>}</section>}
  <div className={'actionbar'+(can?' mine':'')} role="region" aria-label="What to do now">
   <div className="say" role="status">{done&&<span className="said"><Check size={14}/>{done}</span>}<b>{ask?ask.label:can?(stop?'Not ready to approve':food?'Tick the people to approve':'Your turn: final approval'):'This is approved'}</b>{!ask&&<span>{can?stop||(food?'Hold a person if something is not clear.':d.checked.some((c:any)=>c.stage==='First check')&&d.checked.some((c:any)=>c.stage==='Second check')?'Both checks are done.':'Accounts sent this for your approval.'):paid?paid+'.':''}</span>}</div>
   <div className="do">{ask?<form className="ap-ask" onSubmit={x=>{x.preventDefault();if(ready)run(()=>ask.go(ask.text.trim()),ask.said,ask.left)}}>{ask.date&&<label className="small">Starts on <input type="date" value={ask.from} onChange={x=>Ask({...ask,from:x.target.value})}/></label>}{ask.amount&&<input className="ap-money" autoFocus inputMode="decimal" value={ask.n} onChange={x=>Ask({...ask,n:x.target.value})} placeholder="Amount ₹" aria-label={kind==='advances'?'Amount to approve':'Amount to hold'}/>}
     <input className="grow" autoFocus={!ask.amount} value={ask.text} onChange={x=>Ask({...ask,text:x.target.value})} placeholder="Write it here" aria-label={ask.label}/>
     <button type="submit" className={ask.danger?'danger':'primary'} disabled={!ready}>{busy?'Working…':ask.button}</button><button type="button" className="textbtn" onClick={()=>{Ask(null);E('')}}>Cancel</button></form>
    :<>{can&&<button className="primary" disabled={busy||!!stop||(food&&!pick.length)||(sheets&&!rv)} onClick={approve}><Check size={15}/>{busy?'Working…':food?`Approve ${pick.length} ${pick.length===1?'person':'people'}, ${inr(total)}`:d.amount?`Approve ${inr(d.amount)}`:'Approve'}</button>}
     {can&&sheets&&<button className="soft" onClick={()=>word('What must be corrected?','Send back',t=>api(`review/${kind}/${d.id}/back`,{note:t,version:d.version}),'Sent back to be corrected. It comes here again after that.')}>Send back</button>}
     {can&&sheets&&<button className="soft" aria-label={'Ask '+others} onClick={()=>word(`Your question for ${others}`,'Send question',t=>api(`review/${kind}/${d.id}/remarks`,{kind:d.coordinator?'Question for coordinator':'Query',text:t}),`Question sent to ${others}.`,false)}>Ask <span className="long-word">{others}</span><span className="short-word">a question</span></button>}
     {more.length>0&&<details className="menu up"><summary className="soft" aria-label="More actions for this sheet"><MoreHorizontal size={16}/>More</summary><div>{more.map((m:any)=><button key={m.label} className={m.danger?'danger':''} onClick={m.run}><span>{m.label}<small>{m.help}</small></span></button>)}</div></details>}
     {!can&&from==='approve'&&next&&<button className="primary" onClick={()=>open(next)}>Next: {next.who}<ChevronRight size={15}/></button>}</>}</div>
   <ErrorText e={e}/>
  </div></>;
}

function Settings({user,s,refresh}:any){
 const [tab,Tab]=useState('Logins'),[add,Add]=useState(false),[said,Said]=useState('');
 const [wa,err,load]=useLoad<any>(tab==='WhatsApp'?'whatsapp-inbox':null,[tab]);
 return <><div className="titleRow"><div><h1>Logins and settings</h1><p>Only your login can change these. They are not needed for daily work.</p></div></div>
  <div className="tabs">{['Logins','Expense limits','WhatsApp','Scanify'].map(t=><button key={t} className={t===tab?'active':''} aria-current={t===tab?'page':undefined} onClick={()=>{Said('');Tab(t)}}>{t}</button>)}</div>
  {said&&<Note kind="good">{said}</Note>}
  {tab==='Logins'?<Section title="People who can sign in" sub="Give each person their own login." actions={<button className="primary" onClick={()=>Add(true)}><Plus size={15}/>Add a login</button>}>
    <DataTable rows={s.people.filter((p:any)=>p.login)} cols={[{key:'name',label:'Name'},{key:'role',label:'Work',render:(p:any)=>TEAM[p.role]||p.role},{key:'ulb',label:'ULB',render:(p:any)=>p.ulb||'—'}]}/></Section>
   :tab==='Expense limits'?<RateMaster user={user}/>:tab==='Scanify'?<Integrations user={user}/>
   :err?<ErrorText e={err}/>:!wa?<p className="muted">Loading…</p>:<Connection d={wa} done={async(t:string)=>{Said(t);await load()}}/>}
  {add&&<Entry type="people" s={s} close={()=>Add(false)} save={async(type:string,p:any)=>{await api('records/'+type,p);await refresh();Add(false);Said(`${p.name} is added.`)}}/>}
 </>;
}

const STEPS=[['Open a sheet','“To approve” shows only sheets that finished every check. The longest waiting is first.'],
 ['Look at the sheet','“Full sheet” shows every line as on the office sheet. “Short list” shows only the main points.'],
 ['Approve it','Press Approve. Accounts sees it at once and makes the payment.'],
 ['Or send it back','Press Send back and write what must be corrected. It returns to you after the correction.'],
 ['Or ask a question','Press Ask. You can approve after you have read the answer and closed the question.'],
 ['Find a sheet','Open Expenses, Wages, Fooding or Advances. Choose the dates, ULB, coordinator or status, or type a name.'],
 ['Download or print','“Download Excel” on a list saves the rows you have filtered. Excel and Print on a sheet save that one sheet.']];
function Help(){return <><div className="titleRow"><div><h1>Help</h1><p>Your login gives the final approval. Checking and payments are done by others.</p></div></div>
 <section className="panel pad"><ol className="ap-help">{STEPS.map(([a,b])=><li key={a}><b>{a}</b><span>{b}</span></li>)}</ol></section>
 <Note>If something is wrong after you approved a sheet, tell Accounts. They return it to draft and correct it, and it comes to you again.</Note></>}
