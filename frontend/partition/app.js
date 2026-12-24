"use strict";
const $ = id => document.getElementById(id);
const data = JSON.parse($("data").textContent);
const {n,grid,dt,valid,high,cases} = data;
const colors = ["#83ccff","#ffa283","#d4afff","#71e4a9","#ff86be","#ffdb70","#adaaff","#51e4e1","#e2f699"];
const names = data.names || {v19:"v1.9　滚动派工",nine:"U 形九等分",lloyd:"Lloyd 分区",balanced:"均衡 Lloyd",rcb:"加权 RCB",hilbert:"Hilbert 分段"};
const ids = Object.keys(names);
const tint = ["#5fdef1","#ffc58b","#75e5b0","#cfb1ff","#ff9eb7","#9bbaff"];
const clock = t => [Math.floor(t/60),t%60].map(v=>String(v).padStart(2,"0")).join(":");
const pct = (a,b=1) => b ? (a===b?"100":Math.min(99.99,a/b*100).toFixed(2))+"%" : "—";
const rgb = hex => [1,3,5].map(k=>parseInt(hex.slice(k,k+2),16));
const ink = colors.map(rgb), bg=[41,57,77], seen=[30,67,85], amber=[255,168,66], aqua=[93,229,201], pink=[255,108,141];
const hot = new Set(high);
const offsets = valid.map(v=>4*((n-1-Math.floor(v/n))*n+v%n));
const views = ids.map((k,i) => {
  const box=document.createElement("article");
  box.style.setProperty("--c",tint[i]);
  box.innerHTML='<div class="head"><b>'+names[k]+'</b><span>搜完<strong></strong></span></div>'+
    '<canvas width="930" height="930" aria-label="'+names[k]+'仿真图"></canvas>'+
    '<div class="numbers"></div><div class="event"><span></span><button>跳至交接</button></div>';
  $("cards").append(box);
  const base=document.createElement("canvas");
  base.width=base.height=n;
  const image=base.getContext("2d").createImageData(n,n);
  box.querySelector("button").onclick=()=>{
    const events=cases[scenario].runs[k].events;
    const next=events.find(x=>x[0]>time) || events[0];
    if(next){ layer="path"; seek(next[0]); }
  };
  return {k,box,base,image,ctx:box.querySelector("canvas").getContext("2d")};
});
let scenario=0,layer="path",time=0,pilot=-1,playing=false,frame=0,offset=0,last=0;

