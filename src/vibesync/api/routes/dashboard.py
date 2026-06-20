"""Mission Control: dashboard web en vivo servido por el propio VibeSync.

Se sirve en `/` y `/dashboard` (HTML público; el JS se autentica con un token).
Sondea /metrics, /audit y /sync/pending y abre el WebSocket para toasts en vivo.
"""
from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

router = APIRouter(tags=["dashboard"])

_HTML = r"""<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>VibeSync · Mission Control</title>
<style>
:root{--bg:#0d1117;--panel:#161b22;--panel2:#1c2128;--bd:#30363d;--tx:#e6edf3;--mut:#8b949e;
--teal:#2dd4bf;--amber:#f5a623;--red:#f85149;--green:#3fb950;--purple:#a371f7;--blue:#58a6ff}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--tx);
font:14px/1.5 -apple-system,Segoe UI,Roboto,Arial,sans-serif}
header{display:flex;align-items:center;gap:10px;padding:12px 18px;background:var(--panel);
border-bottom:1px solid var(--bd)}
.dia{width:16px;height:16px;background:var(--teal);transform:rotate(45deg);border-radius:3px}
h1{font-size:16px;margin:0;font-weight:700}.muted{color:var(--mut)}.sp{flex:1}
.live{display:flex;align-items:center;gap:6px;color:var(--green);font-size:12px}
.dot{width:8px;height:8px;border-radius:50%;background:var(--green);animation:p 1.4s infinite}
@keyframes p{0%,100%{opacity:.4}50%{opacity:1}}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:14px;padding:14px;max-width:1100px;margin:auto}
.panel{background:var(--panel);border:1px solid var(--bd);border-radius:12px;padding:14px}
.lbl{font-size:11px;font-weight:700;letter-spacing:.04em;color:var(--mut);margin-bottom:10px}
.big{font:700 30px ui-monospace,Menlo,monospace}.teal{color:var(--teal)}.amber{color:var(--amber)}
.row{display:flex;align-items:center;gap:8px;padding:6px 0;border-top:1px solid var(--panel2);font:12px ui-monospace,Menlo,monospace}
.row:first-child{border-top:0}.bd{width:8px;height:8px;border-radius:50%;flex:none}
.span2{grid-column:1/3}.kpis{display:flex;gap:28px;align-items:flex-end}
.tok{padding:40px;text-align:center}.tok input{padding:10px;width:60%;background:#0b0e13;color:var(--tx);
border:1px solid var(--bd);border-radius:8px;font:13px ui-monospace,monospace}
.tok button{padding:10px 16px;margin-left:8px;background:var(--teal);border:0;border-radius:8px;font-weight:700;cursor:pointer}
.pill{font:700 10px sans-serif;padding:2px 8px;border-radius:9px;border:1px solid}
.btn{float:right;background:var(--panel2);color:var(--amber);border:1px solid var(--amber);
border-radius:7px;padding:2px 10px;font:700 11px sans-serif;cursor:pointer}
#toast{position:fixed;right:16px;bottom:16px;display:flex;flex-direction:column;gap:8px}
.toast{background:var(--panel);border:1px solid var(--bd);border-left:3px solid var(--amber);
padding:10px 14px;border-radius:8px;max-width:340px;font-size:13px;animation:in .2s}
@keyframes in{from{transform:translateY(8px);opacity:0}}
</style></head><body>
<header><div class="dia"></div><h1>VibeSync <span class="muted" style="font-weight:400">· Mission Control</span></h1>
<div class="sp"></div><div class="live"><span class="dot"></span><span id="conn">conectando…</span></div></header>
<div id="setup" class="tok" style="display:none">
  <p class="muted">Pega un token de VibeSync (o abre la URL que imprime <code>vibesync-host</code>).</p>
  <input id="tk" placeholder="Bearer token…"><button onclick="saveTok()">Conectar</button>
</div>
<div id="app" class="grid" style="display:none">
  <div class="panel"><div class="lbl">ÁRBOL DE ESTADO · COSTO (FinOps)</div>
    <div class="kpis"><div><div class="muted" style="font:12px monospace">trunk</div><div class="big teal" id="ver">v0</div></div>
    <div><div class="muted" style="font:12px monospace">costo multi-modelo</div><div class="big amber" id="cost">$0.00</div></div></div>
    <div id="projs" style="margin-top:12px"></div></div>
  <div class="panel"><div class="lbl">DECISIONES PENDIENTES (guardrails / colisiones)</div><div id="pending"></div></div>
  <div class="panel span2"><div class="lbl">ACTIVIDAD EN TIEMPO REAL</div><div id="feed"></div></div>
  <div class="panel span2"><div class="lbl">HISTORIAL · TIME-TRAVEL <button id="undoBtn" class="btn">&#8617; Undo último</button></div><div id="history"></div></div>
  <div class="panel span2"><div class="lbl">MAPA DEL PROYECTO · context graph (memoria · ahorro de tokens)</div><div id="graph"></div></div>
</div>
<div id="toast"></div>
<script>
const COL={ok:"var(--green)",committed:"var(--green)",accepted:"var(--blue)",rejected:"var(--red)",
escalate:"var(--amber)",conflict:"var(--amber)",locked:"var(--amber)",released:"var(--mut)"};
let TOKEN=new URLSearchParams(location.search).get("token")||localStorage.getItem("vs_tok");
function saveTok(){TOKEN=document.getElementById("tk").value.trim();localStorage.setItem("vs_tok",TOKEN);location.search="";}
function h(){return{Authorization:"Bearer "+TOKEN}}
async function jget(p){const r=await fetch(p,{headers:h()});if(!r.ok)throw new Error(r.status);return r.json()}
function el(t,c,html){const e=document.createElement(t);if(c)e.className=c;if(html!=null)e.innerHTML=html;return e}
function toast(msg,color){const t=el("div","toast");t.style.borderLeftColor=color||"var(--amber)";t.textContent=msg;
  document.getElementById("toast").appendChild(t);setTimeout(()=>t.remove(),6000)}
function render(m,audit,pending){
  document.getElementById("ver").textContent="v"+(m.root_version||0);
  let total=0;for(const k in m.cost)total+=m.cost[k].usd;document.getElementById("cost").textContent="$"+total.toFixed(2);
  const pj=document.getElementById("projs");pj.innerHTML="";
  (m.projects||[]).forEach(p=>{const conns=(m.connections||{})[p.project_id]||0;
    pj.appendChild(el("div","row","<span class='bd' style='background:var(--teal)'></span>"+p.name+
      " <span class='muted'>· v"+p.version+" · "+(p.head_commit||"—")+" · "+conns+" IDE</span>"))});
  const fd=document.getElementById("feed");fd.innerHTML="";
  (audit.records||[]).slice(-12).reverse().forEach(r=>{const c=COL[r.outcome]||"var(--mut)";
    fd.appendChild(el("div","row","<span class='bd' style='background:"+c+"'></span><b>"+r.subject+
      "</b>&nbsp;"+r.action+"&nbsp;<span class='muted'>"+(r.paths||[]).join(", ")+"</span>&nbsp;→ "+
      "<span style='color:"+c+"'>"+r.outcome+"</span>"))});
  const pn=document.getElementById("pending");pn.innerHTML="";
  const items=(pending.pending||[]);if(!items.length)pn.appendChild(el("div","muted",null,)).textContent="Sin pendientes ✓";
  items.forEach(u=>pn.appendChild(el("div","row","<span class='bd' style='background:var(--amber)'></span>"+
    "<span class='pill' style='color:var(--amber);border-color:var(--amber)'>"+u.kind+"</span>&nbsp;"+u.reason)));
}
function renderHistory(h){const hp=document.getElementById("history");if(!hp)return;hp.innerHTML="";
  const cs=(h.commits||[]).slice().reverse();
  if(!cs.length){hp.appendChild(el("div","muted")).textContent="Sin commits aún";return;}
  cs.forEach(c=>hp.appendChild(el("div","row","<span class='bd' style='background:var(--blue)'></span>"+
    "<b>v"+c.version+"</b>&nbsp;<span class='muted'>"+c.actor+"</span>&nbsp;"+(c.paths||[]).join(", ")+
    "&nbsp;<span class='muted'>· "+(c.message||"")+"</span>")));}
async function undo(){try{const r=await fetch("/history/undo",{method:"POST",headers:h()});
  if(r.ok){toast("↶ Undo aplicado","var(--blue)");tick();}else{toast("Undo: "+r.status,"var(--red)");}
}catch(e){toast("Undo falló: "+e.message,"var(--red)");}}
function renderGraph(g){const gp=document.getElementById("graph");if(!gp)return;gp.innerHTML="";
  const st=g.stats||{};
  gp.appendChild(el("div","muted","<b style='color:var(--teal)'>"+(st.files||0)+"</b> archivos · "+
    "<b style='color:var(--purple)'>"+(st.symbols||0)+"</b> símbolos · "+
    "<b style='color:var(--blue)'>"+(st.notes||0)+"</b> notas · "+
    "<b style='color:var(--green)'>"+(st.commits||0)+"</b> commits"));
  (g.nodes||[]).filter(n=>n.type==="file").slice(0,12).forEach(n=>
    gp.appendChild(el("div","row","<span class='bd' style='background:var(--teal)'></span>"+
      n.label+"&nbsp;<span class='muted'>· "+(n.symbols||0)+" símbolos</span>")));}
async function tick(){try{
  const [m,a,p,hh,g]=await Promise.all([jget("/metrics"),jget("/audit?limit=12").catch(()=>({records:[]})),
    jget("/sync/pending").catch(()=>({pending:[]})),jget("/history?limit=8").catch(()=>({commits:[]})),
    jget("/graph").catch(()=>({nodes:[],stats:{}}))]);
  render(m,a,p);renderHistory(hh);renderGraph(g);document.getElementById("conn").textContent="en vivo";
}catch(e){document.getElementById("conn").textContent="sin conexión ("+e.message+")"}}
function ws(){try{const u=(location.protocol==="https:"?"wss":"ws")+"://"+location.host+"/ws/agents?token="+TOKEN;
  const s=new WebSocket(u);
  s.onmessage=ev=>{const m=JSON.parse(ev.data);
    if(m.type==="collision_alert"){toast("⚠ Colisión: "+(m.payload.paths||[]).join(", ")+" ("+m.payload.by+")","var(--red)");tick()}
    else if(m.type==="git_update"){toast("↻ "+m.payload.project_id+" → "+m.payload.commit+" (auto-sync)","var(--teal)");tick()}
    else if(m.type==="activity"||m.type==="state_update"){tick()}};
  s.onclose=()=>setTimeout(ws,3000);}catch(e){}}
if(!TOKEN){document.getElementById("setup").style.display="block";}
else{document.getElementById("app").style.display="grid";
  document.getElementById("undoBtn").addEventListener("click",undo);
  tick();setInterval(tick,1500);ws();}
</script></body></html>"""


@router.get("/", response_class=HTMLResponse)
@router.get("/dashboard", response_class=HTMLResponse)
def dashboard() -> HTMLResponse:
    return HTMLResponse(_HTML)
