"use strict";
const variants = {...names, fixed:"不调边界", same:"固定归属", plain:"全程无前缀"};
const filters = ["map","smoke","pause"];
const rowsBySeed = new Map(data.study.map(s=>[s.seed,s.shape]));
for (const [seed,shape] of rowsBySeed) {
  $("map").add(new Option(seed+" · "+shape,seed));
}
function updateStudy(){
  const rows=data.study.filter(s=>filters.every(k=>$(k).value==="all" ||
    +$(k).value===(k==="map"?s.seed:Number(s[k]))));
  const runs=k=>rows.map(s=>s.runs[k]);
  const avg=(k,m)=>runs(k).reduce((n,r)=>n+r[m],0)/rows.length;
  const t=x=>x.toFixed(1);
  const relative=(m)=>{
    const d=avg("b240",m)-avg("v19",m);
    return Math.abs(d)<.05?"持平":(d<0?"缩短 ":"增加 ")+t(Math.abs(d))+" 秒";
  };
  const wins=rows.filter(s=>s.runs.b240.full<s.runs.v19.full).length;
  $("finding").textContent=rows.length+" 组中，240 秒组有 "+wins+" 组先于 v1.9 搜完。平均全图用时"+relative("full")+"，重点等待"+relative("mean")+"。";
  const tail = k=>avg(k,"full")-avg(k,"t95");
  $("stages").textContent="从 v1.9 到 240 秒组，前 95% 覆盖用时从 "+t(avg("v19","t95"))+" 秒变为 "+t(avg("b240","t95"))+" 秒，最后 5% 从 "+t(tail("v19"))+" 秒变为 "+t(tail("b240"))+" 秒。";
  $("study").innerHTML=[["full","全图搜完用时 · 秒"],["mean","重点格平均等待 · 秒"]].map(([metric,label])=>{
    const max=Math.max(...ids.map(k=>avg(k,metric)));
    return "<div><h3>"+label+"</h3>"+ids.map((k,i)=>{
      const v=avg(k,metric);
      return '<div class="barrow" style="--c:'+tint[i]+'"><span>'+names[k]+'</span><i style="width:'+100*v/max+'%"></i><b>'+t(v)+'</b></div>';
    }).join("")+"</div>";
  }).join("");
  document.querySelector("#metrics tbody").innerHTML=Object.keys(variants).map((k,i)=>{
    const count=runs(k).filter(r=>r.breach).length;
    const breach=runs(k)[0].breach==null?"—":count+" / "+rows.length;
    const values=["full","home","mean","p90","last"].map(m=>t(avg(k,m)));
    values.push(pct(avg(k,"high600")),pct(avg(k,"shared")),pct(avg(k,"repeat")),breach);
    return '<tr><td style="color:'+(tint[i]||"#afc3d9")+'">'+variants[k]+'</td>'+
      values.map(v=>"<td>"+v+"</td>").join("")+"</tr>";
  }).join("");
}
filters.forEach(k=>$(k).onchange=updateStudy);
$("reset").onclick=()=>{filters.forEach(k=>$(k).value="all");updateStudy()};
updateStudy();
