import {scanifyTeam} from './scanify-team';
import React,{useEffect,useState} from 'react';
import {Download,DatabaseZap,PlugZap,Upload,ArrowRight} from 'lucide-react';
import {api,FIN} from './lib';
import {DataTable,Pill,useLoad,Section,Note,ErrorText,Busy,Reload,L,ddmmyyyy,stamp} from './workbench';

const kinds:any={property_counts:'Plate counts',fe_work:'FE work',employees:'Employees',ulbs:'ULB list'};

function useJob(onDone:()=>void){
 const [job,J]=useState<any>(null);
 useEffect(()=>{if(!job||!['Queued','Running'].includes(job.status))return;const t=setTimeout(async()=>{const j=await api('scanify/jobs/'+job.id);J(j);if(!['Queued','Running'].includes(j.status))onDone()},1500);return()=>clearTimeout(t)},[job]);
 return [job,J] as const;
}

export function JobBanner({job}:{job:any}){if(!job)return null;return <div className={'jobbar '+(job.status==='Failed'?'bad':'')}><div className="row spread"><b>Getting {String(kinds[job.kind]).toLowerCase()} from Scanify</b><Pill v={job.status}/></div><div className="progress"><i style={{width:(job.progress||0)+'%'}}/></div><small>{job.message}</small>{job.error&&<pre className="joberr">{job.error}</pre>}</div>}

import {wageWeek} from './periods';
export function UlbPicker({value,onChange,allowAll=false}:any){
 const [q,Q]=useState('');
 const [all]=useLoad<any[]>('scanify/ulbs',[]);
 const list=React.useId();
 const ulbs=(all||[]).filter(u=>[u.name,u.local_ulb,u.app_id].some(x=>String(x||'').toLowerCase().includes(q.trim().toLowerCase())));
 function type(text:string){
  Q(text);
  const matches=(all||[]).filter(u=>[u.name,u.local_ulb,String(u.app_id),u.name+' · '+u.app_id].some(x=>x&&x.toLowerCase()===text.trim().toLowerCase()));
  const match=matches.length===1?matches[0]:null;
  onChange(match?String(match.app_id):'',match);
 }
 return <div className="ulbpick"><input placeholder="Type the ULB name…" list={list} value={q} onChange={e=>type(e.target.value)} aria-label="Search ULB"/>
 <datalist id={list}>{ulbs.map(u=><option key={u.app_id} value={u.name+' · '+u.app_id}/>)}</datalist>
 <select value={value||''} onChange={e=>{Q('');onChange(e.target.value,ulbs.find(u=>String(u.app_id)===e.target.value))}} aria-label="ULB"><option value="">Or choose from the list…</option>{allowAll&&<option value="all">All ULBs</option>}{(ulbs||[]).map(u=><option key={u.app_id} value={u.app_id}>{u.relevant?'★ ':''}{u.name} · {u.app_id}{u.missing_since?' (no longer listed)':''}</option>)}</select></div>
}

export function ScanifyData({s,useForComparison}:any){
 const [tab,T]=useState('Fetch');
 return <><div className="tabs">{[['Fetch','Get counts'],['Snapshots','Saved counts'],['Employees & identities','Workers']].map(([x,l])=><button key={x} className={tab===x?'active':''} onClick={()=>T(x)}>{l}</button>)}</div>
 {tab==='Fetch'&&<Fetch s={s} useForComparison={useForComparison}/>}{tab==='Snapshots'&&<Snapshots useForComparison={useForComparison}/>}{tab==='Employees & identities'&&<Identities s={s}/>}</>
}

