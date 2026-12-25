"use strict";
const $ = id => document.getElementById(id);
const D = JSON.parse($("data").textContent);
const colors = ["#58d5ac","#72b7ed","#f7bc76","#bb9cef","#95d272","#ff8c8b","#6de8f1","#fee284","#cf8abc"];
const mint="#137970", orange="#c95d1c", dim="#315264";
const clock = seconds => {
  const n=Math.round(seconds);
  return Math.floor(n/60)+":"+String(n%60).padStart(2,"0");
};
function dot(c,x,y,r,color) {
  c.beginPath();c.arc(x,y,r,0,Math.PI*2);c.fillStyle=color;c.fill();
}
function line(c,path,ink,width,dash=[]) {
  c.beginPath();c.strokeStyle=ink;c.lineWidth=width;c.setLineDash(dash);
  path.forEach(([x,y],j)=>j?c.lineTo(x,y):c.moveTo(x,y));c.stroke();c.setLineDash([]);
}
function base(id,scene,fill,pad=10) {
  const canvas=$(id), c=canvas.getContext("2d"), w=canvas.width,h=canvas.height;
  const unit=(Math.min(w,h)-2*pad)/scene.n, pitch=unit/scene.grid;
  const dx=(w-unit*scene.n)/2,dy=(h-unit*scene.n)/2;
  const xy=([x,y])=>[dx+x*pitch,h-dy-y*pitch];
  c.clearRect(0,0,w,h);
  scene.valid.forEach((v,i)=>{
    c.fillStyle=fill(i,v);
    c.fillRect(dx+(v%scene.n)*unit,dy+(scene.n-1-Math.floor(v/scene.n))*unit,unit+.3,unit+.3);
  });
  return {c,xy};
}
function tracks({c,xy},paths,width,offset=0) {
  paths.forEach((path,i)=>{
    if(!path.length)return;
    const p=path.map(xy);
    line(c,p,colors[i],width);
    if(path.length>offset){dot(c,...p.at(-1),9,"#071a24");dot(c,...p.at(-1),6,colors[i])}
  });
}
const u=D.u;
for(const [id,ver] of [["owner19","v19"],["owner22","b240"]]) {
  base(id,u,i=>colors[u[ver].owner[i]]||dim);
}
function showOpening(version) {
  const jobs = u.opening[version], fixed = version === "v1.5.0";
  const assigned = new Map(jobs.flatMap(job => job.cells.map(k => [k, job.uid])));
  // 顶部的完整窗口超出地图 5 行，留出白色虚线框的空间。
  const {c, xy} = base("open16", u, (_, k) => colors[assigned.get(k)] || dim, 32);
  const pitch = xy([u.grid,0])[0] - xy([0,0])[0];
  // 与调度器对齐，按地图原点绘制固定窗口，边框延伸到有效范围以外。
  if (fixed) {
    for (const job of jobs) {
      const cell = job.cells[0], col = Math.floor(cell % u.n / 16) * 16;
      const row = Math.floor(cell / u.n / 16) * 16;
      const [x,y] = xy([col*u.grid,(row+16)*u.grid]);
      c.strokeStyle = "#ffffffb8";
      c.lineWidth = 2.2;
      c.setLineDash([6,5]);
      c.strokeRect(x,y,16*pitch,16*pitch);
    }
    c.setLineDash([]);
  }
  c.textAlign = "center";
  c.textBaseline = "middle";
  for (const {cells,uid} of jobs) {
    const avg = f => cells.reduce((s,k) => s+f(k),0)/cells.length+.5;
    const [x,y] = xy([avg(k => k%u.n)*u.grid,avg(k => Math.floor(k/u.n))*u.grid]);
    c.fillStyle = "#051920";
    c.font = "bold " + (cells.length < 100 ? 24 : 31) + "px Microsoft YaHei";
    c.fillText(String(uid),x,y+1);
  }
  for (const b of $("openingModes").children) b.setAttribute("aria-pressed", b.dataset.opening === version);
  $("openingNote").textContent = fixed
    ? "虚线框为 16 × 16 格。5 号机领到 256 格，4 号机在地图边缘只有 14 × 5 = 70 格。"
    : "5 号机领到 576 格，预计扫掠 192 秒、核实约 45 秒，合计约 237 秒，整块保留。";
}
for (const b of $("openingModes").children) b.onclick = () => showOpening(b.dataset.opening);
showOpening("v1.6.0");
function updateTail(){
  const elapsed=+$("elapsed").value;
  $("timer").textContent=clock(elapsed);
  for(const n of [2,3]){
    const r=u["v1."+n+".0"], t=Math.min(elapsed,r.tail);
    const f=base("tail1"+n,u,i=>r.first[i]>r.t95+t?"#ffae45":"#244960");
    tracks(f,r.tracks.map(path=>path.slice(0,1+t/2)),3,t/2);
    const left=r.first.filter(x=>x>r.t95+t).length;
    $("left1"+n).textContent=left?"还剩 "+left+" 格":"已搜完";
  }
}
$("elapsed").oninput=updateTail;
document.querySelectorAll("[data-time]").forEach(b=>b.onclick=()=>{$("elapsed").value=b.dataset.time;updateTail()});
updateTail();

