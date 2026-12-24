"use strict";
// 交互演示只在按下播放时推进，离页、切标签或查看讲稿时保持进度。
const navy="#1b446e", blue="#2167ae", teal="#087d73", amber="#be5a17";
const inks=["#087d73","#1c65a8","#db8930","#68589a","#428045","#b84f51",
  "#268da4","#ad8a30","#9c5482","#5f79c0","#a1714f","#4f9090"];
const high=new Set(u.high);
const sceneRun=u.start;
function openingFlight(){
  const t=+$("flight").value;
  const frame=base("scene",u,i=>sceneRun.first[i]<=t?"#97d6c7":high.has(i)?"#ffae45":"#d9e6f1");
  sceneRun.tracks.forEach((p,i)=>{
    const path=p.slice(0,1+t/2).map(frame.xy);
    line(frame.c,path,inks[i],3.6);
    dot(frame.c,...path.at(-1),11,"white");
    dot(frame.c,...path.at(-1),8,inks[i]);
  });
  $("flightTime").textContent=clock(t);
  const count=sceneRun.first.filter(v=>v<=t).length;
  const priority=u.high.filter(i=>sceneRun.first[i]<=t).length;
  $("rawNow").textContent=count.toLocaleString("en-US")+" / 14,670";
  $("highNow").textContent=priority+" / 734";
}
function growth(){
  const a=D.a2, depth=+$("growth").value;
  const {c,xy}=base("growthMap",a,i=>a.depth[i]<=depth?inks[a.owner[i]]:"#dae6ef");
  for(const i of a.seeds){
    const id=a.valid[i],p=xy([(id%a.n+.5)*a.grid,(Math.floor(id/a.n)+.5)*a.grid]);
    dot(c,...p,11,navy);dot(c,...p,7,"white");
  }
}
function letter(c,t,x,y,ink=navy,size=32,align="center",weight=500) {
  c.fillStyle=ink;c.font=weight+" "+size+"px Microsoft YaHei, sans-serif";
  c.textAlign=align;c.textBaseline="middle";c.fillText(t,x,y);
}
function arrow(c,a,b,ink,width=5,head=16){
  const angle=Math.atan2(b[1]-a[1],b[0]-a[0]);
  line(c,[a,b],ink,width);
  c.beginPath();
  c.moveTo(...b);
  for(const sign of [1,-1])c.lineTo(b[0]-head*Math.cos(angle+.55*sign),b[1]-head*Math.sin(angle+.55*sign));
  c.closePath();c.fillStyle=ink;c.fill();
}
function copter(c,x,y,color,r){
  for(const i of [-1,1])for(const j of [-1,1]){
    const corner=[x+i*r,y+j*r];
    line(c,[[x,y],corner],color,r*.3);
    dot(c,...corner,.55*r,color);dot(c,...corner,.33*r,"#fff");
  }
  dot(c,x,y,r*.56,color);
}
base("worldFig",u,i=>high.has(i)?"#ef9034":"#aac9df");
base("jobsFig",u,i=>inks[u.b240.owner[i]]||"#bfd1df");
for(const id of ["moveFig","obsFig"]){
  const c=$(id).getContext("2d"), exec=id==="moveFig";
  c.fillStyle="#ebf2f7";c.fillRect(40,12,340,206);
  for(let j=0;j<6;j++)for(let i=0;i<10;i++){
    const x=65+i*32,y=35+j*32;
    const covered=!exec&&(j<2 || (j<5 && i>3));
    dot(c,x,y,covered?9:5,covered?teal:"#9cb4c8");
  }
  if(exec){
    line(c,[[68,47],[349,47],[349,114],[193,114]],blue,5);
    dot(c,193,114,55,"#1e8d9640");copter(c,193,114,blue,17);
  }else{
    dot(c,210,115,48,"#1e8d963c");
    line(c,[[190,115],[205,131],[231,97]],navy,7);
  }
}
function handoff(){
  const t=+$("pauseTime").value, c=$("handoff").getContext("2d");
  const at=s=>220+s*34;
  c.clearRect(0,0,2200,500);
  const segment=(y,start,end,color,name)=>{
    c.fillStyle=color;c.fillRect(at(start),y-57,at(end)-at(start)-3,114);
    if(name)letter(c,name,at((start+end)/2),y,"white",35);
  };
  for(const n of [0,24,42,44,54]){
    const x=at(n);
    line(c,[[x,97],[x,437]],"#adbed0",2,[7,8]);
    letter(c,n+" 秒",x+(n===42?-33:n===44?34:0),55,navy,32);
  }
  for(const [uid,y] of [[1,178],[5,369]]){
    letter(c,uid+" 号机",93,y,navy,43,"center",600);
  }
  segment(178,0,24,blue,"搜索任务 T0002");
  segment(178,24,42,amber,"停机核实");
  segment(178,42,44,"#afc6dc","");
  segment(178,44,54,teal,"新任务 T0013");
  segment(369,0,24,"#607e98","已有任务 T0006");
  segment(369,24,54,blue,"接下 T0002，排入队列");
  if(t<54){
    c.fillStyle="rgba(255,255,255,.84)";c.fillRect(at(t),104,at(54)-at(t),345);
  }
  if(t>=24)arrow(c,[at(24)-92,239],[at(24)+78,306],blue,8,28);
  line(c,[[at(t),90],[at(t),447]],navy,6);
  dot(c,at(t),90,11,navy);
  $("pauseNote").textContent=clock(t)+"　"+(t<24?"两架机各自执行搜索任务。":
    t<42?"1 号机核实疑似目标，T0002 转交 5 号机。":
    t<44?"核实结果为假点，1 号机恢复搜索。":"1 号机领到新任务 T0013，原来的任务仍由 5 号机负责。");
}

