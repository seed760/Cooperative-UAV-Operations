'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const {pairs,cases} = JSON.parse($('data').textContent);
  const panels = [...document.querySelectorAll('article')];
  const slider = $('time');
  let study, sides, frame=0;
  const fmt = (n,d=1) => Number.isFinite(n) ? n.toFixed(d) : '—';
  const mean = values => {
    const a=values.filter(Number.isFinite);
    return a.length ? a.reduce((x,y)=>x+y,0)/a.length : null;
  };
  const delta = n => n==null ? '无法配对' : n===0 ? '持平' : (n>0?'提前 ':'推迟 ')+Math.abs(n)+' 秒';
  const colors = {SEARCH:'#6af2cd',BROADCAST:'#dbafff',VERIFY:'#dbafff',RTL:'#96b8e3'};
  function draw(panel,i) {
    const r=sides[i], t=+slider.value;
    const {grid,n,dt,start}=study;
    const index=Math.min(r.frames.length-1, (t-start)/dt);
    const positions=r.frames[index];
    const canvas=panel.querySelector('canvas');
    const w=canvas.clientWidth,h=canvas.clientHeight,dpr=devicePixelRatio||1;
    canvas.width=w*dpr;
    canvas.height=h*dpr;
    const ctx=canvas.getContext('2d');
    ctx.scale(dpr,dpr);
    const scale=Math.min((w-24)/n,(h-24)/n);
    const X=x=>w/2+scale*(x/grid-n/2), Y=y=>h/2-scale*(y/grid-n/2);
    let pending=0;
    const urgent=[];
    ctx.fillStyle='#23405a';
    study.valid.forEach((id,j)=>{
      const x=X((id%n)*grid), y=Y((Math.floor(id/n)+1)*grid);
      if(r.times[j]>t) {pending++;urgent.push([x,y]);}
      else ctx.fillRect(x,y,scale+.25,scale+.25);
    });
    ctx.fillStyle='#ffbd70';
    urgent.forEach(([x,y])=>ctx.fillRect(x,y,scale+.5,scale+.5));
    const action=r.log.find(e=>e.kind==='batch' && t>=e.t && t<e.t+16);
    const affected=new Set(action ? action.moves.flatMap(([a,b])=>[a,b]) : []);
    ctx.lineJoin='round';
    const tags=positions.map(([x,y,state,left],uid)=>{
      const color=colors[state];
      if (color) {
        ctx.beginPath();
        for(let k=Math.max(0,index-40/dt);k<=index;k++){
          const [px,py]=r.frames[k][uid];
          ctx.lineTo(X(px),Y(py));
        }
        ctx.lineWidth=1.5;
        ctx.strokeStyle=color;
        ctx.stroke();
        ctx.beginPath();
        ctx.arc(X(x),Y(y),8,0,2*Math.PI);
        ctx.fillStyle='#081422';
        ctx.fill();
        ctx.strokeStyle=affected.has(uid)?'#ffbd70':color;
        ctx.stroke();
        ctx.fillStyle=color;
        ctx.font='bold 11px Segoe UI';
        ctx.textAlign='center';
        ctx.fillText(uid,X(x),Y(y)+4);
      }
      const status=state==='SEARCH'?(left?'busy':''):state==='RTL'?'home':state==='LANDED'?'':'check';
      const label=state==='LANDED'?'落地':state==='RTL'?'返航':state==='SEARCH'?(left||'空闲'):state==='VERIFY'?'核实':'广播';
      return '<div class="'+status+(affected.has(uid)?' move':'')+'">'+uid+' 号<strong>'+label+'</strong></div>';
    });
    panel.querySelector('.planes').innerHTML=tags.join('');
    const active=positions.filter(p=>p[2]==='SEARCH'&&p[3]).length;
    const home=positions.filter(p=>p[2]==='LANDED').length;
    panel.querySelector('.live').textContent='剩余 '+pending+' 格　搜索 '+active+' 架　落地 '+home+' 架';
    panel.querySelector('.status').textContent='搜完 '+r.full+' s · 返航 '+r.home+' s';
    if (action) {
      ctx.fillStyle='#ffcc8c';
      ctx.textAlign='left';
      ctx.font='12px Segoe UI';
      action.moves.forEach(([a,b,m],k)=>ctx.fillText(a+' → '+b+'   '+m+' 格',10,18+17*k));
    }
  }
  function render(){
    $('clock').textContent=slider.value+' 秒';
    panels.forEach(draw);
  }
  function halt(){
    cancelAnimationFrame(frame);
    frame=0;
    $('play').textContent='▶ 播放';
  }
  function seek(t){halt();slider.value=t;render();}
  function choose(){
    study=cases[+$('example').value];
    const {runs,at}=study;
    sides=[runs.single||runs.base,runs.full];
    slider.min=study.start;
    slider.max=Math.max(...sides.map(r=>r.home));
    slider.step=study.dt;
    $('scene').textContent=at?'四架飞机，同一轮接两笔任务':'七架飞机返航以后';
    $('explain').textContent=at?'两个分支都跑 v1.9。左边只在第 1404 秒限制为一笔接力，之后正常决策。':'第 1360 秒，v1.8 只剩 3 号和 6 号在搜索。拖动时间轴观察新版如何重新分工。';
    panels[0].querySelector('b').textContent=at?'只选最佳单笔':'v1.8.0';
    panels[1].querySelector('b').textContent=at?'允许两笔接力':'v1.9.0';
    const [a,b]=sides;
    $('insight').textContent='右侧全图搜完'+delta(a.full-b.full)+'，全员返航'+delta(a.home-b.home)+'。';
    const tx=b.log.find(e=>e.kind==='batch' && e.moves.length===2);
    $('note').textContent=at?'8 号交给 5 号 232 格，7 号交给 1 号 128 格。预计比单笔多省 '+fmt(tx.single-tx.after)+' 秒。实际完工时间包含后续所有调整。':
      '两版最后 5% 分别用了 '+(a.full-a.t95)+' 秒和 '+(b.full-b.t95)+' 秒。新版这一局靠连续几次接力和换路线缩短了收尾。';
    seek(at||1360);
  }
  $('example').onchange=choose;
  slider.oninput=()=>seek(slider.value);
  $('start').onclick=()=>seek(slider.min);
  $('last').onclick=()=>seek(slider.max);
  $('focus').onclick=()=>seek(study.at||1360);
  $('play').onclick=()=>{
    if(frame)return halt();
    if(slider.value===slider.max)seek(slider.min);
    let t=+slider.value, last=performance.now();
    function tick(now){
      t+=(now-last)*parseFloat($('speed').value)/1000;
      last=now;
      const target=Math.min(+slider.max,Math.floor(t/study.dt)*study.dt);
      if(target!==+slider.value){slider.value=target;render();}
      if(target>=+slider.max)halt();
      else frame=requestAnimationFrame(tick);
    }
    $('play').textContent='Ⅱ 暂停';
    frame=requestAnimationFrame(tick);
  };
  window.addEventListener('resize',render);
  choose();
  const names={base:'v1.8.0',batch:'仅接力',lab:'仅收尾',full:'v1.9.0'};
  const fields=[['full','搜完 s'],['home','返航 s'],['tail','最后 5% s'],['active','搜索架数'],['early','首返剩余格'],
    ['km','总里程 km'],['zero','无新增 km'],['shared','跨机重叠'],['repeat','同机重访'],['batch','接力笔数'],['doubles','双笔轮数'],['gain','预计多省 s']];
  function refresh(){
    const sample=$('sample').value;
    if(sample==='new')$('fleet').value='9';
    $('fleet').disabled=sample==='new';
    const rows=pairs.filter(p=>p.sample===sample && ['fleet','smoke','pause'].every(k=>$(k).value===''||+p[k]===+$(k).value))
      .sort((a,b)=>a.seed-b.seed||a.fleet-b.fleet||a.smoke-b.smoke||a.pause-b.pause);
    const diffs=rows.map(p=>p.runs.full.full==null||p.runs.base.full==null?null:p.runs.base.full-p.runs.full.full);
    const gain=mean(diffs);
    const scores=[['v1.9 平均'+(gain<0?'多用':'节省'),gain==null?'—':fmt(Math.abs(gain),2)+' 秒'],
      ['最后 5% 平均耗时',fmt(mean(rows.map(p=>p.runs.full.tail)))+' 秒'],
      ['更快 / 持平 / 更慢',[diffs.filter(x=>x>0).length,diffs.filter(x=>x===0).length,diffs.filter(x=>x<0).length].join(' / ')],
      ['全员正常返航',rows.filter(p=>p.runs.full.home!=null).length+' / '+rows.length+' 局']];
    $('scores').innerHTML=scores.map(([k,v])=>'<div>'+k+'<b>'+v+'</b></div>').join('');
    $('count').textContent=rows.length+' 组 · 每局均值';
    $('summary').innerHTML='<table><thead><tr><th>策略</th>'+fields.map(f=>'<th>'+f[1]+'</th>').join('')+'</tr></thead><tbody>'
      +Object.keys(names).map(k=>'<tr class="'+(k==='full'?'best':'')+'"><td>'+names[k]+'</td>'+fields.map(([m])=>{
        const x=mean(rows.map(p=>m==='early'?(p.runs[k].early[0]?.[2]||0):p.runs[k][m]));
        return '<td>'+(['shared','repeat'].includes(m)?fmt(x*100,2)+'%':fmt(x,2))+'</td>';
      }).join('')+'</tr>').join('')+'</tbody></table>';
    const key=$('target').value;
    const data=rows.map(p=>{
      const a=p.runs.base.full,b=p.runs[key].full;
      const d=a==null||b==null?null:a-b;
      return {d,label:p.seed+' · '+p.fleet+' 架 · '+(p.smoke?'加烟':'静态烟雾')+' · '+(p.pause?'核实停机':'不停机')
        +'　v1.8 '+(a??'—')+' s → '+names[key]+' '+(b??'—')+' s　'+delta(d)};
    });
    const values=data.map(x=>x.d).filter(Number.isFinite);
    const amplitude=Math.max(1,...values.map(Math.abs));
    const bars=$('bars');
    bars.replaceChildren();
    let active;
    function select(i){
      if(active)active.setAttribute('aria-pressed','false');
      active=bars.children[i];
      active.setAttribute('aria-pressed','true');
      $('tip').textContent=data[i].label;
    }
    data.forEach(({d,label},i)=>{
      const button=document.createElement('button'),bar=document.createElement('i');
      button.title=label;
      button.setAttribute('aria-label',label);
      bar.style[d<0?'top':'bottom']='50%';
      bar.style.height=(48*Math.abs(d)/amplitude)+'%';
      bar.style.background=d>0?'var(--mint)':d<0?'var(--amber)':'#94a8c0';
      button.append(bar);
      button.onclick=()=>select(i);
      bars.append(button);
    });
    const best=data.findIndex(x=>x.d===Math.max(...values)),worst=data.findIndex(x=>x.d===Math.min(...values));
    $('worst').disabled=worst<0;
    $('best').disabled=best<0;
    $('worst').onclick=()=>select(worst);
    $('best').onclick=()=>select(best);
    select(Math.max(0,worst));
  }
  for(const key of ['sample','fleet','smoke','pause','target'])$(key).onchange=()=>{
    if(key==='sample' && $('sample').value==='old')$('fleet').value='';
    refresh();
  };
  refresh();
})();