function localFlight(id,row) {
  const c=$(id).getContext("2d"), f=D.fill;
  const centers=f.cells.map(i=>[(i%f.n+.5)*f.grid,(Math.floor(i/f.n)+.5)*f.grid]);
  const all=[...centers,f.goal,f.origin,...row.track], xs=all.map(p=>p[0]),ys=all.map(p=>p[1]);
  const x0=Math.min(...xs),x1=Math.max(...xs),y0=Math.min(...ys),y1=Math.max(...ys);
  const scale=630/Math.max(x1-x0,y1-y0), s=scale*f.grid;
  const xy=([x,y])=>[350+(x-(x0+x1)/2)*scale,350-(y-(y0+y1)/2)*scale];
  c.fillStyle=dim;
  for(const [x,y] of centers.map(xy))c.fillRect(x-s/2,y-s/2,s-.85,s-.85);
  const path=row.track.map(xy);
  line(c,path,"#60e6bf",5);line(c,[path.at(-1),xy(f.goal)],"#ffb370",5,[12,8]);
  dot(c,...path[0],12,"#fff");dot(c,...path[0],7,"#08202a");
  dot(c,...xy(f.goal),11,"#ffb370");dot(c,...path.at(-1),8,"#60e6bf");
}
localFlight("local",D.fill.local);localFlight("toward",D.fill.runs.base);
function widths() {
  const c=$("widths").getContext("2d");c.textAlign="center";c.font="36px Microsoft YaHei";
  for(const [cx,start,n] of [[320,2,5],[1000,2.5,6]]) {
    const cy=125+start*73;
    c.fillStyle="#1e3b49";c.fillRect(cx-287,88,574,438);
    c.fillStyle="#2d796f";c.fillRect(cx-287,cy-200,574,400);
    for(let i=0;i<6;i++)for(let j=0;j<8;j++)dot(c,cx-245+70*j,125+i*73,8,i<n?"#d4f8f2":"#ffb370");
    line(c,[[cx-305,cy],[cx+305,cy]],"#60e6bf",5);
    for(let x=cx-245;x<cx+270;x+=140)dot(c,x,cy,11,"#60e6bf");
    c.fillStyle="#c4dbe2";c.fillText(n===5?"沿格心飞，覆盖 5 行":"沿行间飞，覆盖 6 行",cx,580);
  }
}
widths();
$("relayBars").innerHTML=[50,100,300,195,100,180].map((v,i)=>
  '<div class="gantt '+(i<3?'slow':'')+'"><span>'+(i===0?'接力前':i===3?'接力后':'')+
  '</span><div><i style="width:'+v/3+'%"></i></div><span>'+["甲","乙","丙"][i%3]+' '+v+' 秒</span></div>').join("");
