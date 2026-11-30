"""解碼結果 → 單一自含 HTML（`vacant trace export --html`）；`vacant watch` 共用同一套渲染。

設計：`docs/research/RECORD_DECODER_DESIGN_20261130.md` B6。
承重的地方：
- **不需伺服器、不載任何外部資源**：CSS／JS 都內嵌；CSP `default-src 'none'`；資料放在
  `<script type="application/json">`，渲染只用 `textContent`（紀錄內容不會變成 HTML）。
- 紀錄文字裡的網址在輸出前**去活化**（`http://` → `http[:]//`），檔案裡不留任何可點、可載的外部 URL。
- 主角是回合卡片（這一步有沒有被查、過不過、退回後改了什麼）；點開看事件列，再點開看原始行與 src。
- 頂部是鏈驗證狀態與「同一使用者金鑰限制」原文（`docs/AUDIT_RECORD_V1.md`）。
"""
from __future__ import annotations

import json
import re
from typing import Any

_URL_RE = re.compile(r"(?i)\b(https?|ftp|wss?|file)://")

CSS = r"""
*{box-sizing:border-box}body{margin:0;font:14px/1.5 system-ui,-apple-system,"Noto Sans TC",sans-serif;background:#f6f7f9;color:#1d2330}
header{padding:12px 20px;background:#fff;border-bottom:1px solid #dde1e7}
h1{font-size:18px;margin:0 0 4px}h2{font-size:15px;margin:16px 0 8px}h3{font-size:14px;margin:0}
.muted{color:#667085}.small{font-size:12px}.mono{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px}
.banner{padding:8px 12px;border-radius:6px;margin:8px 0;font-weight:600}.ok{background:#e7f6ec;color:#11633a}.bad{background:#fde8e8;color:#9b1c1c}
.limit{background:#fff8e1;border:1px solid #f0d58a;border-radius:6px;padding:8px 12px;font-size:12px}
.cols{display:grid;grid-template-columns:300px 1fr;gap:16px;padding:16px 20px}
@media (max-width:900px){.cols{grid-template-columns:1fr}}
.panel{background:#fff;border:1px solid #dde1e7;border-radius:8px;padding:12px;margin-bottom:12px}
.tag{display:inline-block;padding:0 6px;border-radius:4px;font-size:11px;margin-left:4px;background:#eef0f4;color:#475467;font-weight:500}
.tag.unsigned{background:#fff1e0;color:#8a4b00}.tag.self{background:#efe7ff;color:#5b2fb0}.tag.unknown{background:#f2f2f2;color:#555}
.tag.fail{background:#fde8e8;color:#9b1c1c}.tag.okk{background:#e7f6ec;color:#11633a}.tag.blocked{background:#fff1e0;color:#8a4b00}
.card{background:#fff;border:1px solid #dde1e7;border-radius:8px;margin-bottom:12px}
.card>summary{list-style:none;cursor:pointer;padding:12px}.card>summary::-webkit-details-marker{display:none}
.card .req{font-weight:600;margin:4px 0}.card .body{padding:0 12px 12px}
.kv{display:grid;grid-template-columns:110px 1fr;gap:2px 8px;font-size:13px;margin-top:6px}.kv dt{color:#667085}.kv dd{margin:0}
.check{border-left:4px solid #d0d5dd;padding-left:8px;margin-top:6px}.check.fail{border-color:#d92d20}.check.okk{border-color:#12b76a}
table{border-collapse:collapse;width:100%;font-size:12px}td,th{padding:4px 6px;border-top:1px solid #eef0f4;text-align:left;vertical-align:top}
tr.ev{cursor:pointer}tr.ev:hover{background:#f6f8fb}tr.detail td{background:#fafbfc}
pre{white-space:pre-wrap;word-break:break-all;margin:4px 0;max-height:320px;overflow:auto;background:#f6f7f9;padding:6px;border-radius:4px}
ul.tree{list-style:none;padding-left:14px;margin:4px 0}ul.tree li{margin:2px 0}
.live{border:1px dashed #f0b45a}
"""

