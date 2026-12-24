"use strict";

// 两项都要小。数值相同的方案互不支配，显示才取整。
function dominates(a,b,x){
  return a[x]<=b[x] && a.full<=b.full && (a[x]<b[x] || a.full<b.full);
}
function frontier(points,x){
  return points.filter(a=>!points.some(b=>dominates(b,a,x))).sort((a,b)=>a[x]-b[x]);
}

function mountPareto(onScene){
  const el=id=>document.getElementById("pf"+id);
  const {scenes,maps}=JSON.parse(el("Data").textContent);
  const scene=el("Scene"), metric=el("Metric"), refs=el("Refs");
  const fmt=x=>x.toFixed(1);
  const code=p=>String.fromCharCode(65+current.points.indexOf(p));
  const title=p=>p.name+(p.tag?" · "+p.tag:"");
  const xLabels={mean:"重点平均",p90:"重点 90%",last:"重点全搜完"};
  let current, points, best, active, x;
  const controlled=s=>s && (s.map==="near" || s.map==="far");
  scenes.forEach((s,i)=>scene.add(new Option(s.title,i)));
  const shortcuts=document.querySelectorAll("#pareto [data-pf]");
  const color=k=>"var(--pf-"+k+")";
  function preview(){
    const m=maps[current.map], n=m.n;
    const span=([a,b,len])=>"M"+a+" "+(n-b-1)+"h"+len+"v1h-"+len+"Z";
    el("Map").setAttribute("viewBox","-2 -2 "+(n+4)+" "+(n+4));
    el("Map").innerHTML='<path fill="var(--pf-sub)" opacity=".24" d="'+m.mask.map(span).join("")+'"/>'+
      '<path fill="var(--pf-warm)" d="'+m.hot.map(span).join("")+'"/>'+
      m.starts.map(([a,b])=>'<circle cx="'+a+'" cy="'+(n-b)+'" r="3" fill="var(--pf-focus)" stroke="var(--pf-card)" stroke-width=".8"/>').join("");
    el("Location").innerHTML='<b style="color:var(--pf-warm)">■ '+m.count+' 个高嫌疑格</b>　<b style="color:var(--pf-focus)">● 起点</b>　重点格到最近起点的平均距离为 '+fmt(m.distance)+' 米。';
    const more=controlled(current)?"同图位置实验 · 近远两局仅交换两个同形区域的嫌疑度，静态不停机，共用坐标轴。":
      current.source<2?"U 形演示 · 原始嫌疑分布。切换「热点移近 / 移远」可做同图对照。":"独立测试 · 同一局内比较。不同种子还会改变地图、起点和烟雾。";
    el("Scope").textContent=more;
  }

  function plot(){
    const host=el("Plot"), w=Math.max(230,Math.round(host.clientWidth));
    const h=w<440?270:Math.min(360,Math.round(w*.53)+64);
    const left=43,right=w-17,top=35,bottom=h-48;
    const domain=controlled(current)?scenes.slice(2,4).flatMap(s=>s.points):current.points;
    function axis(field,n){
      const vals=domain.map(p=>p[field]);
      const lo=Math.min(...vals), hi=Math.max(...vals);
      const pad=Math.max((hi-lo)*.075,6);
      const guess=(hi-lo+pad*2)/n;
      const power=10**Math.floor(Math.log10(guess));
      const step=power*[1,2,2.5,5,10].find(m=>m*power>=guess);
      const min=Math.max(0,lo-pad),max=hi+pad;
      const ticks=[];
      for(let t=Math.ceil(min/step)*step;t<=max;t+=step)ticks.push(t);
      return {ticks,norm:value=>(value-min)/(max-min)};
    }
    const ax=axis(x,Math.max(4,Math.floor(w/68))),ay=axis("full",6);
    const X=v=>left+ax.norm(v)*(right-left),Y=v=>bottom-ay.norm(v)*(bottom-top);
    const line=(x1,y1,x2,y2,col,dash="")=>`<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${color(col)}" stroke-dasharray="${dash}"/>`;
    const label=(u,v,str,anchor="middle",col="sub")=>`<text x="${u}" y="${v}" fill="${color(col)}" text-anchor="${anchor}">${str}</text>`;
    let svg=`<svg viewBox="0 0 ${w} ${h}" role="group" aria-label="横轴${xLabels[x]}，纵轴全图搜完，单位秒">`;
    for(const v of ay.ticks)svg+=line(left,Y(v),right,Y(v),"edge")+label(left-7,Y(v)+4,v,"end");
    for(const v of ax.ticks)svg+=line(X(v),top,X(v),bottom,"edge")+label(X(v),bottom+17,v);
    svg+=label(0,18,"全图搜完 / 秒","start","ink")+label((left+right)/2,h-6,metric.selectedOptions[0].text+" / 秒","middle","ink");
    if(x==="mean" && X(240)>=left && X(240)<=right){
      const u=X(240);
      svg+=line(u,top,u,bottom,"warm","3 4")+label(Math.min(right-27,Math.max(u,129)),18,"240 秒线","middle","warm");
    }
    svg+=line(left,bottom,right,bottom,"sub")+line(left,bottom,left,top,"sub");
    const coords=p=>[X(p[x]),Y(p.full)];
    if(best.length>1){
      svg+='<polyline points="'+best.map(p=>coords(p).join(",")).join(" ")+'" stroke="var(--pf-front)" fill="none" stroke-width="1.7" stroke-dasharray="5 4"/>';
    }
    // 字母错开放置，原始坐标保持不动。近距离点也可从列表独立选取。
    const used=points.map(coords);
    const labels=[];
    for(const p of points){
      const [a,b]=coords(p);
      let pos=null;
      for(let dist=16;!pos && dist<110;dist+=9){
        for(const angle of [-45,45,-135,135,0,90,180,-90]){
          const u=a+dist*Math.cos(angle*Math.PI/180),v=b+dist*Math.sin(angle*Math.PI/180);
          if(u<left+7||u>right-6||v<top+6||v>bottom-7)continue;
          if(used.every(([px,py])=>Math.hypot(u-px,v-py)>15)){pos=[u,v];break}
        }
      }
      if(!pos)continue;
      used.push(pos);
      if(Math.hypot(a-pos[0],b-pos[1])>20)svg+=line(a,b,...pos,"sub");
      labels.push([p,pos]);
    }
    const order=points.filter(p=>p!==active).concat(active);
    for(const p of order){
      const [a,b]=coords(p),front=best.includes(p);
      svg+=`<g data-point="${code(p)}" transform="translate(${a},${b})"><title>${title(p)} · ${fmt(p[x])} / ${p.full} 秒</title>`;
      if(p===active)svg+='<circle r="10" fill="none" stroke="var(--pf-focus)" stroke-width="2.2"/>';
      svg+=front?'<path d="M0 -8L8 0 0 8 -8 0Z" fill="var(--pf-front)" stroke="var(--pf-card)" stroke-width="1.4"/>':
        '<circle r="5" fill="var(--pf-sub)" stroke="var(--pf-card)" stroke-width="1.4"/>';
      svg+='<circle class="pf-hit" r="11" fill="transparent"/></g>';
    }
    for(const [p,[u,v]] of labels){
      svg+=`<g data-point="${code(p)}" style="font-weight:650"><rect x="${u-6}" y="${v-7}" width="12" height="14" fill="var(--pf-card)" rx="3"/>${label(u,v+4,code(p),"middle",p===active?"focus":best.includes(p)?"front":"ink")}</g>`;
    }
    host.innerHTML=svg+"</svg>";
  }

  function select(p){
    active=p;
    const others=best.filter(b=>dominates(b,p,x));
    const better=others.sort((a,b)=>a.full-b.full || a[x]-b[x])[0];
    function gain(field,name){
      const d=p[field]-better[field];
      return name+(d===0?"持平":d<.05?"快不到 0.1 秒":"快 "+fmt(d)+" 秒");
    }
    const why=better?code(better)+" "+better.name+" 更好，"+gain(x,xLabels[x])+"，"+gain("full","全图")+"。":
      best.length===1?"同时取得本组两项最小值。":"在前沿上。想让其中一项更快，就要牺牲另一项。";
    el("Story").textContent=code(p)+" "+title(p)+"　"+why;
    el("Options").querySelectorAll("button").forEach(b=>b.setAttribute("aria-pressed",b.dataset.point===code(p)));
    plot();
  }
  function render(index){
    scene.value=String(index);
    const previous=current;
    current=scenes[index];
    x=metric.value;
    points=current.points.filter(p=>refs.checked||!p.ref);
    best=frontier(points,x);
    shortcuts.forEach(b=>b.setAttribute("aria-pressed",b.dataset.pf===scene.value));
    el("Count").textContent="前沿 "+best.length+" / "+points.length+" 套";
    el("X").textContent=xLabels[x];
    const sorted=[...points].sort((a,b)=>a[x]-b[x] || a.full-b.full);
    el("Options").innerHTML=sorted.map(p=>{
      const front=best.includes(p);
      return `<button type="button" class="pf-row" data-point="${code(p)}" aria-label="${title(p)}，${xLabels[x]}${fmt(p[x])} 秒，全图 ${p.full} 秒，${front?"前沿":"可改进"}"><span><i class="${front?"pf-good":""}">${front?"◆":"●"} ${code(p)}</i>${p.name}${p.tag?"<em>"+p.tag+"</em>":""}</span><span>${fmt(p[x])}</span><span>${p.full}</span></button>`;
    }).join("");
    preview();
    const same=controlled(previous)&&controlled(current)&&points.find(p=>p.name===active?.name);
    select(same || (points.includes(active)?active:points.find(p=>p.tag.includes("v2.3"))||points[0]));
  }
  function switchTo(i){
    if(onScene && scenes[i].source!=null)onScene(scenes[i].source);
    else render(i);
  }
  scene.onchange=()=>switchTo(+scene.value);
  shortcuts.forEach(b=>b.onclick=()=>switchTo(+b.dataset.pf));
  refs.onchange=metric.onchange=()=>render(+scene.value);
  el("Plot").onclick=el("Options").onclick=e=>{
    const b=e.target.closest("[data-point]");
    if(b)select(points.find(p=>code(p)===b.dataset.point));
  };
  new ResizeObserver(()=>plot()).observe(el("Plot"));
  render(0);
  return source=>render(scenes.findIndex(s=>s.source===source));
}