function svg(id,desc,draw){
  const items=[];
  const label=(x,y,t,anchor="middle",color="#314d6a",size=18)=>items.push(
    '<text x="'+x+'" y="'+y+'" font-size="'+size+'" fill="'+color+'" text-anchor="'+anchor+'">'+t+'</text>');
  const stroke=(x,y,x2,y2,color="#cfdeea",size=1)=>items.push(
    '<line x1="'+x+'" y1="'+y+'" x2="'+x2+'" y2="'+y2+'" stroke="'+color+'" stroke-width="'+size+'"/>');
  draw(items,label,stroke);
  $(id).innerHTML='<svg viewBox="0 0 700 410" role="img" aria-label="'+desc+'">'+items.join("")+'</svg>';
}
svg("pareto","各档预算的平均等待和全图时间散点图",(items,label,stroke)=>{
  const x=v=>66+(v-140)*1.39,y=v=>351-(v-1310)*2.28;
  for(let i=1320;i<=1440;i+=20){stroke(65,y(i),673,y(i));label(55,y(i)+5,i,"end")}
  for(let i=150;i<=550;i+=100) label(x(i),370,i);
  label(65,29,"全图搜完（秒）","start");label(675,402,"重点格平均等待（秒）","end");
  const points=D.points.map(([k,a,b])=>[x(a),y(b),k]);
  const front=points.filter(([a,b])=>!points.some(([c,d])=>c<=a&&d>=b&&(c<a||d>b))).sort((i,j)=>i[0]-j[0]);
  front.slice(1).forEach(([a,b],i)=>stroke(front[i][0],front[i][1],a,b,mint,2.6));
  const labels={free:["无预算",-10,29,"end"],b300:["300 秒",13,42],b240:["240 秒",48,-16],
    b180:["180 秒",18,-1],b120:["120 秒",18,1],v19:["v1.9",-14,42,"end"]};
  for(const [a,b,k] of points){
    const [t,dx,dy,anchor]=labels[k],col=k==="b240"?orange:k==="v19"?"#17365d":mint;
    items.push('<circle cx="'+a+'" cy="'+b+'" r="6.6" fill="'+col+'"/>');
    if(k==="b240"||k==="v19")stroke(a,b,a+dx*.87,b+dy*.75,col,1);
    label(a+dx,b+dy,t,anchor||"start",col,19);
  }
});
svg("changes","v1.9 和 v2.5 在 16 张历史地图上的全图用时差",(items,label,stroke)=>{
  label(24,24,"相对 v1.9 节省的秒数","start");
  const zero=159;
  stroke(20,zero,681,zero,"#7697a5",2);
  D.gains.forEach((v,i)=>{
    const x=39+i*41.4, col=v>0?mint:orange;
    stroke(x,zero,x,zero-.76*v,col,23);
    label(x,zero-.76*v+(v>0?-10:23),v>0?"+"+v:v,"middle",col,17);
    label(x,406,i+2000,"middle","#324e6b",15);
  });
  label(25,373,"地图种子","start");
});
$("showGains").onclick=()=>{
  $("label").textContent="v1.9 与 v2.5 的全图用时差";
  $("body").innerHTML='<div class="cfDetail gainsDetail"><p>9 架机，加烟并停机核实。两版都搜完了 16 张历史图，v2.5 在 11 张图上更快，5 张更慢，平均提前 <b>21.5 秒</b>。</p>'+
    '<figure>'+$("changes").innerHTML+'<figcaption>正值表示 v2.5 提前搜完。前 95% 平均省 47.3 秒，最后 5% 多用 25.8 秒。</figcaption></figure>'+
    '<p>种子 2001 快了 112 秒，种子 2014 慢了 266 秒。两版之间的差异包含运筹规则和机器学习的多次调整。</p></div>';
  dialog.showModal();
  dialog.scrollTop=0;
};
const boundaryModes=[
  ["v22","v2.2","原公式","原公式"],
  ["a","v2.5-A","模型","原公式"],
  ["b","v2.5-B","原公式","模型"],
  ["v25","v2.5 完整版","模型","模型"]
];
const fullTimes=new Map(D.rows.map(([key,full])=>[key,full]));
$("boundary").innerHTML=boundaryModes.map(([key,name,...phases])=>
  '<tr><td>'+name+'</td>'+phases.map(v=>'<td class="'+(v==="模型"?"accent":"")+'">'+v+'</td>').join("")+
  '<td>'+fullTimes.get(key).toFixed(2)+'</td></tr>').join("");
const labels=["逐机分配","全队匹配","派工选路","自适应扫掠","动态接力","按工时分区","双机改派","联合收尾","学习接力","兼顾返航","全图分区","学习选开局","相对收益","工时调区"];
$("history").innerHTML='<div class="time head"><span>版本与主要改动</span><span>0 至 60 分钟</span><span class="good">前 95%</span><span class="bad">最后 5%</span><span>总用时</span><span>完成数</span></div>'+
 D.times.map(([v,t,f,count],i)=>'<div class="time"><span>'+v+'　'+labels[i]+'</span><div><i style="width:'+t/36+'%"></i><i style="width:'+(f-t)/36+'%"></i></div><span>'+clock(t)+'</span><span>'+clock(f-t)+'</span><span>'+clock(f)+'</span><span class="'+(count===16?'':'bad')+'">'+count+' / 16</span></div>').join("");