#: 共用渲染（靜態 HTML 與 `vacant watch` 同一份）。只用 textContent，不把紀錄內容當 HTML。
RENDER_JS = r"""
var VacantRender=(function(){'use strict';
function el(t,c,x){var e=document.createElement(t);if(c)e.className=c;if(x!==undefined&&x!==null)e.textContent=String(x);return e}
function tag(x,c){return el('span','tag'+(c?' '+c:''),x)}
function dur(ms){if(ms===null||ms===undefined)return '—';if(ms<1000)return ms+' ms';var s=ms/1000;if(s<60)return s.toFixed(1)+' 秒';var m=Math.floor(s/60);return m+' 分 '+Math.round(s%60)+' 秒'}
function tm(ms){if(ms===null||ms===undefined)return '—';var d=new Date(ms);function p(n){return(n<10?'0':'')+n}return d.getFullYear()+'-'+p(d.getMonth()+1)+'-'+p(d.getDate())+' '+p(d.getHours())+':'+p(d.getMinutes())+':'+p(d.getSeconds())}
function resTag(r,L){var c=r==='fail'?'fail':r==='ok'?'okk':r==='blocked'?'blocked':'';return tag(L.results[r]||r,c)}
function whoText(w){if(!w)return '來源不明';var s=w.agent?('子 agent '+w.agent+(w.agent_type?'（'+w.agent_type+'）':'')):'主 agent';if(w.platform)s+=' · '+w.platform;if(w.session)s+=' · '+String(w.session).slice(0,8);return s}
function kv(dl,k,v){dl.appendChild(el('dt',null,k));var dd=el('dd');if(v instanceof Node)dd.appendChild(v);else dd.textContent=v;dl.appendChild(dd)}
function header(root,D){
 var h=el('header');h.appendChild(el('h1',null,'Vacant 病歷解碼 · '+D.project));
 if(D.workspace)h.appendChild(el('div','muted small','工作區：'+D.workspace));
 var v=D.verify||{};var b=el('div','banner '+(v.ok?'ok':'bad'),v.summary||'');h.appendChild(b);
 if(v.notes&&v.notes.length)h.appendChild(el('div','small muted','備註：'+v.notes.join('；')));
 if(v.ledger_anchor)h.appendChild(el('div','small muted','任務帳本錨點：seq '+v.ledger_anchor.seq+(v.ledger_anchor.match?'（對得上）':'（對不上）')));
 var c=D.counts||{};h.appendChild(el('div','small muted','原始 '+c.raw+' 筆＝顯示 '+c.rows+' 列＋收起 '+c.collapsed+' 筆；'+c.volumes+' 個卷檔'+(c.torn_bytes?'；尾巴半行 '+c.torn_bytes+' 位元組未計':'')));
 h.appendChild(el('div','limit',D.same_user_key_limit));
 root.appendChild(h)}
function agentNode(n){var li=el('li');li.appendChild(el('span',null,(n.agent?'子 agent '+n.agent:(n.label||'主 agent'))+(n.agent_type?'（'+n.agent_type+'）':'')+(n.steps!==undefined?' · '+n.steps+' 步':'')));
 if(n.children&&n.children.length){var u=el('ul','tree');n.children.forEach(function(c){u.appendChild(agentNode(c))});li.appendChild(u)}return li}
function side(col,D){
 var L=D.labels;var p=el('div','panel');p.appendChild(el('h2',null,'agent 與子 agent'));
 if(!D.agents||!D.agents.length)p.appendChild(el('div','muted small','鏈上沒有 agent 的事件'));
 (D.agents||[]).forEach(function(s){var d=el('div');d.appendChild(el('div','mono',s.session));var u=el('ul','tree');u.appendChild(agentNode(s.main));
  if(s.unknown_parent&&s.unknown_parent.length){u.appendChild(agentNode({label:L.unknown+'（派工的那一步對不到）',children:s.unknown_parent}))}d.appendChild(u);p.appendChild(d)});
 col.appendChild(p);
 var lv=D.live||{};var q=el('div','panel live');var hh=el('h2',null,'正在跑的');hh.appendChild(tag(L.unsigned,'unsigned'));q.appendChild(hh);
 if(!lv.available)q.appendChild(el('div','muted small','沒有 state.json'));
 var run=(lv.pending||[]);if(!run.length&&lv.available)q.appendChild(el('div','muted small','沒有進行中的工具呼叫'));
 run.forEach(function(p){var d=el('div','small');d.appendChild(el('b',null,p.tool||'?'));d.appendChild(el('span','muted',' '+whoText(p.who)));q.appendChild(d)});
 var subs=(lv.subagents||[]).filter(function(s){return s.running});
 if(subs.length){q.appendChild(el('div','small','子 agent 還在跑：'));subs.forEach(function(s){q.appendChild(el('div','mono',s.key))})}
 var open=(lv.sessions||[]).filter(function(s){return !s.closed});if(open.length){q.appendChild(el('div','small','未結束的工作階段：'+open.length))}
 col.appendChild(q)}
function evRow(tb,r,D,bySeq){
 var L=D.labels;var tr=el('tr','ev');
 tr.appendChild(el('td','mono',tm(r.t_ms)));
 var w=el('td',null,whoText(r.who));if(r.who&&r.who.model){w.appendChild(el('div','small muted',r.who.model));w.lastChild.appendChild(tag(L.self_reported,'self'))}tr.appendChild(w);
 tr.appendChild(el('td',null,(L.actions[r.action]||r.action)+(r.tool?' · '+r.tool:'')));
 var o=el('td');o.textContent=(r.object||[]).join('、');(r.flags||[]).forEach(function(f){o.appendChild(tag(f,'blocked'))});
 (r.self_reported||[]).forEach(function(){o.appendChild(tag(L.self_reported,'self'))});
 if(r.verify==='bad')o.appendChild(tag('驗證失敗在這一行','fail'));else if(r.verify==='after_break')o.appendChild(tag('在斷點之後','fail'));
 tr.appendChild(o);var rs=el('td');rs.appendChild(resTag(r.result,L));tr.appendChild(rs);
 tr.appendChild(el('td',null,dur(r.dur_ms)));
 var ck=el('td');if(r.check_seq!==undefined){if(r.check_seq===null)ck.textContent='沒被查到';else{var c=bySeq[r.check_seq];ck.textContent='驗收 seq '+r.check_seq+' ';if(c)ck.appendChild(resTag(c.result,L))}}tr.appendChild(ck);
 tb.appendChild(tr);var open=null;
 tr.addEventListener('click',function(){if(open){open.remove();open=null;return}open=el('tr','detail');var td=el('td');td.colSpan=7;
  var s=r.src||{};td.appendChild(el('div','mono','src：'+s.file+' 第 '+s.line+' 行 · seq '+s.seq+' · 行 sha256 '+s.sha256));
  if(s.entry_hash)td.appendChild(el('div','mono muted','鏈雜湊 '+s.entry_hash));
  if(r.error)td.appendChild(el('div','small','錯誤：'+r.error));
  var bl=r.blobs||{};Object.keys(bl).forEach(function(k){var d=el('details');d.appendChild(el('summary','small',k+' '+bl[k].slice(0,12)+'…（預設收起；已遮罩）'));var t=(D.blob_previews||{})[bl[k]];var pb=el('pre',null,t===undefined?(D.live_mode?'讀取中…':'（不在物件庫或未匯出）'):t);d.appendChild(pb);
   if(t===undefined&&D.live_mode)d.addEventListener('toggle',function(){if(!d.open||pb.getAttribute('data-done'))return;pb.setAttribute('data-done','1');fetch('/api/blob?sha='+bl[k]).then(function(x){return x.json()}).then(function(j){pb.textContent=j.text!==undefined?j.text:'（不在物件庫）'})});td.appendChild(d)});
  function showRaw(raw){var dr=el('details');dr.appendChild(el('summary','small','原始 JSON 行（已遮罩）'));var pre=el('pre');try{pre.textContent=JSON.stringify(JSON.parse(raw),null,1)}catch(e){pre.textContent=raw}dr.appendChild(pre);td.appendChild(dr)}
  var raw=D.raw&&r.raw_id!==undefined?D.raw[r.raw_id]:null;if(raw)showRaw(raw);else if(D.live_mode&&r.raw_id!==undefined)fetch('/api/raw?id='+r.raw_id).then(function(x){return x.json()}).then(function(j){if(j.raw)showRaw(j.raw)});
  open.appendChild(td);tr.after(open)});}
function evTable(rows,D,bySeq){var t=el('table');var h=el('tr');['時間','誰','動作','對象','結果','耗時','關聯驗收'].forEach(function(x){h.appendChild(el('th',null,x))});t.appendChild(h);rows.forEach(function(r){evRow(t,r,D,bySeq)});return t}
function card(t,D,bySeq){
 var L=D.labels;var d=el('details','card');d.setAttribute('data-turn',String(t.id));var s=el('summary');
 var top=el('div','small muted','回合 '+t.id+' · '+tm(t.t_start)+' · 耗時 '+dur(t.dur_ms)+' · '+t.steps+' 步'+(t.session?' · '+t.session:''));
 if(t.request_source!=='prompt')top.appendChild(tag(L.unknown+'：沒有找到使用者要求','unknown'));
 if(t.after_sendback_of)top.appendChild(tag('接續回合 '+t.after_sendback_of+' 的退回','blocked'));
 s.appendChild(top);s.appendChild(el('div','req',t.request));
 var cs=t.check_summary||{};var ch=el('div','check '+(!t.checks.length?'':(t.delivered&&!cs.left_open_at_delivery?'okk':'fail')));
 ch.appendChild(el('b',null,'驗收：'));ch.appendChild(document.createTextNode(cs.text||''));
 if(cs.found)ch.appendChild(el('div','small','查出沒過：'+cs.found_items.join('；')+(cs.resolved?'；之後改好 '+cs.resolved+' 項':'')));
 if(t.fixed_in_turn)ch.appendChild(el('div','small','退回後在回合 '+t.fixed_in_turn+' 放行'));
 s.appendChild(ch);
 var dl=el('dl','kv');
 kv(dl,'讀了',t.reads_total?(t.reads_total+' 個檔：'+t.reads_shown.join('、')+(t.reads_total>5?'…':'')):'沒有');
 kv(dl,'改了',t.edits.length?t.edits.join('、'):'沒有');
 var cm=el('div');if(!t.commands.length)cm.textContent='沒有';t.commands.slice(0,8).forEach(function(c){var x=el('div','mono',c.cmd+' ');x.appendChild(resTag(c.result,L));cm.appendChild(x)});if(t.commands.length>8)cm.appendChild(el('div','small muted','…另有 '+(t.commands.length-8)+' 個指令'));kv(dl,'跑了',cm);
 var sa=Object.keys(t.subagents||{});kv(dl,'子 agent',sa.length?sa.map(function(k){return k+(t.subagents[k].agent_type?'（'+t.subagents[k].agent_type+'）':'')+' '+t.subagents[k].steps+' 步'}).join('、'):'沒有');
 var g=Object.keys(t.gaps||{});kv(dl,'缺口',g.length?g.map(function(k){return k+' ×'+t.gaps[k]}).join('、'):'沒有');
 if(t.failures||t.blocked)kv(dl,'失敗／被擋',t.failures+'／'+t.blocked);
 s.appendChild(dl);d.appendChild(s);var body=el('div','body');d.appendChild(body);var done=false;
 d.addEventListener('toggle',function(){if(!d.open||done)return;done=true;body.appendChild(evTable(t.rows.map(function(q){return D.events[q]}).filter(Boolean),D,bySeq))});
 return d}
function render(root,D){
 root.textContent='';var bySeq={};var inTurn={};(D.events||[]).forEach(function(r){if(r.seq!==null&&r.seq!==undefined)bySeq[r.seq]=r});
 (D.turns||[]).forEach(function(t){t.rows.forEach(function(q){inTurn[q]=1})});(D.events||[]).forEach(function(r,i){if(r.idx===undefined)r.idx=i});
 header(root,D);var cols=el('div','cols');var left=el('div');var mid=el('div');cols.appendChild(left);cols.appendChild(mid);root.appendChild(cols);
 side(left,D);mid.appendChild(el('h2',null,'回合（'+(D.turns||[]).length+'）'));
 if(!(D.turns||[]).length)mid.appendChild(el('div','muted','還沒有回合'));
 (D.turns||[]).slice().reverse().forEach(function(t){mid.appendChild(card(t,D,bySeq))});
 var rest=(D.events||[]).filter(function(r){return !r.collapsed&&!inTurn[r.idx]});
 if(rest.length){var d=el('details','panel');d.appendChild(el('summary',null,'不屬於任何回合的事件（'+rest.length+'）'));d.appendChild(evTable(rest,D,bySeq));mid.appendChild(d)}
 var col=(D.events||[]).filter(function(r){return r.collapsed});
 var dc=el('details','panel');dc.appendChild(el('summary',null,'收起的維護事件（'+col.length+' 筆）'));dc.addEventListener('toggle',function(){if(dc.open&&dc.childNodes.length===1)dc.appendChild(evTable(col,D,bySeq))});mid.appendChild(dc)}
return {render:render}})();
"""

_PAGE = """<!doctype html>
<html lang="zh-Hant"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Vacant 病歷解碼 · {title}</title><style>{css}</style></head>
<body><div id="app"></div>
<script type="application/json" id="vacant-data">{data}</script>
<script>{js}
VacantRender.render(document.getElementById('app'),JSON.parse(document.getElementById('vacant-data').textContent));
</script></body></html>
"""


def defang(text: str) -> str:
    """紀錄文字裡的網址去活化（呈現用；原始紀錄不動）。"""
    return _URL_RE.sub(lambda m: m.group(1) + "[:]//", text)


def data_json(decoded: dict[str, Any]) -> str:
    """嵌進 `<script type="application/json">` 用：去活化網址、`<`／`>`／`&` 轉義。"""
    s = json.dumps(decoded, ensure_ascii=False, separators=(",", ":"))
    s = defang(s)
    return s.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")


def render_html(decoded: dict[str, Any]) -> str:
    title = str(decoded.get("project") or "").replace("<", "").replace("&", "")
    return _PAGE.format(title=title, css=CSS, js=RENDER_JS, data=data_json(decoded))
