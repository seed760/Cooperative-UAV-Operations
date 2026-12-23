"use strict";
const $ = s => document.querySelector(s);
const cases = JSON.parse($("#payload").textContent);
const real = cases.filter(c=>c.source==="snapshot");
const labels = {base:"v1.6 候选",rotate:"旋转扫掠",contour:"分层轮廓",split:"几何分解",insert:"观测点插入"};
const keys = Object.keys(labels);
const best = c => c.runs[c.choices[0].key];
const mean = a => a.reduce((s,x)=>s+x,0)/a.length;
const fmt = x => x.toFixed(1);
const clock = t => String(Math.floor(t/60)).padStart(2,"0")+"∶"+String(t%60).padStart(2,"0");
const slider = $("#time");
const sample = $("#sample");
let c, frame, started, position;
for (const [i,item] of cases.entries()) {
  sample.add(new Option(item.name+(item.source==="demo"?" · 教学":item.pause?" · 停机":" · 不停机"),i));
}
const sides = ["左","右"].map((name,i)=>{
  const el = $("#panel").content.firstElementChild.cloneNode(true);
  $(".panels").append(el);
  const select = el.querySelector("select");
  select.setAttribute("aria-label",name+"图路线");
  for (const [key,text] of Object.entries({...labels,local:"仅求搜完最短",pick:"含交接择优"}))
    select.add(new Option(text,key));
  select.onchange = refresh;
  return {el,select,canvas:el.querySelector("canvas"),ink:i?"#60e7c6":"#b4bcff"};
});
function selectCase(item, left="base", right="pick"){
  c=item;
  sample.value=cases.indexOf(c);
  sides[0].select.value=left;
  sides[1].select.value=right;
  $("#subtitle").textContent=c.name+"　/　"+(c.source==="demo"?"教学图形 · "+c.cells.length+" 格":
    (c.pause?"停机":"不停机")+"源局 · "+clock(c.at)+" · 机号 "+c.uid);
  $("#source").textContent=c.grid+" m 网格　/　"+c.dt+" s 采样　/　"+c.choices.length+" 个备选出口";
  const ref=$("#reference");
  ref.hidden=!c.exact;
  if(c.exact){
    const e=c.exact;
    ref.textContent="小题精确解　只允许在目标格心定点观测，途中不观测。动态规划遍历 "+
      e.states.toLocaleString()+" 个状态，最短 "+fmt(e.exact)+" m，同条件下贪心走了 "+fmt(e.greedy)+
      " m。上方试飞允许沿途观测，两种规则的成绩不能直接相减。";
  }
  showTable($("#single"),keys.map(k=>({...c.runs[k],name:labels[k]})),true);
  refresh();
}
function refresh(){
  pause();
  for(const s of sides){
    const key=s.select.value;
    const f=s.f=key==="pick"?best(c):key==="local"?c.local:c.runs[key];
    s.el.querySelector("b").textContent=key==="pick"||key==="local"?labels[f.key]:f.count+" 条候选";
    s.canvas.setAttribute("aria-label",labels[f.key]+"，飞行 "+fmt(f.m)+" 米，"+f.sec+" 秒搜完");
    s.el.querySelector(".numbers").innerHTML=[
      ["搜完用时",f.sec+" s"],["实飞",fmt(f.m)+" m"],["交接估算",fmt(f.link)+" m"],["合计",fmt(f.total)+" m"]
    ].map(([label,v])=>"<div>"+label+"<strong>"+v+"</strong></div>").join("");
  }
  const [a,b]=sides.map(s=>s.f);
  const gain=a.total-b.total;
  const diff=n=>Math.abs(n)<.05?"相同":(n>0?"多 ":"少 ")+fmt(Math.abs(n))+" m";
  $("#delta").textContent="右图比左图　实飞"+diff(b.m-a.m)+"　交接"+diff(b.link-a.link)+"　合计"+diff(-gain);
  $("#story").textContent=b.m>a.m && gain>0.05?"右图搜完时离交接点更近。即使区内多飞了一段，下一程仍然划算。":
    "左图首轮漏 "+a.missed+" 格，补扫 "+fmt(a.clean)+" m。右图首轮漏 "+b.missed+" 格，补扫 "+fmt(b.clean)+" m。补扫已计入实飞。";
  slider.max=Math.max(a.sec,b.sec);
  slider.step=c.dt;
  slider.value=slider.max;
  paint();
}
function draw(s,t){
  const f=s.f, cv=s.canvas, dpr=window.devicePixelRatio||1;
  const w=cv.clientWidth, h=cv.clientHeight;
  if(!w||!h)return;
  if(cv.width!==Math.round(w*dpr)||cv.height!==Math.round(h*dpr)){
    cv.width=Math.round(w*dpr); cv.height=Math.round(h*dpr);
  }
  const g=cv.getContext("2d");
  g.setTransform(dpr,0,0,dpr,0,0);
  g.clearRect(0,0,w,h);
  const centers=c.cells.map(id=>[(id%c.n+.5)*c.grid,(Math.floor(id/c.n)+.5)*c.grid]);
  const bounds=[...centers,...sides[0].f.track,...sides[1].f.track,c.goal];
  const xs=bounds.map(p=>p[0]),ys=bounds.map(p=>p[1]);
  const x0=Math.min(...xs),y0=Math.min(...ys),x1=Math.max(...xs),y1=Math.max(...ys);
  const k=Math.min((w-28)/(x1-x0+92),(h-28)/(y1-y0+92));
  const map=([x,y])=>[w/2+(x-(x1+x0)/2)*k,h/2+(y-(y1+y0)/2)*k];
  const step=Math.min(f.track.length-1,Math.floor(t/c.dt)), pos=f.track[step];
  const live=s.el.querySelectorAll(".live span");
  live[0].textContent=f.first.filter(x=>x<=step).length+" / "+c.cells.length+" 格";
  live[1].textContent=step===0?"等待首次观测":(step===f.track.length-1?"已搜完 · ":"")+"半径 "+fmt(pos[2])+" m";
  function line(points,color,width,dash=[]){
    g.beginPath();g.setLineDash(dash);g.strokeStyle=color;g.lineWidth=width;
    points.forEach((p,i)=>i?g.lineTo(...map(p)):g.moveTo(...map(p)));
    g.stroke();g.setLineDash([]);
  }
  function circle(p,r,fill,stroke){
    g.beginPath();g.arc(...map(p),r,0,Math.PI*2);
    g.fillStyle=fill;g.fill();g.strokeStyle=stroke;g.lineWidth=1.5;g.stroke();
  }
  const size=c.grid*k;
  for(let i=0;i<centers.length;i++){
    const [x,y]=map(centers[i]);
    g.fillStyle=f.first[i]<=step?s.ink+"54":"#394b62";
    g.fillRect(x-size/2,y-size/2,Math.max(1,size-.8),Math.max(1,size-.8));
    if($("#smoke").checked&&c.radii[i]<38){
      g.fillStyle="#b891ef85";g.fillRect(x-size/2,y-size/2,size*.46,size*.46);
    }
  }
  const track=f.track.slice(0,step+1);
  line(track,s.ink,2.2);
  if(f.clean>0){
    let rem=f.clean,i=f.track.length-1;
    while(rem>.01&&i>0){
      const [x,y]=f.track[i], [a,b]=f.track[--i];
      rem-=Math.hypot(x-a,y-b);
    }
    line(track.slice(i),"#ff9561",3);
  }
  if(step===f.track.length-1)line([pos,c.goal],"#ffd588",2,[5,5]);
  circle(c.origin,5,"#0c1623","#fff");
  const [gx,gy]=map(c.goal);
  g.save();g.translate(gx,gy);g.rotate(Math.PI/4);g.fillStyle="#ffd588";g.fillRect(-4,-4,8,8);g.restore();
  if(step)circle(pos,pos[2]*k,s.ink+"22",s.ink+"ba");
  const [px,py]=map(pos), last=f.track[Math.max(0,step-1)];
  g.save();g.translate(px,py);g.rotate(step?Math.atan2(pos[1]-last[1],pos[0]-last[0]):c.heading);
  g.beginPath();g.moveTo(10,0);g.lineTo(-7,7);g.lineTo(-4,0);g.lineTo(-7,-7);g.closePath();
  g.fillStyle=s.ink;g.fill();g.strokeStyle="#061321";g.lineWidth=1.5;g.stroke();g.restore();
  const unit=k*100>w*.25?20:100;
  g.fillStyle="#a0b5cc";g.font="11px Consolas,monospace";g.fillText(unit+" m",9,h-13);
  g.fillRect(9,h-8,unit*k,1.5);
}
function paint(){
  $("#clock").textContent=clock(+slider.value)+" / "+clock(+slider.max);
  for(const s of sides)draw(s,+slider.value);
}
function pause(){
  cancelAnimationFrame(frame);frame=null;
  $("#play").textContent="▶ 播放";
}
function tick(now){
  if(!started)started=now;
  const time=position+(now-started)/1000*parseInt($("#speed").value);
  slider.value=Math.floor(time/c.dt)*c.dt;
  paint();
  if(time>=+slider.max)pause();
  else frame=requestAnimationFrame(tick);
}
$("#play").onclick=()=>{
  if(frame)return pause();
  if(slider.value===slider.max)slider.value=0;
  started=0;position=+slider.value;frame=requestAnimationFrame(tick);
  $("#play").textContent="Ⅱ 暂停";
};
$("#speed").onchange=()=>{started=0;position=+slider.value;};
slider.oninput=()=>{pause();paint();};
$("#reset").onclick=()=>{slider.value=0;slider.oninput();};
$("#end").onclick=()=>{slider.value=slider.max;slider.oninput();};
$("#smoke").onchange=paint;
sample.onchange=()=>selectCase(cases[+sample.value]);
for(const [id,d] of [["prev",-1],["next",1]])
  $("#"+id).onclick=()=>selectCase(cases[(+sample.value+d+cases.length)%cases.length]);
