'use client';
import {useCallback,useEffect,useRef,useState} from 'react';
import samples from '../../../fixtures/manifest.json';
import taxonomy from '../../../contracts/context.json';
import {read,writer,Issue,type Project,type Draft,type Context} from './client';

type Room=keyof typeof samples.rooms;
type Row={id:string,title:string,rev:number};
type Event={rev:number,action:string,snapshot:Project};
const useNames:Record<string,Record<string,string>>=taxonomy;
const rooms=samples.rooms;
const gallery=(Object.keys(rooms) as Room[]).filter(k=>k!=='orientation');
const human=(t:string)=>t.charAt(0).toUpperCase()+t.slice(1);
function Photo({p,actor,idea=false}:{p:Project,actor:string,idea?:boolean}){
 const [url,setUrl]=useState(''),[err,error]=useState('');
 const aid=p.asset?.id;
 useEffect(()=>{let active=true,created='';setUrl('');error('');
  if(aid)read('/v1/projects/'+p.id+'/assets/'+aid+'?kind='+(idea?'simulation':'normalized'),actor)
   .then(r=>r.blob()).then(b=>{if(active){created=URL.createObjectURL(b);setUrl(created)}}).catch(e=>{if(active)error(e.message)});
  return ()=>{active=false;if(created)URL.revokeObjectURL(created)};
 },[p.id,aid,actor,idea]);
 return url?<img className="photo" src={url} alt={idea?'Simulated olive cushion appearance in the illustrative living room':'Original authorized room sample'}/>:<p role="status">{err||'Opening the local image…'}</p>;
}

