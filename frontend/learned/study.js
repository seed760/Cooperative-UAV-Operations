"use strict";
const allCases = [...cases,...data.study,...data.location_cases];
const partitions = {rcb:"递归二分",balanced:"均衡 Lloyd",lloyd:"Lloyd"};
const reasons = {
  no_pass:"所有候选都未通过预测筛选，保留原案",
  retain:"原案在筛选和排序后胜出",
  small_gain:"预计节省不足 "+data.rule.gain+" 秒，保留原案",
  priority:"原案未过预测门槛，改选通过筛选的方案",
  faster:"预计节省至少 "+data.rule.gain+" 秒，换用新方案",
  no_global_plan:"没有可行的全图分配，回退到滚动派工"
};
const fmt=x=>x.toFixed(1);
const signed=x=>x>0?"+"+x:String(x);
const condition=p=>(p.smoke?"加烟":"静态")+" · "+(p.pause?"停机":"不停机");
const label=p=>p.seed+" "+p.terrain+" · "+(p.location?p.location+" · ":"")+condition(p);
const title=o=>partitions[o.option.name]+" / "+(o.option.proposal===null?"不限":o.option.proposal+" 秒");
const diff=p=>p.runs.v23.full-p.runs.v22.full;
const delta=d=>Math.abs(d)<.05?"持平":(d<0?"快 ":"慢 ")+fmt(Math.abs(d))+" 秒";
const pass=o=>o.pred.breach<=data.rule.risk && o.pred.mean<=240;
$("rule").textContent="预测重点平均等待不超过 240 秒，且超标风险分不超过 "+data.rule.risk+" 才能入围。预计搜完用时与最快相差 5 秒以内时，先比较收尾，再比较两类重复覆盖之和。原案也过关时，换案须预计节省至少 "+data.rule.gain+" 秒。全部未过关则保留原案。";
allCases.forEach((p,i)=>$("inspect").add(new Option((p.location?"位置实验 ":i<2?"演示 ":"测试 ")+label(p),i)));

const showFrontier=mountPareto(i=>{
  if(i<2)changeScene(i);
  inspect(i);
});

function inspect(i){
  showFrontier(i);
  const p=allCases[i], o=p.options[p.chosen];
  $("inspect").value=i;
  $("reason").textContent=(p.location?"位置实验":i<2?"演示":"独立测试")+" · "+label(p)+"　"+reasons[p.reason]+"。";
  const feasible=p.options.filter(a=>!a.actual.breach).sort((a,b)=>a.actual.full-b.actual.full);
  const best=feasible[0];
  $("verdict").textContent=o?
    "选中 "+title(o)+"，实际比 v2.2 "+delta(diff(p))+"。"+
    (best?"事后看，满足 240 秒目标的最快方案是 "+title(best)+"，用时 "+best.actual.full+" 秒。":
      "事后看，本局所有方案的重点平均等待都超过 240 秒。"):
    "本局未产生可供模型挑选的开局。";
  document.querySelector("#candidates tbody").innerHTML=p.options.map((a,j)=>{
    const v=a.actual, q=a.pred;
    return '<tr class="'+(j===p.chosen?"selected":"")+'"><td>'+title(a)+(j===p.chosen?"　✓":"")+
      '</td><td>'+fmt(q.full)+'</td><td class="'+(a===best?"win":"")+'">'+v.full+
      '</td><td>'+fmt(q.mean)+'</td><td class="'+(v.breach?"over":"")+'">'+fmt(v.mean)+
      '</td><td>'+q.breach.toFixed(3)+'</td><td>'+(pass(a)?"通过":"拦下")+
      '</td><td>'+v.tail+'</td><td>'+pct(v.shared)+'</td></tr>';
  }).join("");
  document.querySelectorAll("#matrix button").forEach(b=>b.setAttribute("aria-pressed",+b.dataset.id===i));
}
$("inspect").onchange=()=>{
  const i=+$("inspect").value;
  if(i<2)changeScene(i);
  inspect(i);
};
document.querySelectorAll("[data-case]").forEach(b=>b.addEventListener("click",()=>inspect(+b.dataset.case)));
const shortLabels=["静不停","静停","烟不停","烟停"];
for(let i=0;i<data.study.length;i+=4){
  const p=data.study[i], tile=document.createElement("section");
  const group=document.createElement("div");
  tile.innerHTML="<h3>"+p.terrain+"<span>"+p.seed+"</span></h3>";
  data.study.slice(i,i+4).forEach((r,c)=>{
    const b=document.createElement("button"), d=diff(r);
    b.title=label(r)+"，比 v2.2 "+delta(d);
    b.setAttribute("aria-label",b.title);
    b.className=d<0?"fast":d>0?"slow":"";
    b.dataset.id=i+c+2;
    b.innerHTML="<small>"+shortLabels[c]+"</small>"+signed(d);
    b.onclick=()=>{inspect(i+c+2);$("pareto").scrollIntoView({block:"start"})};
    group.append(b);
  });
  tile.append(group);
  $("matrix").append(tile);
}
function updateStudy(){
  const matches=p=>["smoke","pause"].every(k=>$(k).value==="all" || +$(k).value===Number(p[k]));
  const group=data.study.filter(matches);
  const avg=(k,m)=>group.reduce((s,p)=>s+p.runs[k][m],0)/group.length;
  const wins=group.filter(p=>diff(p)<0).length, losses=group.filter(p=>diff(p)>0).length;
  $("finding").textContent=group.length+" 组中，v2.3 换案 "+group.filter(p=>p.chosen!==0).length+
    " 次。相比 v2.2，"+wins+" 组更快，"+losses+" 组更慢，"+(group.length-wins-losses)+" 组持平。平均搜完"+delta(avg("v23","full")-avg("v22","full"))+"。";
  document.querySelector("#metrics tbody").innerHTML=ids.map((k,i)=>{
    const row=["t95","tail","full","home","mean","p90"].map(m=>fmt(avg(k,m)));
    row.push(pct(avg(k,"shared")),pct(avg(k,"repeat")),group.filter(p=>p.runs[k].breach).length+" / "+group.length);
    return '<tr><td style="color:'+tint[i]+'">'+names[k]+'</td>'+row.map(v=>"<td>"+v+"</td>").join("")+"</tr>";
  }).join("");
  document.querySelectorAll("#matrix button").forEach(b=>b.disabled=!matches(allCases[+b.dataset.id]));
}
$("smoke").onchange=$("pause").onchange=updateStudy;
$("reset").onclick=()=>{$("smoke").value=$("pause").value="all";updateStudy()};
updateStudy();
changeScene(1);
inspect(1);
