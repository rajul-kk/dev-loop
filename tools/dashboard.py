"""Local read-only web dashboard for devloop status, inbox, tasks, agents, jobs and context.

CLI: python dashboard.py [--port 8765] [--tasks <tasks.json>] [--no-open] [--once]
"""
import argparse
import json
import sys
import time
import urllib.parse
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import agents
import brief
import dispatch
import handoffs
import loop
import onboard
import services
import slots
import stackconfig
import taskgraph

CSP = ("default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
       "connect-src 'self'; img-src 'none'; frame-ancestors 'none'")

HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>dev-loop dashboard</title>
<style>
:root{
  --bg:#0b1120;--bg2:#0f172a;--card:#131c2e;--card-hi:#182338;--bd:#243046;--bd-soft:#1c273b;
  --fg:#f1f5f9;--fg2:#cbd5e1;--muted:#7e8fa6;
  --acc:#60a5fa;--acc-bg:rgba(96,165,250,.12);--acc-bd:rgba(96,165,250,.35);
  --sky:#38bdf8;--purp:#a78bfa;--purp-bg:rgba(167,139,250,.12);
  --ok:#34d399;--ok-bg:rgba(52,211,153,.12);--ok-bd:rgba(52,211,153,.32);
  --warn:#fbbf24;--warn-bg:rgba(251,191,36,.12);
  --err:#f87171;--err-bg:rgba(248,113,113,.12);
  --mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
  --sans:system-ui,-apple-system,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;
  --r:12px;--rs:8px;
}
@media(prefers-color-scheme:light){:root{
  --bg:#f4f6fa;--bg2:#ffffff;--card:#ffffff;--card-hi:#f8fafc;--bd:#dde3ec;--bd-soft:#eaedf2;
  --fg:#0f172a;--fg2:#334155;--muted:#64748b;
  --acc:#2563eb;--acc-bg:rgba(37,99,235,.08);--acc-bd:rgba(37,99,235,.28);
  --sky:#0284c7;--purp:#7c3aed;--purp-bg:rgba(124,58,237,.08);
  --ok:#059669;--ok-bg:rgba(5,150,105,.09);--ok-bd:rgba(5,150,105,.28);
  --warn:#b45309;--warn-bg:rgba(180,83,9,.09);
  --err:#dc2626;--err-bg:rgba(220,38,38,.09);
}}
*{box-sizing:border-box}
body{margin:0;font:13.5px/1.5 var(--sans);background:var(--bg);color:var(--fg);-webkit-font-smoothing:antialiased}
.shell{max-width:1160px;margin:0 auto;padding:16px 18px 28px;display:grid;gap:14px}
header{display:flex;flex-wrap:wrap;gap:12px;align-items:center;justify-content:space-between;padding:12px 16px;background:var(--card);border:1px solid var(--bd);border-radius:var(--r)}
.brand{display:flex;align-items:center;gap:11px;min-width:0}
.logo{flex:0 0 30px;width:30px;height:30px}
.brand h1{margin:0;font-size:15.5px;font-weight:700;letter-spacing:-.2px;line-height:1.15}
.meta{display:block;font-size:11.5px;color:var(--muted);margin-top:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:440px}
.controls{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
select,button{font:inherit;font-size:12.5px;color:var(--fg);background:var(--bg2);border:1px solid var(--bd);border-radius:var(--rs);padding:6px 10px;cursor:pointer;transition:border-color .15s,background .15s,color .15s}
select{max-width:250px}
button:hover,select:hover{border-color:var(--acc-bd);background:var(--card-hi)}
.ro-pill{display:inline-flex;align-items:center;gap:6px;padding:4px 10px;border-radius:99px;background:var(--ok-bg);border:1px solid var(--ok-bd);color:var(--ok);font:600 10.5px/1 var(--mono);letter-spacing:.4px;text-transform:uppercase}
.dot{width:6px;height:6px;border-radius:50%;background:currentColor}
nav{display:inline-flex;flex-wrap:wrap;gap:4px;padding:4px;background:var(--card);border:1px solid var(--bd);border-radius:var(--r);width:fit-content;max-width:100%}
nav button{display:inline-flex;align-items:center;gap:6px;border:1px solid transparent;background:transparent;color:var(--muted);font-weight:500;padding:6px 12px;border-radius:var(--rs)}
nav button:hover{color:var(--fg);background:var(--card-hi);border-color:transparent}
nav button.active{color:var(--acc);background:var(--acc-bg);border-color:var(--acc-bd);font-weight:600}
.cnt{display:inline-block;padding:1px 6px;border-radius:99px;font:600 10.5px/1.3 var(--mono);background:var(--bd-soft);color:var(--fg2);font-variant-numeric:tabular-nums}
nav button.active .cnt{background:var(--acc-bg);color:var(--acc)}
.cnt.warn{background:var(--warn-bg);color:var(--warn)}
main{display:grid;gap:12px}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px}
.kpi{background:var(--card);border:1px solid var(--bd);border-radius:var(--r);padding:13px 15px;display:grid;gap:4px}
.kpi-label{font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.45px;color:var(--muted)}
.kpi-val{font-size:21px;font-weight:700;letter-spacing:-.4px;font-variant-numeric:tabular-nums;line-height:1.15}
.kpi-sub{font-size:11.5px;color:var(--muted)}
.bar{height:5px;border-radius:99px;background:var(--bd-soft);overflow:hidden;margin-top:4px}
.bar>i{display:block;height:100%;border-radius:99px;background:linear-gradient(90deg,var(--acc),var(--ok))}
.bar.warn>i{background:var(--warn)}.bar.err>i{background:var(--err)}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:12px}
.card{background:var(--card);border:1px solid var(--bd);border-radius:var(--r);padding:15px 16px;min-width:0}
.card.wide{grid-column:1/-1}
.card.accent-blue{border-left:3px solid var(--acc)}
.card.accent-purp{border-left:3px solid var(--purp)}
.card.accent-err{border-left:3px solid var(--err)}
.card.accent-warn{border-left:3px solid var(--warn)}
.card.accent-sky{border-left:3px solid var(--sky)}
.chead{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:10px}
.card h2{margin:0;font-size:12.5px;font-weight:700;text-transform:uppercase;letter-spacing:.45px;color:var(--fg2)}
.kv{display:grid;grid-template-columns:auto 1fr;gap:7px 14px;font-size:13px;align-items:center}
.kv>.k{color:var(--muted);font-size:12.5px}
.kv>.v{min-width:0;word-break:break-word}
.chips{display:flex;flex-wrap:wrap;gap:5px;align-items:center}
.chip{display:inline-flex;align-items:center;gap:5px;padding:2px 8px;border-radius:99px;background:var(--bg2);border:1px solid var(--bd);font:500 11.5px/1.4 var(--mono);color:var(--fg2);white-space:nowrap}
.chip.ok{background:var(--ok-bg);border-color:var(--ok-bd);color:var(--ok)}
.chip.acc{background:var(--acc-bg);border-color:var(--acc-bd);color:var(--acc)}
.chip.warn{background:var(--warn-bg);border-color:transparent;color:var(--warn)}
.chip.err{background:var(--err-bg);border-color:transparent;color:var(--err)}
.chip.purp{background:var(--purp-bg);border-color:transparent;color:var(--purp)}
.lmetrics{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:10px}
.lstat{background:var(--bg2);border:1px solid var(--bd-soft);border-radius:var(--rs);padding:7px 11px;display:grid;gap:1px}
.lstat b{font-size:14.5px;font-variant-numeric:tabular-nums}.lstat span{font-size:11px;color:var(--muted)}
.lgroup{margin-top:8px;display:grid;gap:5px}
.lgroup-t{font-size:11px;font-weight:600;color:var(--muted);text-transform:uppercase;letter-spacing:.35px}
.twrap{overflow-x:auto;margin:0 -4px;padding:0 4px}
table{width:100%;border-collapse:collapse;font-size:12.5px}
th{text-align:left;padding:7px 8px;font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.35px;color:var(--muted);border-bottom:1px solid var(--bd);white-space:nowrap}
td{text-align:left;padding:8px 8px;border-bottom:1px solid var(--bd-soft);vertical-align:middle}
tr:last-child td{border-bottom:none}
tbody tr.click{cursor:pointer}tbody tr.click:hover{background:var(--card-hi)}
td.num,th.num{text-align:right;font-variant-numeric:tabular-nums}
.pname{font-weight:600;color:var(--fg)}.ppath{display:block;font:11px/1.35 var(--mono);color:var(--muted);margin-top:1px}
pre{margin:8px 0 0;white-space:pre-wrap;word-break:break-word;font:12px/1.5 var(--mono);background:var(--bg2);border:1px solid var(--bd-soft);padding:10px 12px;border-radius:var(--rs);color:var(--fg2);max-height:360px;overflow:auto}
.empty{display:flex;align-items:center;gap:8px;padding:12px 14px;border-radius:var(--rs);background:var(--ok-bg);border:1px solid var(--ok-bd);color:var(--ok);font-weight:500}
.muted{color:var(--muted)}.ok{color:var(--ok)}.warn{color:var(--warn)}.err{color:var(--err)}
</style>
</head>
<body>
<div class="shell">
<header>
  <div class="brand">
    <svg class="logo" viewBox="0 0 36 36" aria-hidden="true">
      <defs>
        <linearGradient id="lg" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stop-color="#60a5fa"/><stop offset="100%" stop-color="#34d399"/>
        </linearGradient>
      </defs>
      <rect width="36" height="36" rx="9" fill="#0f172a" stroke="#243046" stroke-width="1.2"/>
      <path d="M 24.5 11.5 A 9.5 9.5 0 1 0 26.8 21" fill="none" stroke="url(#lg)" stroke-width="3" stroke-linecap="round"/>
      <path d="M 26.8 21 L 23.8 18.8 L 28.4 18 Z" fill="#34d399"/>
      <rect x="13.5" y="12.5" width="9" height="11" rx="1.8" fill="#182338" stroke="#64748b" stroke-width="1.2"/>
      <line x1="15.8" y1="16" x2="20.2" y2="16" stroke="#60a5fa" stroke-width="1.5" stroke-linecap="round"/>
      <line x1="15.8" y1="19.2" x2="18.8" y2="19.2" stroke="#34d399" stroke-width="1.5" stroke-linecap="round"/>
    </svg>
    <div style="min-width:0">
      <h1>dev-loop</h1>
      <small id="meta" class="meta">Loading snapshot…</small>
    </div>
  </div>
  <div class="controls">
    <select id="projSel" aria-label="Project"></select>
    <button id="refreshBtn" type="button">Refresh</button>
    <span class="ro-pill"><span class="dot"></span>read-only</span>
  </div>