let timerId=0, activeId="";
const playButton=id=>document.querySelector('[data-play="'+id+'"]');
const clocks={
  flight:[openingFlight,48,"播放起飞"],
  growth:[growth,8,"播放分区"],
  pauseTime:[handoff,6,"播放交接"],
  elapsed:[updateTail,80,"播放收尾"]
};
function stop(){
  if(timerId)cancelAnimationFrame(timerId);
  if(activeId)playButton(activeId).textContent=clocks[activeId][2];
  timerId=0;activeId="";
}
function run(id){
  const playing=activeId===id;
  stop();
  if(playing)return;
  const [draw,rate]=clocks[id],input=$(id);
  const max=Number(input.max);
  let from=+input.value;
  if(from>=max||input.dataset.initial==="yes")from=0;
  input.dataset.initial="no";
  activeId=id;
  const start=performance.now(),step=+input.step||1;
  playButton(id).textContent="暂停";
  function tick(now){
    input.value=Math.min(max,from+step*Math.floor(Math.max(0,now-start)*rate/(1000*step)));
    if(input.value!==input.dataset.drawn||now===start){draw();input.dataset.drawn=input.value}
    if(+input.value>=max){stop();return}
    timerId=requestAnimationFrame(tick);
  }
  tick(start);
}
$("elapsed").dataset.initial="yes";
for(const [id,[draw,,caption]] of Object.entries(clocks)){
  const play=playButton(id);
  play.textContent=caption;
  play.onclick=()=>run(id);
  $(id).oninput=()=>{stop();$(id).dataset.initial="no";draw()};
  draw();
}
for(const b of document.querySelectorAll("[data-jump]")){
  b.onclick=()=>{stop();const id=b.dataset.jump;$(id).value=b.dataset.at;clocks[id][0]()};
}
for(const b of document.querySelectorAll("[data-time]"))b.addEventListener("click",()=>{stop();$("elapsed").dataset.initial="no"});
const reduce=matchMedia("(prefers-reduced-motion: reduce)");
let tween=0;
function animate(draw,ms){
  cancelAnimationFrame(tween);
  if(!ms||reduce.matches){draw(1);return}
  const start=performance.now();
  function frame(now){
    const k=Math.max(0,Math.min(1,(now-start)/ms));
    draw(k);
    if(k<1)tween=requestAnimationFrame(frame);
  }
  tween=requestAnimationFrame(frame);
}
function freeze(){
  stop();
  cancelAnimationFrame(tween);
  drawMatch(1);drawSweep(1);
}
window.addEventListener("slideleave",freeze);
document.addEventListener("visibilitychange",()=>{if(document.hidden)freeze()});
for(const id of ["notes","contents"])$(id).addEventListener("click",freeze);
let matching=0;
function drawMatch(k){
  const c=$("matchGraph").getContext("2d");
  c.clearRect(0,0,1200,625);
  const y=[133,480];
  for(const [i,j,cost] of [[0,0,1],[0,1,2],[1,0,2],[1,1,100]]){
    const select=matching===0||((i===j)===(matching===1));
    const ink=matching===0?blue:!select?"#dae4ee":matching===1&&cost===100?amber:teal;
    const pct=select?Math.min(1,Math.max(0,k*2-i)):1;
    line(c,[[235,y[i]],[959,y[j]]], "#dce7ef",5);
    if(select)line(c,[[235,y[i]],[235+724*pct,y[i]+(y[j]-y[i])*pct]],ink,matching===0?5:10);
    const px=i===j?.5:.32, x=235+724*px, cy=y[i]+(y[j]-y[i])*px;
    dot(c,x,cy,48,"#fff");letter(c,cost,x,cy,select?ink:"#9cb0c3",43,"center",650);
  }
  for(const i of [0,1]){
    copter(c,140,y[i]-22,navy,32);
    letter(c,i+" 号机",140,y[i]+68,navy,37);
    c.fillStyle="#d8e9f5";c.fillRect(965,y[i]-70,188,140);
    letter(c,(i?"B":"A")+" 区",1059,y[i],navy,43);
  }
}
function match(mode,showMotion=true){
  matching=mode;
  for(const b of $("matchModes").children)b.setAttribute("aria-pressed",+b.dataset.match===mode);
  const [title,copy,total]=[
    ["两架飞机都想去 A 区","0 号机去哪里都便宜，1 号机去 B 却很贵。每架机只能领一个区，每个区也只能分给一架机。","共 2 种配法"],
    ["0 号机先选 A 区","0 号机选了代价最小的 A，剩下的 B 只能交给 1 号机。","1 + 100 = 101"],
    ["0 号机改去 B 区","0 号机多付 1，给队友省了 98。两架机各花 2，全队合计只花 4。","2 + 2 = 4"]
  ][mode];
  $("matchTitle").textContent=title;$("matchText").textContent=copy;$("matchSum").textContent=total;
  animate(drawMatch,showMotion?940:0);
}
for(const b of $("matchModes").children)b.onclick=()=>match(+b.dataset.match);
match(0,false);
const switches=[false,false,false];
function drawSweep(k){
  const c=$("sweep").getContext("2d"),[vertical,back,reverse]=switches;
  c.clearRect(0,0,1240,630);
  const x=261,y=105,w=720,h=450;
  const start=[94,540],next=[1148,90];
  c.fillStyle="#eaf2f9";c.fillRect(x,y,w,h);
  const count=vertical?8:5,points=[];
  for(let i=0;i<count;i++){
    const progress=((back?count-1-i:i)+.5)/count;
    for(let j=0;j<2;j++){
      const side=(i+j+Number(reverse))%2;
      points.push(vertical?[x+w*progress,y+h*(1-side)]:[x+w*side,y+h*(1-progress)]);
    }
  }
  const distances=(p,q)=>Math.hypot(q[0]-p[0],q[1]-p[1]);
  const travel=points.slice(1).reduce((s,p,i)=>s+distances(points[i],p),0);
  let remaining=travel*k;
  line(c,[start,points[0]],amber,5,[14,10]);
  line(c,[points.at(-1),next],teal,5,[14,10]);
  line(c,points,"#acbfd4",4);
  const trail=[points[0]];
  for(let i=1;i<points.length;i++){
    const a=points[i-1],b=points[i],d=distances(a,b),t=Math.min(remaining/d,1);
    trail.push([a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t]);remaining-=d;
    if(remaining<=0)break;
  }
  line(c,trail,blue,7);
  if(k===1){
    for(let i=0;i<points.length;i+=2){
      const a=points[i],b=points[i+1],mid=[(a[0]+b[0])/2,(a[1]+b[1])/2];
      arrow(c,mid,[mid[0]+Math.sign(b[0]-a[0])*15,mid[1]+Math.sign(b[1]-a[1])*15],blue,6,20);
    }
  }else copter(c,...trail.at(-1),navy,13);
  for(const [p,ink] of [[points[0],amber],[points.at(-1),teal],[next,teal]])dot(c,...p,14,ink);
  copter(c,...start,navy,21);
  letter(c,"飞机",start[0],start[1]+64,navy,32);
  letter(c,"邻区",next[0],next[1]-50,navy,32);
  letter(c,"入口",390,41,amber,34);dot(c,324,41,12,amber);
  letter(c,"出口",807,41,teal,34);dot(c,744,41,12,teal);
  $("routeCosts").textContent="进场 "+Math.round(distances(start,points[0])/3)+" 米　区内 "+Math.round(travel/3)+" 米　离场 "+Math.round(distances(points.at(-1),next)/3)+" 米";
}
function refreshSweep(ms=0){
  const [v,back,rev]=switches;
  const keys=[v?"竖扫":"横扫",v?(back?"向左推进":"向右推进"):(back?"向下推进":"向上推进"),
    "起扫端 "+(v?(rev?"上":"下"):(rev?"右":"左"))];
  for(const b of document.querySelectorAll("[data-flip]")){
    b.textContent=keys[+b.dataset.flip]+" ⇄";
  }
  animate(drawSweep,ms);
}
for(const b of document.querySelectorAll("[data-flip]")){
  b.onclick=()=>{const i=+b.dataset.flip;switches[i]=!switches[i];refreshSweep(1050)};
}
$("flyRoute").onclick=()=>refreshSweep(3500);
refreshSweep();
svg("effectsPlot","五项改动后相对 v1.3 增加的平均用时，单位秒",(items,label,stroke)=>{
  const zero=268;
  [0,100,200].forEach(t=>{stroke(zero+1.32*t,43,zero+1.32*t,377,"#b4c5d6");label(zero+1.32*t,32,t+" 秒")});
  D.changes.forEach(([value],i)=>{
    const y=82+66*i,ink=value>0?blue:amber;
    label(0,y+7,["固定横扫","取消空闲预判","忽略出口距离","取消重复惩罚","漏格也用条带扫"][i],"start",navy,22);
    stroke(zero,y,zero+value*1.32,y,ink,26);
    label(zero+Math.max(0,value)*1.32+11,y+7,(value>0?"+":"")+value.toFixed(2),"start",ink,22);
  });
});
$("firstThree").innerHTML=D.times.slice(0,3).map(([v,t,f,n])=>
  '<div><b>'+v+'</b><div><i style="width:'+t/36+'%">'+clock(t)+'</i><i style="width:'+(f-t)/36+'%">'+clock(f-t)+'</i></div><b>'+clock(f)+'</b><span>完成 '+n+' / 16</span></div>').join("");
