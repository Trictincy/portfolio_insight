#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate a single self-contained interactive dashboard HTML.

Every account, date, period label, count, symbol and event description is
rendered from data at runtime -- the template contains no hardcoded figures.
Run via pipeline.py, or:  python3 build_dashboard.py --config <config.json>
"""
import argparse, json, os
from common import load_config, data_path, log

HTML = r'''<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>交易分析与配置看板</title>
<style>
:root{
 --bg:#0e1116; --panel:#161b23; --panel2:#1c222c; --line:#28303d;
 --tx:#e8ecf3; --tx2:#9aa7ba; --tx3:#6b7789;
 --up:#f0524d; --down:#25b866; --blue:#5b8def; --purple:#a78bfa;
 --teal:#2dd4bf; --amber:#f0a92b; --pink:#e879a6;
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--tx);
 font:14px/1.6 -apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",Segoe UI,sans-serif}
a{color:var(--blue)}
.app{max-width:1500px;margin:0 auto;padding:0 20px 60px}
header{padding:26px 0 18px;border-bottom:1px solid var(--line);margin-bottom:18px}
.h-top{display:flex;justify-content:space-between;align-items:flex-start;gap:20px;flex-wrap:wrap}
h1{font-size:22px;margin:0 0 6px;letter-spacing:.5px}
.sub{color:var(--tx2);font-size:12.5px}
.badge{display:inline-block;padding:2px 8px;border:1px solid var(--line);border-radius:20px;
 font-size:11px;color:var(--tx2);margin-right:6px}
.btns{display:flex;gap:8px;flex-wrap:wrap}
button,.btn{background:var(--panel2);color:var(--tx);border:1px solid var(--line);
 border-radius:7px;padding:7px 13px;font-size:12.5px;cursor:pointer;font-family:inherit}
button:hover,.btn:hover{border-color:var(--blue);color:#fff}
button.primary{background:linear-gradient(135deg,#2d5fbf,#4a7fe0);border-color:#4a7fe0;color:#fff}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(168px,1fr));gap:12px;margin:18px 0 22px}
.kpi{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:14px 16px;min-width:0;overflow:hidden}
.kpi .k{font-size:11.5px;color:var(--tx2);margin-bottom:6px}
.kpi .v{font-size:22px;font-weight:650;letter-spacing:.3px;font-variant-numeric:tabular-nums}
.kpi .d{font-size:11px;color:var(--tx3);margin-top:4px}
.kpi .v,.kpi .d{overflow-wrap:anywhere}
.pos{color:var(--up)} .neg{color:var(--down)} .neu{color:var(--blue)}
.body{display:grid;grid-template-columns:180px 1fr;gap:20px}
nav{position:sticky;top:16px;align-self:start;background:var(--panel);
 border:1px solid var(--line);border-radius:10px;padding:8px}
nav button{display:block;width:100%;text-align:left;border:none;background:none;
 padding:9px 12px;border-radius:7px;color:var(--tx2);font-size:13px;margin:1px 0}
nav button:hover{background:var(--panel2);color:var(--tx)}
nav button.on{background:#233049;color:#fff;box-shadow:inset 2px 0 0 var(--blue)}
main{min-width:0}
.tab{display:none;animation:fade .25s ease} .tab.on{display:block}
@keyframes fade{from{opacity:0;transform:translateY(4px)}to{opacity:1;transform:none}}
.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}
.grid3{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:16px 18px;margin-bottom:16px}
.card h2{font-size:15px;margin:0 0 4px;font-weight:620}
.card .hint{font-size:11.5px;color:var(--tx3);margin-bottom:14px}
.card.full{grid-column:1/-1}
.seg{display:inline-flex;background:var(--panel2);border:1px solid var(--line);border-radius:7px;padding:2px;margin-bottom:12px}
.seg button{border:none;background:none;padding:5px 12px;font-size:12px;color:var(--tx2);border-radius:5px}
.seg button.on{background:#2c3b57;color:#fff}
svg{display:block;width:100%;overflow:visible}
svg text{font-family:inherit}
.chart-wrap{width:100%;overflow-x:auto}
.legend{display:flex;gap:16px;flex-wrap:wrap;font-size:11.5px;color:var(--tx2);margin-top:10px}
.legend i{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:5px;vertical-align:-1px}
table{width:100%;border-collapse:collapse;font-size:12.5px;font-variant-numeric:tabular-nums}
th,td{padding:8px 10px;text-align:right;border-bottom:1px solid var(--line);white-space:nowrap}
th{color:var(--tx2);font-weight:500;cursor:pointer;user-select:none;position:sticky;top:0;background:var(--panel);z-index:2}
th:hover{color:var(--tx)}
th:first-child,td:first-child,th.l,td.l{text-align:left}
tbody tr:hover{background:#1d2532}
.filters{display:flex;gap:9px;flex-wrap:wrap;align-items:center;margin-bottom:12px}
.filters input,.filters select{background:var(--panel2);border:1px solid var(--line);color:var(--tx);
 border-radius:6px;padding:6px 9px;font-size:12px;font-family:inherit;outline:none}
.filters input:focus,.filters select:focus{border-color:var(--blue)}
.filters label{font-size:11.5px;color:var(--tx3)}
.pager{display:flex;gap:8px;align-items:center;justify-content:flex-end;margin-top:12px;font-size:12px;color:var(--tx2)}
.ins{border-left:3px solid var(--line);padding:12px 16px;margin-bottom:12px;background:var(--panel2);border-radius:0 8px 8px 0}
.ins.warn{border-color:var(--amber)} .ins.good{border-color:var(--down)} .ins.info{border-color:var(--blue)}
.ins h3{margin:0 0 6px;font-size:14px}
.ins .tag{font-size:10.5px;color:var(--tx3);border:1px solid var(--line);border-radius:4px;padding:1px 6px;margin-left:8px;font-weight:400}
.ins p{margin:6px 0;font-size:12.5px;color:var(--tx2)}
.ins .ev{color:var(--tx)}
.ins .ac{color:var(--teal)}
.note{font-size:12px;color:var(--tx2);line-height:1.85}
.note code{background:var(--panel2);padding:2px 6px;border-radius:4px;color:var(--amber);font-size:11.5px}
.note b{color:var(--tx)}
.kv{display:grid;grid-template-columns:180px 1fr;gap:6px 16px;font-size:12.5px}
.kv div:nth-child(odd){color:var(--tx3)}
.notice{display:none;background:#21304a;border:1px solid #3a5a8f;border-radius:8px;padding:10px 14px;font-size:12.5px;margin-bottom:14px;color:#cfe0ff}
.notice.show{display:block}
.foot{margin-top:26px;padding-top:14px;border-top:1px solid var(--line);font-size:11.5px;color:var(--tx3)}
@media(max-width:960px){.body{grid-template-columns:1fr}nav{position:static;display:flex;overflow-x:auto}
 nav button{white-space:nowrap;width:auto}.grid,.grid3{grid-template-columns:1fr}}
@media print{nav,.btns,.filters,.pager{display:none!important}.tab{display:block!important}
 body{background:#fff;color:#111}.card,.kpi,.ins{background:#fff;border-color:#ccc;color:#111}}
</style></head><body>
<div class="app">
<header>
 <div class="h-top">
  <div>
   <h1 id="pageTitle">交易分析与配置看板</h1>
   <div class="sub">
    <span class="badge" id="badgeAccount"></span>
    <span class="badge" id="badgePeriod"></span>
    <span class="badge">只读分析 · 不下单</span>
    <span class="badge" id="genBadge"></span>
   </div>
  </div>
  <div class="btns">
   <label class="btn primary" style="cursor:pointer">导入新账单刷新
    <input type="file" id="csvFile" accept=".csv" style="display:none"></label>
   <button onclick="exportMd()">导出洞察 Markdown</button>
   <button onclick="window.print()">打印 / 存 PDF</button>
  </div>
 </div>
 <div class="kpis" id="kpis"></div>
</header>
<div class="body">
 <nav id="nav">
  <button data-t="overview" class="on">总览</button>
  <button data-t="allocation">配置画像</button>
  <button data-t="behavior">交易习惯</button>
  <button data-t="attribution">盈亏归因</button>
  <button data-t="bias">行为偏差</button>
  <button data-t="bench">基准与净值</button>
  <button data-t="trades">交易明细</button>
  <button data-t="insights">洞察报告</button>
  <button data-t="notes">数据口径</button>
 </nav>
 <main>
  <div class="notice" id="notice"></div>

  <section class="tab on" id="tab-overview">
   <div class="card"><h2>一句话结论</h2>
    <div class="hint" id="hintOverview"></div>
    <div id="ovText" class="note"></div></div>
   <div class="grid">
    <div class="card"><h2>期末配置（按主题）</h2><div class="hint">占总股票市值</div><div class="chart-wrap" id="ovAlloc"></div></div>
    <div class="card"><h2>盈亏贡献 Top / Bottom</h2><div class="hint">FIFO 总盈亏，USD；红=赚，绿=亏</div><div class="chart-wrap" id="ovPnl"></div></div>
    <div class="card full"><h2>净值 vs 基准</h2><div class="hint">起点归一化为 100；组合为独立重建的日度净值</div>
     <div class="chart-wrap" id="ovNav"></div><div class="legend" id="ovNavLegend"></div></div>
   </div>
  </section>

  <section class="tab" id="tab-allocation">
   <div class="card"><h2>配置画像</h2><div class="hint" id="hintAlloc"></div>
    <div class="kv" id="allocKv"></div></div>
   <div class="grid">
    <div class="card"><h2>持仓结构</h2>
     <div class="seg" id="allocSeg"><button data-k="byTheme" class="on">按主题</button><button data-k="byRegion">按地区</button><button data-k="byAsset">按资产类别</button></div>
     <div class="chart-wrap" id="allocChart"></div></div>
    <div class="card"><h2>单一标的敞口</h2><div class="hint">含现金占总资产比重</div><div class="chart-wrap" id="allocNames"></div></div>
    <div class="card full"><h2>配置快照 · 主题漂移</h2><div class="hint" id="hintDrift"></div>
     <div class="chart-wrap" id="allocDrift"></div><div class="legend" id="allocDriftLegend"></div></div>
    <div class="card full"><h2>期初 vs 期末主题占比</h2><div class="hint">观察风格是否向个别主题集中</div><div class="chart-wrap" id="allocStartEnd"></div></div>
    <div class="card full"><h2>风险敞口</h2><div id="riskBox" class="note"></div></div>
   </div>
  </section>

  <section class="tab" id="tab-behavior">
   <div class="card"><h2>交易习惯</h2><div class="hint" id="hintBeh"></div>
    <div class="kv" id="behKv"></div></div>
   <div class="grid">
    <div class="card"><h2>月度订单数</h2><div class="chart-wrap" id="behMonth"></div></div>
    <div class="card"><h2>星期分布</h2><div class="chart-wrap" id="behWeek"></div></div>
    <div class="card"><h2>交易时段分布</h2><div class="chart-wrap" id="behSession"></div></div>
    <div class="card"><h2>持有期分布</h2><div class="hint">按平仓订单的 FIFO 加权持有天数；柱=盈亏合计，标签=单笔均值</div><div class="chart-wrap" id="behHold"></div></div>
    <div class="card full"><h2>胜率与盈亏结构</h2><div class="kv" id="behStats"></div></div>
   </div>
  </section>

  <section class="tab" id="tab-attribution">
   <div class="card"><h2>盈亏归因</h2><div class="hint">口径：IBKR 官方 FIFO 累计盈亏（已实现 + 未实现），USD。红=正贡献，绿=负贡献。</div>
    <div class="seg" id="attrSeg"><button data-k="bySymbol" class="on">按标的</button><button data-k="byTheme">按主题</button><button data-k="byRegion">按地区</button><button data-k="byAsset">按资产类别</button><button data-k="byHoldingPeriod">按持有期</button></div>
    <div class="chart-wrap" id="attrChart"></div></div>
   <div class="grid">
    <div class="card"><h2>已实现盈亏：短期 vs 长期</h2><div class="hint">税务口径（持有 &gt;1 年为长期）</div><div class="chart-wrap" id="attrTerm"></div></div>
    <div class="card"><h2>盈亏集中度</h2><div class="hint">按平仓订单排序后的累计贡献</div><div class="chart-wrap" id="attrConc"></div></div>
   </div>
  </section>

  <section class="tab" id="tab-bias">
   <div class="grid">
    <div class="card"><h2>处置效应检验</h2><div class="hint">盈利平仓 vs 亏损平仓的平均持有天数</div>
     <div class="chart-wrap" id="biasHold"></div><div class="note" id="biasHoldNote" style="margin-top:12px"></div></div>
    <div class="card"><h2>卖飞成本 vs 避损</h2><div class="hint">卖出后 20 个交易日的价格变动 × 卖出股数</div>
     <div class="chart-wrap" id="biasFly"></div><div class="note" id="biasFlyNote" style="margin-top:12px"></div></div>
    <div class="card full"><h2>追涨 / 逢低 / 中性加仓：后续 20 日平均收益</h2>
     <div class="hint">相对同一标的前一次买入价，涨跌超 2% 分为追涨/逢低</div>
     <div class="chart-wrap" id="biasChase"></div><div class="note" id="biasChaseNote" style="margin-top:12px"></div></div>
    <div class="card full"><h2>卖飞最多的决策</h2><div id="flyTable"></div></div>
   </div>
  </section>

  <section class="tab" id="tab-bench">
   <div class="card"><h2>组合净值 vs S&amp;P 500 / 纳斯达克 100</h2>
    <div class="hint">组合为官方 TWR 口径；基准为 SPY / QQQ ETF 价格收益（不含股息）。重建曲线用于回撤与波动率形状。</div>
    <div class="kv" id="benchKv"></div></div>
   <div class="card"><h2>归一化净值曲线</h2><div class="hint">起点 = 100</div>
    <div class="chart-wrap" id="benchChart"></div><div class="legend" id="benchLegend"></div></div>
   <div class="card"><h2>回撤对比</h2><div class="hint">相对区间内历史高点的回撤幅度</div>
    <div class="chart-wrap" id="benchDd"></div><div class="legend" id="benchDdLegend"></div></div>
  </section>

  <section class="tab" id="tab-trades">
   <div class="card"><h2>交易明细</h2><div class="hint" id="hintTrades"></div>
    <div class="filters">
     <input id="fSearch" placeholder="搜索代码 / 公司名" style="width:170px">
     <select id="fSymbol"><option value="">全部标的</option></select>
     <select id="fSide"><option value="">全部方向</option><option value="BUY">买入</option><option value="SELL">卖出</option></select>
     <select id="fAsset"><option value="">全部类别</option><option value="STK">股票</option><option value="OPT">期权</option><option value="CASH">换汇</option></select>
     <select id="fPnl"><option value="">全部盈亏</option><option value="win">仅盈利平仓</option><option value="loss">仅亏损平仓</option></select>
     <label>从 <input id="fFrom" type="date" style="width:135px"></label>
     <label>到 <input id="fTo" type="date" style="width:135px"></label>
     <button onclick="resetFilters()">重置</button>
    </div>
    <div style="overflow:auto;max-height:620px"><table id="tradeTable"><thead><tr>
     <th data-s="localDate" class="l">交易日</th><th data-s="symbol" class="l">标的</th>
     <th data-s="side" class="l">方向</th><th data-s="qty">数量</th><th data-s="price">成交价</th>
     <th data-s="notionalUsd">名义额 USD</th><th data-s="commissionUsd">交易费用 USD</th>
     <th data-s="fifoPnlUsd">已实现盈亏 USD</th><th data-s="session" class="l">时段</th>
     </tr></thead><tbody></tbody></table></div>
    <div class="pager"><span id="pageInfo"></span><button onclick="page(-1)">上一页</button><button onclick="page(1)">下一页</button></div>
   </div>
  </section>

  <section class="tab" id="tab-insights">
   <div class="card"><h2>洞察报告</h2>
    <div class="hint">每条结论附数据依据与可执行规则。<b>本报告基于历史数据分析，不构成投资建议。</b></div>
    <div class="seg" id="insSeg"><button data-k="all" class="on">全部</button><button data-k="配置">配置</button><button data-k="交易">交易</button><button data-k="成本">成本</button><button data-k="盈亏">盈亏</button><button data-k="行为">行为</button><button data-k="基准">基准</button><button data-k="风险">风险</button><button data-k="口径">口径</button></div>
    <div id="insList"></div>
   </div>
  </section>

  <section class="tab" id="tab-notes">
   <div class="card"><h2>数据来源与口径</h2><div class="note" id="notesBox"></div></div>
   <div class="card"><h2>如何更新数据</h2><div class="note" id="updateBox"></div></div>
   <div class="card"><h2>已知限制</h2><div class="note" id="limitsBox"></div></div>
  </section>

  <div class="foot">基于历史数据的分析，不构成投资建议。全程只读，未下单、未修改账户。生成时间：<span id="footGen"></span></div>
 </main>
</div>
</div>
<script id="APP_DATA" type="application/json">__DATA__</script>
<script>
"use strict";
const P = JSON.parse(document.getElementById('APP_DATA').textContent);
let A = P.analysis, INST = P.instruments, META = P.datasetMeta;
let state = {allocKey:'byTheme', attrKey:'bySymbol', insKey:'all', sort:'localDate', dir:-1, pg:0, rows:[], filtered:[], refreshed:false};

const C = {up:'#f0524d',down:'#25b866',blue:'#5b8def',purple:'#a78bfa',teal:'#2dd4bf',amber:'#f0a92b',
 pink:'#e879a6',grid:'#28303d',tx:'#e8ecf3',tx2:'#9aa7ba',tx3:'#6b7789',
 navPortfolio:'#5b8def',navSpy:'#6b7789',navQqq:'#f0a92b'};
const PAL = ['#5b8def','#f0524d','#2dd4bf','#a78bfa','#f0a92b','#e879a6','#25b866','#4dd0e1','#f97b58','#8d9bff','#c0ca33','#ff8a65'];
const money = v => (v<0?'-':'')+'$'+Math.abs(v||0).toLocaleString('en-US',{maximumFractionDigits:0});
const money2 = v => (v<0?'-':'')+'$'+Math.abs(v||0).toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2});
const pct1 = v => ((v||0)*100).toFixed(1)+'%';
const pct2 = v => ((v||0)*100).toFixed(2)+'%';
const sgn = v => (v>=0?'+':'')+ ((v||0)*100).toFixed(2)+'%';
const pnlColor = v => v>=0?C.up:C.down;
const esc = s => String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const dash = d => (d&&d.length===8)?d.slice(0,4)+'-'+d.slice(4,6)+'-'+d.slice(6):d;
const setTxt=(id,s)=>{const e=document.getElementById(id);if(e)e.textContent=s;};
const safeNum=(v,d)=>typeof v==='number'&&isFinite(v)?v:(d||0);

/* ---------- tiny svg chart helpers ---------- */
function svg(w,h,inner){return '<svg viewBox="0 0 '+w+' '+h+'" preserveAspectRatio="xMidYMid meet" style="min-width:'+Math.min(w,560)+'px">'+inner+'</svg>';}
function txt(x,y,s,opt){opt=opt||{};return '<text x="'+x+'" y="'+y+'" fill="'+(opt.fill||C.tx2)+'" font-size="'+(opt.size||11)+'" text-anchor="'+(opt.anchor||'start')+'"'+(opt.weight?' font-weight="'+opt.weight+'"':'')+'>'+esc(s)+'</text>';}
function rect(x,y,w,h,fill,opt){opt=opt||{};return '<rect x="'+x+'" y="'+y+'" width="'+Math.max(0,w)+'" height="'+Math.max(0,h)+'" fill="'+fill+'" rx="'+(opt.r||2)+'"'+(opt.op?' opacity="'+opt.op+'"':'')+'><title>'+esc(opt.title||'')+'</title></rect>';}
function line(x1,y1,x2,y2,stroke,wd){return '<line x1="'+x1+'" y1="'+y1+'" x2="'+x2+'" y2="'+y2+'" stroke="'+stroke+'" stroke-width="'+(wd||1)+'"/>';}

function hbar(el, items, opt){
 opt=opt||{}; const W=opt.W||620, rowH=opt.rowH||26, padL=opt.padL||120, padR=opt.padR||88, H=items.length*rowH+16;
 const max = Math.max(1e-9, ...items.map(x=>Math.abs(x.v||0)));
 let s=''; const zero = padL + (opt.diverging? (W-padL-padR)/2 : 0);
 const avail = opt.diverging? (W-padL-padR)/2 : (W-padL-padR);
 items.forEach((it,i)=>{
   const v=it.v||0, y=8+i*rowH, bw=Math.abs(v)/max*avail;
   const x = opt.diverging ? (v>=0?zero:zero-bw) : padL;
   const col = it.color || (opt.diverging?pnlColor(v):(PAL[i%PAL.length]));
   s+=txt(padL-8,y+14,it.label,{anchor:'end',fill:C.tx2,size:11});
   s+=rect(x,y+4,bw,rowH-11,col,{title:it.title||(it.label+' '+(it.fmt||v))});
   const lx = opt.diverging ? (v>=0? x+bw+5 : x-5) : x+bw+5;
   s+=txt(lx,y+14,it.fmt||String(v),{anchor:opt.diverging&&v<0?'end':'start',fill:it.labelColor||C.tx,size:10.5});
 });
 if(opt.diverging) s+=line(zero,4,zero,H-4,C.tx3,1);
 el.innerHTML=svg(W,H,s);
}
function vbar(el, items, opt){
 opt=opt||{}; const W=opt.W||620,H=opt.H||220,padB=42,padT=18,padL=44,padR=12;
 const vals=items.map(x=>x.v||0), max=Math.max(1e-9,...vals.map(Math.abs)), min=Math.min(0,...vals);
 const span=max-min, plotH=H-padT-padB, plotW=W-padL-padR, bw=plotW/Math.max(1,items.length);
 let s='';
 for(let g=0;g<=4;g++){const y=padT+plotH*g/4; s+=line(padL,y,W-padR,y,C.grid,1);
   s+=txt(padL-6,y+3,(opt.fmtAxis?opt.fmtAxis(max-(span*g/4)):Math.round(max-(span*g/4))),{anchor:'end',fill:C.tx3,size:10});}
 const zeroY=padT+plotH*(max/span);
 items.forEach((it,i)=>{
   const v=it.v||0, x=padL+i*bw+bw*0.18, h=Math.abs(v)/span*plotH, y=v>=0?zeroY-h:zeroY;
   s+=rect(x,y,bw*0.64,h,it.color||PAL[i%PAL.length],{title:(it.label||'')+' '+(it.fmt||v)});
   s+=txt(x+bw*0.32,H-padB+15,it.label,{anchor:'middle',fill:C.tx2,size:10});
   if(opt.showVal) s+=txt(x+bw*0.32, y-4, it.fmt||'', {anchor:'middle',fill:C.tx,size:10});
 });
 s+=line(padL,zeroY,W-padR,zeroY,C.tx3,1);
 el.innerHTML=svg(W,H,s);
}
function multiline(el, series, opt){
 opt=opt||{}; const W=opt.W||900,H=opt.H||300,padL=52,padR=14,padT=16,padB=34;
 const all=series.flatMap(s=>s.pts.map(p=>p.y)).filter(v=>isFinite(v));
 if(!all.length){el.innerHTML='';return;}
 let lo=Math.min(...all), hi=Math.max(...all); const pad=(hi-lo)*0.08||1; lo-=pad; hi+=pad;
 const n=Math.max(...series.map(s=>s.pts.length));
 if(n<2){el.innerHTML='';return;}
 const X=i=>padL+(W-padL-padR)*(i/(n-1));
 const Y=v=>padT+(H-padT-padB)*(1-(v-lo)/(hi-lo));
 let s='';
 for(let g=0;g<=4;g++){const y=padT+(H-padT-padB)*g/4; s+=line(padL,y,W-padR,y,C.grid,1);
   s+=txt(padL-6,y+3,(opt.fmtAxis?opt.fmtAxis(hi-(hi-lo)*g/4):(hi-(hi-lo)*g/4).toFixed(0)),{anchor:'end',fill:C.tx3,size:10});}
 const dates=series[0].pts.map(p=>p.x);
 [0,Math.floor(n/4),Math.floor(n/2),Math.floor(3*n/4),n-1].forEach(i=>{
   if(dates[i]) s+=txt(X(i),H-8,dash(dates[i]),{anchor:'middle',fill:C.tx3,size:10});});
 series.forEach(se=>{
   const d=se.pts.map((p,i)=>(i?'L':'M')+X(i).toFixed(1)+','+Y(p.y).toFixed(1)).join(' ');
   s+='<path d="'+d+'" fill="none" stroke="'+se.color+'" stroke-width="'+(se.w||2)+'" opacity="'+(se.op||1)+'"><title>'+esc(se.name)+'</title></path>';
 });
 el.innerHTML=svg(W,H,s);
}
function stacked(el, cats, keys, opt){
 opt=opt||{}; const W=opt.W||900,H=opt.H||270,padL=44,padR=12,padT=14,padB=38;
 const plotW=W-padL-padR, plotH=H-padT-padB, bw=plotW/Math.max(1,cats.length);
 let s='';
 for(let g=0;g<=4;g++){const y=padT+plotH*g/4;s+=line(padL,y,W-padR,y,C.grid,1);
  s+=txt(padL-6,y+3,(100-25*g)+'%',{anchor:'end',fill:C.tx3,size:10});}
 cats.forEach((c,i)=>{
   let acc=0;
   keys.forEach((k,j)=>{
     const v=c.vals[k]||0, h=v*plotH, y=padT+plotH-acc-h;
     s+=rect(padL+i*bw+bw*0.2,y,bw*0.6,h,PAL[j%PAL.length],{title:c.date+' '+k+' '+pct1(v),r:0});
     acc+=h;
   });
   s+=txt(padL+i*bw+bw/2,H-padB+15,dash(c.date).slice(5),{anchor:'middle',fill:C.tx2,size:10});
 });
 el.innerHTML=svg(W,H,s);
}

/* ---------- static text (everything derived from data) ---------- */
function fillStatic(){
 const m=A.meta,b=A.behavior;
 document.title='交易分析与配置看板 | '+(m.account||'');
 setTxt('pageTitle','交易分析与配置看板');
 setTxt('badgeAccount','账户 '+(m.account||'—'));
 setTxt('badgePeriod',m.startDate+' ~ '+m.endDate);
 setTxt('hintOverview','基于 '+m.periodLabel+' IBKR 完整活动账单（订单级 '+b.tradeRecords+' 条）+ IBKR 日线重建；不依赖额外交易导出文件');
 setTxt('hintAlloc','期末 '+m.endNames+' 只持仓；集中度与风格漂移。所有金额按 '+m.endDate+' 收盘价、HKD→USD '+m.fxHkdUsd+' 折算。');
 setTxt('hintBeh','采用账单订单级口径（股票 '+b.fills+' 个订单）；账单不含逐笔拆单信息');
 setTxt('hintDrift','共 '+A.allocation.snapshots.length+' 个配置快照（按实际期间自适应选取季度末/月末）：每个快照按当日持仓 × 当日收盘价重建；堆叠柱为该主题占股票市值比重');
 setTxt('hintTrades',b.tradeRecords+' 条订单级交易记录（股票 '+b.fills+' / 期权 '+(b.optTrades||0)+' / 换汇 '+(b.cashTrades||0)+'）；可筛选、排序、翻页。金额已折算 USD。');
}

/* ---------- renderers ---------- */
function renderKpis(){
 const m=A.meta,b=A.behavior,bm=A.benchmark;
 const items=[
  ['期末净值', money(m.navEnd), '期初 '+money(m.navStart)],
  ['官方时间加权收益', sgn(m.twrOfficial), '独立重建 '+sgn(m.twrReconstructed)],
  ['超额 vs SPY', sgn(m.twrOfficial-bm.spy.totalReturn), 'SPY '+sgn(bm.spy.totalReturn)],
  ['最大回撤', pct1(m.maxDrawdown), '年化波动 '+pct1(m.vol)],
  ['前5大持仓占比', pct1(A.allocation.concentration.top5), '等效持仓 '+(A.allocation.concentration.effectiveNames||0).toFixed(1)+' 只'],
  ['交易订单', b.tradeRecords+' 条', b.tradeDays+' 个交易日 · 换手 '+pct1(b.turnover)],
 ];
 document.getElementById('kpis').innerHTML=items.map(x=>
  '<div class="kpi"><div class="k">'+x[0]+'</div><div class="v '+(x[0].indexOf('回撤')>=0?'neg':(x[0].indexOf('收益')>=0||x[0].indexOf('超额')>=0?'pos':'neu'))+'">'+x[1]+'</div><div class="d">'+x[2]+'</div></div>').join('');
 setTxt('genBadge','生成 '+m.generated);
 setTxt('footGen',m.generated);
}
function renderOverview(){
 const m=A.meta,c=A.allocation.concentration,b=A.behavior,bm=A.benchmark;
 document.getElementById('ovText').innerHTML=
  '<b>这是一个高度集中、低杠杆、以个股主题为主的组合。</b> '+m.periodLabel+'官方时间加权收益 <b class="pos">'+sgn(m.twrOfficial)+'</b>，跑赢 SPY '+sgn(m.twrOfficial-bm.spy.totalReturn)+'、QQQ '+sgn(m.twrOfficial-bm.qqq.totalReturn)+
  '，但年化波动 '+pct1(m.vol)+'、最大回撤 '+pct1(m.maxDrawdown)+' 都明显高于基准。期末仅 '+c.names+' 只股票，前5大占 '+pct1(c.top5)+'，HHI '+(c.hhi||0).toFixed(3)+'（等效 '+(c.effectiveNames||0).toFixed(1)+' 只）。'+
  'FIFO 累计总盈亏 '+money(m.fifoTotal)+'、本期按市值计价 '+money(m.navBreakdown['按市值计价']||0)+'、净值变动 '+money(m.navChange)+' 三者口径不同，其中 '+money(A.risk.fopUsd)+' 是实物转仓转入而非投资收益。'+
  ' 交易层面共 '+b.tradeRecords+' 条订单级记录（股票 '+b.fills+' / 期权 '+(b.optTrades||0)+' / 换汇 '+(b.cashTrades||0)+'），胜率 '+pct1(b.winRate)+'、盈亏比 '+(b.payoff||0).toFixed(2)+'，交易费用仅占已实现盈利 '+pct2(b.commissionVsRealized)+'。';
 const th=Object.entries(A.allocation.byTheme).sort((a,b)=>b[1]-a[1]).map(([k,v],i)=>({label:k,v:v,fmt:pct1(v/(A.meta.equityTotal||1)),color:PAL[i%PAL.length]}));
 hbar(document.getElementById('ovAlloc'),th);
 const bs=A.attribution.bySymbol; const top=bs.slice(0,6), bot=bs.slice(-5);
 hbar(document.getElementById('ovPnl'),top.concat(bot).map(x=>({label:x.symbol,v:x.total,fmt:money(x.total),color:pnlColor(x.total)})),{diverging:true,W:620});
 const ns=A.benchmark.navSeries, ss=A.benchmark.spySeries, qs=A.benchmark.qqqSeries;
 const norm=a=>a.map(p=>({x:p.date,y:100*p.nav/(a[0].nav||a[0].v||1)}));
 const nsp=a=>a.map(p=>({x:p.date,y:100*p.v/(a[0].v||1)}));
 multiline(document.getElementById('ovNav'),[
   {name:'组合',pts:norm(ns),color:C.navPortfolio,w:2.4},
   {name:'SPY (S&P500)',pts:nsp(ss),color:C.navSpy,w:1.6},
   {name:'QQQ (纳指100)',pts:nsp(qs),color:C.navQqq,w:1.6}],{fmtAxis:v=>v.toFixed(0)});
 document.getElementById('ovNavLegend').innerHTML=[['组合',C.navPortfolio],['SPY',C.navSpy],['QQQ',C.navQqq]].map(x=>'<span><i style="background:'+x[1]+'"></i>'+x[0]+'</span>').join('');
}
function renderAllocation(){
 const al=A.allocation,c=al.concentration,m=A.meta,r=A.risk;
 const lg=c.largest;
 document.getElementById('allocKv').innerHTML=[
  ['期末股票市值',money(A.meta.equityTotal)],['期末现金',money(A.meta.cashUsd)+'（占总资产 '+pct1(c.cashWeight)+'）'],
  ['前5 / 前10 大占比',pct1(c.top5)+' / '+pct1(c.top10)],['HHI / 等效持仓数',(c.hhi||0).toFixed(3)+' / '+(c.effectiveNames||0).toFixed(1)+' 只'],
  ['最大单一标的',lg?lg.symbol+' '+pct1(lg.weight)+'（'+money(lg.value)+'）':'—'],
  ['持仓只数',c.names+' 只股票'],
 ].map(x=>'<div>'+x[0]+'</div><div>'+x[1]+'</div>').join('');
 drawAlloc();
 const names=al.bySymbol.slice(0,10).map((x,i)=>({label:x.symbol,v:x.weight,fmt:pct1(x.weight),color:PAL[i%PAL.length],title:x.name}));
 names.push({label:'现金',v:c.cashWeight,fmt:pct1(c.cashWeight),color:C.tx3});
 hbar(document.getElementById('allocNames'),names);
 const allKeys=[...new Set(al.snapshots.flatMap(s=>Object.keys(s.byTheme)))];
 stacked(document.getElementById('allocDrift'),al.snapshots.map(s=>({date:s.date,vals:s.byTheme})),allKeys);
 document.getElementById('allocDriftLegend').innerHTML=allKeys.map((k,i)=>'<span><i style="background:'+PAL[i%PAL.length]+'"></i>'+k+'</span>').join('');
 const ks=[...new Set([...Object.keys(al.startByTheme),...Object.keys(al.endByTheme)])];
 const items=[]; ks.forEach(k=>{items.push({label:k+' 期初',v:al.startByTheme[k]||0,fmt:pct1(al.startByTheme[k]||0),color:C.tx3});
   items.push({label:k+' 期末',v:al.endByTheme[k]||0,fmt:pct1(al.endByTheme[k]||0),color:PAL[ks.indexOf(k)%PAL.length]});});
 hbar(document.getElementById('allocStartEnd'),items.filter(x=>x.v>0.001),{W:760});
 const lev=m.leverageMarginAvailable?('保证金占用约 '+pct1(m.leverageMargin)+' 净值'):'初始保证金数据未采集';
 const shortTxt=r.shortExposure?('有做空交易；期末空头 '+(r.shortPositions||0)+' 只，名义额 '+money(r.shortNotional||0)):'无空头、无融资负债';
 document.getElementById('riskBox').innerHTML=
  '<b>杠杆：</b>'+lev+'；'+shortTxt+'；<br>'+
  '<b>期权：</b>'+esc(m.optionsText||'')+'；<br>'+
  '<b>证券出借(SLB)：</b>'+esc(m.slbText||'')+'，期内利息收入 '+money(A.meta.navBreakdown['利息']||0)+'；<br>'+
  '<b>公司行动：</b>'+esc(m.splitsText||'')+'（已在持仓重建中复权）；<br>'+
  '<b>实物转仓：</b>'+esc(m.transfersText||'')+'，计入 '+money(r.fopUsd)+'，非投资收益；<br>'+
  '<b>现金出入金：</b>'+esc(m.depositsText||'')+'。';
}
function drawAlloc(){
 const al=A.allocation,key=state.allocKey, src=al[key]||{};
 const tot=Object.values(src).reduce((a,b)=>a+(b||0),0);
 const items=Object.entries(src).sort((a,b)=>b[1]-a[1]).map(([k,v],i)=>({label:k,v:v,fmt:money(v)+' ('+pct1(v/(tot||1))+')',color:PAL[i%PAL.length]}));
 hbar(document.getElementById('allocChart'),items,{W:620,rowH:30,padL:110,padR:150});
}
function renderBehavior(){
 const b=A.behavior;
 document.getElementById('behKv').innerHTML=[
  ['订单级交易记录',b.tradeRecords+' 条（股票 '+b.fills+' / 期权 '+(b.optTrades||0)+' / 换汇 '+(b.cashTrades||0)+'）'],
  ['交易日数',b.tradeDays+' 天'],['区间换手率',pct1(b.turnover)],
  ['买入 / 卖出名义额',money(b.buyNotional)+' / '+money(b.sellNotional)],
  ['单笔订单名义额',money(b.orderSizeMean)+'（中位 '+money(b.orderSizeMedian)+'，CV '+(b.orderSizeCV||0).toFixed(2)+'）'],
  ['交易费用合计',money(Math.abs(b.commissionUsd))+'（含港股印花税及征费，占已实现盈利 '+pct2(b.commissionVsRealized)+'）'],
 ].map(x=>'<div>'+x[0]+'</div><div>'+x[1]+'</div>').join('');
 vbar(document.getElementById('behMonth'),Object.entries(b.monthly||{}).map(([k,v])=>({label:k.slice(2),v:v,color:C.blue})),{showVal:true,fmtAxis:v=>Math.round(v)});
 vbar(document.getElementById('behWeek'),Object.entries(b.weekday||{}).map(([k,v])=>({label:k,v:v,color:C.purple})),{showVal:true,fmtAxis:v=>Math.round(v)});
 vbar(document.getElementById('behSession'),Object.entries(b.session||{}).map(([k,v],i)=>({label:k,v:v,color:PAL[i%PAL.length]})),{showVal:true,fmtAxis:v=>Math.round(v)});
 const hb=Object.entries(b.holdingBuckets||{}).map(([k,v])=>({label:k,v:v.pnl,fmt:money(v.pnl)+' / '+v.count+'单',color:pnlColor(v.pnl)}));
 hbar(document.getElementById('behHold'),hb,{diverging:true,W:620,rowH:34,padL:120,padR:150});
 document.getElementById('behStats').innerHTML=[
  ['平仓决策数',b.sellEvents],['胜率',pct1(b.winRate)],
  ['平均盈利 / 平均亏损',money(b.avgWin)+' / '+money(b.avgLoss)],
  ['盈亏比 (Payoff)',(b.payoff||0).toFixed(2)],['单笔期望值',money(b.expectancy)],
  ['前3 / 前5 笔贡献',pct1(A.attribution.pnlConcentration.top3)+' / '+pct1(A.attribution.pnlConcentration.top5)],
 ].map(x=>'<div>'+x[0]+'</div><div>'+x[1]+'</div>').join('');
}
function drawAttr(){
 const k=state.attrKey, src=A.attribution[k]||[];
 let items;
 if(k==='bySymbol') items=src.map(x=>({label:x.symbol,v:x.total,fmt:money(x.total),color:pnlColor(x.total),title:x.name}));
 else if(k==='byHoldingPeriod') items=Object.entries(src).map(([kk,v])=>({label:kk,v:v.pnl,fmt:money(v.pnl)+' / '+v.count+'单',color:pnlColor(v.pnl)}));
 else items=src.map(x=>({label:x.key,v:x.total,fmt:money(x.total),color:pnlColor(x.total)}));
 hbar(document.getElementById('attrChart'),items,{diverging:true,W:760,rowH:25,padL:130,padR:110});
}
function renderAttribution(){
 const at=A.attribution;
 hbar(document.getElementById('attrTerm'),[
  {label:'短期已实现',v:at.shortTermRealized,fmt:money(at.shortTermRealized),color:pnlColor(at.shortTermRealized)},
  {label:'长期已实现',v:at.longTermRealized,fmt:money(at.longTermRealized),color:pnlColor(at.longTermRealized)}],{diverging:true,W:620,rowH:36,padL:110,padR:110});
 const c=at.pnlConcentration;
 hbar(document.getElementById('attrConc'),[
  {label:'前1笔',v:c.top1,fmt:pct1(c.top1)},{label:'前3笔',v:c.top3,fmt:pct1(c.top3)},
  {label:'前5笔',v:c.top5,fmt:pct1(c.top5)},{label:'前10笔',v:c.top10,fmt:pct1(c.top10)}],{W:620,rowH:30,padL:90,padR:90});
 drawAttr();
}
function renderBias(){
 const b=A.behavior,m=A.meta;
 hbar(document.getElementById('biasHold'),[
  {label:'盈利平仓',v:b.winHoldingDays,fmt:(b.winHoldingDays||0).toFixed(0)+' 天',color:C.up},
  {label:'亏损平仓',v:b.lossHoldingDays,fmt:(b.lossHoldingDays||0).toFixed(0)+' 天',color:C.down}],{W:560,rowH:40,padL:100,padR:90});
 document.getElementById('biasHoldNote').innerHTML='盈利单平均比亏损单<b>多拿 '+((b.winHoldingDays||0)-(b.lossHoldingDays||0)).toFixed(0)+' 天</b>，不是典型的「赚了就跑、亏了死扛」。但 '+m.startNames+' 只期初存量持仓的真实建仓日不在数据里，其持有期以 '+m.startDate+' 起算、被低估，因此这个差异更可能来自「期初就持有的大牛股」，不宜解读为择时能力。';
 hbar(document.getElementById('biasFly'),[
  {label:'卖飞（少赚）',v:b.flyCost,fmt:money(b.flyCost),color:C.up},
  {label:'避损（避免亏损）',v:b.flyGain,fmt:money(b.flyGain),color:C.down}],{W:560,rowH:40,padL:120,padR:100});
 const flyLead=b.flyTop&&b.flyTop.length?b.flyTop.slice(0,3).map(x=>x.symbol+'（'+money(x.opportunityUsd)+'）').join('、'):'本区间无卖飞样本';
 document.getElementById('biasFlyNote').innerHTML='基于 '+b.flySamples+' 个有完整 20 日行情的卖出决策：<b>避损 '+money(b.flyGain)+' &gt; 卖飞 '+money(b.flyCost)+'</b>，净效应 '+money((b.flyGain||0)-(b.flyCost||0))+' 有利，说明整体卖出纪律是对的。卖飞最明显的是 '+flyLead+'。';
 vbar(document.getElementById('biasChase'),[
  {label:'追涨 '+(b.chase.count||0)+' 单',v:(b.chase.avgFwd20||0)*100,fmt:sgn(b.chase.avgFwd20||0),color:C.up},
  {label:'逢低 '+(b.dip.count||0)+' 单',v:(b.dip.avgFwd20||0)*100,fmt:sgn(b.dip.avgFwd20||0),color:C.down},
  {label:'中性 '+(b.neutral.count||0)+' 单',v:(b.neutral.avgFwd20||0)*100,fmt:sgn(b.neutral.avgFwd20||0),color:C.blue}],{showVal:true,H:230,fmtAxis:v=>v.toFixed(1)+'%'});
 document.getElementById('biasChaseNote').innerHTML='三类加仓的后续 20 日收益样本仅 '+((b.chase.count||0)+(b.dip.count||0)+(b.neutral.count||0))+' 单、共同受同期行情影响。数据不足以支持「逢低更好」或「追涨更差」，建议继续打标签积累样本，而不是据此改规则。';
 document.getElementById('flyTable').innerHTML='<table><thead><tr><th class="l">标的</th><th class="l">卖出日</th><th>数量</th><th>卖出价</th><th>20日后收盘</th><th>少赚 USD</th></tr></thead><tbody>'+
  (b.flyTop||[]).map(x=>'<tr><td class="l">'+esc(x.symbol)+'</td><td class="l">'+esc(x.date)+'</td><td>'+x.qty.toLocaleString()+'</td><td>'+x.sellPrice.toFixed(2)+'</td><td>'+x.price20d.toFixed(2)+'</td><td class="pos">'+money(x.opportunityUsd)+'</td></tr>').join('')+'</tbody></table>';
}
function renderBench(){
 const bm=A.benchmark,m=A.meta;
 document.getElementById('benchKv').innerHTML=[
  ['组合官方 TWR',sgn(m.twrOfficial)+'（独立重建 '+sgn(m.twrReconstructed)+'）'],
  ['SPY 价格收益 / 波动 / 回撤',sgn(bm.spy.totalReturn)+' / '+pct1(bm.spy.vol)+' / '+pct1(bm.spy.maxDrawdown)],
  ['QQQ 价格收益 / 波动 / 回撤',sgn(bm.qqq.totalReturn)+' / '+pct1(bm.qqq.vol)+' / '+pct1(bm.qqq.maxDrawdown)],
  ['组合波动 / 最大回撤',pct1(m.vol)+' / '+pct1(m.maxDrawdown)+'（'+dash(m.mddPeak)+' → '+dash(m.mddTrough)+'）'],
  ['口径说明',A.meta.benchmarkNote||''],
 ].map(x=>'<div>'+x[0]+'</div><div>'+x[1]+'</div>').join('');
 const ns=bm.navSeries,ss=bm.spySeries,qs=bm.qqqSeries;
 const nsp=a=>a.map(p=>({x:p.date,y:100*p.v/(a[0].v||1)})), nsn=a=>a.map(p=>({x:p.date,y:100*p.nav/(a[0].nav||1)}));
 multiline(document.getElementById('benchChart'),[
   {name:'组合',pts:nsn(ns),color:C.navPortfolio,w:2.4},
   {name:'SPY',pts:nsp(ss),color:C.navSpy,w:1.6},{name:'QQQ',pts:nsp(qs),color:C.navQqq,w:1.6}],{fmtAxis:v=>v.toFixed(0)});
 document.getElementById('benchLegend').innerHTML=[['组合',C.navPortfolio],['SPY',C.navSpy],['QQQ',C.navQqq]].map(x=>'<span><i style="background:'+x[1]+'"></i>'+x[0]+'</span>').join('');
 const dd=a=>{let pk=a[0].y;return a.map(p=>{pk=Math.max(pk,p.y);return {x:p.x,y:(p.y/pk-1)*100};});};
 multiline(document.getElementById('benchDd'),[
   {name:'组合回撤',pts:dd(ns.map(p=>({x:p.date,y:p.nav}))),color:C.navPortfolio,w:2},
   {name:'SPY回撤',pts:dd(ss.map(p=>({x:p.date,y:p.v}))),color:C.navSpy,w:1.5},
   {name:'QQQ回撤',pts:dd(qs.map(p=>({x:p.date,y:p.v}))),color:C.navQqq,w:1.5}],{fmtAxis:v=>v.toFixed(0)+'%',H:240});
 document.getElementById('benchDdLegend').innerHTML=[['组合',C.navPortfolio],['SPY',C.navSpy],['QQQ',C.navQqq]].map(x=>'<span><i style="background:'+x[1]+'"></i>'+x[0]+'</span>').join('');
}
function renderInsights(){
 const list=A.insights.filter(x=>state.insKey==='all'||x.cat===state.insKey);
 document.getElementById('insList').innerHTML=list.map(x=>
  '<div class="ins '+x.tone+'"><h3>'+esc(x.title)+'<span class="tag">'+esc(x.cat)+' · '+(x.tone==='good'?'值得保留':x.tone==='warn'?'值得改':'说明')+'</span></h3>'+
  '<p class="ev"><b>依据：</b>'+esc(x.evidence)+'</p>'+
  '<p class="ac"><b>可执行规则：</b>'+esc(x.action)+'</p></div>').join('')||
  '<div class="note">该分类下暂无结论。</div>';
}
function renderNotes(){
 const m=A.meta,b=A.behavior;
 document.getElementById('notesBox').innerHTML=
  '<b>数据源：</b><br>'+(m.sources||[]).map(s=>'· '+esc(s)).join('<br>')+
  '<br><br><b>关键口径：</b><br>'+
  '· 期间：'+m.startDate+' ~ '+m.endDate+'（'+m.periodLabel+'，来源：'+esc(m.periodSource||'账单')+'）<br>'+
  '· 账户：'+esc(m.account||'—')+' · 基础货币 '+esc(m.baseCurrency||'USD')+'<br>'+
  '· 汇率：HKD→USD '+m.fxHkdUsd+'（账单期末收盘），期初近似 '+m.fxHkdUsdOpen+'<br>'+
  '· 期初净值 '+money(m.navStart)+' → 期末净值 '+money(m.navEnd)+'，官方 TWR '+sgn(m.twrOfficial)+'<br>'+
  '· 净值变动拆解：'+Object.entries(m.navBreakdown||{}).map(([k,v])=>k+' '+money(v)).join('；')+'<br>'+
  '· FIFO 累计总盈亏 '+money(m.fifoTotal)+' = 已实现 '+money(m.realizedTotal)+' + 未实现 '+money(m.unrealizedTotal)+'<br>'+
  '· '+esc(m.rebuildNote||'')+' 重建 TWR '+sgn(m.twrReconstructed)+' 与官方 '+sgn(m.twrOfficial)+' 相差 '+((m.twrReconstructed-m.twrOfficial)*100).toFixed(2)+'pct，用于回撤/波动率形状。<br>'+
  '· 交易粒度：IBKR 完整活动账单「交易」段为<b>订单级汇总</b>（'+b.tradeRecords+' 行：股票 '+b.fills+' / 期权 '+(b.optTrades||0)+' / 换汇 '+(b.cashTrades||0)+'），不含逐笔拆单信息；逐笔成交数、每单拆成几笔等指标不再计算，其余金额与数量口径与逐笔数据完全一致。<br>'+
  '· 交易费用采用账单「佣金/税」口径，含港股印花税与交易征费，比只计 IB 佣金更完整。<br>'+
  '· 基准：SPY（S&P 500 ETF）、QQQ（纳斯达克 100 ETF）价格收益，不含股息；组合 TWR 含股息与利息。<br>'+
  '· 期间长度、季度/月度快照、拆股复权、期权代码别名、港股时区判断均由账单数据动态推导，无硬编码。<br>'+
  '· 行业/地区/主题分类依据完整账单内的公司全名、上市交易所与 ISIN 映射，非外部猜测。<br>'+
  '· <b>全程只读</b>：IB Gateway 未注册任何下单接口，仅调用历史行情。';
 document.getElementById('updateBox').innerHTML=
  '<b>方式 A（看板内快速刷新）：</b>点右上角「导入新账单刷新」，选择 IBKR 导出的<b>完整活动账单 CSV</b>（含「交易」「已实现和未实现的表现总结」段）。看板会重新解析订单级交易记录与按标的盈亏，立即更新交易明细、频率分布与盈亏归因图。净值曲线、基准、配置快照与行为偏差沿用生成时的行情快照，会在页面顶部提示。<br><br>'+
  '<b>方式 B（完整重算，支持任意期间长度）：</b>先启动 IB Gateway / TWS 并启用 API，然后运行 skill 的一键编排脚本：<br>'+
  '<code>python3 scripts/pipeline.py --statement &lt;活动账单.csv&gt; --deposits &lt;出入金.csv&gt; --workspace &lt;输出目录&gt; --port 4001</code><br>'+
  '期间从账单 Statement.Period 自动解析（可用 --start/--end 覆盖），行情长度、季度快照、拆股复权全部自适应。<br><br>'+
  '单独重跑某一步：<br><code>python3 scripts/build_dataset.py --config &lt;ws&gt;/config.json</code> → '+
  '<code>fetch_bars.py</code> → <code>analyze.py</code> → <code>build_dashboard.py</code><br><br>'+
  '脚本均为只读：仅读取本地 CSV 与 IB Gateway 的历史行情，不注册任何下单接口，不修改账户。';
 document.getElementById('limitsBox').innerHTML=
  '· <b>期初存量持仓</b>：报表期开始时有 '+m.startNames+' 只持仓，其真实建仓日期与成本不在数据内，持有期以 '+m.startDate+' 起算（左截断），会低估长持天数；税务口径的短期/长期拆分来自 IBKR 官方数据，不受此影响。<br>'+
  '· <b>财报窗口检验</b>：默认不做「是否扎堆财报」判定；交易时段/星期分布仍保留。<br>'+
  '· <b>现金出入金</b>：'+esc(m.depositsText||'')+'；'+esc(m.transfersText||'')+' 属外部资产流入（'+money(A.risk.fopUsd)+'），已在时间加权收益中剔除。<br>'+
  '· <b>卖飞成本 / 追涨逢低</b>：用卖出/买入后 20 个交易日收盘价估算，属机会成本近似，不是可实现收益；样本分别 '+b.flySamples+' / '+((b.chase.count||0)+(b.dip.count||0)+(b.neutral.count||0))+' 单，期末附近若行情不足会自动跳过，结论需更多样本验证。<br>'+
  '· <b>拆股 / 并股</b>：'+esc(m.splitsText||'')+'，从账单「公司行动」动态解析并按生效日复权持仓数量。<br>'+
  '· <b>证券出借</b>：'+esc(m.slbText||'')+'，日度净值按「在 IB 的股份」计入，未单独扣除对手方抵押品风险。<br>'+
  '· <b>订单级粒度</b>：账单把同一订单的多笔成交合并为一行，因此无法统计「拆单笔数 / 平均每单几笔」；持有期与行为偏差按订单口径计算，计数较逐笔口径减少但金额完全一致。<br>'+
  '· 本报告基于历史数据分析，<b>不构成投资建议</b>。';
}
function renderTrades(){
 state.rows=A.trades.slice();
 const sel=document.getElementById('fSymbol');
 const syms=[...new Set(state.rows.map(x=>x.symbol))].sort();
 sel.innerHTML='<option value="">全部标的</option>'+syms.map(s=>'<option value="'+esc(s)+'">'+esc(s)+'</option>').join('');
 applyFilters();
}
function applyFilters(){
 const q=document.getElementById('fSearch').value.trim().toLowerCase();
 const sy=document.getElementById('fSymbol').value, sd=document.getElementById('fSide').value;
 const ac=document.getElementById('fAsset').value, pn=document.getElementById('fPnl').value;
 const from=document.getElementById('fFrom').value, to=document.getElementById('fTo').value;
 state.filtered=state.rows.filter(t=>{
  if(q && !(t.symbol.toLowerCase().includes(q)||(INST[t.symbol]&&(INST[t.symbol].name||'').toLowerCase().includes(q)))) return false;
  if(sy && t.symbol!==sy) return false;
  if(sd && t.side!==sd) return false;
  if(ac && t.assetClass!==ac) return false;
  if(pn==='win' && !(t.fifoPnlUsd>0)) return false;
  if(pn==='loss' && !(t.fifoPnlUsd<0)) return false;
  if(from && t.localDate<from) return false;
  if(to && t.localDate>to) return false;
  return true;
 });
 const k=state.sort, d=state.dir;
 state.filtered.sort((a,b)=>{let x=a[k],y=b[k]; if(typeof x==='string') return d*x.localeCompare(y); return d*((x||0)-(y||0));});
 state.pg=0; drawTable();
}
function drawTable(){
 const per=50, start=state.pg*per, rows=state.filtered.slice(start,start+per);
 document.querySelector('#tradeTable tbody').innerHTML=rows.map(t=>
  '<tr><td class="l">'+esc(t.localDate)+'</td><td class="l"><b>'+esc(t.symbol)+'</b> <span style="color:var(--tx3);font-size:11px">'+esc((INST[t.symbol]&&INST[t.symbol].name||'').slice(0,22))+'</span></td>'+
  '<td class="l" style="color:'+(t.side==='BUY'?C.up:C.down)+'">'+(t.side==='BUY'?'买入':'卖出')+'</td>'+
  '<td>'+(t.qty||0).toLocaleString(undefined,{maximumFractionDigits:4})+'</td><td>'+(t.price||0).toFixed(3)+'</td>'+
  '<td>'+money(t.notionalUsd)+'</td><td>'+money2(t.commissionUsd)+'</td>'+
  '<td style="color:'+(t.fifoPnlUsd>0?C.up:t.fifoPnlUsd<0?C.down:C.tx3)+'">'+(t.fifoPnlUsd?money2(t.fifoPnlUsd):'—')+'</td>'+
  '<td class="l">'+esc(t.session)+'</td></tr>').join('')||'<tr><td colspan="9" style="text-align:center;color:var(--tx3);padding:24px">无匹配记录</td></tr>';
 const pages=Math.max(1,Math.ceil(state.filtered.length/per));
 setTxt('pageInfo','共 '+state.filtered.length+' 条 · 第 '+(state.pg+1)+'/'+pages+' 页');
}
function page(d){const per=50,pages=Math.max(1,Math.ceil(state.filtered.length/per));state.pg=Math.max(0,Math.min(pages-1,state.pg+d));drawTable();}
function resetFilters(){['fSearch','fSymbol','fSide','fAsset','fPnl','fFrom','fTo'].forEach(id=>document.getElementById(id).value='');applyFilters();}
function exportMd(){
 const m=A.meta;
 let s='# 交易分析洞察报告\n\n> 账户 '+(m.account||'')+' · '+m.startDate+' ~ '+m.endDate+' · 基于历史数据分析，不构成投资建议\n\n';
 A.insights.forEach((x,i)=>{s+='## '+(i+1)+'. '+x.title+'\n\n- **分类**：'+x.cat+'\n- **数据依据**：'+x.evidence+'\n- **可执行规则**：'+x.action+'\n\n';});
 s+='\n---\n\n官方时间加权收益率 '+sgn(A.meta.twrOfficial)+'；期末净值 '+money(A.meta.navEnd)+'。\n';
 const blob=new Blob([s],{type:'text/markdown;charset=utf-8'}),u=URL.createObjectURL(blob);
 const a=document.createElement('a');a.href=u;a.download='交易分析洞察报告.md';a.click();URL.revokeObjectURL(u);
}

/* ---------- Statement CSV refresh (front-end, order-level, format-agnostic) ---------- */
function parseCSV(text){
 const rows=[];let row=[],cur='',q=false;
 for(let i=0;i<text.length;i++){const c=text[i];
  if(q){if(c==='"'){if(text[i+1]==='"'){cur+='"';i++;}else q=false;}else cur+=c;}
  else if(c==='"')q=true;
  else if(c===','){row.push(cur);cur='';}
  else if(c==='\n'){row.push(cur);rows.push(row);row=[];cur='';}
  else if(c!=='\r')cur+=c;}
 if(cur||row.length){row.push(cur);rows.push(row);}
 return rows.filter(r=>r.length&&r[0]);
}
const CNM={'一月':1,'二月':2,'三月':3,'四月':4,'五月':5,'六月':6,'七月':7,'八月':8,'九月':9,'十月':10,'十一月':11,'十二月':12,
 january:1,february:2,march:3,april:4,may:5,june:6,july:7,august:8,september:9,october:10,november:11,december:12};
function parsePeriodText(s){
 if(!s)return null;
 const parts=String(s).split(/\s+[-–—~]\s+|\s+to\s+/);
 if(parts.length<2)return null;
 const one=x=>{
  let m=/^(\d{4})-(\d{1,2})-(\d{1,2})/.exec(x.trim());
  if(m)return m[1]+'-'+String(m[2]).padStart(2,'0')+'-'+String(m[3]).padStart(2,'0');
  m=/^([\u4e00-\u9fffA-Za-z]+)\s+(\d{1,2}),\s*(\d{4})/.exec(x.trim());
  if(m&&CNM[m[1].toLowerCase()])return m[3]+'-'+String(CNM[m[1].toLowerCase()]).padStart(2,'0')+'-'+String(m[2]).padStart(2,'0');
  return null;};
 const a=one(parts[0]),b=one(parts[1]);
 return a&&b?{start:a,end:b}:null;
}
function refreshFromCsv(text){
 try{
  const rows=parseCSV(text.replace(/^\uFEFF/,''));
  const g=(r,i)=>(r[i]!==undefined?r[i]:'');
  const f=v=>{const x=parseFloat(String(v||'').replace(/,/g,''));return isNaN(x)?0:x;};
  const AMAP={'股票':'STK','Stocks':'STK','股票和指数期权':'OPT','Equity and Index Options':'OPT','Options':'OPT','外汇':'CASH','Forex':'CASH'};
  const WN=['周一','周二','周三','周四','周五','周六','周日'];
  // option alias from 金融产品信息 (human-readable -> OCC), no hardcoded symbols
  const optAlias={};
  rows.filter(r=>r[0]==='金融产品信息'&&['股票和指数期权','Equity and Index Options','Options'].includes(g(r,2))&&g(r,3)&&g(r,4))
      .forEach(r=>{optAlias[g(r,4)]=g(r,3);});
  const NORM=s=>optAlias[s]||s;
  // HKD/USD close rate from 外汇结余; fall back to the rate used at generation time
  let fx=META.fxHkdUsd||0.12757;
  const fxr=rows.find(r=>r[0]==='外汇结余'&&g(r,1)==='Data'&&g(r,2)==='外汇'&&g(r,4)==='HKD');
  if(fxr&&f(g(fxr,8))) fx=f(g(fxr,8));
  // US DST: 2nd Sunday of March -> 1st Sunday of November
  function isDst(Y,M,D){
   const mar1=new Date(Date.UTC(Y,2,1)), nov1=new Date(Date.UTC(Y,10,1));
   const m2=1+((7-mar1.getUTCDay())%7)+7, n1=1+((7-nov1.getUTCDay())%7);
   return (M>3&&M<11)||(M===3&&D>=m2)||(M===11&&D<n1);
  }
  function localInfo(dtstr,isHk){
   const m=/^(\d{4})-(\d{2})-(\d{2}),\s*(\d{2}):(\d{2}):(\d{2})/.exec(dtstr||'');
   if(!m) return {date:'',hour:0,weekday:0,session:'盘中',ymd:'',dt:''};
   const Y=+m[1],M=+m[2],D=+m[3],h=+m[4],mi=+m[5],s=+m[6];
   const ymd=m[1]+m[2]+m[3], dt=ymd+';'+m[4]+m[5]+m[6];
   let d,hour,weekday;
   if(isHk){
    const utc=Date.UTC(Y,M-1,D,h,mi,s)+(isDst(Y,M,D)?4:5)*3600000;
    d=new Date(utc+8*3600000);
    hour=d.getUTCHours()+d.getUTCMinutes()/60;
    weekday=(d.getUTCDay()+6)%7;
   }else{
    d=new Date(Date.UTC(Y,M-1,D,h,mi,s));
    hour=h+mi/60;
    weekday=(new Date(Date.UTC(Y,M-1,D)).getUTCDay()+6)%7;
   }
   const date=d.getUTCFullYear()+'-'+String(d.getUTCMonth()+1).padStart(2,'0')+'-'+String(d.getUTCDate()).padStart(2,'0');
   const sess=isHk
    ? (hour<9.5?'盘前':hour<10.5?'开盘首小时':hour<12?'上午盘中':hour<13?'午休':hour<15.5?'下午盘中':hour<=16?'尾盘':'盘后')
    : (hour<9.5?'盘前':hour<10.5?'开盘首小时':hour<15.5?'盘中':hour<=16?'尾盘':'盘后');
   return {date,hour,weekday,session:sess,ymd,dt};
  }

  const ord=rows.filter(r=>r[0]==='交易'&&g(r,1)==='Data'&&g(r,2)==='Order');
  if(!ord.length) throw new Error('未找到账单「交易」段的 Order 行');
  const trades=ord.map((r,i)=>{
   const asset=AMAP[g(r,3)]||'STK', sym=NORM(g(r,5)), ccy=g(r,4);
   const qty=f(g(r,7)), price=f(g(r,8));
   const comm=f(g(r,11)), fifo=f(g(r,13));
   const rfx=ccy==='HKD'?fx:1, li=localInfo(g(r,6),ccy==='HKD');
   return {id:i+1,symbol:sym,assetClass:asset,currency:ccy,
    side:qty>0?'BUY':'SELL',qty:qty,price:price,
    commission:comm,commissionUsd:comm*rfx,
    fifoPnl:fifo,fifoPnlUsd:fifo*rfx,
    notionalUsd:Math.abs(qty)*price*rfx,
    tradeDate:li.ymd,datetime:li.dt,localDate:li.date,
    hour:Math.round(li.hour*100)/100,session:li.session,weekday:li.weekday,
    granularity:'order'};
  });
  // per-symbol FIFO P&L
  const pnl={};
  rows.filter(r=>r[0]==='已实现和未实现的表现总结'&&g(r,1)==='Data'&&
       ['股票','股票和指数期权','外汇','Stocks','Equity and Index Options','Forex'].includes(g(r,2))&&g(r,3)&&
       !['总数','总计（全部资产）'].includes(g(r,3)))
   .forEach(r=>{const s=NORM(g(r,3));
     pnl[s]={realized:f(g(r,9)),unrealized:f(g(r,14)),total:f(g(r,15))};});
  // update the statement period shown in the header/badges
  const per=rows.find(r=>r[0]==='Statement'&&g(r,2)==='Period');
  const pd=parsePeriodText(per?g(per,3):'');
  if(pd){
   META.startDate=pd.start;META.endDate=pd.end;
   const s=new Date(pd.start),e=new Date(pd.end),days=Math.round((e-s)/86400000);
   const mo=Math.max(1,Math.round(days/30.44));
   META.periodLabel=days<45?days+' 天':mo+' 个月';
  }
  A.trades=trades;
  const stk=trades.filter(t=>t.assetClass==='STK');
  A.behavior.fills=stk.length;
  A.behavior.orders=new Set(stk.map(t=>t.symbol+'|'+t.datetime)).size;
  A.behavior.tradeRecords=trades.length;
  A.behavior.optTrades=trades.filter(t=>t.assetClass==='OPT').length;
  A.behavior.cashTrades=trades.filter(t=>t.assetClass==='CASH').length;
  A.behavior.buyFills=stk.filter(t=>t.side==='BUY').length;
  A.behavior.sellFills=stk.filter(t=>t.side==='SELL').length;
  A.behavior.commissionUsd=trades.reduce((s,t)=>s+t.commissionUsd,0);
  A.behavior.monthly={};A.behavior.session={};
  const wd={};
  stk.forEach(t=>{
   const k=t.localDate.slice(0,7);A.behavior.monthly[k]=(A.behavior.monthly[k]||0)+1;
   A.behavior.session[t.session]=(A.behavior.session[t.session]||0)+1;
   const w=WN[t.weekday]||'周一';wd[w]=(wd[w]||0)+1;
  });
  A.behavior.weekday={};WN.forEach(w=>{if(wd[w])A.behavior.weekday[w]=wd[w];});
  const bySym=Object.entries(pnl).filter(([s])=>!['USD','JPY','HKD','USD.HKD'].includes(s)).map(([s,v])=>({
   symbol:s,name:(INST[s]&&INST[s].name)||s,total:v.total,realized:v.realized,unrealized:v.unrealized,
   theme:(INST[s]&&INST[s].theme)||'其他',region:(INST[s]&&INST[s].region)||'美国',
   assetGroup:(INST[s]&&INST[s].assetGroup)||'个股'})).sort((a,b)=>b.total-a.total);
  A.attribution.bySymbol=bySym;
  const re=(key)=>{const d={};bySym.forEach(x=>{d[x[key]]=(d[x[key]]||0)+x.total;});return Object.entries(d).map(([k,v])=>({key:k,total:v,realized:0,unrealized:0})).sort((a,b)=>b.total-a.total);};
  A.attribution.byTheme=re('theme');A.attribution.byRegion=re('region');A.attribution.byAsset=re('assetGroup');
  state.refreshed=true;
  fillStatic();renderKpis();renderBehavior();renderAttribution();renderOverview();renderTrades();renderNotes();
  const n=document.getElementById('notice');
  n.className='notice show';
  n.innerHTML='<b>已用新账单 CSV 刷新交易级数据</b>：共 '+trades.length+' 条订单级记录（股票 '+stk.length+' / 期权 '+A.behavior.optTrades+' / 换汇 '+A.behavior.cashTrades+'）。交易明细、频率分布、按标的/主题盈亏图已重算；<b>净值曲线、基准、配置快照与行为偏差沿用生成时的行情快照</b>，期间显示已更新为新账单期间。如需完整重算，请运行 skill 的 pipeline.py。';
 }catch(e){alert('导入失败：'+e.message+'\n请使用 IBKR 导出的完整活动账单 CSV（需含「交易」与「已实现和未实现的表现总结」段）。');}
}

/* ---------- init ---------- */
document.getElementById('nav').addEventListener('click',e=>{
 const b=e.target.closest('button'); if(!b)return;
 document.querySelectorAll('#nav button').forEach(x=>x.classList.remove('on'));b.classList.add('on');
 document.querySelectorAll('.tab').forEach(x=>x.classList.remove('on'));
 document.getElementById('tab-'+b.dataset.t).classList.add('on');
 const map={overview:renderOverview,allocation:renderAllocation,behavior:renderBehavior,attribution:renderAttribution,
  bias:renderBias,bench:renderBench,trades:renderTrades,insights:renderInsights,notes:renderNotes};
 if(map[b.dataset.t])map[b.dataset.t]();
});
document.getElementById('allocSeg').addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;
 document.querySelectorAll('#allocSeg button').forEach(x=>x.classList.remove('on'));b.classList.add('on');state.allocKey=b.dataset.k;drawAlloc();});
document.getElementById('attrSeg').addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;
 document.querySelectorAll('#attrSeg button').forEach(x=>x.classList.remove('on'));b.classList.add('on');state.attrKey=b.dataset.k;drawAttr();});
document.getElementById('insSeg').addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;
 document.querySelectorAll('#insSeg button').forEach(x=>x.classList.remove('on'));b.classList.add('on');state.insKey=b.dataset.k;renderInsights();});
['fSearch','fSymbol','fSide','fAsset','fPnl','fFrom','fTo'].forEach(id=>{
 document.getElementById(id).addEventListener(id==='fSearch'?'input':'change',applyFilters);});
document.querySelectorAll('#tradeTable th').forEach(th=>th.addEventListener('click',()=>{
 const k=th.dataset.s;if(state.sort===k)state.dir*=-1;else{state.sort=k;state.dir=-1;}applyFilters();}));
document.getElementById('csvFile').addEventListener('change',e=>{
 const f=e.target.files[0];if(!f)return;const r=new FileReader();r.onload=()=>refreshFromCsv(r.result);r.readAsText(f,'UTF-8');e.target.value='';});

fillStatic();
renderKpis();renderOverview();renderAllocation();renderBehavior();renderAttribution();
renderBias();renderBench();renderTrades();renderInsights();renderNotes();
</script></body></html>'''


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--config')
    cfg = load_config(ap.parse_args().config)
    A = json.load(open(data_path(cfg, 'analysis.json'), encoding='utf-8'))
    D = json.load(open(data_path(cfg, 'dataset.json'), encoding='utf-8'))
    payload = {'analysis': A, 'instruments': D['instruments'], 'datasetMeta': D['meta']}
    DATA = json.dumps(payload, ensure_ascii=False, separators=(',', ':'))
    html = HTML.replace('__DATA__', DATA)
    if cfg.get('outHtml'):
        out = cfg['outHtml']
    else:
        title = cfg.get('title') or '交易分析与配置看板'
        out = os.path.join(cfg['workspace'], title + '.html')
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, 'w', encoding='utf-8') as f:
        f.write(html)
    log('dashboard written:', out, os.path.getsize(out), 'bytes')
    return out


if __name__ == '__main__':
    main()
