"use strict";
// 开局对照只切换显示，底图仍来自两次独立飞行的逐格归属。
function openingDiff(){
  const r=cases[scenario].runs;
  const count=r.v25.owner.reduce((n,v,i)=>n+Number(v!==r.v22.owner[i]),0);
  $("editCount").textContent="本局开局有 "+count+" 格换了负责人。"+r.v25.edits.map(e=>e.ids[0]+" 号 → "+e.ids[1]+" 号　"+e.moved+" 格").join("　·　");
}
$("pairOnly").onclick=()=>{
  const on=$("cards").classList.toggle("pair");
  $("pairOnly").setAttribute("aria-pressed",on);
  $("pairOnly").textContent=on?"显示全部五版":"对照分区 · v2.2 / v2.5";
  if(on){layer="owner";pilot=-1;seek(0)}
};
const allCases = [...cases,...data.study,...data.history,...data.location_cases,...data.boundary];
const extraNames={geometry:"规则调区",a:"v2.5-A · 仅开局",b:"v2.5-B · 仅途中"};
const runName=k=>names[k]||extraNames[k];
const sampleOf=p=>["boundary","study","history"].find(key=>data[key].includes(p));
const partitions = {rcb:"递归二分",balanced:"均衡 Lloyd",lloyd:"Lloyd"};
const reasons = {
  no_pass:"所有候选都未通过预测筛选，保留原案",
  retain:"原案在筛选和排序后胜出",
  small_gain:"预计节省不足 "+data.rule.gain+" 秒，保留原案",
  priority:"原案未过预测门槛，改选通过筛选的方案",
  faster:"预计节省至少 "+data.rule.gain+" 秒，换用新方案",
  no_global_plan:"没有可行的全图分配，回退到滚动派工"
};
const gateNames={base:"原案",wait:"等待增幅过大",budget:"预计超预算",small_gain:"收益不足",pass:"通过"};
const fmt=x=>x.toFixed(1);
const signed=x=>x>0?"+"+x:String(x);
const condition=p=>(p.smoke?"加烟":"静态")+" · "+(p.pause?"停机":"不停机");
const label=p=>p.seed+" "+p.terrain+" · "+(p.location?p.location+" · ":"")+condition(p);
const title=o=>partitions[o.option.name]+" / "+(o.option.proposal===null?"不限":o.option.proposal+" 秒");
const diff=(p,k)=>p.runs[k].full-p.runs.v22.full;
const delta=d=>Math.abs(d)<.05?"持平":(d<0?"快 ":"慢 ")+fmt(Math.abs(d))+" 秒";
const pass=o=>o.pred.breach<=data.rule.risk && o.pred.mean<=240;
const letter=i=>String.fromCharCode(65+i);
const source=p=>data.boundary.includes(p)?"调区测试":p.location?"位置实验":cases.includes(p)?"演示":data.history.includes(p)?"历史复盘":"换案测试";
const choice=(p,k)=>k==="v24"?p.switch.chosen:p.chosen;
const scoreRule=data.switchRule;
const rule24="七组模型分别预测全图节省、重点等待变化和重点平均等待。保守估计用节省均值减去一份组间标准差，两项等待均值各加一份对应标准差。重点平均须在 "+
  (240-scoreRule.margin)+" 秒以内，相对原案最多多等 "+scoreRule.slack+" 秒。预计全图至少节省 "+scoreRule.gain+" 秒，且不低于等待增量的两倍。在通过者中选保守节省最多的方案。组间分歧只作筛选参考。";
const rule23="预测重点平均等待不超过 240 秒，且超标风险分不超过 "+data.rule.risk+" 才能入围。预计搜完用时与最快相差 5 秒以内时，先比较收尾，再比较两类重复覆盖之和。原案也过关时，换案须预计节省至少 "+data.rule.gain+" 秒。全部未过关则保留原案。风险分未经概率校准。";
allCases.forEach((p,i)=>$("inspect").add(new Option(source(p)+" · "+label(p),i)));

const showFrontier=mountPareto(i=>{
  if(i<2)changeScene(i);
  inspect(i);
});