function draw(view){
  const {k,box,base,image,ctx}=view;
  const r=cases[scenario].runs[k];
  const opening=layer==="owner", t=opening?0:Math.min(time,r.full);
  let count=0,priority=0,shared=0;
  for(let i=0;i<valid.length;i++){
    const hit=r.first[i]<=t, twice=r.sharedAt[i]>=0 && r.sharedAt[i]<=t;
    const owner=r.owner[i], focus=hot.has(i);
    count+=hit; shared+=twice; priority+=hit && focus;
    let c=hit?seen:bg;
    if(opening) c=owner<0 || (pilot>=0 && owner!==pilot)?bg:ink[owner];
    else if(layer==="shared" && twice)c=pink;
    else if(layer==="high" && focus)c=hit?aqua:amber;
    const pos=offsets[i], px=image.data;
    px[pos]=c[0]; px[pos+1]=c[1]; px[pos+2]=c[2]; px[pos+3]=255;
  }
  base.getContext("2d").putImageData(image,0,0);
  const side=ctx.canvas.width, scale=side/(grid*n), end=3*t/dt;
  ctx.clearRect(0,0,side,side);
  ctx.imageSmoothingEnabled=false;
  ctx.drawImage(base,0,0,side,side);
  const order=r.tracks.map((_,i)=>i).sort((a,b)=>(a===pilot)-(b===pilot));
  for(const uid of order){
    const track=r.tracks[uid], chosen=pilot===uid, fade=pilot>=0 && !chosen;
    ctx.globalAlpha=fade ? .10 : (layer==="path"||chosen ? 1 : .26);
    ctx.strokeStyle=colors[uid];
    ctx.lineWidth=chosen?4.5:2.4;
    ctx.lineJoin="round";
    ctx.beginPath();
    for(let j=0;j<=end;j+=3){
      if(track[j+2]>=3)break;
      ctx.lineTo(track[j]*scale,side-track[j+1]*scale);
    }
    ctx.stroke();
    ctx.globalAlpha=1;
    if(fade) continue;
    const state=track[end+2];
    if(state>=3)continue;
    const x=track[end]*scale,y=side-track[end+1]*scale;
    ctx.fillStyle=colors[uid];
    ctx.lineWidth=3; ctx.strokeStyle="#071222";
    ctx.beginPath();ctx.arc(x,y,chosen?11:8,0,Math.PI*2);ctx.fill();ctx.stroke();
    if(state===1 || state===2){
      ctx.strokeStyle="#ffe0a0";ctx.beginPath();ctx.arc(x,y,15,0,Math.PI*2);ctx.stroke();
    }
  }
  if(opening){
    ctx.textAlign="center";ctx.textBaseline="middle";ctx.font="bold 27px sans-serif";
    for(let uid=0;uid<9;uid++){
      if(pilot>=0 && uid!==pilot)continue;
      let sx=0,sy=0,total=0,dist=Infinity,x,y;
      r.owner.forEach((id,i)=>{if(id===uid){sx+=valid[i]%n;sy+=Math.floor(valid[i]/n);total++}});
      r.owner.forEach((id,i)=>{
        if(id!==uid)return;
        const u=valid[i]%n,v=Math.floor(valid[i]/n),d=(u-sx/total)**2+(v-sy/total)**2;
        if(d<dist){dist=d;x=(u+.5)*side/n;y=side-(v+.5)*side/n}
      });
      ctx.fillStyle="#091521";ctx.beginPath();ctx.arc(x,y,20,0,Math.PI*2);ctx.fill();
      ctx.fillStyle=colors[uid];ctx.fillText(uid,x,y+1);
    }
  }
  box.querySelector("strong").textContent=clock(r.full);
  const values=opening?[["起飞时已分",pct(r.assigned,valid.length)],["连通分区",r.links+" / 9"],["待分格数",valid.length-r.assigned]]:
    [["全图覆盖",pct(count,valid.length)],["重点格",pct(priority,high.length)],["跨机重叠",pct(shared,count)]];
  box.querySelector(".numbers").innerHTML=values.map(([key,v])=>"<span>"+key+"<b>"+v+"</b></span>").join("");
  const moves=r.events.filter(e=>e[0]<=t);
  const prev=moves.at(-1), next=r.events.find(e=>e[0]>t);
  const latest=prev?moves.filter(x=>x[0]===prev[0]):[];
  const moveText=prev?clock(prev[0])+"　"+latest.map(x=>x[1]+" → "+x[2]).join("、"):"尚无交接";
  const current=box.querySelector(".event span");
  if(opening)current.textContent=pilot<0?"已派 "+r.assigned.toLocaleString("zh-CN")+" 格":pilot+" 号领到 "+r.owner.filter(x=>x===pilot).length+" 格";
  else if(pilot>=0)current.textContent=pilot+" 号 · "+["搜索","核实","广播","返航","落地"][r.tracks[pilot][end+2]]+"　"+moveText;
  else current.textContent="交接 "+moves.length+" 次　"+moveText;
  const jump=box.querySelector("button");
  jump.textContent=next&&!opening?"下次交接 ↗":"首次交接 ↗";
  jump.disabled=!r.events.length;
}