const pages=[...document.querySelectorAll("section")], dialog=$("drawer");
let current=0, short=false;
function fit(){
  const s=Math.min(innerWidth/1280,(innerHeight-document.querySelector("nav").offsetHeight)/720);
  document.documentElement.style.setProperty("--scale",s);
}
const route=()=>pages.filter(s=>!short||s.hasAttribute("data-short"));
function show(i){
  const idx=Number.isInteger(i)&&pages[i]?i:0;
  if(!route().includes(pages[idx]))short=false;
  if(current!==idx)window.dispatchEvent(new Event("slideleave"));
  current=idx;
  const link=$("demoLink"), page=pages[idx];
  link.href=page.dataset.demo;
  link.textContent=page.dataset.link+" ↗";
  link.hidden=idx===0;

  pages.forEach((s,k)=>s.classList.toggle("active",k===current));
  const list=route(),j=list.indexOf(pages[current]);
  $("prev").disabled=j===0;$("next").disabled=j===list.length-1;
  $("number").textContent=(j+1)+" / "+list.length;
  $("mode").setAttribute("aria-pressed",short);
  $("mode").textContent=short?"看全部":"精讲";
  window.scrollTo(0,0);
  if(location.hash!=="#"+(current+1))location.replace("#"+(current+1));
}
function step(dir){
  const list=route(),s=list[list.indexOf(pages[current])+dir];
  if(s) show(pages.indexOf(s));
}
$("prev").onclick=()=>step(-1);$("next").onclick=()=>step(1);
$("mode").onclick=()=>{
  short=!short;show(pages.indexOf(route().find(s=>pages.indexOf(s)>=current)));
};
$("close").onclick=()=>dialog.close();
$("contents").onclick=()=>{
  $("label").textContent="目录";
  $("body").replaceChildren();
  for(const [i,s] of pages.entries()){
    const b=document.createElement("button");
    b.textContent=String(i+1).padStart(2,"0")+"　"+(i?s.querySelector(".k").textContent:"课程设计封面");
    if(i===current)b.className="current";
    b.onclick=()=>{dialog.close();show(i)};
    $("body").append(b);
  }
  dialog.showModal();dialog.scrollTop=0;
};
$("notes").onclick=()=>{
  const p=pages[current];
  $("label").textContent="讲稿　"+p.querySelector(".k").textContent;
  $("body").innerHTML=p.querySelector("aside").innerHTML;
  dialog.showModal();dialog.scrollTop=0;
};
$("full").onclick=async()=>{
  try{if(document.fullscreenElement)await document.exitFullscreen();else await document.documentElement.requestFullscreen()}
  catch{$("full").textContent="请按 F11"}
};
document.addEventListener("fullscreenchange",()=>{$("full").textContent=document.fullscreenElement?"退出 F":"全屏 F";fit()});
window.addEventListener("hashchange",()=>show(Number(location.hash.slice(1))-1));
window.addEventListener("resize",fit);
window.addEventListener("keydown",e=>{
  if(e.altKey||e.metaKey||e.ctrlKey)return;
  const k=e.key.toLowerCase();
  if(dialog.open){if(k==="n")dialog.close();return}
  if(e.target.matches("input")&&["arrowleft","arrowright","arrowup","arrowdown","home","end"," "].includes(k))return;
  if(e.target.matches("button")&&k===" ")return;
  if(["arrowright","pagedown"," "].includes(k))step(1);
  else if(["arrowleft","pageup"].includes(k))step(-1);
  else if(k==="home")show(0);
  else if(k==="end")show(pages.length-1);
  else if(k==="n")$("notes").click();
  else if(k==="f")$("full").click();
  else if(k==="m")$("contents").click();
  else return;
  e.preventDefault();
});
fit();show(Number(location.hash.slice(1))-1);

