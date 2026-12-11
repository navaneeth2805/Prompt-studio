'use strict';
const main=document.querySelector('main');
let session={user:null,csrf:''}, state=null, shownPrompt=null, requestNo=0, messageTimer;
const elem=(id)=>document.getElementById(id);
const safe=(s)=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt=(n)=>Number(n||0).toLocaleString();
const route=(name,args={})=>'#'+name+(Object.keys(args).length?'?'+new URLSearchParams(args):'');
const jump=(name,args={})=>{const h=route(name,args);if(location.hash===h)render();else location.hash=h;};
const link=(name,label,args={},cls='')=>`<a class="${cls}" href="${safe(route(name,args))}">${safe(label)}</a>`;
const dest=()=>{const [page,query]=location.hash.slice(1).split('?');return [page||'home',Object.fromEntries(new URLSearchParams(query))]};
const toast=(msg)=>{elem('toast').textContent=msg;clearTimeout(messageTimer);messageTimer=setTimeout(()=>elem('toast').textContent='',5000)};
async function api(path,data){
 const options=data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json','X-CSRF':session.csrf},body:JSON.stringify(data)};
 const response=await fetch('/api/'+path,{...options,cache:'no-store'});let result;
 try{result=await response.json()}catch{throw Error('The local server returned an unreadable response.')}
 if(!response.ok)throw Error(result.error||'Request failed.');return result;
}
function params(data){return new URLSearchParams(data).toString()}
const title=(heading,subtitle='')=>`<div class="title"><h1>${safe(heading)}</h1>${subtitle?`<p>${safe(subtitle)}</p>`:''}</div>`;
const empty=(msg)=>`<p class="empty">${safe(msg)}</p>`;
const button=(action,label,args='')=>`<button type="button" class="subdued" data-action="${action}" ${args}>${safe(label)}</button>`;
const tabs=[['projects','Projects'],['studio','Prompt Studio'],['agents','Agent Hub'],['startups','Startup Studio'],['academy','Academy'],['community','Community'],['pricing','Plans']];
function workspaceTabs(page){return `<nav class="tabs" aria-label="Workspace sections">${[...tabs,...(session.user?.admin?[['admin','Administration']]:[])].map(([p,label])=>link(p,label,{},'tab '+(p===page?'active':''))).join('')}</nav>`}
function identity(){
 const accountLink=elem('account');
 accountLink.textContent=session.user?.name??'Sign in';
 accountLink.href=session.user?'#account':'#signin';
 elem('signup').hidden=Boolean(session.user);
}
function searchBox(q='',cat=''){return `<form data-form="search" class="search"><span aria-hidden="true">⌕</span><input name="q" aria-label="Search prompts" type="search" maxlength="200" value="${safe(q)}" placeholder="Search projects, technologies, or prompt IDs"><input type="hidden" name="category" value="${safe(cat)}"><button>Search</button></form>`}
function card(record){return `<a class="card" href="${safe(route('prompt',{id:record.id}))}"><span class="chip">${safe(record.category||'Unclassified')}</span><h3>${safe(record.title)}</h3><div class="bottom"><span class="number">${safe(record.id)}</span><span class="arrow" aria-hidden="true">↗</span></div></a>`}
function globe(){
 const canvas=elem('globe');if(!canvas)return;
 const ctx=canvas.getContext('2d');if(!ctx)return;
 const cx=260,cy=260,r=185;
 const project=(lat,lon)=>{const x=Math.cos(lat)*Math.cos(lon),y=Math.sin(lat),z=Math.cos(lat)*Math.sin(lon);const t=-.38;return [cx+r*(x*Math.cos(t)-y*Math.sin(t)),cy+r*(x*Math.sin(t)+y*Math.cos(t)),z]};
 const glow=ctx.createRadialGradient(cx,cy,10,cx,cy,240);glow.addColorStop(0,'#9274ff22');glow.addColorStop(1,'#9274ff00');ctx.fillStyle=glow;ctx.fillRect(0,0,520,520);
 function trace(points){ctx.beginPath();let was=false;for(const [x,y,z] of points){if(z<0){was=false;continue}if(was)ctx.lineTo(x,y);else ctx.moveTo(x,y);was=true}ctx.stroke()}
 ctx.strokeStyle='#c4b8ff53';ctx.lineWidth=.9;
 for(let i=-7;i<8;i++)trace(Array.from({length:145},(_,j)=>project(i*Math.PI/16,j*Math.PI/72)));
 for(let i=0;i<32;i++)trace(Array.from({length:97},(_,j)=>project(-Math.PI/2+j*Math.PI/96,i*Math.PI/16+.24)));
 ctx.beginPath();ctx.arc(cx,cy,r,0,Math.PI*2);ctx.strokeStyle='#dfd2ff9c';ctx.stroke();
 ctx.beginPath();ctx.ellipse(cx,cy,243,75,-.49,0,2*Math.PI);ctx.strokeStyle='#a5dad6aa';ctx.stroke();
 for(let i=0;i<26;i++){const [x,y,z]=project(Math.sin(i*31.7)*1.25,(i*.78+.24)%(Math.PI*2));if(z<=0)continue;ctx.fillStyle=i%3?'#c5b6f3':'#99f2dd';ctx.beginPath();ctx.arc(x,y,i%3?2:3.5,0,2*Math.PI);ctx.fill()}
}
async function home(){
 const [stats,rec]=await Promise.all([api('stats'),api('featured')]);const cats=stats.categories||[];
 return `<section class="hero"><div class="atlasArt" aria-hidden="true"><canvas id="globe" width="520" height="520"></canvas></div><div class="heroContent"><div class="eyebrow">Venture & engineering library</div><h1>Build what others<br><em>haven’t imagined yet.</em></h1><p>Explore ${fmt(stats.total)} project prompts. Find a brief, shape it in your studio, and turn it into a working project.</p>${searchBox()}<div class="actions spaced">${link('ventures','Explore startup ideas ↗',{},'heroLink')}</div></div></section>
 <section class="section"><div class="row"><h2>Explore the library</h2>${link('library','View all prompts →')}</div><div class="grid">${rec.items.slice(0,3).map(card).join('')}</div>${rec.items.length?'':empty('The catalog has no imported prompts yet.')}</section>
 <section class="section"><div class="row"><h2>Browse by field</h2>${link('categories',fmt(cats.length)+' fields →')}</div><div class="grid">${cats.slice(0,6).map(catCard).join('')}</div></section>
 <section class="section"><div class="row"><h2>Build with your workspace</h2></div><div class="grid">${[['studio','Prompt Studio','Customize a source brief and keep each revision.'],['agents','Agent Hub','Add a local build, validation, or launch plan to a project.'],['startups','Startup Studio','Capture a customer problem, revenue model, and first experiment.']].map(([p,h,desc])=>`<a class="card" href="#${p}"><h3>${h} ↗</h3><p>${desc}</p></a>`).join('')}</div></section>`;
}
const catCard=c=>`<a class="card" href="${safe(route('library',{category:c.name}))}"><h3>${safe(c.name)}</h3><div class="bottom"><small>${fmt(c.count)} prompts</small><span class="arrow">→</span></div></a>`;
async function categories(){const s=await api('stats');return title('Fields of practice',`Explore ${fmt(s.categories.length)} fields from the original source collections.`)+`<div class="grid">${s.categories.map(catCard).join('')}</div>`}
async function library(args){
 const q=args.q||'',category=args.category||'',page=Math.max(1,parseInt(args.page)||1);const [s,r]=await Promise.all([api('stats'),api('search?'+params({q,category,page}))]);
 const size=r.page_size||r.pageSize||r.limit||24;
 return title('Prompt library')+searchBox(q,category)+`<div class="filters"><label>Field<select id="category"><option value="">All fields</option>${s.categories.map(c=>`<option value="${safe(c.name)}" ${category===c.name?'selected':''}>${safe(c.name)} (${fmt(c.count)})</option>`).join('')}</select></label>${q||category?link('library','Clear filters',{},'link'):''}</div><div class="countline">${fmt(r.total)} results · Page ${page}</div><div class="grid">${r.items.map(card).join('')}</div>${r.items.length?'':empty('No prompts matched. Try a different term or field.')}<div class="pager">${page>1?link('library','← Previous',{q,category,page:page-1},'button subdued'):'<span></span>'}${(r.has_more??(page*size<r.total))?link('library','Next →',{q,category,page:page+1},'button subdued'):''}</div>`;
}
async function promptView(args){
 const [p,related]=await Promise.all([api('prompt?'+params({id:args.id||''})),api('related?'+params({id:args.id||''}))]);shownPrompt=p;
 const source=p.source||p.source_file||p.filename;const meta=['format','mastery','concept','context','type','volume','source_id'].filter(k=>typeof p[k]==='string'&&p[k]);
 return `<div class="row">${link('library','← Library')} ${link('library',p.category||'Unclassified',{category:p.category||''},'chip')}</div><div class="eyebrow">${safe(p.id)}</div>${title(p.title)}<div class="actions">${button('draft','Open in Prompt Studio')}${button('project','Start project')}${button('copy','Copy prompt')}${button('download','Download TXT')}${button('json','Export JSON')}${button('print','Print / PDF')}</div>${source?`<p class="spaced">Source · ${safe(typeof source==='object'?JSON.stringify(source):source)}</p>`:''}${meta.length?`<div class="filters">${meta.map(k=>`<span class="chip">${safe(k)} · ${safe(p[k])}</span>`).join('')}</div>`:''}<article class="box spaced"><h2>Original prompt</h2><div class="content">${safe(p.body)}</div></article>${related.items.length?`<section class="section"><div class="row"><h2>Related projects</h2></div><div class="grid">${related.items.slice(0,6).map(card).join('')}</div></section>`:''} `;
}
function field(name,label,value='',type='text',required=true){
 const attrs=`name="${name}" ${required?'required':''}`;
 return `<label>${safe(label)}${type==='area'?`<textarea ${attrs}>${safe(value)}</textarea>`:`<input type="${type}" ${attrs} value="${safe(value)}">`}</label>`;
}
function account(args){
 const passwordField=(name,label,isNew)=>`<label>${label}<input name="${name}" type="password" autocomplete="${isNew?'new-password':'current-password'}" ${isNew?'minlength="12"':''} maxlength="256" required></label>`;
 const confirmation=passwordField('confirm','Confirm password',true);
 const controls='<label class="visibility"><input type="checkbox" data-password-toggle> Show passwords</label><p class="error" role="alert" data-auth-error></p>';
 if(session.user)return title('Your account')+`<div class="box limited stack"><h3>${safe(session.user.name)}</h3><p>${session.user.admin?'Administrator':'Member'} · Local account</p><div class="actions">${link('projects','Open workspace',{},'button')}${button('logout','Sign out')}</div><details><summary>Change password</summary><form class="stack spaced" data-form="password">${passwordField('current','Current password',false)}${passwordField('password','New password',true)}${confirmation}${controls}<button>Update password</button></form></details></div>`;
 const register=args.mode==='register',next=args.next||'projects';
 const label=register?'Sign up':'Sign in';
 return `<section class="box limited center">${title(label,register?'Create a local account to save prompts and build projects.':'Open your saved prompts, projects, and learning progress.')}
 <form class="stack" data-form="${register?'register':'login'}"><input type="hidden" name="next" value="${safe(next)}">
 <label>Username<input name="name" autocomplete="username" autocapitalize="none" spellcheck="false" ${register?'minlength="3" maxlength="40"':''} required></label>
 ${register?'<small>Use 3–40 letters, numbers, spaces, periods, underscores, or hyphens.</small>':''}
 ${passwordField('password','Password',register)}${register?'<small>Use at least 12 characters.</small>'+confirmation:''}${controls}<button>${label}</button></form>
 <p class="spaced">${register?'Already have an account?':'New to Prompt Atlas?'} ${link(register?'signin':'signup',register?'Sign in':'Sign up',{next},'link')}</p>
 ${register?'':'<details class="spaced"><summary>Forgot your password?</summary><p>Ask the person who runs this local installation to reset your password. From the Prompt Atlas folder, they can run <code>python server.py --reset-password "Your username"</code>.</p></details>'}</section>`;
}
const form=(name,fields,label,hidden={})=>`<form class="stack" data-form="${name}">${Object.entries(hidden).map(([k,v])=>`<input type="hidden" name="${k}" value="${safe(v)}">`).join('')}${fields}<button>${safe(label)}</button></form>`;
const idAttr=id=>`data-id="${safe(id)}"`;
function projects(){
 const cards=state.projects.map(p=>`<article class="box stack"><div><h3>${safe(p.title)}</h3>${p.prompt_id?link('prompt','Source '+p.prompt_id,{id:p.prompt_id},'link'):''}</div>
 ${p.tasks.length?`<div>${p.tasks.map(t=>`<div class="task actions">${button('toggle',t.done?'Reopen':'Finish',idAttr(t.id))}<span class="${t.done?'done':''}">${safe(t.title)}</span></div>`).join('')}</div>`:empty('Add the first task or choose a plan in Agent Hub.')}
 ${form('task',field('title','New task'),'Add task',{project_id:p.id})}</article>`).join('');
 return title('Project workspace','Manage your projects and track implementation tasks.')+`<div class="columns"><aside class="box"><h3>New project</h3>${form('project',field('title','Project name'),'Create project')}</aside><section class="stack">${cards||empty('Your projects will appear here.')}</section></div>`;
}
async function studio(args){
 let detail=null;if(args.id)detail=await api('work/draft?'+params({id:args.id}));
 const d=detail?.draft;
 const cards=state.drafts.map(i=>`<a class="card" href="${safe(route('studio',{id:i.id}))}"><span class="number">Revision ${safe(i.version)}</span><h3>${safe(i.title)}</h3></a>`).join('');
 return title('Prompt Studio','Edit a private copy of a catalog prompt. Each save creates a revision.')+`<div class="columns"><aside class="stack">${link('library','Choose a source prompt →',{},'button subdued')}${cards||empty('No drafts yet.')}</aside><section>${d?`<div class="box stack"><div class="row"><h2>Edit draft</h2>${link('prompt','View source',{id:d.prompt_id})}</div>${form('save',field('title','Draft title',d.title)+`<label>Prompt body<textarea class="editor" required name="body">${safe(detail.versions[0]?.body)}</textarea></label>`,'Save revision',{id:d.id,version:d.version})}<details><summary>Revision history (${detail.versions.length})</summary>${detail.versions.map(v=>`<details class="spaced"><summary>Revision ${safe(v.version)} · ${safe(v.title)}</summary><div class="content">${safe(v.body)}</div></details>`).join('')}</details>${studioTools(d,detail.versions)}</div>`:empty('Choose a draft or open a prompt from the library to begin.')}</section></div>`;
}
function agentHub(){
 const picker=`<label>Project<select name="project_id" required>${state.projects.map(p=>`<option value="${p.id}">${safe(p.title)}</option>`).join('')}</select></label>`;
 const modes=[['build','Build planner','Create implementation milestones.'],['validate','Validation planner','Add verification tasks to a project.'],['launch','Launch planner','Prepare a project for release.']];
 return title('Agent Hub','Local planning tools add a structured checklist to your project. Plans run without an AI provider.')+`<div class="grid">${modes.map(([m,h,d])=>`<article class="card"><span class="chip">Local template</span><h3>${h}</h3><p>${d}</p>${state.projects.length?form('agent',picker,'Add plan',{mode:m}):link('projects','Create a project first',{},'link')}</article>`).join('')}</div>`;
}
function startups(args){
 const c=state.canvases.find(item=>String(item.id)===args.id);
 return title('Startup Studio','Turn a venture idea into a customer hypothesis and a measurable experiment.')+`<div class="columns"><aside class="stack">${link('startups','New venture canvas',{},'button subdued')}${state.canvases.map(x=>link('startups',x.title,{id:x.id},'card')).join('')||empty('Your canvases will appear here.')}</aside><section class="box"><h2>${c?'Edit canvas':'New venture canvas'}</h2>${form('canvas',[['title','Venture name'],['customer','Target customer'],['problem','Customer problem'],['solution','Proposed solution'],['revenue','Revenue hypothesis'],['experiment','First validation experiment']].map(([k,l])=>field(k,l,c?.[k],k==='title'?'text':'area',k==='title')).join(''),'Save canvas',c?{id:c.id}:{})}</section></div>`;
}
function academy(){
 return title('Engineering Academy',`${state.completed.length} of ${state.lessons.length} lessons completed.`)+`<div class="stack">${state.lessons.map(l=>`<article class="box stack"><h2>${safe(l.title)}</h2><div class="content">${safe(l.body)}</div><div><h3>Exercise</h3><p>${safe(l.exercise)}</p></div>${state.completed.includes(l.id)?'<strong class="good">✓ Completed</strong>':form('complete','','Mark complete',{lesson_id:l.id})}</article>`).join('')}</div>`;
}
function community(){return title('Community','Share a project update or a question. Submissions go through local moderation.')+`<div class="columns"><aside class="box"><h3>New submission</h3>${form('post',field('title','Title')+field('body','Message','','area'),'Submit for review')}</aside><section class="stack">${state.posts.map(p=>`<article class="box"><div class="row"><small>${safe(p.author)}</small><span class="chip">${safe(p.status)}</span></div><h3>${safe(p.title)}</h3><p class="content">${safe(p.body)}</p></article>`).join('')||empty('Published posts and your submissions will appear here.')}</section></div>`}
function plans(){return title('Workspace plans','Manage local access. Pro requests are reviewed by an administrator. No payment is collected.')+`<div class="columns"><section class="box"><span class="chip">Current plan</span><h2 class="spaced">${safe(state.plan)}</h2></section><section class="box stack"><h3>Pro access</h3>${state.plan==='Pro'?'<p class="good">Pro access is active.</p><a class="button subdued" download="prompt-atlas-workspace.json" href="/api/work/export">Export workspace JSON</a>':form('request',field('note','Request note','','area',false),'Request access')}<div>${state.requests.map(r=>`<p>Request #${safe(r.id)} · ${safe(r.status)}</p>`).join('')}</div></section></div>`}
function adminReview(name,values){
 return values.map(x=>`<article class="box"><h3>${safe(x.title||x.author||x.name||'Request #'+x.id)}</h3><p class="content">${safe(x.body||x.note||'')}</p><div class="actions spaced">${(name==='moderate'?['publish','reject']:['approve','reject']).map(d=>form(name,'',d.charAt(0).toUpperCase()+d.slice(1),{id:x.id,decision:d})).join('')}</div></article>`).join('')||empty('No requests awaiting review.');
}
async function admin(){
 const a=await api('admin');return title('Administration')+`<div class="grid">${[['Accounts',a.users],['Projects',a.projects],['Imported prompts',a.prompts]].map(([k,v])=>`<div class="box"><div class="metric">${fmt(v)}</div><p>${k}</p></div>`).join('')}</div><section class="section stack"><h2>Community moderation</h2>${adminReview('moderate',state.pendingPosts)}</section><section class="section stack"><h2>Plan requests</h2>${adminReview('entitlement',state.planRequests)}</section>`;
}
async function saved(){
 const data=await api('library');return title('Saved library')+`<section class="stack"><h2>Prompt collections</h2>${data.saved.map(p=>`<div class="entry"><div><span class="chip">${safe(p.collection||'Favorites')}</span><h3 class="spaced">${link('prompt',p.title,{id:p.id})}</h3></div>${button('remove','Remove',idAttr(p.id))}</div>`).join('')||empty('Open a prompt and save it to your collection.')}</section><section class="section stack"><h2>Saved searches</h2>${data.searches.map(s=>`<div class="entry">${link('library',s.label,{q:s.q,category:s.category})}${button('forget','Remove',idAttr(s.id))}</div>`).join('')||empty('Save a query or field from the library.')}</section>`;
}
function updateExtras(page,args){
 if(page==='prompt')main.querySelector('.actions')?.insertAdjacentHTML('beforeend',button('bookmark','Save to collection'));
 if(page==='library'&&(args.q||args.category))main.querySelector('.filters')?.insertAdjacentHTML('beforeend',button('saveSearch','Save search'));
 const nav=main.querySelector('.tabs');if(nav)nav.insertAdjacentHTML('beforeend',link('saved','Saved library',{},'tab '+(page==='saved'?'active':'')));
}
async function render(){
 const n=++requestNo;const [page,args]=dest();document.title=(page==='home'?'Discover':page[0].toUpperCase()+page.slice(1))+' · Prompt Atlas';shownPrompt=null;
 document.querySelectorAll('header nav a').forEach(a=>{a.removeAttribute('aria-current');if(a.hash==='#'+page)a.setAttribute('aria-current','page')});
 main.setAttribute('aria-busy','true');let html;
 try{
 if(page==='home')html=await home();
 else if(page==='ventures')html=await ventures(args);
 else if(page==='library')html=await library(args);
 else if(page==='prompt')html=await promptView(args);
 else if(page==='categories')html=await categories();
 else if(['account','signin','signup'].includes(page))html=account({...args,mode:page==='signup'?'register':args.mode});
 else if(tabs.some(([p])=>p===page)||['admin','saved'].includes(page)){
   if(!session.user)html=account({next:location.hash.slice(1)});
   else if(page==='admin'&&!session.user.admin)html=title('Administrator access required');
   else{
   state=await api('work/state?'+params({page:args.page||1}));
   const pages={projects,studio,agents:agentHub,startups,academy,community,pricing:plans,admin,saved};
   html=workspaceTabs(page)+await pages[page](args)+workPager(page,args);
   }
 }else html=title('Page not found')+link('home','Return home',{},'button');
 }catch(e){html=title('Unable to open this page',e.message)+button('retry','Try again')}
 if(n!==requestNo)return;main.innerHTML=html;main.removeAttribute('aria-busy');updateExtras(page,args);globe();
}
async function perform(btn,fn){if(btn?.disabled)return;if(btn)btn.disabled=true;try{await fn()}catch(e){toast(e.message)}finally{if(btn)btn.disabled=false}}
function needAccount(){if(session.user)return false;jump('signin',{next:location.hash.slice(1)});return true}
document.addEventListener('submit',e=>{
 const f=e.target.closest('[data-form]');if(!f)return;e.preventDefault();
 perform(e.submitter,async()=>{
 const d=Object.fromEntries(new FormData(f)),name=f.dataset.form;
 if(name==='search'){jump('library',{q:d.q.trim(),category:d.category});return}
 if(['register','login','password'].includes(name)){
   const error=f.querySelector('[data-auth-error]');
   error.textContent='';
   if(d.confirm!==undefined&&d.confirm!==d.password){error.textContent='Passwords do not match.';f.elements.confirm.focus();return}
   try{
     const payload=name==='password'?{current:d.current,password:d.password}:{name:d.name,password:d.password};
     session=await api(name,payload);identity();
     if(name==='password'){await render();toast('Password updated.');}
     else {location.hash='#'+(d.next||'projects');await render();}
   }catch(e){error.textContent=e.message;}
   return;
 }
 for(const k of ['id','project_id','version'])if(d[k]&&/^\d+$/.test(d[k]))d[k]=Number(d[k]);
 if(name==='compare'){const result=await api('work/compare?'+params(d));elem('diff-output').textContent=result.diff||'These revisions are identical.';return}
 if(name==='suggest'){const result=await api('work/suggest',d);elem('suggest-output').textContent=result.suggestion;return}
 const resp=await api('work/'+name,d);
 if(name==='canvas'&&resp.id)jump('startups',{id:resp.id});else if(name==='agent')jump('projects');else await render();
 toast(({save:'Revision saved.',request:'Request sent.',post:'Submitted for review.',agent:'Plan added to project.'})[name]||'Saved.');
 });
});
document.addEventListener('click',e=>{
 const b=e.target.closest('[data-action]');if(!b)return;
 perform(b,async()=>{
 const action=b.dataset.action,id=b.dataset.id;
 if(action==='retry'){await render();return}
 if(action==='logout'){session=await api('logout',{});identity();jump('home');return}
 if(action==='print'){window.print();return}
 if(action==='copy'){await navigator.clipboard.writeText(shownPrompt.body);toast('Full prompt copied.');return}
 if(action==='download'||action==='json'){
 const isJSON=action==='json',blob=new Blob([isJSON?JSON.stringify(shownPrompt,null,2):shownPrompt.body],{type:isJSON?'application/json':'text/plain;charset=utf-8'});const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=String(shownPrompt.id).replace(/[^a-zA-Z0-9_-]/g,'_')+(isJSON?'.json':'.txt');a.click();setTimeout(()=>URL.revokeObjectURL(a.href),10000);return;
 }
 if(needAccount())return;
 if(action==='draft'||action==='project'){
 const r=await api('work/'+action,{prompt_id:shownPrompt.id,title:shownPrompt.title});if(action==='draft')jump('studio',{id:r.id});else jump('projects');return
 }
 if(action==='toggle'){await api('work/toggle',{id:Number(id)});await render();return}
 if(action==='bookmark'){const collection=window.prompt('Collection name','Favorites');if(!collection?.trim())return;await api('library/save',{id:shownPrompt.id,collection:collection.trim()});toast('Prompt saved to your library.');return}
 if(action==='saveSearch'){const [,a]=dest();const label=window.prompt('Name this search',a.q||a.category);if(!label?.trim())return;await api('library/search',{label:label.trim(),q:a.q||'',category:a.category||''});toast('Search saved.');return}
 if(action==='remove'||action==='forget'){await api('library/'+action,{id:action==='forget'?Number(id):id});await render()}
 });
});
document.addEventListener('change',e=>{if(e.target.id==='category'){const [,args]=dest();jump('library',{q:args.q||'',category:e.target.value})}});
elem('theme').onclick=()=>{const light=document.documentElement.classList.toggle('light');try{localStorage.setItem('atlas-theme',light?'light':'dark')}catch{}};
try{document.documentElement.classList.toggle('light',localStorage.getItem('atlas-theme')==='light')}catch{}
document.addEventListener('change',e=>{
 if(e.target.matches('[data-password-toggle]')){
   for(const input of e.target.form.querySelectorAll('input[autocomplete$="password"]'))input.type=e.target.checked?'text':'password';
 }
});
window.addEventListener('hashchange',()=>{window.scrollTo(0,0);render()});
(async()=>{try{session=await api('me');identity();await render()}catch(e){main.innerHTML=title('Unable to connect',e.message);}})();
function studioTools(d,versions){
 const options=versions.map(v=>`<option value="${v.version}">${v.version}</option>`).join('');
 const configure=form('customize',[['project_name','Project name'],['platform','Platform'],['stack','Technology stack'],['budget','Budget constraint'],['testing','Testing requirements']].map(([k,l])=>field(k,l,'','text',false)).join(''),'Create customized revision',{id:d.id,version:d.version});
 return `<details><summary>Customize requirements</summary><p class="spaced">Add these values to the saved revision. Save editor changes first.</p>${configure}</details>${versions.length>1?`<details><summary>Compare revisions</summary>${form('compare',`<label>From<select name="from">${versions.slice(1).map(v=>`<option value="${v.version}">${v.version}</option>`).join('')}</select></label><label>To<select name="to">${options}</select></label>`,'Compare',{id:d.id})}<pre id="diff-output" class="content"></pre></details>`:''}${state.localModel?`<details><summary>Local AI suggestion</summary>${form('suggest','',`Ask ${state.localModel}`,{id:d.id,version:d.version})}<div id="suggest-output" class="content"></div></details>`:''}`;
}
function workPager(page,args){
 const keys={projects:['projects'],studio:['drafts'],startups:['canvases'],community:['posts'],pricing:['requests'],admin:['pendingPosts','planRequests']};
 const lists=keys[page];if(!lists)return '';
 const i=Number(args.page||1),more=lists.some(k=>state[k]?.length===50);
 if(i===1&&!more)return '';
 return `<div class="pager">${i>1?link(page,'← Previous',{page:i-1},'button subdued'):'<span></span>'}${more?link(page,'Next →',{page:i+1},'button subdued'):''}</div>`;
}
async function ventures(args){
 const page=Math.max(1,Number(args.page)||1);const r=await api('ventures?'+params({page}));
 return title('Startup ventures',`Browse ${fmt(r.total)} prompts from the Venture Mastery startup edition.`)+`<div class="row">${link('startups','Open Startup Studio →',{},'link')}<span class="number">Page ${page}</span></div><div class="grid">${r.items.map(card).join('')}</div><div class="pager">${page>1?link('ventures','← Previous',{page:page-1},'button subdued'):'<span></span>'}${page*(r.page_size||24)<r.total?link('ventures','Next →',{page:page+1},'button subdued'):''}</div>`;
}