function inspectBoundary(p){
  const r=p.runs.v25;
  const shifts=r.shifts.filter(e=>e.trigger==="pause").length;
  $("reason").textContent=source(p)+" · "+label(p)+"　工时模型如何影响分工";
  $("verdict").textContent="v2.5 相对 v2.2，全图"+delta(diff(p,"v25"))+"，重点平均"+delta(r.mean-p.runs.v22.mean)+
    "。途中变更边界 "+r.shifts.length+" 次，其中核实触发 "+shifts+" 次。";
  document.querySelector("#candidates thead tr").innerHTML=["策略","开局调区","移交格次","途中调区","重点平均","重点 P90","全图搜完","全员落地"].map(t=>"<th>"+t+"</th>").join("");
  document.querySelector("#candidates tbody").innerHTML=Object.entries(p.runs).map(([key,v])=>{
    const cells=[runName(key),v.edits.length,v.edits.reduce((a,e)=>a+e.moved,0),v.shifts.length,fmt(v.mean),v.p90,v.full,v.home];
    return '<tr class="'+(key==="v25"?"selected":"")+'">'+cells.map((c,i)=>'<td class="'+(i===4&&v.breach?"over":"")+'">'+c+"</td>").join("")+"</tr>";
  }).join("");
}
function inspect(i, syncSample=true){
  const p=allCases[i], k=$("version").value, newer=k==="v24";
  openingDiff();
  const sample=sampleOf(p), recent=sample==="boundary";
  $("version").hidden=$("legacyNotes").hidden=recent;
  const edits=p.runs.v25.edits;
  $("boundaryNote").textContent="v2.5 开局　"+(edits.length?edits.map(e=>e.ids[0]+" 号 → "+e.ids[1]+" 号移交 "+e.moved+" 格，两机较长预计工时 "+fmt(Math.max(...e.before))+" → "+fmt(Math.max(...e.after))+" 秒").join("。"):"沿用原分区")+"。时间均以秒计。";
  $("inspect").value=i;
  showFrontier(i);
  if(recent)inspectBoundary(p);
  else {
  const chosen=choice(p,k), o=p.options[chosen];
  const action=!newer||!o?reasons[p.reason]:chosen?"换用 "+letter(chosen)+"，保守预计节省 "+
      fmt(p.switch.scores[chosen].gain-p.switch.scores[chosen].gain_sd)+" 秒":
      "保留 A，其他开局均未通过筛选";
  $("reason").textContent=source(p)+" · "+label(p)+"　"+names[k]+"　"+action+"。";
  const feasible=p.options.filter(a=>!a.actual.breach).sort((a,b)=>a.actual.full-b.actual.full);
  const best=feasible[0];
  $("verdict").textContent=o?
    "选中 "+letter(chosen)+" "+title(o)+"，实际比 v2.2 全图"+delta(diff(p,k))+
    "，重点平均"+delta(p.runs[k].mean-p.runs.v22.mean)+"。"+
    (best?"事后看，满足 240 秒目标的最快方案是 "+letter(p.options.indexOf(best))+" "+title(best)+"，用时 "+best.actual.full+" 秒。":
      "事后看，本局所有方案的重点平均等待都超过 240 秒。"):
    "本局未产生可供模型挑选的开局。";
  $("rule").textContent=newer?rule24:rule23;
  const columns=newer?["预计节省","模型分歧","保守节省","实测节省","保守等待增量","保守重点平均","实测重点平均","筛选"]:
    ["预测搜完","实测搜完","预测重点等待","实测重点等待","超标风险分","门槛","实测收尾","跨机重叠"];
  document.querySelector("#candidates thead tr").innerHTML=["分区与开局预算",...columns].map(c=>"<th>"+c+"</th>").join("");
  const td=(v,cls="")=>'<td class="'+cls+'">'+v+'</td>';
  document.querySelector("#candidates tbody").innerHTML=p.options.map((a,j)=>{
    const v=a.actual, q=a.pred, s=p.switch.scores[j];
    const observed=td(fmt(v.mean),v.breach?"over":"");
    const cells=newer?
      td(fmt(s.gain))+td(fmt(s.gain_sd))+td(fmt(s.gain-s.gain_sd))+
      td(p.runs.v22.full-v.full,a===best?"win":"")+td(fmt(s.wait_change+s.wait_change_sd))+
      td(fmt(s.mean+s.mean_sd))+observed+td(gateNames[s.gate]):
      td(fmt(q.full))+td(v.full,a===best?"win":"")+td(fmt(q.mean))+observed+
      td(q.breach.toFixed(3))+td(pass(a)?"通过":"拦下")+td(v.tail)+td(pct(v.shared));
    return '<tr class="'+(j===chosen?"selected":"")+'">'+td(letter(j)+"　"+title(a)+(j===chosen?"　✓":""))+cells+"</tr>";
  }).join("");
  }
  if(syncSample && sample && sample!==$("sample").value){
    $("sample").value=sample;
    renderMatrix();
  }
  document.querySelectorAll("#matrix button").forEach(b=>b.setAttribute("aria-pressed",+b.dataset.id===i));
}
$("inspect").onchange=()=>{
  const i=+$("inspect").value;
  if(i<2)changeScene(i);
  inspect(i);
};
$("version").onchange=()=>{
  if($("sample").value!=="boundary")$("compare").value=$("version").value;
  renderMatrix();
  inspect(+$("inspect").value,false);
};
document.querySelectorAll("[data-case]").forEach(b=>b.addEventListener("click",()=>inspect(+b.dataset.case)));
const shortLabels=["静不停","静停","烟不停","烟停"];
function renderMatrix(preferred){
  const keys=Object.keys(data[$("sample").value][0].runs);
  const prev=typeof preferred==="string"?preferred:$("compare").value;
  $("compare").replaceChildren(...keys.filter(k=>k!=="v22").reverse().map(k=>new Option(runName(k),k)));
  $("compare").value=keys.includes(prev)?prev:"v25";
  const sample=data[$("sample").value], k=$("compare").value;
  $("matrix").replaceChildren();
  for(let i=0;i<sample.length;i+=4){
    const p=sample[i], tile=document.createElement("section");
    const group=document.createElement("div");
    tile.innerHTML="<h3>"+p.terrain+"<span>"+p.seed+"</span></h3>";
    sample.slice(i,i+4).forEach((r,c)=>{
      const b=document.createElement("button"), d=diff(r,k), idx=allCases.indexOf(r);
      b.title=label(r)+"，"+runName(k)+" 比 v2.2 "+delta(d);
      b.setAttribute("aria-label",b.title);
      b.setAttribute("aria-pressed",idx===+$("inspect").value);
      b.className=d<0?"fast":d>0?"slow":"";
      b.dataset.id=idx;
      b.innerHTML="<small>"+shortLabels[c]+"</small>"+signed(d);
      b.onclick=()=>{inspect(idx);$("pareto").scrollIntoView({block:"start"})};
      group.append(b);
    });
    tile.append(group);
    $("matrix").append(tile);
  }
  updateStudy();
}
function updateStudy(){
  const matches=p=>["smoke","pause"].every(k=>$(k).value==="all" || +$(k).value===Number(p[k]));
  const sample=$("sample").value, key=$("compare").value;
  const group=data[sample].filter(matches);
  const avg=(k,m)=>group.reduce((s,p)=>s+p.runs[k][m],0)/group.length;
  const wins=group.filter(p=>diff(p,key)<0).length, losses=group.filter(p=>diff(p,key)>0).length;
  const change=group.filter(p=>p.runs[key].edits?.length).length;
  const detail=key==="v19"?"":key==="v23"||key==="v24"?"，其中 "+group.filter(p=>choice(p,key)!==0).length+" 组换案":"，其中 "+change+" 组在起飞前调整了边界";
  $("finding").textContent=source(group[0])+" · "+group.length+" 组，"+runName(key)+detail+"。相比 v2.2，"+wins+" 组更快，"+losses+" 组更慢，"+(group.length-wins-losses)+" 组持平。全图平均"+delta(avg(key,"full")-avg("v22","full"))+"，重点平均"+delta(avg(key,"mean")-avg("v22","mean"))+"。";
  document.querySelector("#metrics tbody").innerHTML=Object.keys(group[0].runs).map((k,i)=>{
    const row=["t95","tail","full","home","mean","p90"].map(m=>fmt(avg(k,m)));
    row.push(pct(avg(k,"shared")),pct(avg(k,"repeat")),group.filter(p=>p.runs[k].breach).length+" / "+group.length);
    return '<tr><td style="color:'+tint[i]+'">'+runName(k)+'</td>'+row.map(v=>"<td>"+v+"</td>").join("")+"</tr>";
  }).join("");
  document.querySelectorAll("#matrix button").forEach(b=>b.disabled=!matches(allCases[+b.dataset.id]));
}
$("smoke").onchange=$("pause").onchange=updateStudy;
$("reset").onclick=()=>{$("smoke").value=$("pause").value="all";updateStudy()};
$("sample").onchange=renderMatrix;
$("compare").onchange=renderMatrix;
renderMatrix();
changeScene(1);
// 课件用种子和实验条件定位单局，普通入口仍然使用原来的默认演示。
function openStudyLink(){
  const q=new URLSearchParams(location.search);
  const group=q.get("sample");
  const row=["history","study","boundary"].includes(group) &&
    data[group].find(p=>p.seed===Number(q.get("seed")) &&
      Number(p.smoke)===Number(q.get("smoke")) && Number(p.pause)===Number(q.get("pause")));
  if(row){
    const version=group==="boundary"?"v25":q.get("version")==="v23"?"v23":"v24";
    if(version!=="v25")$("version").value=version;
    $("sample").value=group;
    renderMatrix(version);
    inspect(allCases.indexOf(row));
    const label=version.slice(0,2)+"."+version.slice(2);
    const active=Array.from($("pfVersions").querySelectorAll("button"))
      .find(b=>b.textContent.trim().startsWith(label));
    if(active)active.click();
    return;
  }
  inspect(location.hash==="#pareto" ? allCases.indexOf(data.boundary[3]) : 1);
  if(q.get("pair")==="1")$("pairOnly").click();
}
openStudyLink();