const biggest=fn=>real.reduce((a,b)=>fn(a)>=fn(b)?a:b);
$("#diag").onclick=()=>selectCase(cases[0],"base","rotate");
$("#tiny").onclick=()=>selectCase(cases[5]);
$("#fog").onclick=()=>selectCase(cases[6],"rotate","insert");
$("#exit").onclick=()=>selectCase(biggest(t=>t.local.total-best(t).total),"local","pick");
$("#gain").onclick=()=>selectCase(biggest(t=>t.runs.base.total-best(t).total));
function showTable(el, rows, single){
  const headers=["方法","实飞 m","交接 m","合计 m","搜完 s","转向","首轮漏格","补扫 m","计算 ms"];
  const low=Math.min(...rows.map(r=>r.total));
  const tr=rows.map(r=>{
    const name=single?'<button data-key="'+r.key+'">'+r.name+'</button>':r.name;
    const nums=["m","link","total","sec","turns","missed","clean","ms"].map(k=>fmt(r[k]));
    return '<tr class="'+(r.total-low<.00001?"best":"")+'"><td>'+[name,...nums].join("</td><td>")+"</td></tr>";
  });
  el.innerHTML="<table><thead><tr><th>"+headers.join("</th><th>")+"</th></tr></thead><tbody>"+tr.join("")+"</tbody></table>";
  if(single)el.querySelectorAll("button").forEach(b=>b.onclick=()=>{
    sides[1].select.value=b.dataset.key;refresh();
    $(".panels").scrollIntoView({block:"start"});
  });
}
function summary(){
  const set=real.filter(t=>$("#group").value==="all"||t.pause===($("#group").value==="on"));
  const rows=[...keys,"pick"].map(key=>{
    const row={name:labels[key]||"逐块择优"};
    for(const field of ["m","link","total","sec","turns","missed","clean","ms"]){
      row[field]=mean(set.map(t=>key!=="pick"?t.runs[key][field]:field==="ms"?
        keys.reduce((sum,k)=>sum+t.runs[k].ms,0):best(t)[field]));
    }
    return row;
  });
  const saved=rows[0].total-rows.at(-1).total;
  $("#overview").textContent=set.length+" 个区块 · 相比 v1.6 候选，逐块择优平均少 "+
    fmt(saved)+" m（"+(100*saved/rows[0].total).toFixed(2)+"%）。其中 "+
    set.filter(t=>t.runs.base.total-best(t).total>1e-6).length+" 块更短。计算耗时按五种方法相加。";
  showTable($("#summary"),rows,false);
}
$("#group").onchange=summary;
window.addEventListener("resize",paint);
summary();
$("#exit").click();