function Fetch({s,useForComparison}:any){
 const [status,,reloadStatus]=useLoad<any>('integrations/scanify');
 const [scope,Scope]=useState('single'),[chosen,Choose]=useState<any[]>([]);
 const [app,A]=useState(''),[ulb,U]=useState<any>(null),[emp,E]=useState('-1'),[from,F]=useState(()=>wageWeek()[0]),[to,To]=useState(()=>wageWeek()[1]),[err,Er]=useState(''),[doc,D]=useState('');
 const kind='property_counts';
 const [employees]=useLoad<any[]>(app&&app!=='all'?'scanify/employees?app_id='+app:null,[app]);
 const [snapId,Snap]=useState<number|null>(null);
 const [job,J]=useJob(()=>{reloadStatus()});
 useEffect(()=>{if(job?.status==='Succeeded'&&job.snapshot)Snap(job.snapshot)},[job]);
 const start=async()=>{Snap(null);const r=await api('scanify/jobs',{kind,app_id:scope==='single'?app:null,all_ulbs:scope!=='single',app_ids:scope==='selected'?chosen.map(u=>u.app_id):undefined,remaining:scope==='remaining',from_date:from,to_date:to,user_id:emp,search:''});J(await api('scanify/jobs/'+r.id))};
 const sheets=(s.documents||[]).filter(d=>/\.(xlsx|xls|csv)$/i.test(d.name));
 return <div className="wb-grid">
 <Section title="Get counts from Scanify" sub="Choose the ULB and the week, then press the button." how={<>Regular and FE workers come together. A name ending in FE is an FE worker. Long date ranges can take several minutes; you can leave this page meanwhile. Two saves of the same dates are never added together. Getting counts never makes wages or payments.</>}
  actions={status&&<Pill v={status.state}/>}>
  {status&&!status.token_configured&&<Note kind="warn">Scanify is not connected, so counts cannot be fetched. Use an Excel file from Scanify instead (below), or ask the project manager to connect it under Settings, Scanify connection.</Note>}
  {status&&status.token_configured&&!status.house_configured&&<Note kind="warn">The Scanify web address is missing. The project manager can add it under Settings, Scanify connection.</Note>}
  <div className="fields four">
   <L label="Which ULBs"><select value={scope} onChange={e=>{Scope(e.target.value);A('');U(null);E('-1')}}>
    <option value="single">One ULB</option><option value="selected">Selected ULBs</option><option value="all">All ULBs</option><option value="remaining">ULBs not fetched yet for these dates</option></select></L>
   {['single','selected'].includes(scope)&&<L label="ULB" wide><UlbPicker key={scope+chosen.length} value={app} onChange={(v,u)=>{
    if(scope==='selected'){if(u&&!chosen.some(x=>x.app_id===u.app_id))Choose([...chosen,u]);return}
    A(v);U(u);E('-1')
   }}/></L>}
   {scope==='selected'&&<div className="row gap wrap">{chosen.map(u=><button className="soft small" key={u.app_id} onClick={()=>Choose(chosen.filter(x=>x!==u))}>{u.name} ×</button>)}</div>}
   <L label="Worker"><select value={emp} onChange={e=>E(e.target.value)}><option value="-1">All workers</option>{(employees||[]).map(x=><option key={x.id} value={x.qr_emp_id}>{x.name} · {x.qr_emp_id}{x.duplicate_name?' (same name as another ID)':''}</option>)}</select></L>
   <L label="From date"><input type="date" value={from} onChange={e=>F(e.target.value)}/></L>
   <L label="To date"><input type="date" value={to} onChange={e=>To(e.target.value)}/></L>
  </div>
  <div className="row gap"><Busy label="Get counts" disabled={(status&&!status.token_configured)||(scope==='single'&&!app)||(scope==='selected'&&!chosen.length)||!from||!to} run={start}/>{app&&app!=='all'&&status?.token_configured&&<Busy cls="soft" label="Update the worker list" run={async()=>{const r=await api('scanify/jobs',{kind:'employees',app_id:app});J(await api('scanify/jobs/'+r.id))}}/>}</div>
  <JobBanner job={job}/>
  <details className="fold mt" open={!!status&&!status.token_configured}><summary>Use an Excel file from Scanify instead</summary>
  <p className="muted">First upload the file under More, Uploaded files. Choose the ULB and dates above, then the file here. Do not change the column names in the file.</p>
  <div className="fields four"><L label="Excel file" wide><select value={doc} onChange={e=>D(e.target.value)}><option value="">Select spreadsheet…</option>{sheets.map(d=><option key={d.id} value={d.id}>{d.name} · {ddmmyyyy(d.received)}</option>)}</select></L></div>
  <Busy cls="soft" label="Read this file" disabled={!doc||!app||app==='all'||!from||!to} run={async()=>{const r=await api('scanify/import',{kind,doc:Number(doc),app_id:app,from_date:from,to_date:to});Snap(r.id);if(r.issues?.length)Er(r.issues.length+' rows need a look. See the list below.')}}/>
  </details>
  <ErrorText e={err}/>
 </Section>
 {snapId&&<SnapshotView id={snapId} useForComparison={useForComparison}/>}
 </div>
}

