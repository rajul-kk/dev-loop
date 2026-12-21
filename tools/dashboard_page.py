"""The dashboard's page and icon, kept as Python strings because staged releases copy only scripts."""

ICON = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
<rect width="512" height="512" rx="112" fill="#17211f"/>
<path d="M346 150A142 142 0 1 0 398 256" fill="none" stroke="#e6eee9" stroke-width="44" stroke-linecap="round"/>
<circle cx="398" cy="256" r="40" fill="#f4b63f"/>
</svg>"""

PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>dev-loop</title>
<link rel="icon" href="/icon.svg">
<link rel="manifest" href="/manifest.webmanifest">
<meta name="devloop-token" content="__TOKEN__">
<style>
:root{
  color-scheme:light dark;
  --bg:light-dark(#e8eeea,#17211f);--panel:light-dark(#f7faf8,#1e2a27);--line:light-dark(#cad5ce,#31413c);
  --ink:light-dark(#16211d,#e6eee9);--dim:light-dark(#52635b,#9bb0a8);
  --work:light-dark(#935600,#f4b63f);--go:light-dark(#0d704d,#5bd1a1);--stop:light-dark(#b93423,#ff8672);
  --done:light-dark(#9fb4a9,#48605a);
  --body:"Segoe UI Variable Text","Segoe UI",system-ui,sans-serif;
  --sign:Bahnschrift,"DIN Alternate","Roboto Condensed",var(--body);
  --mono:"Cascadia Mono",Consolas,ui-monospace,Menlo,monospace;
}
*{box-sizing:border-box}
html{background:var(--bg)}
body{margin:0;font:14px/1.5 var(--body);color:var(--ink);overflow-wrap:anywhere}
button,input{font:inherit;color:inherit}
button{background:none;border:0;padding:0;text-align:left;cursor:pointer}
:focus-visible{outline:2px solid var(--work);outline-offset:2px;border-radius:4px}
#app{display:grid;grid-template-columns:216px minmax(0,1fr);min-height:100vh}
#rail{border-right:1px solid var(--line);padding:22px 12px;display:flex;flex-direction:column;gap:2px;position:sticky;top:0;height:100vh;overflow:auto}
.brand{display:flex;align-items:center;gap:9px;font:600 18px/1 var(--sign);padding:0 10px 18px}
.brand svg{width:22px;height:22px}
#rail a{display:flex;align-items:center;gap:8px;padding:7px 10px;border-radius:7px;color:var(--dim);text-decoration:none}
#rail a:hover{color:var(--ink)}
#rail a[aria-current]{background:var(--panel);color:var(--ink);font-weight:600}
#rail a span:first-child{flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#rail hr{border:0;border-top:1px solid var(--line);margin:8px 10px;width:auto;align-self:stretch}
.n{font:600 13px/1 var(--sign);font-variant-numeric:tabular-nums}
.you{color:var(--stop)}.running{color:var(--work)}.ready{color:var(--go)}.dim{color:var(--dim)}
#foot{margin-top:auto;padding:12px 10px 0;font-size:12px;color:var(--dim);display:flex;gap:12px;flex-wrap:wrap}
#foot button,.link{color:var(--ink);text-decoration:underline;text-decoration-color:var(--line);text-underline-offset:3px}
#foot button:hover,.link:hover{text-decoration-color:currentColor}
main{padding:30px 36px 60px;max-width:1080px;width:100%}
h1{font:600 30px/1.15 var(--sign);margin:0;letter-spacing:-.01em;text-wrap:balance}
h2{font:600 17px/1.3 var(--sign);margin:34px 0 8px}
h3{font:600 14px/1.4 var(--body);margin:16px 0 4px}
p{margin:6px 0 0;max-width:72ch}
.lede{color:var(--dim);margin-top:8px}
.lede+.rows{margin-top:16px}
.rows{border-top:1px solid var(--line)}
.row{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:2px 18px;padding:11px 0;border-bottom:1px solid var(--line);align-items:baseline}
.row>.full{grid-column:1/-1}
.id{font-weight:600}
.where{color:var(--dim);font-size:13px;font-weight:400}
.id+.where,:is(.sum,summary)>span:nth-child(2)>.where{margin-left:8px}.bit{margin-right:12px}
.clip{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;color:var(--dim)}
.act{border:1px solid var(--line);border-radius:6px;padding:3px 10px;font-size:13px;background:var(--panel);white-space:nowrap}
.act:hover{border-color:var(--dim)}
.act[aria-pressed=true]{background:var(--ink);border-color:var(--ink);color:var(--bg)}
.picks{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:8px 0}.picks>span{margin-right:4px}
fieldset{border:0;margin:0;padding:0;min-width:0}fieldset:disabled{opacity:.6}
.pick{display:flex;gap:10px;align-items:baseline;padding:4px 0}
pre{font:12.5px/1.5 var(--mono);background:var(--panel);border:1px solid var(--line);border-radius:6px;padding:10px 12px;margin:10px 0;overflow-x:auto}
.track{display:flex;gap:1px;height:14px;align-items:center;margin:8px 0 2px}
.track i{flex:1 1 0;min-width:0;height:6px;background:var(--done)}
.track i:first-child{border-top-left-radius:3px;border-bottom-left-radius:3px}.track i:last-child{border-top-right-radius:3px;border-bottom-right-radius:3px}
.track .s-running,.track .s-you,.track .s-ready{flex:0 0 9px;height:14px;border-radius:2px}
.track .s-running{background:var(--work);animation:live 2.4s ease-in-out infinite}
.track .s-you{background:var(--stop)}
.track .s-ready{background:none;border:2px solid var(--go)}
.track .s-waiting{background:none;border-top:2px dotted var(--dim);height:2px}
@keyframes live{50%{opacity:.45}}
@media(prefers-reduced-motion:reduce){.track i{animation:none!important}}
.proj{display:block;width:100%;padding:14px 0 12px;border-bottom:1px solid var(--line);color:inherit;text-decoration:none}
.proj:hover .id{text-decoration:underline;text-underline-offset:3px}
.proj .top{display:flex;justify-content:space-between;gap:16px;align-items:baseline}
.proj .id{font:600 17px/1.3 var(--sign)}
.tabs{display:flex;gap:20px;margin:22px 0 0;border-bottom:1px solid var(--line);overflow-x:auto;scrollbar-width:none}
.tabs button{padding:7px 0;color:var(--dim);border-bottom:2px solid transparent;margin-bottom:-1px;white-space:nowrap}
.tabs button[aria-selected=true]{color:var(--ink);border-color:var(--ink);font-weight:600}
#q{width:100%;margin:18px 0 4px;padding:8px 12px;border:1px solid var(--line);border-radius:7px;background:var(--panel)}
#q::placeholder{color:var(--dim)}
details>summary{cursor:pointer;list-style:none}
details>summary::-webkit-details-marker{display:none}
.group>summary{font:600 17px/1.3 var(--sign);margin:28px 0 8px;display:flex;gap:8px;align-items:baseline}
.group>summary::after{content:"show";font:13px var(--body);color:var(--dim);margin-left:auto}
.group[open]>summary::after{content:"hide"}
.task{border-bottom:1px solid var(--line)}
.task>summary,.task>.sum{padding:9px 0;display:grid;grid-template-columns:12px minmax(0,1fr) auto;gap:2px 10px;align-items:baseline}
.task>summary:hover .id{text-decoration:underline;text-underline-offset:3px}
.task .clip{grid-column:2/-1}
.task[open] .clip{display:none}
.mark{width:9px;height:9px;border-radius:2px;background:var(--done)}
.mark.running{background:var(--work)}.mark.you{background:var(--stop)}.mark.ready{background:none;border:2px solid var(--go)}
.mark.waiting{background:none;border:1px dashed var(--dim)}.mark.dropped{background:none;border:1px solid var(--line)}
.body{padding:0 0 14px 22px}
dl{display:grid;grid-template-columns:max-content minmax(0,1fr);gap:4px 18px;margin:10px 0 0}
dt{color:var(--dim)}dd{margin:0}
.kv{margin:0}.kv dt,.kv dd{padding:6px 0;border-bottom:1px solid var(--line)}.kv{gap:0}.kv dt{padding-right:24px}
.gauge{height:6px;border-radius:3px;background:var(--line);margin-top:6px;max-width:340px;overflow:hidden}
.gauge i{display:block;height:100%;background:var(--ink)}
.gauge.hot i{background:var(--stop)}
.cols{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,330px),1fr));gap:0 44px}
.md{max-width:80ch}.md ul{margin:4px 0;padding-left:20px}.md li{margin:3px 0}
code{font:12.5px/1.5 var(--mono);background:var(--panel);padding:1px 4px;border-radius:4px}
#alert{background:var(--stop);color:var(--bg);padding:9px 36px;font-weight:600}
#alert:empty{display:none}
.skel{height:14px;border-radius:4px;background:var(--line);margin:14px 0}
.answer{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:6px}
.answer input{flex:1 1 260px;padding:5px 10px;border:1px solid var(--line);border-radius:6px;background:var(--panel)}
.lane{display:grid;grid-template-columns:minmax(80px,170px) minmax(0,1fr) minmax(110px,auto);gap:12px;align-items:center;padding:6px 0;border-bottom:1px solid var(--line)}
.lane>span:first-child{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.lane.axis{border:0;padding:0;color:var(--dim);font-size:12px}.lane.axis div{display:flex;justify-content:space-between}
.bar{position:relative;height:12px;background:linear-gradient(90deg,var(--line) 1px,transparent 1px) 0 0/25% 100%}
.bar i{position:absolute;top:2px;height:8px;border-radius:2px;background:var(--done)}
.bar i.running{background:var(--work)}.bar i.ok{background:var(--go)}.bar i.failed,.bar i.overdue{background:var(--stop)}
.bar b{position:absolute;top:-2px;bottom:-2px;border-left:2px dotted var(--ink)}
.weeks{display:flex;gap:10px;align-items:flex-end;height:72px;margin:14px 0 4px;max-width:560px}
.weeks div{flex:1;display:flex;gap:1px;align-items:flex-end;height:100%}
.weeks i{flex:1;background:var(--done);min-height:1px}.weeks i.r{background:var(--stop)}.weeks i.l{background:var(--go)}
.key{display:flex;gap:16px;font-size:12px;color:var(--dim);margin-bottom:6px}.key i{display:inline-block;width:9px;height:9px;border-radius:2px;margin-right:5px;background:var(--done)}
.key i.r{background:var(--stop)}.key i.l{background:var(--go)}
@media(max-width:600px){.lane{grid-template-columns:minmax(0,1fr) auto;row-gap:6px}.lane .bar,.lane.axis div{grid-column:1/-1;order:1}.lane.axis>span{display:none}}
@media(max-width:860px){
  #app{display:block}
  #rail{position:static;height:auto;flex-direction:row;align-items:center;border:0;border-bottom:1px solid var(--line);padding:10px 14px;overflow-x:auto;scrollbar-width:none}
  #rail a{flex:none}.brand{padding:0 6px 0 0}.brand b{display:none}
  #rail hr{display:none}
  #foot{margin:0 0 0 auto;padding:0 0 0 10px;flex-wrap:nowrap;white-space:nowrap}
  main{padding:20px 18px 36px}#alert{padding:9px 18px}
  h1{font-size:24px}
}
.embed,.embed body{background:none}
.embed #app{min-height:0}.embed main{padding:16px 10px 8px;max-width:none}.embed #rail{padding:2px 10px 8px}
.embed h1{font-size:21px}
.embed .brand b{display:none}
@media(min-width:861px){.embed #rail{padding:16px 12px}.embed main{padding:24px 40px 32px}}
</style>
</head>
<body>
<div id="alert" role="status"></div>
<div id="app">
<nav id="rail" aria-label="Views"></nav>
<main id="main"><div class="skel" style="width:46%;height:28px"></div><div class="skel" style="width:70%"></div><div class="skel"></div><div class="skel"></div></main>
</div>
<script type="application/json" id="boot">__SNAPSHOT__</script>
<script>
'use strict';
const $=id=>document.getElementById(id);
const EMBED=window.parent!==window;
const TOKEN=document.querySelector('meta[name=devloop-token]').content;
const NAMES={you:'Needs you',running:'Working now',ready:'Ready to start',waiting:'Waiting on other tasks',done:'Done',dropped:'Dropped'};
const ui={open:new Set(),shut:new Set(),q:'',tab:'tasks',at:'#/',drafts:{}};
const trails={};
let data=null,tag='',notes={},seen='',timer=0,hostModes=[],hostMode='inline';

function h(name,props,...kids){
  const [t,...cls]=name.split('.'),n=document.createElement(t||'div');
  if(cls.length)n.className=cls.join(' ');
  for(const [k,v] of Object.entries(props||{})){
    if(v==null||v===false)continue;
    if(k==='on')for(const [e,f] of Object.entries(v))n.addEventListener(e,f);
    else n.setAttribute(k,v===true?'':v);
  }
  n.append(...kids.flat(9).filter(x=>x!=null&&x!==false).map(x=>x instanceof Node?x:String(x)));
  return n;
}
const plural=(n,one,many)=>n+' '+(n===1?one:many||one+'s');
const clock=t=>new Date(t).toLocaleTimeString([],{hour:'numeric',minute:'2-digit'});
const when=t=>{const d=new Date(t);return (d.toDateString()===new Date().toDateString()?'':d.toLocaleDateString([],{day:'numeric',month:'short'})+', ')+clock(t);};
const byState=p=>{const g={you:[],running:[],ready:[],waiting:[],done:[],dropped:[]};for(const [id,t] of Object.entries(p.tasks))(g[t.state]||g.waiting).push([id,t]);return g;};
const route=()=>{const p=decodeURIComponent((EMBED?ui.at:location.hash).slice(2));return p==='machine'?{view:'machine'}:{view:'project',p:data.projects.find(x=>p==='p/'+x.path)};};
const flat=(mark,title,where,side)=>h('div.task',{},h('div.sum',{},h('span.mark.'+mark),h('span',{},title,where?h('span.where',{},where):null),h('span.where',{},side||'')));
const link=p=>'#/p/'+encodeURIComponent(p.path);
const names=()=>{const c={};for(const p of data.projects)c[p.name]=(c[p.name]||0)+1;return p=>c[p.name]>1?p.path:p.name.replace(/^\./,'');};

function track(p){
  const g=byState(p),total=Object.keys(p.tasks).length-g.dropped.length;
  if(!total)return null;
  const label=Object.entries(g).filter(([k,v])=>v.length&&k!=='dropped').map(([k,v])=>v.length+' '+NAMES[k].toLowerCase()).join(', ');
  return h('div.track',{role:'img','aria-label':label,title:label},
    g.done.length?h('i',{style:'flex-grow:'+g.done.length}):null,['running','you','ready','waiting'].flatMap(s=>g[s].map(()=>h('i.s-'+s))));
}
function why(id,t,p){
  const deps=t.deps.filter(d=>!p.tasks[d]||p.tasks[d].state!=='done');
  const held=t.uses.flatMap(r=>Object.entries(p.tasks).filter(([o,x])=>o!==id&&x.state==='running'&&x.uses.includes(r)).map(([o])=>o+' holds '+r));
  const st=d=>p.tasks[d]?(NAMES[p.tasks[d].state]||p.tasks[d].state).toLowerCase():'not in tasks.json';
  return {deps,held,text:[deps.length?'Waiting for '+deps.map(d=>d+' ('+st(d)+')').join(', '):'',
    held.length&&!deps.length?'Free to start, but '+held.join(' and '):''].filter(Boolean).join('. ')};
}
function thread(t){
  const th=t.claim&&data.t3&&data.t3.env&&data.t3.threads[t.claim.agent.split(':').pop().slice(0,8)];
  if(!th)return null;
  const path='threads/'+data.t3.env+'/'+th.id;
  return EMBED?h('button.link',{on:{click:()=>host('ui/open-link',{url:'https://app.t3.codes/'+path}).catch(()=>{})}},th.title)
    :h('a.link',{href:'t3code://'+path,title:'Open this thread in T3 Code'},th.title);
}
function task(id,t,p,where){
  const w=why(id,t,p);
  const side=t.state==='running'?(t.claim?t.claim.agent.split(':')[0]+(t.claim.live?' until '+when(t.claim.until):', claim expired'):'no claim')
    :t.state==='waiting'?'after '+w.deps[0]+(w.deps.length>1?' and '+(w.deps.length-1)+' more':''):t.state==='ready'&&w.held.length?w.held[0]:'';
  const key='t:'+p.path+':'+id;
  return fold('task',key,false,[h('span.mark.'+t.state),h('span',{},h('span.id',{},id),where?h('span.where',{},where):null),h('span.where',{},side),h('span.clip',{},t.what)],()=>
    h('div.body',{},h('p',{},t.what||'No description.'),
      h('dl',{},[['Why not moving',t.state!=='done'&&t.state!=='dropped'&&w.text],['After',t.deps.join(', ')],['Uses',t.uses.join(', ')],['Goal',t.serves.join(', ')],
        ['Held by',t.claim&&t.claim.agent+', '+(t.claim.live?'until ':'expired ')+when(t.claim.until)],['Thread',thread(t)],['Ended by',t.ended_by]]
        .filter(r=>r[1]).map(([a,b])=>[h('dt',{},a),h('dd',{},b)])),
      t.state==='ready'||t.state==='you'?h('p',{},askButton(id,t,p)):null,
      EMBED?null:trailBox(id,p)));
}
function trailBox(id,p){
  const key=p.path+'|'+id,box=h('div');
  const show=()=>{
    const t=trails[key];
    if(t.error)return box.replaceChildren(h('p.you',{},'Its record could not be read: '+t.error));
    const sec=(title,items,fmt)=>items&&items.length?[h('h3',{},title),h('div.md',{},h('ul',{},items.map(x=>h('li',{},fmt(x)))))]:[];
    const out=[...sec('Commits',t.commits,c=>[h('code',{},c.sha),' ',c.date,' ',c.subject,h('span.where',{},' '+c.repo)]),
      ...sec('Events',t.events,e=>[when(e.t),' ',e.job,' ',e.event,' ',Object.entries(e).filter(([k])=>!['t','job','event','tasks'].includes(k)).map(([k,v])=>k+' '+v).join(', ')]),
      ...sec('Decisions',t.decisions,l=>inline(l)),...sec('Log',t.log,l=>inline(l.replace(/^\s*-\s*/,''))),
      ...(t.acceptance?[h('h3',{},'Acceptance'),h('p',{},h('code',{},JSON.stringify(t.acceptance)))]:[])];
    box.replaceChildren(...(out.length?out:[h('p.dim',{},'No commit, event, decision or log line names '+id+' yet.')]));
  };
  const b=h('button.act',{'data-k':'trail:'+key,on:{click:async()=>{
    b.textContent='Reading';
    try{const r=await fetch('/api/trail?project='+encodeURIComponent(p.path)+'&task='+encodeURIComponent(id)),j=await r.json();trails[key]=r.ok?j:{error:j.error};}
    catch(e){trails[key]={error:e.message};}
    show();
  }}},'Show its record: commits, events, decisions');
  if(trails[key])show();else box.append(h('p',{},b));
  return box;
}
function fold(cls,key,openByDefault,summary,body){
  const isOpen=openByDefault?!ui.shut.has(key):ui.open.has(key);
  const d=h('details.'+cls,{open:isOpen},h('summary',{'data-k':key},summary));
  let built=false;
  const build=()=>{if(!built&&d.open){built=true;d.append(h('div',{},body()));}};
  d.addEventListener('toggle',()=>{build();const s=openByDefault?ui.shut:ui.open;s[d.open!==openByDefault?'add':'delete'](key);});
  build();
  return d;
}
function askButton(id,t,p){
  const mine=t.state==='you',text='Use devloop. '+(mine?'Task '+id+' in '+p.path+' is waiting for me: tell me what I need to decide or do.':'Claim task '+id+' in '+p.path+' and work on it.');
  const b=h('button.act',{'data-k':'ask:'+p.path+id,on:{click:async()=>{
    try{if(EMBED){await host('ui/message',{role:'user',content:[{type:'text',text}]});b.textContent='Sent to this thread';}
      else{await navigator.clipboard.writeText(text);b.textContent='Prompt copied';}}
    catch(e){b.textContent='Could not '+(EMBED?'send':'copy')+': '+e.message;}
  }}},EMBED?(mine?'Ask in this thread':'Start in this thread'):mine?'Copy question for an agent':'Copy start prompt');
  return b;
}

function answerBox(x,q){
  const input=h('input',{type:'text','aria-label':'Your answer',placeholder:'Your answer','data-k':'ans:'+x.id,value:ui.drafts[x.id]||'',on:{input:e=>{ui.drafts[x.id]=e.target.value;}}});
  const say=h('span.where',{role:'status'});
  const go=async()=>{
    const a=input.value.trim();
    if(!a)return input.focus();
    try{
      if(EMBED){await host('ui/message',{role:'user',content:[{type:'text',text:'Use devloop. My answer to the open question in '+x.source+'/handoff.md ("'+q+'"): '+a+'. Record it as a decision and clear the question.'}]});say.textContent='Sent to this thread';}
      else{const j=await write('/api/answer',{project:x.source,question:q,answer:a});delete ui.drafts[x.id];say.textContent='Saved as '+j.decision+' in decisions.md';poll();}
    }catch(e){say.textContent='Not saved: '+e.message;}
  };
  input.addEventListener('keydown',e=>{if(e.key==='Enter')go();});
  return h('div.answer',{},input,h('button.act',{'data-k':'save:'+x.id,on:{click:go}},EMBED?'Send to this thread':'Save answer'),say);
}
function question(x,where){
  const q=x.kind==='question'?x.text.slice(x.source.length+2):x.text;
  return fold('task','q:'+x.id,false,[h('span.mark.you'),h('span',{},q,where?h('span.where',{},where):null),h('span.where',{},'question')],
    ()=>h('div.body',{},EMBED||TOKEN?answerBox(x,q):null));
}
function needs(){
  const nm=names(),out=[];
  for(const p of data.projects)for(const [id,t] of byState(p).you)out.push(task(id,t,p,nm(p)));
  const proj=src=>{const p=data.projects.find(x=>x.path===src);return p?nm(p):src;};
  for(const x of data.inbox.decisions)out.push(question(x,proj(x.source)));
  for(const x of [...data.inbox.flags.filter(f=>f.kind!=='quiet'),...data.inbox.budgets])out.push(flat('waiting',x.text,'',x.kind.replace(/_/g,' ')));
  for(const x of data.inbox.blockers)if(x.kind!=='incident')out.push(flat('you',x.text,proj(x.source),x.kind.replace(/_/g,' ')));
  for(const x of data.inbox.errors)out.push(flat('you',x.text,'','could not be read'));
  return out;
}
function working(){
  const nm=names(),out=[];
  for(const p of data.projects)for(const [id,t] of byState(p).running)out.push(task(id,t,p,nm(p)));
  for(const r of data.timeline||[])if(!r.end)out.push(flat('running',h('span.id',{},r.job),r.start?'started '+when(r.start):'',
    r.state==='overdue'?'past its expected end, '+when(r.due):r.due?'expected by '+when(r.due):'running'));
  for(const r of data.ps)if(['queued','handoff','error'].includes(r.kind))
    out.push(flat(r.kind==='error'?'you':r.kind==='queued'?'waiting':'running',h('span.id',{},r.id),r.detail,r.kind+', '+r.state));
  return out;
}
function nowView(){
  const need=needs(),work=working(),nm=names();
  const rank=p=>{const g=byState(p);return g.running.length*1e3+g.you.length*100+g.ready.length;};
  const all=[...data.projects].sort((a,b)=>rank(b)-rank(a));
  const ready=all.reduce((a,p)=>a+byState(p).ready.length,0);
  const live=p=>rank(p)||p.error||byState(p).waiting.length;
  const row=p=>{const g=byState(p),total=Object.keys(p.tasks).length-g.dropped.length;
    const bits=[['running','working'],['you','need you'],['ready','ready'],['waiting','waiting']].filter(([k])=>g[k].length).map(([k,w])=>h('span.bit.'+k,{},g[k].length+' '+w));
    return h('a.proj',{href:link(p),'data-k':'row:'+p.path},h('span.top',{},h('span.id',{},nm(p)),h('span.where',{},p.error?h('span.you',{},'tasks.json could not be read'):total?[bits,g.done.length+' of '+total+' done']:'notes only')),track(p));};
  const rest=all.filter(p=>!live(p));
  const tidy=data.projects.flatMap(p=>p.upkeep.map(u=>[p,u]));
  return [
    h('h1',{},need.length?plural(need.length,'thing needs','things need')+' you':'Nothing needs you right now'),
    need.length?[h('p.lede',{},'Open one to see why it waits and what to do.'),h('div.rows',{},need)]
      :h('p.lede',{},work.length?plural(work.length,'item')+' in progress.':'No agent is working.',' ',ready?plural(ready,'task')+' ready to start.':'No task is ready to start.'),
    work.length?[h('h2',{},'Working now'),h('div.rows',{},work)]:null,
    h('h2',{},'Projects'),
    data.projects.length?h('div.rows',{},all.filter(live).map(row)):h('p',{},'No project has a tasks.json yet. Say "use devloop" in a project to create one.'),
    rest.length?fold('group','rest',!all.some(live),['Nothing open',h('span.dim',{},rest.length)],()=>h('div.rows',{},rest.map(row))):null,
    tidy.length?fold('group','tidy',false,['Housekeeping',h('span.dim',{},tidy.length)],()=>[h('p.dim',{},'Loose ends in the project records. Any agent session in the project tidies them when told to use devloop.'),h('div.rows',{},tidy.map(([p,u])=>flat('waiting',u,nm(p))))]):null,
  ];
}
function projectView(p){
  const g=byState(p),tabs=[['tasks','Tasks'],['plan','Plan'],['goals','Goals'],...(p.upkeep.length?[['tidy','Housekeeping']]:[]),...(p.code&&(p.code.error||p.code.now.files||p.code.speed.length)?[['code','Code']]:[]),...(EMBED?[]:[['handoff','Handoff'],['log','Log'],['decisions','Decisions']])];
  if(!tabs.some(t=>t[0]===ui.tab))ui.tab='tasks';
  const total=Object.keys(p.tasks).length-g.dropped.length;
  return [
    h('h1',{},names()(p)),
    h('p.lede',{},p.path,total?'. '+g.done.length+' of '+total+' tasks done.':''),
    track(p),
    p.error?h('p.you',{},'tasks.json could not be read: '+p.error):null,
    p.problems.map(x=>h('p.you',{},x)),
    Object.entries(p.clashes).map(([r,ts])=>h('p.dim',{},'Only one of '+ts.join(', ')+' can run at a time: they share '+r+'.')),
    h('div.tabs',{role:'tablist'},tabs.map(([k,l])=>h('button',{role:'tab','aria-selected':String(ui.tab===k),'data-k':'tab:'+k,on:{click:()=>{ui.tab=k;render(true);}}},l))),
    ui.tab==='tasks'?tasksTab(p):ui.tab==='plan'?planTab(p):ui.tab==='goals'?goalsTab(p):ui.tab==='tidy'?h('div.rows',{style:'margin-top:18px'},p.upkeep.map(u=>flat('waiting',u))):ui.tab==='code'?codeTab(p.code):notesTab(p),
  ];
}
function codeTab(c){
  if(c.error)return h('p.you',{style:'margin-top:18px'},'The code scan failed: '+c.error);
  const n=c.now,row=(label,k,what)=>[label,[String(n[k]),h('div.where',{},what)]];
  const d=(x,k)=>x.before[k]===x.after[k]?String(x.after[k]):x.before[k]+' to '+x.after[k];
  const worse=x=>['eager_cycles','cycles','hidden'].some(k=>x.after[k]>x.before[k]);
  return h('div',{style:'margin-top:18px'},
    h('p.dim',{},plural(n.files,'Python file')+' with '+plural(n.edges,'import')+' between them. These point review at likely trouble; they are not a score.'),
    kv([row('Cycles at startup','eager_cycles','files that import each other as they load: break these first'),
      row('All import cycles','cycles','also counting imports made inside a function'),
      row('Hidden links','hidden','files that keep changing together without importing each other'),
      row('Needless links','needless','imports between files that seldom change together'),
      row('Volatile imports','volatile','a file importing one that changes far more often'),
      n.errors?row('Scan problems','errors','files the scan could not read'):null]),
    h('h2',{},'Recent untangle passes'),
    c.passes.length?kv(c.passes.slice().reverse().map(x=>[when(x.t),h('span',{class:worse(x)?'you':''},
      'cycles at startup '+d(x,'eager_cycles')+', all cycles '+d(x,'cycles')+', hidden links '+d(x,'hidden')+', imports '+d(x,'edges'))]))
      :h('p.dim',{},'None recorded yet. Each untangle receipt records these counts for the last commit and for the change.'),
    h('h2',{},'Recent speed checks'),
    c.speed.length?kv(c.speed.slice().reverse().map(x=>[when(x.t),h('span',{class:['faster','no change'].includes(x.verdict)?'':'you'},
      x.name+': '+x.verdict+', '+x.seconds.before.toFixed(2)+' s to '+x.seconds.after.toFixed(2)+' s'+(x.peak_gb?', '+Math.round(x.peak_gb.before*1024)+' MB to '+Math.round(x.peak_gb.after*1024)+' MB':''))]))
      :h('p.dim',{},'None yet. bench.py compares a benchmark in bench.json between the last commit and the change.'));
}
function tasksTab(p){
  const list=h('div');
  const fill=()=>{
    const q=ui.q.trim().toLowerCase(),g=byState(p);
    const hit=([id,t])=>!q||(id+' '+t.what+' '+t.serves.join(' ')+' '+(t.claim?t.claim.agent:'')).toLowerCase().includes(q);
    const groups=Object.entries(g).map(([k,v])=>[k,v.filter(hit)]).filter(([,v])=>v.length);
    list.replaceChildren(...(groups.length?groups.map(([k,v])=>fold('group',(q?'q:':'g:')+p.path+':'+k,q||!['done','dropped'].includes(k),[NAMES[k],h('span.dim',{},v.length)],()=>h('div.rows',{},(k==='done'||k==='dropped'?[...v].reverse():v).map(([id,t])=>task(id,t,p)))))
      :[h('p.dim',{},q?'No task matches "'+ui.q+'".':'This project has no tasks yet.')]));
  };
  fill();
  return [h('input',{id:'q',type:'search',placeholder:'Find a task by name, text, goal or agent','aria-label':'Find a task',value:ui.q,'data-k':'q',on:{input:e=>{ui.q=e.target.value;fill();}}}),list];
}
function planTab(p){
  if(!p.waves.length&&!p.stuck.length)return h('p.dim',{style:'margin-top:18px'},'No open tasks.');
  const share=w=>{const u={};for(const id of w)for(const r of p.tasks[id].uses)(u[r]=u[r]||[]).push(id);return Object.entries(u).filter(([,v])=>v.length>1);};
  return [h('p.lede',{},'Each wave can start once every wave above it is done. Tasks in one wave that share a resource run one at a time.'),
    p.waves.map((w,i)=>[h('h2',{},i?'Wave '+(i+1):'Wave 1: can run now',' ',h('span.dim',{},w.length)),
      share(w).map(([r,ts])=>h('p.dim',{},'One at a time: '+ts.join(', ')+' (they share '+r+').')),
      h('div.rows',{},w.map(id=>task(id,p.tasks[id],p)))]),
    p.stuck.length?[h('h2',{},'Stuck ',h('span.dim',{},p.stuck.length)),h('p.dim',{},'These wait on a dropped or missing task, or on a loop of tasks: fix their After list.'),h('div.rows',{},p.stuck.map(id=>task(id,p.tasks[id],p)))]:null];
}
function goalsTab(p){
  const wave={};p.waves.forEach((w,i)=>w.forEach(id=>{wave[id]=i+1;}));
  const rows=Object.entries(p.ambitions).map(([id,a])=>{
    const tasks=Object.fromEntries(Object.entries(p.tasks).filter(([,t])=>t.serves.includes(id)));
    const all=Object.values(tasks).filter(t=>t.state!=='dropped'),done=all.filter(t=>t.state==='done').length;
    const left=Math.max(0,...Object.keys(tasks).map(t=>wave[t]||0));
    const head=h('div.row',{},h('span.full',{},h('span.id',{},id),'  ',h('span',{},a.what)),
      h('span.where',{},{'in-progress':'In progress','goals-done':'All tasks done; decide what is next','needs-hash-out':'Has no tasks yet',retired:'Retired'}[a.state]||a.state,a.confidence?', '+a.confidence+' confidence':'',left?', '+plural(left,'wave')+' of tasks to go':''),
      h('button.link',{'data-k':'goal:'+id,on:{click:()=>{ui.tab='tasks';ui.q=id;render(true);}}},done+' of '+all.length+' done'),
      h('div.full',{},track({tasks})));
    return [a.state==='retired',head];
  });
  if(!rows.length)return h('p.dim',{},'No long-term goals are recorded for this project.');
  const old=rows.filter(r=>r[0]).map(r=>r[1]),cur=rows.filter(r=>!r[0]).map(r=>r[1]);
  return [h('div.rows',{style:'margin-top:18px'},cur),old.length?fold('group','retired:'+p.path,!cur.length,['Retired',h('span.dim',{},old.length)],()=>h('div.rows',{},old)):null];
}

function inline(s){
  return s.split(/(`[^`]+`|\*\*[^*]+\*\*)/).map(x=>x.startsWith('`')&&x.length>2?h('code',{},x.slice(1,-1)):x.startsWith('**')&&x.length>4?h('b',{},x.slice(2,-2)):x);
}
function md(lines){
  const out=[];let list=null,item=null;
  for(const l of lines){
    const m=l.match(/^\s*[-*] (.*)/),t=l.match(/^#+ (.*)/);
    if(t){out.push(h('h3',{},inline(t[1])));list=null;}
    else if(m){if(!list)out.push(list=h('ul'));list.append(item=h('li',{},inline(m[1])));}
    else if(!l.trim())list=null;
    else if(list)item.append(' ',...inline(l.trim()));
    else out.push(h('p',{},inline(l)));
  }
  return h('div.md',{},out);
}
function notesTab(p){
  const n=notes[p.path],file={handoff:'handoff.md',log:'context.md',decisions:'decisions.md'}[ui.tab];
  if(!n||Date.now()-n.at>30000)loadNotes(p);
  if(!n)return h('div.skel');
  if(n.error)return h('p.you',{},'Notes could not be read: '+n.error);
  const lines=n[ui.tab];
  if(!lines.length)return h('p.dim',{},'This project has no '+file+'.');
  if(ui.tab==='handoff')return md(lines);
  if(ui.tab==='decisions'){
    const rows=lines.filter(l=>/^\|\s*D\d/.test(l)).map(l=>l.split(/(?<!\\)\|/).slice(1,-1).map(c=>c.trim())).reverse();
    if(!rows.length)return md(lines);
    return h('div.rows',{style:'margin-top:18px'},rows.map(([id,date,who,what,why])=>fold('task','d:'+p.path+id,false,[h('span'),h('span',{},h('span.id',{},id),h('span.where',{},who)),h('span.where',{},date),h('span.clip',{},inline(what||''))],()=>h('div.body',{},h('p',{},inline(what||'')),why?h('p.dim',{},'Why: ',inline(why)):null))));
  }
  const entries=[];
  for(const l of lines)if(/^\s*- /.test(l)||!entries.length)entries.push([l]);else entries[entries.length-1].push(l);
  return md(entries.reverse().flat());
}
async function loadNotes(p){
  if(notes.busy)return;
  notes.busy=true;
  try{const r=await fetch('/api/notes?project='+encodeURIComponent(p.path)),j=await r.json();notes[p.path]={...j,at:Date.now()};}
  catch(e){notes[p.path]={error:e.message,at:Date.now()};}
  notes.busy=false;render(true);
}

const kv=rows=>h('dl.kv',{},rows.filter(r=>r&&r[1]!=null&&r[1]!=='').map(([a,b])=>[h('dt',{},a),h('dd',{},b)]));
function jobsSection(){
  const runs=data.timeline||[];
  if(!runs.length)return null;
  const now=Date.now(),t0=now-864e5,pct=t=>Math.max(0,Math.min(100,(new Date(t).getTime()-t0)/864e5*100));
  const lanes={};for(const r of runs)(lanes[r.job]=lanes[r.job]||[]).push(r);
  const lane=([job,rs])=>{
    const last=rs[rs.length-1],bad=last.state==='failed'||last.state==='overdue';
    return h('div.lane',{},h('span.id',{title:job},job),
      h('div.bar',{},rs.map(r=>{const a=pct(r.start||r.end),b=r.end?pct(r.end):100;
        return h('i.'+r.state,{style:'left:'+a+'%;width:calc('+(b-a)+'% + 3px)',title:job+': '+(r.start?'from '+when(r.start):'')+(r.end?' to '+when(r.end):', still going')+(r.note?' ('+r.note+')':'')});}),
        last.due&&!last.end?h('b',{style:'left:'+pct(last.due)+'%',title:'Expected end '+when(last.due)}):null),
      h(bad?'span.where.you':'span.where',{},{running:'running',overdue:'past its expected end',failed:'failed',ok:'finished'}[last.state]+(last.note?', '+last.note:'')));
  };
  return h('section',{},h('h2',{},'Jobs, last 24 hours'),
    h('div.lane.axis',{'aria-hidden':'true'},h('span'),h('div',{},h('span',{},'24 h ago'),h('span',{},'12 h ago'),h('span',{},'now')),h('span')),
    h('div.rows',{},Object.entries(lanes).map(lane)));
}
function learningSection(){
  const l=data.learning;
  if(!l)return null;
  const max=Math.max(1,...l.weeks.flatMap(w=>[w.found,w.repeats,w.lessons])),hi=n=>'height:'+(100*n/max)+'%';
  const said=w=>'Week of '+w.start+': '+w.found+' found, '+w.repeats+' repeats, '+w.lessons+' lessons written';
  return h('section',{},h('h2',{},'Are the agents getting better?'),
    h('p.lede',{},'Each week: mistakes found, mistakes a written lesson should already have caught, and lessons written. Fewer repeats while lessons keep coming means the lessons work.'),
    h('div.weeks',{role:'img','aria-label':l.weeks.map(said).join('; ')},l.weeks.map(w=>h('div',{title:said(w)},h('i',{style:hi(w.found)}),h('i.r',{style:hi(w.repeats)}),h('i.l',{style:hi(w.lessons)})))),
    h('div.key',{},h('span',{},h('i'),'found'),h('span',{},h('i.r'),'repeats'),h('span',{},h('i.l'),'lessons written'),h('span',{},'8 weeks, oldest first')),
    kv([['Open lessons',l.open+(l.oldest_days!=null?', the oldest '+plural(l.oldest_days,'day')+' old':'')],['Repeats, last 30 days',l.repeats],
      ['Caught by hooks, last 30 days',l.hits],['Lessons checked automatically',l.enforced[0]+' of '+l.enforced[1]],
      l.make_check.length?['Repeated twice, still checked by hand',h('span',{title:l.make_check.join(', ')},plural(l.make_check.length,'lesson'))]:null,
      ...Object.entries(l.timing).map(([c,[n,m]])=>[c[0].toUpperCase()+c.slice(1)+' jobs take','x'+m+' of their estimate ('+plural(n,'job')+')'])]));
}
function machineView(){
  const m=data.machine,hl=data.health,used=m.ram_total_gb?Math.round(100*(1-m.ram_free_gb/m.ram_total_gb)):0;
  const kind=k=>data.ps.filter(r=>r.kind===k),bad=s=>/down|error|stopped/.test(s);
  const inc=data.inbox.blockers.filter(x=>x.kind==='incident');
  const timers=hl.timer&&hl.timer.folders?Object.entries(hl.timer.folders):[];
  const upkeep=['memory','skills'].flatMap(k=>Array.isArray(hl[k])?hl[k]:hl[k]&&hl[k].error?[k+': '+hl[k].error]:[]).map(x=>typeof x==='string'?x:JSON.stringify(x));
  const today=data.sessions.filter(s=>s.idle_min<1440),recent=today.filter(s=>s.idle_min<120).sort((a,b)=>a.idle_min-b.idle_min);
  const queued=timers.filter(([,t])=>{const [a,b]=t.done.split('/');return a!==b;}),empty=timers.filter(x=>!queued.includes(x)).map(([n])=>n);
  const agents=kind('agent'),svc=kind('service');
  return [
    h('h1',{},'Machine'),
    h('p.lede',{},m.ram_free_gb+' GB of '+m.ram_total_gb+' GB memory free. '+(m.active_slots||m.queued_jobs?plural(m.active_slots,'job')+' running, '+m.queued_jobs+' queued.':'No job is running.')),
    h('div.gauge'+(used>=85?'.hot':''),{role:'img','aria-label':used+'% of memory used'},h('i',{style:'width:'+used+'%'})),
    jobsSection(),
    h('div.cols',{},
      h('section',{},h('h2',{},'Capacity'),kv([
        ...Object.entries(m.disks||{}).map(([d,gb])=>['Disk '+d,gb+' GB free']),
        ['Jobs at once',Object.entries(m.effective_limits.limits).map(([k,v])=>v+' '+k).join(', ')],
        ['Kept for the system',m.effective_limits.os_reserve_gb+' GB'],
        m.env_overrides.length?['Set by environment',m.env_overrides.join(', ')]:null,
        ['Autonomy',data.config.autonomy||'defaults'],['Loop',data.config.loop||'full'],['Add-ons',data.config.modules.join(', ')||'none']])),
      svc.length||agents.length?h('section',{},h('h2',{},'Services and agents'),kv([...svc,...agents].map(r=>[r.id,[h('span',{class:bad(r.state)?'you':''},r.state.replace(/(\d{4}-\d\d-\d\dT[\d:]+)/,when)),r.detail?h('div.where',{title:r.detail},r.detail.replace(/\b([0-9a-f]{8})-[0-9a-f-]{27}\b/g,'$1')):null]]))):null,
      timers.length?h('section',{},h('h2',{},'Commit queues'),kv([...queued.map(([n,t])=>{const [a,b]=t.done.split('/');return [n,(b-a)+' waiting'+(!t.due?'':new Date(t.due)<new Date()?', due now':', next '+when(t.due))];}),
        empty.length?['Empty',empty.join(', ')]:null])):null,
      today.length?h('section',{},h('h2',{},'Sessions today'),kv([...recent.map(s=>[s.sid8,[s.cwd||'unknown folder',h('div.where',{},s.idle_min<2?'active now':'idle '+(s.idle_min<60?s.idle_min+' min':Math.round(s.idle_min/60)+' h'))]]),
        today.length>recent.length?['Idle 2 h or more',plural(today.length-recent.length,'session')]:null])):null),
    loopSection(),
    learningSection(),
    inc.length?fold('group','inc',false,['Open lessons',h('span.dim',{},inc.length)],()=>[h('p.dim',{},'Failures and review findings that still need a check or a written lesson.'),h('div.rows',{},inc.map(x=>h('div.row',{},h('span',{},x.text),h('span.where',{},x.source))))]):null,
    upkeep.length?fold('group','upkeep',false,['Notes and skills to tidy',h('span.dim',{},upkeep.length)],()=>h('div.rows',{},upkeep.map(x=>h('div.row',{},h('span.full',{},x))))):null,
    Object.entries(data.errors).map(([k,v])=>h('p.you',{},k+' could not be read: '+v)),
  ];
}

const STEPS={lints:'Read the lessons that fit before starting',speed:'Check nothing with a benchmark got slower',triage:'A triage agent sorts the findings first',untangle:'Untangle the code that was touched',learn:'Turn each mistake into a lesson',docs:'Update the docs the change made stale',last_review:'Review the fixes once more',tests:'Run lint and tests before the commit'};
const PRESETS={full:'Everything','no-triage':'No triage'},REVIEWS={panel:'Two models',self:'One model',off:'Off'};
function loopSection(){
  if(EMBED||!TOKEN)return null;
  const f=data.loop_form,d=ui.loop||{preset:f.preset,steps:f.steps},edit=(x,say)=>{ui.loop=x&&{...d,shown:null,...x};ui.loopSay=say||'';ui.loopBusy=false;render(true);};
  const picks=(name,opts,names,cur,go)=>h('div.picks',{role:'group','aria-label':name},h('span',{},name),opts.map(k=>h('button.act',{'aria-pressed':String(k===cur),'data-k':'loop:'+name+k,on:{click:()=>go(k)}},names[k]||k)));
  const send=async diff=>{
    const base=f.presets[d.preset],set=Object.keys(base).filter(k=>d.steps[k]!==base[k]).map(k=>k+'='+(d.steps[k]===true?'on':d.steps[k]===false?'off':d.steps[k]));
    ui.loopBusy=true;render(true);
    try{
      const r=await write('/api/loop',{preset:d.preset,set,...(diff?{diff}:{})});
      if(r.applied)await poll(true);
      edit(r.diff&&!r.applied?{shown:r}:null,r.applied?'Applied. New sessions use it; one already running sees it at its next status check.':r.diff?'':'This is already your loop.');
    }catch(e){edit({},'Not applied: '+e.message);}
    const go=document.querySelector('[data-k="loop:go"]');if(go)go.focus({preventScroll:true});
  };
  return fold('group','loop',false,['Your loop',h('span.dim',{},data.config.loop)],()=>[
    h('p.dim',{},'Which steps run on every change. Gates and tasks that require a step keep it.'),
    h('fieldset',{disabled:ui.loopBusy},picks('Start from',Object.keys(f.presets),PRESETS,d.preset,k=>edit({preset:k,steps:f.presets[k]})),
    picks('Review by',f.review,REVIEWS,d.steps.review,k=>edit({steps:{...d.steps,review:k}})),
    Object.keys(d.steps).filter(k=>k!=='review').map(k=>h('label.pick',{},h('input',{type:'checkbox',checked:d.steps[k],'data-k':'loop:'+k,on:{change:e=>edit({steps:{...d.steps,[k]:e.target.checked}})}}),STEPS[k]||k)),
    d.shown?[h('pre',{},d.shown.diff),d.shown.warnings.map(w=>h('p.you',{},w))]:null,
    h('div.picks',{},d.shown?h('button.act',{'data-k':'loop:go',on:{click:()=>send(d.shown.diff)}},'Apply this change'):h('button.act',{'data-k':'loop:go',on:{click:()=>send()}},'Preview the change'),h('span.dim',{role:'status'},ui.loopSay||'')))]);
}

function rail(r){
  const nm=names(),item=(href,text,cur,badges)=>h('a',{href,'aria-current':cur?'page':null,'data-k':href},h('span',{},text),badges);
  const badge=p=>{const g=byState(p);return ['running','you','ready'].filter(k=>g[k].length).slice(0,1).map(k=>h('span.n.'+k,{title:NAMES[k]},g[k].length));};
  const live=data.projects.filter(p=>badge(p).length||(r.p&&r.p.path===p.path));
  $('rail').replaceChildren(h('div.brand',{},logo(),h('b',{},'dev-loop')),
    item('#/','Now',!r.p&&r.view!=='machine'),...live.map(p=>item(link(p),nm(p),r.p&&r.p.path===p.path,badge(p))),h('hr'),
    item('#/machine','Machine',r.view==='machine'),
    h('div',{id:'foot'},h('span',{title:'Machine facts read '+when(data.generated_at)},'Updated '+clock(data.generated_at)),h('button',{'data-k':'refresh',on:{click:()=>poll(true)}},'Refresh'),
      hostModes.includes('fullscreen')&&hostMode!=='fullscreen'?h('button',{'data-k':'full',on:{click:()=>host('ui/request-display-mode',{mode:'fullscreen'})}},'Expand'):null,
      alertsButton()));
}
function alertsButton(){
  if(EMBED||!TOKEN)return null;
  const perm='Notification' in window?Notification.permission:'denied';
  const ask=async()=>{if(perm==='default')await Notification.requestPermission();};
  const flip=async on=>{
    let err='';
    try{await write('/api/quiet',{on});if(!on)await ask();}catch(e){err='Alerts could not be changed: '+e.message;}
    await poll();render(true);
    if(err)$('alert').textContent=err;
  };
  return [h('button',{'data-k':'alerts',on:{click:()=>flip(!data.quiet)},
      title:data.quiet?'Every dev-loop alert is off. Click to turn alerts back on.':'Alerts for new questions, failed or late jobs and results. Click to turn every dev-loop alert off.'},
    data.quiet?'Alerts off':'Alerts on'),
    !data.quiet&&perm==='default'?h('button',{'data-k':'allow',title:'Show these alerts on this computer\'s desktop too',on:{click:async()=>{await ask();render(true);}}},'Allow desktop alerts'):null];
}
const SEEN='devloop-alerted';
function alertsTick(){
  if(EMBED||!data||!data.alerts||!('Notification' in window))return;
  const ids=data.alerts.map(a=>a.id),raw=localStorage.getItem(SEEN),seen=new Set(raw?JSON.parse(raw):ids);
  const fresh=data.alerts.filter(a=>!seen.has(a.id));
  if(fresh.length&&!data.quiet&&Notification.permission==='granted'){
    for(const a of fresh.slice(0,3))new Notification('dev-loop',{body:a.text,tag:a.id,icon:'/icon.svg'});
    if(fresh.length>3)new Notification('dev-loop',{body:(fresh.length-3)+' more on the dashboard',tag:'more'});
  }
  localStorage.setItem(SEEN,JSON.stringify(ids));
}
async function write(path,body){
  const r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json','X-Devloop-Token':TOKEN},body:JSON.stringify(body)}),j=await r.json();
  if(!r.ok)throw new Error(j.error);
  return j;
}
function logo(){
  const NS='http://www.w3.org/2000/svg',s=document.createElementNS(NS,'svg');
  s.setAttribute('viewBox','0 0 24 24');s.setAttribute('aria-hidden','true');
  for(const [n,a] of [['path',{d:'M16.6 5.4A8 8 0 1 0 19.9 12',fill:'none',stroke:'currentColor','stroke-width':'2.6','stroke-linecap':'round'}],['circle',{cx:19.9,cy:12,r:2.6,fill:'var(--work)'}]]){
    const e=document.createElementNS(NS,n);for(const k in a)e.setAttribute(k,a[k]);s.append(e);}
  return s;
}
function render(force){
  if(!data)return;
  const r=route(),key=r.view==='machine'?JSON.stringify(data):JSON.stringify([data.projects,data.inbox,data.ps,data.t3,data.quiet]);
  if(!force&&key===seen){$('foot').firstChild.textContent='Updated '+clock(data.generated_at);return;}
  seen=key;
  const at=document.activeElement,k=at&&at.dataset.k,sel=at&&at.id==='q'?at.selectionStart:null;
  rail(r);
  $('main').replaceChildren(...[r.view==='machine'?machineView():r.p?projectView(r.p):nowView()].flat(9).filter(x=>x!=null&&x!==false));
  document.title=(r.p?names()(r.p):r.view==='machine'?'Machine':'Now')+' | dev-loop';
  const back=k&&document.querySelector('[data-k="'+CSS.escape(k)+'"]');
  if(back){back.focus({preventScroll:true});if(sel!=null)back.setSelectionRange(sel,sel);}
}

async function poll(refresh){
  clearTimeout(timer);
  try{
    if(EMBED){
      const r=await host('resources/read',{uri:'ui://devloop/dashboard'});
      data=JSON.parse(new DOMParser().parseFromString(r.contents[0].text,'text/html').getElementById('boot').textContent);render();
    }else{
      const r=await fetch('/api/snapshot'+(refresh?'?refresh=1':''),{headers:tag?{'If-None-Match':tag}:{},cache:'no-store'});
      if(r.status!==304){const j=await r.json();if(!r.ok)throw new Error(j.error);tag=r.headers.get('ETag');data=j;render();alertsTick();}
    }
    $('alert').textContent='';
  }catch(e){$('alert').textContent=e instanceof TypeError?'The dashboard has stopped. Start it again with: python tools/devloop.py dashboard':'Could not refresh: '+e.message;}
  if(!EMBED)timer=setTimeout(poll,document.hidden?60000:5000);
}

const waiting=new Map();let nextId=1;
const post=m=>window.parent.postMessage({jsonrpc:'2.0',...m},'*');
const host=(method,params)=>new Promise((ok,no)=>{const id=nextId++;waiting.set(id,{ok,no});post({id,method,params});});
function theme(c){
  if(!c)return;
  const css=document.documentElement.style,v=(c.styles&&c.styles.variables)||{};
  if(c.theme)css.colorScheme=c.theme;
  for(const [mine,theirs] of [['--ink','--color-text-primary'],['--dim','--color-text-secondary'],['--line','--color-border-primary'],['--panel','--color-background-secondary'],['--bg','--color-background-primary'],['--body','--font-sans'],['--mono','--font-mono']])if(v[theirs])css.setProperty(mine,v[theirs]);
  if(c.availableDisplayModes)hostModes=c.availableDisplayModes;
  if(c.displayMode)hostMode=c.displayMode;
}
async function embed(){
  document.documentElement.classList.add('embed');
  window.addEventListener('message',e=>{
    if(e.source!==window.parent||!e.data||e.data.jsonrpc!=='2.0')return;
    const m=e.data,w=waiting.get(m.id);
    if(w&&!m.method){waiting.delete(m.id);m.error?w.no(new Error(m.error.message)):w.ok(m.result);}
    else if(m.method==='ui/notifications/host-context-changed'){theme(m.params);render(true);}
    else if(m.method&&m.id!=null)post({id:m.id,result:{}});
  });
  const r=await host('ui/initialize',{protocolVersion:'2026-01-26',appInfo:{name:'dev-loop',version:'1'},appCapabilities:{availableDisplayModes:['inline','fullscreen']}});
  theme(r.hostContext);
  post({method:'ui/notifications/initialized',params:{}});
  new ResizeObserver(()=>post({method:'ui/notifications/size-changed',params:{height:Math.ceil($('app').getBoundingClientRect().height)}})).observe($('app'));
  render(true);
}

data=JSON.parse($('boot').textContent);
const moved=()=>{ui.q='';render(true);scrollTo(0,0);};
window.addEventListener('hashchange',moved);
// In a srcdoc frame a "#" link resolves against the host's address and would leave the page.
if(EMBED)document.addEventListener('click',e=>{const a=e.target.closest('a[href^="#"]');if(a){e.preventDefault();ui.at=a.getAttribute('href');moved();}});
document.addEventListener('keydown',e=>{if(e.key==='/'&&$('q')&&document.activeElement!==$('q')){e.preventDefault();$('q').focus();}});
render(true);
alertsTick();
if(EMBED)embed();
else{poll();document.addEventListener('visibilitychange',()=>{if(!document.hidden)poll();});}
</script>
</body>
</html>
"""