const hints={
  path:"颜色对应机号，浅色圆环表示核实或广播。轨迹止于返航或全图搜完。",
  owner:"显示起飞时的任务归属。灰色为尚未分配，数字为机号，圆点为起点。",
  high:"橙色为待搜重点格，薄荷绿为已搜重点格。重点格按先验取前 5%。",
  shared:"粉色格已被至少两架飞机观察。分母为当前已覆盖的有效格。"
};
function render(){
  $("clock").textContent=clock(time);
  $("time").value=time;
  $("guide").textContent=hints[layer];
  $("notice").textContent=scenario===0?"静态烟雾 · 即时核实":time<600?"10:00 将加烟 · 停机核实":"10:00 已加烟 · 停机核实";
  for(const [key,value] of [["case",scenario],["layer",layer],["pilot",pilot]]){
    document.querySelectorAll("[data-"+key+"]").forEach(el=>el.setAttribute("aria-pressed",el.dataset[key]===String(value)));
  }
  views.forEach(draw);
}
function stop(){
  playing=false;cancelAnimationFrame(frame);
  $("play").textContent="▶ 播放";
}
function seek(t){
  stop();
  if(layer==="owner" && t>0)layer="path";
  time=Math.min(+$("time").max,Math.max(0,Math.round(t/dt)*dt)); render();
}
function changeScene(id){
  scenario=id;
  const runs=cases[id].runs;
  const times=Object.values(runs).map(r=>r.full);
  const reference=high.map(i=>runs.v19.first[i]).sort((a,b)=>a-b)[Math.ceil(high.length*.9)-1];
  $("early").onclick=()=>{layer="high";seek(reference)};
  $("delay").innerHTML=ids.map((k,i)=>{
    const avg=high.reduce((sum,j)=>sum+runs[k].first[j],0)/high.length;
    return '<div style="--c:'+tint[i]+'"><span>'+names[k]+'</span><i style="width:'+Math.min(100,avg/6)+'%"></i><b>'+avg.toFixed(1)+' 秒</b></div>';
  }).join("");
  $("time").max=Math.max(...times);
  $("first").onclick=()=>seek(Math.min(...times));
  seek(layer==="owner"?0:+$("time").max);
}
function tick(now){
  if(!playing)return;
  offset+=Math.min(180,now-last)*parseInt($("speed").value,10)/1000;
  last=now;
  if(offset>=dt){
    time=Math.min(+$("time").max,time+Math.floor(offset/dt)*dt);offset%=dt;render();
  }
  if(time>=+$("time").max)stop();else frame=requestAnimationFrame(tick);
}
$("play").onclick=()=>{
  if(playing)return stop();
  if(layer==="owner")layer="path";
  if(time>=+$("time").max)time=0;
  playing=true;offset=0;last=performance.now();
  $("play").textContent="Ⅱ 暂停";render();frame=requestAnimationFrame(tick);
};
$("time").oninput=e=>seek(+e.target.value);
$("zero").onclick=()=>seek(0);
$("ten").onclick=()=>{layer="high";seek(600)};
$("end").onclick=()=>{layer="path";seek(+$("time").max)};
document.querySelectorAll("[data-case]").forEach(b=>b.onclick=()=>changeScene(+b.dataset.case));
document.querySelectorAll("[data-layer]").forEach(b=>b.onclick=()=>{
  layer=b.dataset.layer;seek(layer==="owner"?0:time);
});
for(let i=-1;i<colors.length;i++){
  const b=document.createElement("button");
  b.dataset.pilot=i;b.title=i<0?"全部飞机":"高亮 "+i+" 号机";
  b.style.setProperty("--c",colors[i]||"#e7effb");
  b.innerHTML=i<0?"全部":"<i></i>"+i;
  b.onclick=()=>{pilot=pilot===i?-1:i;render()};
  $("pilots").append(b);
}
const caseTable = document.querySelector("#caseStats tbody") || document.querySelector("#table tbody");
caseTable.innerHTML=ids.map((k,i)=>'<tr><td style="color:'+tint[i]+'">'+names[k]+"</td>"+cases.map(c=>{
  const r=c.runs[k],best=r.full===Math.min(...Object.values(c.runs).map(a=>a.full));
  return '<td class="'+(best?"win":"")+'">'+clock(r.full)+" <span>"+pct(r.high600)+"</span></td>";
}).join("")+"</tr>").join("");
changeScene(0);