function Snapshots({useForComparison}:any){
 const [kind,K]=useState('property_counts');const [list,,load]=useLoad<any[]>('scanify/snapshots?kind='+kind,[kind]);const [open,O]=useState<number|null>(null);
 return <><Section title="Saved counts" sub="Click one to open it. Older ones are kept." actions={<><select value={kind} onChange={e=>K(e.target.value)}>{Object.entries(kinds).map(([k,v]:any)=><option key={k} value={k}>{v}</option>)}</select><Reload load={load}/></>}>
 <DataTable rows={list||[]} onRow={r=>O(r.id)} empty="No counts saved yet." cols={[{key:'ulb_name',label:'ULB',render:r=>r.ulb_name||r.app_id||'All'},{key:'from_date',label:'Period',render:(r:any)=>`${ddmmyyyy(r.from_date)} – ${ddmmyyyy(r.to_date)}`},{key:'source',label:'Came from'},{key:'record_count',label:'Workers',num:true},{key:'issue_count',label:'To check',num:true},{key:'status',label:'Status',render:r=><><Pill v={r.status}/>{r.locked?<small className="lock"> locked</small>:null}</>},{key:'fetched',label:'Saved on',render:r=>stamp(r.fetched)},{key:'fetched_name',label:'By'}]}/>
 </Section>{open&&<SnapshotView id={open} useForComparison={useForComparison}/>}</>
}

export function SnapshotView({id,useForComparison}:any){
 const [snap,err,reload]=useLoad<any>('scanify/snapshots/'+id,[id]);const [only,O]=useState('');
 if(err)return <ErrorText e={err}/>;if(!snap)return <p className="muted">Loading counts…</p>;
 const records=(snap.records||[]).filter(r=>!only||(only==='issues'?(r.issues?.length):only==='unmapped'?String(r.mapping_status).startsWith('Unmapped'):true));
 return <Section title={`${kinds[snap.kind]} no. ${snap.id}`} sub={`${snap.ulb_name||snap.app_id||''} · ${ddmmyyyy(snap.from_date)} to ${ddmmyyyy(snap.to_date)} · ${snap.source} · fetched ${stamp(snap.fetched)}`}
  actions={<><Pill v={snap.status}/><a className="soft small" href={`/api/scanify/snapshots/${snap.id}/xlsx`}><Download size={14}/>Export to Excel</a>{snap.kind==='property_counts'&&useForComparison&&<><button className="primary small" onClick={()=>useForComparison(snap)}>Make regular wage sheet <ArrowRight size={14}/></button>{snap.records.some(r=>r.worker_type==='FE')&&<button className="soft small" onClick={()=>useForComparison({...snap,wage_type:'FE wages'})}>Make FE wage sheet</button>}</>}</>}>
  {snap.overlaps?.length>0&&<Note kind="warn">Other saved counts cover some of these dates (no. {snap.overlaps.map(o=>o.id).join(', ')}). They are not added together.</Note>}
  {snap.kind==='property_counts'&&<><div className="row gap"><select value={only} onChange={e=>O(e.target.value)} aria-label="Show"><option value="">Everyone</option><option value="issues">Only those to check</option><option value="unmapped">Not matched</option></select><span className="muted small">House, street and liquid counts include their master plates.</span></div>
  <DataTable rows={records} cols={[{key:'qr_emp_id',label:'ID',num:true},{key:'emp_name',label:'Worker',render:r=>{const team=scanifyTeam(r.emp_name);return <>{r.emp_name}{team.length>1&&<small className="block">{team.length} workers · {team.join(" / ")}</small>}{r.identities?.length?<small className="block">works: {r.identities.map(i=>i.actual_name).join(', ')}</small>:null}</>}},
   ...workerColumns(snap.app_id,reload), ...[['house','House'],['street','Street'],['liquid','Liquid'],['dump','Dump'],['point','Point'],['master_plate','House master plates'],['street_master_plate','Street master plates'],['liquid_master_plate','Liquid master plates']].map(([k,l])=>({key:k,label:l,num:true,render:(r:any)=>r[k]===null?<span className="missing">missing</span>:r[k]})),
   {key:'mapping_status',label:'Status',render:r=><><Pill v={r.mapping_status}/>{r.issues?.length?<small className="block warn">{r.issues.join('; ')}</small>:null}</>}]}/></>}
  {snap.kind==='fe_work'&&<><h3>Period-wise totals</h3><Note>The meaning of Total and EmpType is not confirmed by the provider. Totals are shown as recorded and are not treated as attendance days or wages.</Note>
   <DataTable rows={snap.summary} cols={[{key:'emp_code',label:'EmpCode'},{key:'emp_name',label:'EmpName'},...workerColumns(snap.app_id,reload),{key:'emp_type',label:'EmpType'},{key:'ulb_name',label:'ULB_Name'},{key:'first',label:'First date',date:true},{key:'last',label:'Last date',date:true},{key:'days',label:'Days with records',num:true},{key:'total',label:'Period Total',num:true},{key:'issues',label:'Rows needing review',num:true}]}/>
   <h3 className="mt">Daily records</h3><DataTable rows={snap.records} cols={[{key:'work_date',label:'Date',render:r=>r.work_date?ddmmyyyy(r.work_date):<span className="missing">{r.source_date}</span>},{key:'emp_code',label:'EmpCode'},{key:'emp_name',label:'EmpName'},{key:'emp_type',label:'EmpType'},{key:'ulb_name',label:'ULB_Name'},{key:'total',label:'Total',num:true},{key:'issues',label:'Review',render:r=>r.issues?.length?<small className="warn">{r.issues.join('; ')}</small>:'—'}]}/></>}
  {['ulbs','employees'].includes(snap.kind)&&<DataTable rows={snap.records} cols={Object.keys(snap.records[0]||{}).map(k=>({key:k,label:k}))}/>}
 </Section>
}