</header>
<nav id="tabs">
  <button data-tab="overview" class="active" type="button">Overview</button>
  <button data-tab="inbox" type="button">Inbox</button>
  <button data-tab="tasks" type="button">Tasks</button>
  <button data-tab="ps" type="button">Running</button>
  <button data-tab="context" type="button">Context</button>
</nav>
<main id="view"></main>
</div>
<script>
const S={tab:'overview',proj:0,projects:[],overview:null,inbox:null,tasks:null,ps:null,ctx:null};
function el(t,p,c){const n=document.createElement(t);if(p)for(const[k,v]of Object.entries(p)){if(k==='class')n.className=v;else if(k==='text')n.textContent=v;else if(k==='onclick')n.onclick=v;else if(k==='title')n.title=v;else n.setAttribute(k,v);}if(c)for(const x of c)if(x!=null)n.append(typeof x==='string'?document.createTextNode(x):x);return n;}
function chip(text,tone){return el('span',{class:tone?'chip '+tone:'chip',text:String(text)});}
function card(title,children,opts){const o=opts||{};const cls=['card'];if(o.wide)cls.push('wide');if(o.accent)cls.push('accent-'+o.accent);const hd=el('div',{class:'chead'},[el('h2',{text:title}),o.right||null]);return el('section',{class:cls.join(' ')},[hd,...(Array.isArray(children)?children:[children])]);}
function kv(pairs){const g=el('div',{class:'kv'});for(const[k,v]of pairs){g.append(el('span',{class:'k',text:k}),el('div',{class:'v'},[v&&typeof v==='object'&&v.nodeType?v:document.createTextNode(v==null?'—':String(v))]));}return g;}
function table(cols,rows,opts){const o=opts||{};if(!rows.length)return el('p',{class:'muted',text:'None.'});const t=el('table');t.append(el('thead',{},[el('tr',{},cols.map(c=>el('th',{class:c.num?'num':'',text:typeof c==='string'?c:c.label})))]));const tb=el('tbody');rows.forEach((r,ri)=>{const cells=Array.isArray(r)?r:r.cells;const tr=el('tr',{class:o.onRow?'click':'',onclick:o.onRow?()=>o.onRow(ri):null});cells.forEach((v,ci)=>{const isNum=cols[ci]&&cols[ci].num;const td=el('td',{class:isNum?'num':''});if(v&&typeof v==='object'&&v.nodeType)td.append(v);else td.textContent=v==null?'—':String(v);tr.append(td);});tb.append(tr);});t.append(tb);return el('div',{class:'twrap'},[t]);}
function setTabBadge(id,val,warn){const b=document.querySelector('#tabs button[data-tab="'+id+'"]');if(!b)return;const old=b.querySelector('.cnt');if(old)old.remove();if(val!=null&&val!==0)b.append(el('span',{class:warn?'cnt warn':'cnt',text:String(val)}));}
function updateBadges(){const inb=S.inbox;const inbN=inb?['approvals','decisions','blockers','budgets','flags','errors'].reduce((a,k)=>a+(inb[k]||[]).length,0):0;setTabBadge('inbox',inbN,inbN>0);const tk=S.tasks&&!S.tasks.error?Object.values(S.tasks.tasks||{}).filter(v=>v.status==='todo'||v.status==='running').length:0;setTabBadge('tasks',tk,false);setTabBadge('ps',S.ps?(S.ps.rows||[]).length:0,false);}
function parseLearning(line){if(!line)return null;const parts=line.split('|').map(s=>s.trim()).filter(Boolean);const stats=[],checks=[],timings=[];for(const p of parts){let m;if((m=p.match(/^(\d+)\s+open(?:\s*\(oldest\s+([^)]+)\))?/)))stats.push([m[1],'Open incidents'+(m[2]?' ('+m[2]+')':'')]);else if((m=p.match(/^repeats\s+30\s*d:\s*(\d+)/)))stats.push([m[1],'Repeats (30d)']);else if((m=p.match(/^hook hits\s+30\s*d:\s*(\d+)/)))stats.push([m[1],'Hook hits (30d)']);else if((m=p.match(/^enforced\s+(\d+\/\d+)/)))stats.push([m[1],'Enforced lints']);else if((m=p.match(/^make a check:\s*(.+)/)))checks.push(...m[1].split(',').map(x=>x.trim()).filter(Boolean));else if((m=p.match(/^(\w+)\s+jobs\s+actual\/expected\s+x([0-9.]+)\s*\(n=(\d+)\)/)))timings.push(m[1]+' ×'+m[2]+' (n='+m[3]+')');else stats.push([p,'Note']);}return{stats,checks,timings};}
async function get(u){const r=await fetch(u);if(!r.ok)throw new Error(r.status+' '+await r.text());return r.json();}
async function load(force){
  const q=force?'?refresh=1':'';
  const [ov,inb,ps]=await Promise.all([get('/api/overview'+q),get('/api/inbox'),get('/api/ps'+q)]);
  S.overview=ov;S.inbox=inb;S.ps=ps;S.projects=ov.detect.projects||[];
  const sel=document.getElementById('projSel');sel.replaceChildren();
  if(!S.projects.length)sel.append(el('option',{value:'0',text:'No projects'}));
  S.projects.forEach((p,i)=>{const o=el('option',{value:String(i),text:p.name});o.title=p.path;if(i===S.proj)o.selected=true;sel.append(o);});
  if(S.proj>=S.projects.length)S.proj=0;
  if(S.projects.length){const [tk,cx]=await Promise.all([get('/api/tasks?project='+S.proj),get('/api/context?project='+S.proj)]);S.tasks=tk;S.ctx=cx;}
  document.getElementById('meta').textContent='Updated '+ov.generated_at.replace('T',' ')+' · '+(ov.ext_enabled?'orchestration-ext':'core only')+' · autonomy: '+(ov.detect.config.autonomy||'unset');
  updateBadges();
  render();
}
function renderOverview(){
  const d=S.overview.detect,m=d.machine,c=d.config,st=S.overview.status;
  const usedRam=m.ram_total_gb?Math.max(0,Math.min(100,Math.round(((m.ram_total_gb-m.ram_free_gb)/m.ram_total_gb)*100))):0;
  const ramTone=usedRam>=85?'err':usedRam>=70?'warn':'';
  const openTotal=d.projects.reduce((a,p)=>a+(p.open_tasks||0),0);
  const orchTotal=d.projects.filter(p=>p.in_orchestration).length;
  const flagsN=Array.isArray(st.flags)?st.flags.length:0;
  const hoN=Array.isArray(st.handoffs)?st.handoffs.length:0;
  const downN=Array.isArray(st.agents)?st.agents.length:0;
  const resumeN=Array.isArray(st.resume)?st.resume.length:0;
  const kpis=el('div',{class:'kpis'},[
    el('div',{class:'kpi'},[el('span',{class:'kpi-label',text:'RAM free'}),el('span',{class:'kpi-val',text:m.ram_free_gb+' GB'}),el('span',{class:'kpi-sub',text:'of '+m.ram_total_gb+' GB · '+usedRam+'% used'}),el('div',{class:'bar'+(ramTone?' '+ramTone:'')},[el('i',{style:'width:'+usedRam+'%'})])]),
    el('div',{class:'kpi'},[el('span',{class:'kpi-label',text:'Open tasks'}),el('span',{class:'kpi-val',text:String(openTotal)}),el('span',{class:'kpi-sub',text:'across '+d.projects.length+' project'+(d.projects.length===1?'':'s')})]),
    el('div',{class:'kpi'},[el('span',{class:'kpi-label',text:'Attention'}),el('span',{class:'kpi-val'+(flagsN+hoN+downN?' warn':' ok'),text:String(flagsN+hoN+downN)}),el('span',{class:'kpi-sub',text:flagsN+' flags · '+hoN+' handoffs · '+downN+' down'})]),
    el('div',{class:'kpi'},[el('span',{class:'kpi-label',text:'Projects'}),el('span',{class:'kpi-val',text:String(d.projects.length)}),el('span',{class:'kpi-sub',text:orchTotal+' opted into ext · '+resumeN+' idle due'})]),
  ]);
  const modChips=c.modules.length?el('div',{class:'chips'},c.modules.map(x=>chip(x,'acc'))):chip('core only');
  const lim=m.effective_limits.limits||{};
  const slotChips=el('div',{class:'chips'},Object.entries(lim).map(([k,v])=>chip(k+': '+v,'acc')));
  const g=el('div',{class:'grid'},[
    card('Configuration',kv([
      ['Status',chip(c.configured?'configured':'unconfigured',c.configured?'ok':'warn')],
      ['Autonomy',chip(c.autonomy||'unset (defaults)',c.autonomy?'acc':'')],
      ['Modules',modChips],
      ['Extension',chip(c.ext_installed?'installed':'off',c.ext_installed?'ok':'')],
      ['Staged',chip(c.is_staged_release?'yes':'no',c.is_staged_release?'acc':'')],
    ])),
    card('Machine & Limits',kv([
      ['Platform',m.os+' · Python '+m.python+' · '+m.cpus+' CPUs'],
      ['Slots',slotChips],
      ['RAM reserve',m.effective_limits.os_reserve_gb+' GB (margin '+m.effective_limits.margin_gb+' GB)'],
      ['Env overrides',m.env_overrides.length?el('div',{class:'chips'},m.env_overrides.map(x=>chip(x,'warn'))):chip('none','ok')],
      ['Queue',m.active_slots+' active · '+m.queued_jobs+' queued'],
    ])),
  ]);
  const lp=st.learning&&st.learning.line?parseLearning(st.learning.line):null;
  const learnKids=[];
  if(lp){
    learnKids.push(el('div',{class:'lmetrics'},lp.stats.map(([v,lbl])=>el('div',{class:'lstat'},[el('b',{text:v}),el('span',{text:lbl})]))));
    if(lp.checks.length)learnKids.push(el('div',{class:'lgroup'},[el('span',{class:'lgroup-t',text:'Suggested checks ('+lp.checks.length+')'}),el('div',{class:'chips'},lp.checks.map(x=>chip(x,'warn')))]));
    if(lp.timings.length)learnKids.push(el('div',{class:'lgroup'},[el('span',{class:'lgroup-t',text:'Job runtime actual / expected'}),el('div',{class:'chips'},lp.timings.map(x=>chip(x,'acc')))]));
  } else {
    learnKids.push(el('p',{class:'muted',text:st.learning&&st.learning.error||'No learning summary.'}));
  }
  const learnCard=card('Learning & Calibration',learnKids,{wide:true});
  const projs=card('Projects',table(
    ['Project',{label:'Tasks',num:false},{label:'Ext',num:false},{label:'Open',num:true},{label:'Claims',num:true}],
    d.projects.map(p=>[
      el('div',{},[el('span',{class:'pname',text:p.name}),el('span',{class:'ppath',text:p.path})]),
      chip(p.has_tasks?'yes':'no',p.has_tasks?'ok':''),
      chip(p.in_orchestration?'on':'off',p.in_orchestration?'acc':''),
      String(p.open_tasks||0),
      String((p.live_claims||[]).length),
    ]),
    {onRow:async idx=>{S.proj=idx;document.getElementById('projSel').value=String(idx);S.tab='tasks';for(const b of document.querySelectorAll('#tabs button'))b.classList.toggle('active',b.dataset.tab==='tasks');try{const[tk,cx]=await Promise.all([get('/api/tasks?project='+idx),get('/api/context?project='+idx)]);S.tasks=tk;S.ctx=cx;updateBadges();render();}catch(err){document.getElementById('view').replaceChildren(card('Error',el('p',{class:'err',text:err.message})));}}}
  ),{wide:true,right:el('span',{class:'muted',text:'click a row for tasks'})});
  return [kpis,g,learnCard,projs];
}
function renderInbox(){
  const inb=S.inbox,out=[];
  const accents={approvals:'blue',decisions:'purp',blockers:'err',budgets:'warn',flags:'sky',errors:'err'};
  const labels={approvals:'Approvals',decisions:'Decisions',blockers:'Blockers',budgets:'Budgets',flags:'Active Flags',errors:'Source Errors'};
  for(const k of ['approvals','decisions','blockers','budgets','flags','errors']){
    const rows=inb[k]||[];
    if(rows.length)out.push(card(labels[k],table(['Kind','Source','Detail'],rows.map(x=>[chip(x.kind,accents[k]==='blue'?'acc':accents[k]),x.source,x.text])),{accent:accents[k],right:chip(rows.length,accents[k]==='blue'?'acc':accents[k])}));
  }
  if(!out.length)out.push(card('Inbox',el('div',{class:'empty'},[el('span',{class:'dot'}),el('span',{text:'All clear — no open approvals, decisions, blockers, or alerts.'})]),{right:chip(inb.scope)}));
  else out.unshift(el('div',{class:'chips'},[chip('Scope: '+inb.scope,'acc')]));
  return out;
}
function renderTasks(){
  if(!S.tasks)return [card('Tasks',el('p',{class:'muted',text:'No project selected.'}))];
  if(S.tasks.error)return [card('Tasks',el('p',{class:'err',text:S.tasks.error}),{accent:'err'})];
  const t=S.tasks;
  const tone=s=>s==='done'?'ok':s==='running'?'acc':s==='dropped'?'warn':'';
  const rows=Object.entries(t.tasks||{}).map(([id,v])=>[
    el('span',{class:'pname',text:id}),
    chip(v.status||'todo',tone(v.status)),
    v.owner||'agent',
    (v.deps||[]).length?el('div',{class:'chips'},v.deps.map(d=>chip(d))):el('span',{class:'muted',text:'—'}),
    v.claim?chip(v.claim.agent,'purp'):el('span',{class:'muted',text:'—'}),
    v.what||'',
  ]);
  const wavesEl=(t.waves||[]).length?el('div',{class:'chips'},t.waves.map((w,i)=>chip('W'+(i+1)+': '+w.join(', '),'acc'))):chip('none');
  const clashEl=(t.clashes||[]).length?el('div',{class:'chips'},t.clashes.map(c=>chip(c.resource+': '+c.tasks.join(', '),'warn'))):chip('none','ok');
  const probEl=(t.problems||[]).length?el('div',{class:'chips'},t.problems.map(p=>chip(p,'err'))):chip('clean','ok');
  return [
    card('Plan',kv([
      ['Project',el('span',{class:'ppath',text:t.project})],
      ['Ready',t.ready.length?el('div',{class:'chips'},t.ready.map(r=>chip(r,'ok'))):chip('none')],
      ['Waves',wavesEl],
      ['Clashes',clashEl],
      ['Checks',probEl],
    ])),
    card('Tasks',table(['ID','Status','Owner','Deps','Claim','Description'],rows),{right:chip(rows.length+' total')}),
  ];
}
function renderPs(){
  const tone=s=>/error|down|expired/i.test(s)?'err':/overdue|waiting|paused/i.test(s)?'warn':/service|running|alive/i.test(s)?'ok':'';
  const rows=(S.ps.rows||[]).map(r=>[chip(r.kind,'acc'),r.id,r.project||'—',chip(r.state,tone(r.state)),r.detail||'']);
  return [card('Running & Registered',table(['Kind','ID','Project','State','Detail'],rows),{right:chip(S.ps.scope)})];
}
function renderContext(){
  if(!S.ctx)return [card('Context',el('p',{class:'muted',text:'No project selected.'}))];
  const owners=S.ctx.owner_lines||[];
  return [
    card('Handoff',el('div',{},[
      el('div',{class:'chips',style:'margin-bottom:6px'},[chip('age: '+(S.ctx.handoff_age||'absent')),chip('owner lines: '+owners.length,owners.length?'warn':'ok')]),
      el('pre',{text:S.ctx.handoff_preview||'No handoff.md'}),
    ]),{right:el('span',{class:'ppath',text:S.ctx.project})}),
    card('Recent context.md',el('pre',{text:(S.ctx.context_tail||[]).join('\n')||'No context.md'})),
    card('Recent decisions.md',el('pre',{text:(S.ctx.decisions_tail||[]).join('\n')||'No decisions.md'})),
  ];
}
function render(){
  const v=document.getElementById('view');v.replaceChildren();
  const nodes=S.tab==='overview'?renderOverview():S.tab==='inbox'?renderInbox():S.tab==='tasks'?renderTasks():S.tab==='ps'?renderPs():renderContext();
  for(const n of nodes)v.append(n);
}
document.getElementById('tabs').onclick=e=>{const btn=e.target.closest('button[data-tab]');if(btn){S.tab=btn.dataset.tab;for(const b of document.querySelectorAll('#tabs button'))b.classList.toggle('active',b===btn);render();}};
document.getElementById('projSel').onchange=async e=>{try{S.proj=Number(e.target.value)||0;if(S.projects.length){const[tk,cx]=await Promise.all([get('/api/tasks?project='+S.proj),get('/api/context?project='+S.proj)]);S.tasks=tk;S.ctx=cx;}updateBadges();render();}catch(err){document.getElementById('view').replaceChildren(card('Error',el('p',{class:'err',text:err.message}),{accent:'err'}));}};
document.getElementById('refreshBtn').onclick=()=>load(true).catch(err=>{document.getElementById('view').replaceChildren(card('Error',el('p',{class:'err',text:err.message}),{accent:'err'}));});
load(false).catch(err=>{document.getElementById('view').replaceChildren(card('Error',el('p',{class:'err',text:err.message}),{accent:'err'}));});
</script>
</body>
</html>
"""


def _safe_cfg_summary(cfg):
    return {
        "autonomy": cfg.get("autonomy", ""),
        "modules": list(cfg.get("modules", [])),
        "orchestration": list(cfg.get("orchestration", [])),
        "notify_configured": bool(cfg.get("notify")),
        "resume_cmd_configured": bool(cfg.get("resume_cmd")),
        "resume_env_configured": bool(cfg.get("resume_env")),
        "block_hand_pushes": bool(cfg.get("block_hand_pushes")),
        "quiet_hours": list(cfg.get("quiet_hours", [])),
    }


def _core_ps_rows(now):
    rows = []
    sources = [
        ("agents", lambda: [("agent", n, "", f"down until {downs[n]['until']}" if n in downs else "in service",
                             f"{', '.join(e['roles'])} via {e['channel'] or '?'}")
                            for downs in [agents.downs(now)] for n, e in sorted(agents.registry().items())]),
        ("handoffs", lambda: [("handoff", h, "", handoffs.state(x, now),
                               f"{x['agent']} {x['kind']}" + (f" for {x['task']}" if x.get("task") else ""))
                              for h, x in sorted(handoffs.load().items()) if x["state"] in handoffs.OPEN]),
        ("jobs", lambda: [("job", h["job"], "", h.get("stale", "overdue, reserved" if h.get("overdue") else "running"),
                           f"{h['cls']} slot {h['id']}, {h['ram_gb']:g} GB")
                          for h in slots.holders(slots.ROOT, prune=False)]),
        ("queue", lambda: [("queued", t["job"], "", "waiting", f"{t['cls']} {t['ram_gb']:g} GB")
                           for t in dispatch.waiting(slots.ROOT)]),
        ("services", lambda: [("service", n, "", s, "") for n, s in sorted(services.view(now).items())]),
    ]
    for name, fn in sources:
        try:
            rows.extend(fn())
        except Exception as exc:  # noqa: BLE001
            rows.append(("error", name, "", "error", f"{type(exc).__name__}: {exc}"))
    return [{"kind": r[0], "id": r[1], "project": r[2], "state": r[3], "detail": r[4]} for r in rows]


class State:
    """Shared read-only snapshot builder with cached process discovery for the HTTP handler."""

    def __init__(self, tasks_path=None):
        self.tasks_path = tasks_path or stackconfig.CFG["tasks"]
        self._cache = {}

    def _detect(self, refresh=False):
        now_t = time.monotonic()
        hit = self._cache.get("detect")
        if not refresh and hit and now_t - hit[0] < 15:
            return hit[1]
        data = onboard.detect(include_processes=refresh)
        self._cache["detect"] = (now_t, data)
        return data

    def projects(self, refresh=False):
        return self._detect(refresh)["projects"]

    def _project_at(self, idx_str):
        projs = self.projects(False)
        try:
            idx = int(idx_str)
        except (TypeError, ValueError):
            raise ValueError("project must be an integer index") from None
        if not (0 <= idx < len(projs)):
            raise IndexError(f"project index {idx} out of range (0..{max(0, len(projs) - 1)})")
        return projs[idx]

    def overview(self, refresh=False):
        cfg = stackconfig.load()
        det = self._detect(refresh)
        args = argparse.Namespace(tasks=self.tasks_path, json=True)
        st = loop.status(args, scan=False)
        return {
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "ext_enabled": stackconfig.ext_on(Path(self.tasks_path).parent if self.tasks_path else None),
            "config_summary": _safe_cfg_summary(cfg),
            "detect": det,
            "status": st,
        }

    def inbox(self):
        now = datetime.now()
        if stackconfig.ext_tools() and stackconfig.CFG["orchestration"]:
            import inbox as ext_inbox
            return ext_inbox.structured(now)
        paths = [Path(self.tasks_path)] if self.tasks_path and Path(self.tasks_path).is_file() else []
        _, buckets, _ = loop.core_inbox_items(paths, now)
        extra = loop.core_blockers(paths, now)
        return {
            "scope": f"core ({paths[0].parent.as_posix() if paths else 'no default tasks.json'})",
            "approvals": buckets["approvals"],
            "decisions": buckets["decisions"],
            "blockers": buckets["blockers"] + extra["blockers"],
            "budgets": [],
            "flags": extra["flags"],
            "errors": buckets["errors"] + extra["errors"],
        }

    def ps(self):
        if stackconfig.ext_tools() and stackconfig.CFG["orchestration"]:
            import ps as ext_ps
            rs = ext_ps.rows(datetime.now())
            return {"scope": "orchestration-ext",
                    "rows": [{"kind": r[0], "id": r[1], "project": r[2], "state": r[3], "detail": r[4]} for r in rs]}
        return {"scope": "core", "rows": _core_ps_rows(datetime.now())}

    def tasks_view(self, idx_str):
        proj = self._project_at(idx_str)
        graph = Path(proj["path"]) / "tasks.json"
        if not graph.is_file():
            return {"project": proj["path"], "error": "no tasks.json in this project"}
        try:
            doc = taskgraph.load_doc(graph)
            t = doc["tasks"]
            waves, stuck = taskgraph.waves(t)
            clash_rows = [{"resource": r, "tasks": sorted(ts)}
                          for r, ts in (taskgraph.clashes(t, waves[0]) if waves else {}).items()]
            return {
                "project": proj["path"],
                "problems": taskgraph.check(t) + taskgraph.ambition_problems(doc),
                "ready": taskgraph.ready(t),
                "waves": waves,
                "stuck": stuck,
                "clashes": clash_rows,
                "ambitions": taskgraph.ambition_view(doc),
                "tasks": t,
            }
        except (OSError, ValueError, KeyError, TypeError) as exc:
            return {"project": proj["path"], "error": f"{type(exc).__name__}: {exc}"}

    def context_view(self, idx_str, task_id=None):
        proj = self._project_at(idx_str)
        p = Path(proj["path"])
        handoff = p / "handoff.md"
        ctx = p / "context.md"
        dec = p / "decisions.md"
        h_text = handoff.read_text(encoding="utf-8", errors="replace") if handoff.is_file() else ""
        h_age = f"{round((time.time() - handoff.stat().st_mtime) / 60)} min" if handoff.is_file() else None
        out = {
            "project": proj["path"],
            "handoff_age": h_age,
            "owner_lines": [ln[7:].strip() for ln in h_text.splitlines() if ln.startswith("Owner: ") and ln[7:].strip()],
            "handoff_preview": "\n".join(h_text.splitlines()[:40]),
            "context_tail": ctx.read_text(encoding="utf-8", errors="replace").splitlines()[-40:] if ctx.is_file() else [],
            "decisions_tail": dec.read_text(encoding="utf-8", errors="replace").splitlines()[-15:] if dec.is_file() else [],
        }
        if task_id:
            graph = p / "tasks.json"
            if not graph.is_file():
                out["brief_error"] = "no tasks.json"
            else:
                out["brief"] = brief.brief(graph, task_id)
        return out


def make_handler(state):
    """Build a read-only HTTP request handler bound to `state`."""
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):  # noqa: A002
            return

        def _headers(self, code, ctype, length):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(length))
            self.send_header("Content-Security-Policy", CSP)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()

        def _send(self, code, ctype, body, head_only=False):
            data = body if isinstance(body, bytes) else body.encode("utf-8")
            self._headers(code, ctype, len(data))
            if not head_only:
                self.wfile.write(data)

        def _json(self, code, obj, head_only=False):
            self._send(code, "application/json; charset=utf-8", json.dumps(obj, allow_nan=False, default=str), head_only)

        def _dispatch(self, head_only=False):
            parsed = urllib.parse.urlparse(self.path)
            qs = urllib.parse.parse_qs(parsed.query)
            refresh = qs.get("refresh", ["0"])[0] == "1"
            try:
                if parsed.path in ("/", "/index.html"):
                    return self._send(200, "text/html; charset=utf-8", HTML, head_only)
                if parsed.path == "/api/overview":
                    return self._json(200, state.overview(refresh), head_only)
                if parsed.path == "/api/inbox":
                    return self._json(200, state.inbox(), head_only)
                if parsed.path == "/api/ps":
                    return self._json(200, state.ps(), head_only)
                if parsed.path == "/api/tasks":
                    return self._json(200, state.tasks_view(qs.get("project", ["0"])[0]), head_only)
                if parsed.path == "/api/context":
                    tid = qs.get("task", [None])[0]
                    return self._json(200, state.context_view(qs.get("project", ["0"])[0], tid), head_only)
                return self._json(404, {"error": "not found"}, head_only)
            except (ValueError, IndexError, SystemExit) as exc:
                return self._json(400, {"error": str(exc)}, head_only)
            except Exception as exc:  # noqa: BLE001
                return self._json(500, {"error": f"{type(exc).__name__}: {exc}"}, head_only)

        def do_GET(self):
            self._dispatch(False)

        def do_HEAD(self):
            self._dispatch(True)

        def _deny(self):
            self._json(405, {"error": "read-only dashboard"})

        do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = _deny

    return Handler


def main(argv=None):
    ap = argparse.ArgumentParser(prog="dashboard.py", description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--tasks", default=None)
    ap.add_argument("--no-open", action="store_true")
    ap.add_argument("--once", action="store_true")
    a = ap.parse_args(argv)
    state = State(a.tasks)
    if a.once:
        print(json.dumps({"overview": state.overview(False), "inbox": state.inbox()}, indent=2, allow_nan=False, default=str))
        return 0
    server = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(state))
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(url, flush=True)
    if not a.no_open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