// 展开同一个决策点的原始特征，差值均为备选减原案。
function relayLesson() {
  const {base, examples} = D.relayExample;
  const state = {
    coverage:"全图覆盖率", fleet:"机队架数", active:"参与工时比较的机数", waiting:"等待接力的机数",
    verify:"是否开启停机核实", longest:"最慢机剩余工时（秒）", lead:"最慢与次慢工时差（秒）",
    third:"第三慢的剩余工时（秒）", left:"全图待搜格数"
  };
  const plan = {
    count:"接力笔数", slow:"最慢机剩余工时（秒）", second:"次慢机剩余工时（秒）",
    total:"全队剩余工时之和（秒）", gap:"最慢与次慢工时差（秒）", moved:"交接格数",
    transit:"帮手进场时间（秒）", split_gap:"拆分后双方工时差（秒）", paused:"暂停搜索的原机数",
    pause_cost:"交接格预计核实耗时（秒）", smoke:"交接区平均烟雾强度", radius:"交接格到区域质心的平均距离（米）",
    helper_eta:"帮手预计工时（秒）", route_points:"双方航点数", exit_gap:"双方预计出口间距（米）",
    owner_gain:"原机预计节省工时（秒）", extra_work:"接力增加的总工时（秒）"
  };
  const home = {
    home:"全员落地还需时间（秒）", home_gap:"最后两架落地时间差（秒）",
    home_leg:"最晚落地机的回程（秒）", home_total:"全队回程时间之和（秒）",
    home_finish:"最晚落地机的剩余工时（秒）", home_tail:"搜完至全员落地的间隔（秒）",
    search_leg:"最后搜完的飞机的回程（秒）", home_changed:"最晚落地机是否参与接力",
    changed_home:"参与接力的飞机全部落地还需时间（秒）", changed_leg:"参与接力的飞机回程时间之和（秒）"
  };
  let selected;
  const fmt = n => n.toLocaleString("zh-CN",{maximumFractionDigits:3});
  const signed = n => (n>0?"+":"")+fmt(n);
  function select(action) {
    selected = action;
    const end = examples[action].end;
    $("cfEnd").textContent = "第 "+fmt(end)+" 秒";
    $("cfGain").textContent = fmt(base)+" − "+fmt(end)+" = "+signed(base-end)+" 秒";
    $("cfGain").classList.toggle("bad", end>base);
    for(const b of $("cfChoices").children) b.setAttribute("aria-pressed", b.dataset.branch===action);
  }
  function table(title, fields, row, paired) {
    const cells = Object.entries(fields).map(([key,name])=>{
      if(!paired) return "<tr><td>"+name+"</td><td>"+fmt(row[key])+"</td></tr>";
      const x=row["base_"+key], delta=row["delta_"+key];
      return "<tr><td>"+name+"</td><td>"+fmt(x)+"</td><td>"+fmt(x+delta)+"</td><td>"+signed(delta)+"</td></tr>";
    }).join("");
    return "<h4>"+title+"</h4><table><thead><tr><th>指标</th>"+
      (paired?"<th>原案</th><th>备选</th><th>差值</th>":"<th>现场值</th>")+
      "</tr></thead><tbody>"+cells+"</tbody></table>";
  }
  function inspect(returning) {
    const sample=examples[selected], action=selected==="alternate"?"换一笔接力":"本轮不接力";
    $("label").textContent=returning?"v2.1　新增的 20 个特征":"v2.0　43 个特征";
    $("body").innerHTML='<div class="cfDetail"><p>训练地图 51000，第 944 秒，备选为“'+action+'”。'+
      '模型读取原案和差值（备选减原案）。表中另列备选值，方便核算。各列独立取整或保留至多三位小数。</p>'+
      (returning?table("10 项返航估计，每项提供两个输入",home,sample.home,true)+
        "<p>所有时间均从当前时刻起算。是否参与用 1 和 0 表示。没有接力时，参与接力的机组统计记为 0。回到上一页可切换备选。</p>":
        table("9 项现场状态",state,sample.x,false)+table("17 项方案指标，每项提供两个输入",plan,sample.x,true)+
        "<p>本轮不接力时，没有交接格或帮手，相应的接力指标记为 0。现场状态仍按实际数值记录。</p>")+"</div>";
    dialog.showModal();
    dialog.scrollTop=0;
  }
  for(const b of $("cfChoices").children) b.onclick=()=>select(b.dataset.branch);
  document.querySelectorAll("[data-inspect]").forEach(b=>b.onclick=()=>inspect(b.dataset.inspect==="home"));
  select("alternate");
}
relayLesson();