function workerColumns(app:string,reload:()=>void){
 return [{key:'worker_type',label:'Worker type'},{key:'engagement',label:'Hiring type',render:r=>r.worker_type==='FE'?'—':<HiringType row={r} app={app} reload={reload}/>}];
}

function HiringType({row,app,reload}:any){
 const [busy,B]=useState(false),[error,E]=useState('');
 return <><select aria-label={'Hiring type for '+(row.name||row.emp_name)} value={row.engagement} disabled={busy} onChange={async e=>{
  const engagement=e.target.value;B(true);E('');
  try{await api('scanify/engagement',{app_id:app,employee_key:row.employee_key,engagement});await reload()}catch(x:any){E(x.message)}finally{B(false)}
 }}><option>Contractor</option><option>Other than contractor</option></select><ErrorText e={error}/></>;
}

function Identities({s}:any){
 const [app,A]=useState('');const [employees,,loadE]=useLoad<any[]>(app?'scanify/employees?app_id='+app:null,[app]);const [ids,,loadI]=useLoad<any[]>(app?'scanify/identities?app_id='+app:null,[app]);
 const [form,F]=useState<any>(null),[err,E]=useState('');
 const people=(s.people||[]).filter(p=>![...FIN,'Auditor'].includes(p.role));
 return <div className="wb-grid"><Section title="Scanify employees" sub="Names ending in FE are FE workers. All others are regular workers.">
  <UlbPicker value={app} onChange={v=>A(v)}/>
  {app&&<DataTable rows={employees||[]} cols={[{key:'qr_emp_id',label:'ID',num:true},{key:'name',label:'Name in Scanify',render:r=><>{r.name}{r.duplicate_name&&<small className="warn block">same name as another ID</small>}</>},...workerColumns(app,loadE),{key:'last_seen',label:'Last seen',render:r=>stamp(r.last_seen)},{key:'missing_since',label:'Status',render:r=>r.missing_since?<Pill v="No longer listed"/>:<Pill v="Current"/>},{key:'act',label:'',render:r=><button className="soft small" onClick={()=>F({qr_emp_id:r.qr_emp_id,scanify_name:r.name,relation:'Works under this ID',effective_from:'',actual_name:'',person:'',note:''})}>Set who really works</button>}]}/>}
 </Section>
 {form&&<Section title={`Who works as ${form.scanify_name}?`} sub="Scanify itself does not change. Accounts confirms this separately.">
  <div className="fields four"><L label="Relation"><select value={form.relation} onChange={e=>F({...form,relation:e.target.value})}>{['Self','Works under this ID','Shared team'].map(x=><option key={x}>{x}</option>)}</select></L>
  <L label="Team member"><select value={form.person} onChange={e=>F({...form,person:e.target.value})}><option value="">Not in team list</option>{people.map(p=><option key={p.id} value={p.id}>{p.name} · {p.role}</option>)}</select></L>
  <L label="Actual working person / payee"><input value={form.actual_name} onChange={e=>F({...form,actual_name:e.target.value})}/></L>
  <L label="From"><input type="date" value={form.effective_from} onChange={e=>F({...form,effective_from:e.target.value})}/></L>
  <L label="Confirmed by (supervisor / coordinator) and reference" wide><input value={form.note} onChange={e=>F({...form,note:e.target.value})}/></L></div>
  <div className="row gap"><Busy label="Save" run={async()=>{await api('scanify/identities',{...form,app_id:app,person:form.person?Number(form.person):null});F(null);loadI()}}/><button className="soft" onClick={()=>F(null)}>Cancel</button></div></Section>}
 {app&&<Section title="Who works under each ID" sub="More than one person on the same date is a shared team.">
  <DataTable rows={ids||[]} cols={[{key:'qr_emp_id',label:'Scanify ID',num:true},{key:'scanify_name',label:'Scanify name'},{key:'relation',label:'Relation'},{key:'actual_name',label:'Actual staff'},{key:'effective_from',label:'From',date:true},{key:'effective_to',label:'To',date:true},{key:'status',label:'Status',render:r=><Pill v={r.status}/>},{key:'note',label:'Source'},{key:'confirmed_name',label:'Confirmed by'},
   {key:'act',label:'',render:r=>r.status==='Proposed'?<span className="row gap"><Busy cls="soft small" label="Confirm" run={async()=>{const note=prompt('Confirmation reference (call, message or document):');if(note){await api('scanify/identities/'+r.id,{decision:'Confirm',note});loadI()}}}/><Busy cls="soft small" label="Reject" run={async()=>{const note=prompt('Reason for rejecting:');if(note){await api('scanify/identities/'+r.id,{decision:'Reject',note});loadI()}}}/></span>:null}]}/>
 </Section>}<ErrorText e={err}/></div>
}