export default function Studio(){
 const [divider,setDivider]=useState(50);
 const [view,show]=useState('home'),[actor,as]=useState('studio-a'),[pid,id]=useState('');
 const [p,project]=useState<Project|null>(null),[rows,projects]=useState<Row[]>([]),[events,history]=useState<Event[]>([]);
 const [listReady,loaded]=useState(false);
 const [status,say]=useState(''),[error,fail]=useState(''),[stale,conflict]=useState(false),[busy,waiting]=useState(false);
 const [property,prop]=useState(''),[uses,setUses]=useState<string[]>([]),[propDetail,pd]=useState(''),[useDetail,ud]=useState('');
 const [draft,edit]=useState<Draft>({}),[editingContext,editContext]=useState(false),[idea,compare]=useState(false),[deleting,askDelete]=useState(false);
 const retry=useRef<null|(()=>Promise<void>)>(null),lock=useRef(false);
 const url=(v:string,who=actor,room='')=>'/?view='+v+'&actor='+who+(room?'&project='+room:'');
 const apply=useCallback((s:Project,keepDraft=false,keepContext=false)=>{
  project(s);
  if(!keepDraft)edit(s.draft);
  if(!keepContext){prop(s.context?.property||'');setUses(s.context?.use||[]);pd(s.context?.property_detail||'');ud(s.context?.use_detail||'')}
 },[]);
 useEffect(()=>{const q=new URLSearchParams(location.search);as(q.get('actor')==='studio-b'?'studio-b':'studio-a');id(q.get('project')||'');show(q.get('view')||'home')},[]);
 const list=useCallback(async()=>{let cursor:string|null=null;const all:Row[]=[];do{
  const page=await (await read('/v1/projects'+(cursor?'?cursor='+cursor:''),actor)).json();all.push(...page.projects);cursor=page.next_cursor;
 }while(cursor);projects(all);loaded(true)},[actor]);
 async function loadHistory(s:Project){let after=0;const all:Event[]=[];do{const page=await(await read('/v1/projects/'+s.id+'/history?cursor='+after,actor)).json();all.push(...page.history);after=page.next_cursor}while(after);history(all.reverse())}
 useEffect(()=>{if(view==='projects')list().catch(e=>fail(e.message));
 if(view==='workspace'&&pid)read('/v1/projects/'+pid,actor).then(r=>r.json()).then(apply).catch(e=>fail(e.message));
 },[actor,view,pid,list,apply]);
 async function run(action:()=>Promise<void>){
  if(lock.current)return; lock.current=true;waiting(true);fail('');conflict(false);say('Saving locally…');
  try{await action();retry.current=null;say('Saved locally')}
  catch(e){say('');const issue=e as Issue;fail(issue.message||'The local service could not be reached.');conflict(issue.status===409);retry.current=(!issue.status||issue.status>=500)?action:null}
  finally{lock.current=false;waiting(false)}
 }
 function change(endpoint:string,body:unknown,done?:()=>void,method='POST'){
  if(!p)return;const send=writer(actor),s=p;
  void run(async()=>{const r=await send('/v1/projects/'+s.id+endpoint,body,s.rev,method);if(method!=='DELETE'){apply(r.project,endpoint!=='/drafts',endpoint!=='/context');history([])}done?.()});
 }
 function attach(room:Room,file?:File){
  const f=rooms[room],send=writer(actor),existing=p;
  void run(async()=>{
   const bytes=file||await(await fetch('/samples/'+f.file)).blob();
   const sha=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await bytes.arrayBuffer())),i=>i.toString(16).padStart(2,'0')).join('');
   if(sha!==f.sha256)throw new Issue(422,'Choose one of the bundled room files.');
   const start=existing||(await send('/v1/projects',{title:f.title})).project;
   const path='/v1/projects/'+start.id+'/uploads',mime=f.file.endsWith('.jpg')?'image/jpeg':'image/png';
   const intent=await send(path,{fixture_id:room,mime,byte_length:bytes.size,digest:sha,purpose:'local-design-draft'},start.rev);
   const upload=path+'/'+intent.upload_id;
   const sent=await send(upload+'/bytes',bytes,intent.project.rev,'PUT',mime);
   const end=await send(upload+'/finalize',{expected_digest:sha},sent.project.rev);
   location.assign(url('workspace',actor,end.project.id));
  });
 }
 async function localFile(file?:File){
  if(!file)return;
  if(file.size>15000000){fail('Choose a bundled sample smaller than 15 MB.');return}
  const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await file.arrayBuffer())),i=>i.toString(16).padStart(2,'0')).join('');
  const key=(Object.keys(rooms) as Room[]).find(k=>rooms[k].sha256===hash);
  if(!key){fail('The file does not match a bundled sample. Your project is unchanged.');return}
  attach(key,file);
 }
 function blank(){const send=writer(actor);void run(async()=>{const r=await send('/v1/projects',{title:'Untitled room'});location.assign(url('workspace',actor,r.project.id))})}
 const thumbnail=(k:Room)=><img src={'/samples/'+rooms[k].file} alt="" loading="lazy"/>;
 const chooser=<><div className="tiles">{gallery.map(k=><button className="tile" disabled={busy} key={k} onClick={()=>attach(k)}>{thumbnail(k)}<span><strong>{rooms[k].title}</strong><small>{rooms[k].description}</small></span></button>)}</div>
 <details><summary>Use a bundled file from this device</summary><p>Choose an original sample from the source package’s <code>apps/web/public/samples</code> directory.</p><input aria-label="Authorized sample file" type="file" accept="image/png,image/jpeg" disabled={busy} onChange={e=>void localFile(e.target.files?.[0])}/></details></>;
 const isLiving=p?.context?.property==='home'&&p.context.use.includes('living-room');
 return <><a className="skip" href="#main">Skip to content</a><header><a className="brand" href={url('home')}><img src="/icon.svg" alt=""/>Atelier Room AI</a><nav><a href={url('new')}>Design with AI</a><a href={url('projects')}>Projects</a></nav></header>
 <main id="main"><div role="status" aria-live="polite">{status}</div>{error&&<section className="notice" role="alert">{error} {retry.current&&<button disabled={busy} onClick={()=>retry.current&&run(retry.current)}>Retry same request</button>} {stale&&<button onClick={()=>location.reload()}>Reopen saved revision and discard unsaved changes</button>} {!p&&<a href={url('projects')}>Open projects</a>}</section>}
 {view==='home'&&<><section className="hero"><div><p className="eyebrow">A space that feels like you</p><h1>Redesign your space.<br/><em>Keep what matters.</em></h1><p>Explore a fresh look for a room you love. Start with an illustrative space and keep your design decisions together.</p><div className="actions"><a className="primary" href={url('new')}>Design with AI →</a><a className="button" href={url('projects')}>My projects</a></div></div><figure><img src="/samples/hero.jpg" alt="Warm neutral living room with arched windows and cream seating"/><figcaption>Design inspiration · concept artwork</figcaption></figure></section>
 <section><h2>Start with a sample space.</h2><div className="tiles">{(['photo-study','bedroom','living'] as Room[]).map(k=><button className="tile" key={k} disabled={busy} onClick={()=>attach(k)}>{thumbnail(k)}<span><strong>{rooms[k].title}</strong></span></button>)}</div></section>
 <section className="example"><div><h2>See the difference.</h2><p>Compare the original illustration with an authored cushion colour study.</p><label>Original / simulated idea<input type="range" min="0" max="100" value={divider} onChange={e=>setDivider(Number(e.target.value))}/></label></div>
 <figure><img src="/samples/cushion-simulation.png" alt="Simulated olive cushion idea"/><img className="overlay" style={{clipPath:'inset(0 '+(100-divider)+'% 0 0)'}} src="/samples/photo-study.png" alt="Original sample comparison"/><i style={{left:divider+'%'}}/></figure></section></>}
 {view==='projects'&&<><div className="bar"><div><p className="eyebrow">Your workspace</p><h1>Projects</h1></div><a className="primary" href={url('new')}>New design</a></div>
 <p>Each room keeps its own original, context and design notes on this device.</p>{!listReady?<p role="status">Opening projects…</p>:!rows.length?<section className="panel"><h2>No projects yet</h2><a href={url('new')}>Choose a room</a></section>:<div className="projects">{rows.map(r=><a className="project" href={url('workspace',actor,r.id)} key={r.id}><strong>{r.title}</strong><small>Revision {r.rev} · Open project →</small></a>)}</div>}
 <details><summary>Local development identity</summary><p>Current studio {actor.slice(-1).toUpperCase()}. Both identities are local test fixtures.</p><a href={url('projects',actor==='studio-a'?'studio-b':'studio-a')}>Switch studio</a></details></>}
 {view==='new'&&<><p className="eyebrow">New design</p><h1>Choose a room photo</h1><p>Start with an illustrative or schematic room from the local sample collection.</p>{chooser}<button disabled={busy} onClick={blank}>Start a draft without a photo</button></>}
 {view==='workspace'&&p&&<><div className="bar"><div><p className="eyebrow">Design workspace</p><h1>{p.title}</h1><p>{p.context?human(p.context.property)+' · '+p.context.use.map(v=>useNames[p.context!.property][v]).join(' + '):'Context awaiting confirmation'} · Saved revision {p.rev}</p></div><a href={url('projects')}>My projects</a></div>
 <div className="studio"><section>{p.asset?<figure className="canvas"><Photo p={p} actor={actor} idea={!!(idea&&isLiving)}/><figcaption>{idea&&isLiving?'Simulated idea · authored cushion colour':'Original · authorized room sample'} · {p.asset.grid.join(' × ')}</figcaption></figure>:<details open><summary>Add a room sample</summary>{chooser}</details>}
 {p.asset?.has_simulation&&isLiving&&<div className="panel"><h2>Compare a sample idea</h2><p>An authored olive cushion variation. Your original stays in place.</p><div className="actions"><button aria-pressed={!idea} onClick={()=>compare(false)}>Original</button><button aria-pressed={idea} onClick={()=>compare(true)}>Simulated idea</button><button disabled={busy} onClick={()=>change('/shortlist',{simulation_ref:p.asset!.simulation_ref,saved:!p.shortlist})}>{p.shortlist?'Remove saved idea':'Save idea'}</button></div></div>}
 <details onToggle={e=>{if(e.currentTarget.open)loadHistory(p).catch(err=>fail(err.message))}}><summary>Revision history</summary>{events.map(e=><div className="row" key={e.rev}><strong>Revision {e.rev}</strong> · {human(e.action.split('/')[0])}<small>{e.snapshot.draft.note||''}</small></div>)}</details></section>
 <aside><div className="panel"><h2>Room context</h2>{p.context&&!editingContext?<><p>{human(p.context.property)} · {p.context.use.map(v=>useNames[p.context!.property][v]).join(' + ')}</p><button onClick={()=>editContext(true)}>Edit context</button></>:<form onSubmit={e=>{e.preventDefault();change('/context',{property,use:uses,property_detail:property==='other'?propDetail:null,use_detail:uses.includes('other')?useDetail:null},()=>editContext(false))}}>
 <label>Property<select required value={property} onChange={e=>{prop(e.target.value);setUses([])}}><option value="">Choose property</option>{Object.keys(taxonomy).map(v=><option value={v} key={v}>{human(v)}</option>)}</select></label>
 {property==='other'&&<label>Describe property<input required value={propDetail} onChange={e=>pd(e.target.value)}/></label>}
 <fieldset><legend>Intended use</legend>{property?Object.entries(useNames[property]).map(([v,label])=><label className="check" key={v}><input type="checkbox" checked={uses.includes(v)} onChange={e=>setUses(e.target.checked?(v==='empty-or-undecided'?[v]:[...uses.filter(u=>u!=='empty-or-undecided'),v]):uses.filter(u=>u!==v))}/>{label}</label>):<small>Choose the property first.</small>}</fieldset>
 {uses.includes('other')&&<label>Describe intended use<input required value={useDetail} onChange={e=>ud(e.target.value)}/></label>}
 <button className="primary" disabled={busy||!uses.length}>Confirm context</button></form>}</div>
 <details open={!p.context||undefined}><summary>Design direction</summary><form onSubmit={e=>{e.preventDefault();change('/drafts',{...draft,source_grid_id:p.asset?.id||null})}}>
 <label>Your design note<textarea maxLength={1000} value={draft.note||''} onChange={e=>edit({...draft,note:e.target.value})}/></label>
 <label>Appearance preferences<select value={draft.preference||'skip'} onChange={e=>edit({...draft,preference:e.target.value as Draft['preference']})}><option value="skip">Skip for now</option><option value="defer">Decide later</option><option value="custom">Add a direction</option></select></label>
 {draft.preference==='custom'&&(['style','colour','finish'] as const).map(k=><label key={k}>{human(k)}<input maxLength={160} value={draft[k]||''} onChange={e=>edit({...draft,[k]:e.target.value||null})}/></label>)}
 <button disabled={busy}>Save draft</button></form></details>
 <details><summary>Planning advice</summary><p>Start by naming one detail to keep and one thing you’d like to change. You can leave appearance choices open.</p>{p.context&&p.context.property!=='home'&&<p>This space supports discussion and draft notes.</p>}</details>
 <details><summary>Project settings</summary>{deleting?<><p>Delete this project and its private local image files?</p><button disabled={busy} onClick={()=>change('',{},()=>location.assign(url('projects')),'DELETE')}>Confirm deletion</button><button onClick={()=>askDelete(false)}>Cancel</button></>:<button onClick={()=>askDelete(true)}>Delete project</button>}</details>
 </aside></div></>}
 </main><footer>Atelier Room AI · Local design studio · Illustrative samples</footer></>;
}