export function Integrations({user}:any){
 const [st,err,load]=useLoad<any>('integrations/scanify');const [cfg,C]=useState<any>(null),[token,T]=useState(''),[msg,M]=useState('');
 const [ulbQ,UQ]=useState('');const [ulbs,,loadU]=useLoad<any[]>('scanify/ulbs?search='+encodeURIComponent(ulbQ),[]);
 useEffect(()=>{if(st&&!cfg)C(st.settings)},[st]);
 useEffect(()=>{if(st?.running_jobs){const t=setTimeout(load,2000);return()=>clearTimeout(t)}},[st]);
 const sign=user?.role==='Signatory';
 if(err)return <ErrorText e={err}/>;if(!st||!cfg)return <p className="muted">Loading…</p>;
 return <div className="wb-grid">
 <Section title="Scanify connection" sub="FieldLedger only reads from Scanify. It never changes anything there." actions={<><Pill v={st.state}/><Reload load={load}/></>}>
  <div className="kv"><span>Access key</span><b>{st.token_configured?'Saved (hidden)':'Not saved yet'}</b>
  <span>Last test</span><b>{st.last_test?`${stamp(st.last_test.tested)} · ${st.last_test.ok?'passed':'failed'} · ${st.last_test.message}`:'Never tested'}</b>
  <span>ULB list updated</span><b>{stamp(st.last_ulb_sync)}</b><span>Saved counts</span><b>{st.cached_snapshots}</b></div>
  {sign&&<div className="row gap mt"><input type="password" autoComplete="off" placeholder={st.token_configured?'Paste a new access key':'Paste the access key'} value={token} onChange={e=>T(e.target.value)} aria-label="Access key"/><Busy label="Save key" disabled={!token} run={async()=>{await api('integrations/scanify/token',{token});T('');M('Access key saved.');load()}}/>{st.token_configured&&st.token_source!=='Environment variable SCANIFY_TOKEN'&&<Busy cls="soft" label="Remove key" run={async()=>{await api('integrations/scanify/token',{token:''});load()}}/>}</div>}
  <div className="row gap mt"><Busy cls="soft" label="Test connection" disabled={!st.token_configured} run={async()=>{const r=await api('integrations/scanify/test',{});M(r.message);load()}}/>{!user?.duties?.only_approves&&<><Busy cls="soft" label="Update ULB list" disabled={!st.token_configured} run={async()=>{await api('scanify/jobs',{kind:'ulbs'});load()}}/><Busy cls="soft" label="Update worker list" disabled={!st.token_configured} run={async()=>{await api('scanify/jobs',{kind:'employees'});load()}}/></>}</div>
  {msg&&<Note>{msg}</Note>}
 </Section>
 <details className="panel fold"><summary>Technical settings <small className="muted">for the person who set up Scanify</small></summary><div className="wb-body">
  <div className="fields four">{Object.keys(cfg).map(k=><L key={k} label={k.replace(/_/g,' ')} wide={k.endsWith('url')||k.endsWith('path')}><input value={cfg[k]} disabled={!sign||st.locked_settings.includes(k)} onChange={e=>C({...cfg,[k]:e.target.value})} placeholder={k==='house_url'?'Full House Scanify URL':''}/></L>)}</div>
  {sign&&<Busy label="Save settings" run={async()=>{const out:any={};Object.keys(cfg).forEach(k=>{if(!st.locked_settings.includes(k))out[k]=cfg[k]});await api('integrations/scanify/settings',out);M('Settings saved. Run a connection test to confirm them.');load()}}/>}
  <Note kind="warn">Not yet confirmed by the provider: {st.pending.join('; ')}. These are not guessed.</Note>
 </div></details>
 <Section title="ULB list" sub="Tick the ULBs you work in, and type the name you use for each." actions={<input placeholder="Search…" value={ulbQ} onChange={e=>UQ(e.target.value)}/>}>
  <DataTable search={false} rows={ulbs||[]} cols={[{key:'app_id',label:'Code'},{key:'name',label:'Name in Scanify'},{key:'local_ulb',label:'Name you use',render:r=><input className="inline" defaultValue={r.local_ulb} onBlur={async e=>{if(e.target.value!==r.local_ulb){await api('scanify/ulbs/'+r.app_id,{local_ulb:e.target.value});loadU()}}}/>},{key:'relevant',label:'We work here',render:r=><input type="checkbox" checked={!!r.relevant} onChange={async e=>{await api('scanify/ulbs/'+r.app_id,{relevant:e.target.checked});loadU()}}/>},{key:'employees',label:'Workers',num:true},{key:'last_seen',label:'Last seen',render:r=>stamp(r.last_seen)},{key:'missing_since',label:'Status',render:r=>r.missing_since?<Pill v="No longer listed"/>:<Pill v="Current"/>}]}/>
 </Section>
 <details className="panel fold"><summary>History</summary><div className="wb-body"><DataTable empty="Nothing fetched yet." rows={st.jobs} cols={[{key:'id',label:'#',num:true},{key:'kind',label:'Type',render:r=>kinds[r.kind]},{key:'app_id',label:'ULB code'},{key:'status',label:'Status',render:r=><Pill v={r.status}/>},{key:'message',label:'Result'},{key:'error',label:'Errors',render:r=>r.error?<small className="warn pre">{r.error.slice(0,400)}</small>:'—'},{key:'created',label:'Requested',render:r=>stamp(r.created)},{key:'requested_name',label:'By'},
  {key:'act',label:'',render:r=>!user?.duties?.only_approves&&['Failed','Partially failed'].includes(r.status)?<Busy cls="soft small" label="Retry" run={async()=>{await api('scanify/jobs/'+r.id+'/retry',{});load()}}/>:null}]}/></div></details>
 </div>
}
