"use strict";
function learningLesson(){
  const {plans,flights,stages,estimates,patch}=D.ml;
  const fmt=(n,d=1)=>n.toLocaleString("zh-CN",{minimumFractionDigits:d,maximumFractionDigits:d});
  const sign=n=>(n>0?"+":"")+fmt(n);
  const val=n=>n.toLocaleString("zh-CN",{maximumFractionDigits:4});
  const parts={rcb:"递归二分",balanced:"均衡 Lloyd",lloyd:"Lloyd"};
  const wrap=(title,html)=>{
    $("label").textContent=title;
    $("body").innerHTML='<div class="cfDetail mlData">'+html+'</div>';
    dialog.showModal();
    dialog.scrollTop=0;
  };
  const cells=row=>"<tr>"+row.map(v=>"<td>"+v+"</td>").join("")+"</tr>";
  const table=(headers,rows)=>"<table><thead><tr>"+headers.map(v=>"<th>"+v+"</th>").join("")+
    "</tr></thead><tbody>"+rows.map(cells).join("")+"</tbody></table>";
  function toggle(id,draw){
    const keys=Array.from($(id).children);
    const select=i=>{
      keys.forEach((b,k)=>b.setAttribute("aria-pressed",i===k));
      draw(i);
    };
    keys.forEach((b,k)=>b.onclick=()=>select(k));
    select(0);
  }
  $("boundaryAll").onclick=()=>{
    const names={v22:"v2.2 基准",v24:"v2.4 选择开局",geometry:"规则调区",a:"v2.5-A 仅开局校正",b:"v2.5-B 仅途中校正",v25:"v2.5 完整版"};
    wrap("六种策略对照",
      '<div class="allBoundary"><p>16 张新图各测 4 种条件。下表为 64 组平均用时，单位为秒，越短越好。</p>'+
      table(["策略","全图搜完","重点等待"],D.rows.map(([key,full,wait])=>[names[key],full.toFixed(2),wait.toFixed(2)]))+
      "<p>规则调区和 A 版都在起飞前尝试移动边界。前者用原公式估时，后者用模型校正估时。B 版保留 v2.2 的初始分区。</p>"+
      "<p>规则调区的全图均值最短，B 版的重点格平均等待最短。完整版与 v2.2 相比，26 组更快、29 组更慢、9 组持平。</p></div>");
  };
  const one={
    rcb:"是否递归二分",balanced:"是否工时均衡 Lloyd",pause:"是否停机核实",valid:"有效格数",
    aspect:"地图外接框宽高比",compact:"有效格占外接框比例",boundary:"周长除以格数平方根",
    shape_turns:"每行平均有效性变化次数",area_high_smoke:"观察半径小于两格的比例",
    forecast:"最晚完工估计（秒）",wait:"重点格预计平均等待（秒）",excess:"预计超预算（秒）",
    gap:"最慢两机工时差（秒）",load_gap:"最慢机比全队平均多用（秒）",load_cv:"预计工时变异系数",
    border_share:"区间公共边数除以有效格数",slow_border:"最慢区域公共边数",slow_neighbors:"最慢区域邻区数",
    slow_help:"支援最慢区域的时间差（秒）",nearest_support:"出口到最近他区中心的平均用时（秒）",
    late_support:"预计支援晚于完工的区域比例",work_cv:"区域工作量变异系数",tail_proxy:"最大工时与第 80 百分位之差（秒）",
    cross_proxy:"跨机重复经过估计比例",repeat_proxy:"同机重复经过估计比例",
    min_reserve:"最小电量余量（Wh）",max_wait:"各区重点平均等待最大值（秒）"
  };
  const per={
    area:"区域格数",fill:"外接框填充率",work:"区域工作量（秒）",smoke:"平均烟雾强度",
    hot_fraction:"重点格占比",hot_time:"重点格预计平均等待（秒）",verification:"预计核实（秒）",
    prefix:"是否先扫热点",entry:"进场距离（米）",sweep:"进场后航程（米）",turns:"累计转角（弧度）",
    turn_count:"超过 0.7 弧度的转弯数",waypoints:"航点数",eta:"预计工时（秒）",reserve:"电量余量（Wh）",
    home_wh:"预计返航耗电（Wh）",last_leg:"最后一段距离（米）",center_to_exit:"中心到出口距离（米）"
  };
  $("mlCandidates").innerHTML=plans.slice(0,3).map(p=>
    cells([parts[p.option.name],sign(p.x.slow_help)+" 秒",val(p.y.full)+" 秒"])).join("");
  $("ml81").onclick=()=>{
    wrap("v2.3　开局特征与训练标签",
      '<p>训练图 61000。选择一套方案，查看当时的全部输入和仿真结束后得到的标签。</p>'+
      '<label class="mlSelect">候选开局 <select id="mlPlan">'+plans.map((p,i)=>
        '<option value="'+i+'">'+String.fromCharCode(i+65)+"　"+parts[p.option.name]+"　"+
        (p.option.proposal===null?"不限额":p.option.proposal+" 秒")+"</option>").join("")+
        '</select></label><div id="mlFeatures"></div>');
    const average=plans.reduce((sum,p)=>sum+p.y.full,0)/plans.length;
    const update=()=>{
      const {x,y}=plans[+$("mlPlan").value];
      $("mlFeatures").innerHTML="<h4>27 项全局特征</h4>"+
        table(["起飞前可用","数值"],Object.entries(one).map(([k,name])=>[name,val(x[k])]))+
        "<h4>18 项单机指标，每项取 3 个值，共 54 项</h4>"+
        table(["指标","均值","标准差","最慢机"],Object.entries(per).map(([k,name])=>
          [name,...["avg","sd","slow"].map(s=>val(x[k+"_"+s]))]))+
        "<p>最慢机按预计工时确定。是否类特征用 1 和 0 表示，均值为比例。数值最多保留四位小数。</p>"+
        "<h4>飞完以后才得到的七个训练标签</h4>"+table(["预测目标","实测值"],[
          ["全图搜完",val(y.full)+" 秒"],["相对同图七套均值",sign(y.full-average)+" 秒"],
          ["重点平均等待",fmt(y.mean)+" 秒"],["最后 5%",val(y.tail)+" 秒"],
          ["跨机重叠",fmt(y.shared*100,2)+"%"],["同机重访",fmt(y.repeat*100,2)+"%"],
          ["重点平均等待超过 240 秒",y.mean>240?"是":"否"]]);
    };
    $("mlPlan").onchange=update;
    update();
  };
  let seed=63007, smoke=0;
  function showSmoke(){
    const {rows,prediction,wait}=flights[seed];
    const row=rows[smoke], [a,b]=row, name=seed===63007?"星形图":"哑铃图";
    const diff=n=>n===0?"持平":(n>0?"快 ":"慢 ")+Math.abs(n)+" 秒";
    const effect=r=>diff(r[0][2]-r[1][2]);
    $("mlCaseTitle").textContent=name+"上，换案在静态时"+effect(rows[0])+"，加烟后"+effect(rows[1]);
    $("mlBars").innerHTML=row.map(([main,tail,full],j)=>
      '<div class="mlBar"><div><span>v2.'+(2+j)+(j?" 换案":" 原案")+'</span><b>'+val(full)+' 秒</b></div>'+
      '<div class="mlTrack"><span style="width:'+main/17+'%">'+val(main)+'</span>'+
      '<span style="width:'+tail/17+'%">'+tail+'</span></div></div>').join("");
    const tag=a[2]>b[2]?"b":"strong";
    $("mlEffect").innerHTML="前段"+diff(a[0]-b[0])+"，收尾"+diff(a[1]-b[1])+
      "，合计<"+tag+">"+effect(row)+"</"+tag+">。";
    $("mlPrediction").textContent="模型预计换案能让全图快 "+fmt(prediction)+" 秒，重点格平均等待 "+fmt(wait)+" 秒。";
    $("mlWait").textContent=(smoke?"加烟后":"静态时")+"，重点格实际平均等待从 v2.2 的 "+fmt(a[3])+
      " 秒变为 v2.3 的 "+fmt(b[3])+" 秒。";
    const page=$("mlSmoke").closest("section");
    page.dataset.demo=page.dataset.demo.replace(/seed=\d+/,"seed="+seed).replace(/smoke=[01]/,"smoke="+smoke);
    if(page===pages[current])$("demoLink").href=page.dataset.demo;
  }
  toggle("mlMapChoice",i=>{seed=i?63005:63007;showSmoke()});
  toggle("mlSmoke",i=>{smoke=i;showSmoke()});
  const steps=["至少省 5 秒","加上 240 秒预算","限制额外等待及代价","再扣除模型分歧"];
  $("mlSteps").innerHTML=stages.map((r,i)=>
    '<div><span>'+steps[i]+'</span><div><i style="width:'+100*r.changes/64+
    '%"></i></div><b>'+r.changes+' 次</b></div>').join("");
  $("mlRules").onclick=()=>wrap("v2.4　逐步加入换案条件",
    "<p>每行累计加入一项条件，用各候选的起飞前预测选方案，再对照实际飞行结果。差值均为该规则减 v2.2，按 64 组取平均。负值表示用时缩短。</p>"+
    table(["累计条件","换案次数","全图差（秒）","等待差（秒）"],
      stages.map((r,i)=>[steps[i],r.changes,fmt(r.diff,2),fmt(r.wait,2)]))+
    "<h4>七组模型分别判断三件事</h4><p>全图节省取预测均值减一份组间标准差。重点等待和等待增量各取均值加一份标准差。组间分歧只表示模型意见有多一致。</p>"+
    "<h4>352 套备选各记第一项未通过的条件</h4>"+
    table(["筛选条件","未通过的备选数"],[["重点平均等待不超过 240 秒",134],["比原案最多多等 15 秒",16],["全图至少省 5 秒，且不少于新增等待的两倍",202]])+
    "<p>正式方案共评估 416 套开局，扣除每组一套原案后剩 352 套备选。三项合计 352 套，最终没有换案。</p>");
  $("ml12").onclick=()=>wrap("v2.4　新增的 12 个热点特征",
    "<p>先验嫌疑度最高的 5% 有效格为重点格。起飞时就能知道这些位置、烟雾和各机起点。</p>"+
    "<h4>同一张图固定的 7 项</h4>"+table(["特征","计算方式"],[
      ["偏移","重点格质心到有效区域质心的距离"],["分散程度","重点格到自身质心的平均距离"],
      ["方向集中度","以地图有效格质心为原点，四个象限中最大的重点格份额"],
      ["平均接近距离","逐格找最近起点，再对距离求平均"],["较远的重点格","最近起点距离的第 90 百分位"],
      ["烟雾","重点格的平均烟雾强度"],["视野","重点格的平均观察半径"]])+
    "<h4>随方案改变的 5 项</h4>"+table(["特征","计算方式"],[
      ["最大份额","一架机负责的重点格占比的最大值"],["分工集中度","各机重点格份额的平方和"],
      ["额外距离","负责机起点比最近起点多出的平均直线距离"],["入口距离","各重点格到负责机扫掠入口的平均距离"],
      ["优先覆盖份额","采用热点优先路线的飞机负责多少比例的重点格"]])+
    "<p>原来的 81 项加上 12 项得到 93 项，其中 14 项与方案无关。其余 79 项再给出备选减原案的差值，共 172 项输入。</p>");
  const units={
    estimate:"原估时（秒）",approach:"进场（秒）",delay:"已知等待（秒）",pause:"预计核实（秒）",flight:"航点间飞行（秒）",
    turns:"转向开销（秒）",short:"短航段数",waypoints:"航点数",cells:"剩余责任格数",sweep:"预计扫掠（秒）",
    spread:"外接框长边（格）",density:"外接框填充率",compact:"外接框短长边比",excess:"航点间飞行减预计扫掠（秒）",
    priority:"重点格比例",prior:"先验值之和",radius:"平均观察半径（米）",minimum:"最小观察半径（米）",
    variation:"观察半径标准差（米）",initial:"是否处于起飞时刻",verify:"是否停机核实",speed:"当前速度（米/秒）",
    progress:"全图覆盖率",hot:"是否先扫热点"
  };
  toggle("mlPlane",i=>{
    const {uid,x,adjusted,actual}=estimates[i], a=x.estimate;
    const f=Math.abs(a-actual),g=Math.abs(adjusted-actual);
    $("mlEstimate").innerHTML=table(["工时估计","用时（秒）","绝对误差（秒）"],
      [["原公式",fmt(a),fmt(f)],["校正后",fmt(adjusted),fmt(g)],["单机实测",val(actual),"—"]])+
      '<p>模型预测偏差为 '+sign(adjusted-a)+' 秒，误差'+(g<f?"<b>缩小 ":"<strong>增加 ")+
      fmt(Math.abs(f-g))+(g<f?" 秒</b>。":" 秒</strong>。")+"</p>";
    $("ml24").onclick=()=>wrap("v2.5　"+uid+" 号机的 24 个输入",
      "<p>验证图 62000，起飞时刻。训练目标为单机实测工时减原估时，本例实际偏差为 "+sign(actual-a)+" 秒。该结果只用于检验预测。</p>"+
      table(["当前任务与路线","输入值"],Object.entries(units).map(([k,n])=>[n,val(x[k])])));
  });
  const e=patch.edit, editCols=["before","after"];
  $("mlEdit").innerHTML=["8 号机","0 号机","两机中较慢的一架","全队最慢的一架"].map((label,k)=>
    cells([label,...editCols.map(tag=>fmt(k<2?e[tag][k]:k===2?Math.max(...e[tag]):e["team_"+tag]))])).join("");
  const moved=new Set(patch.moved), n=u.n;
  const fleetColors=["#83ccff","#ffa283","#d4afff","#71e4a9","#ff86be","#ffdb70","#adaaff","#51e4e1","#e2f699"];
  const region=patch.moved.map(i=>u.valid[i]);
  const box=axis=>[Math.min(...region.map(axis)),Math.max(...region.map(axis))];
  const [x1,x2]=box(k=>k%n), [y1,y2]=box(k=>Math.floor(k/n));
  const canvas=$("mlPatch"),ctx=canvas.getContext("2d");
  let zoom=false;
  function renderPatch(after){
    const span=zoom?Math.max(x2-x1+1,y2-y1+1)+14:n+6;
    const scale=canvas.width/span;
    const cx=zoom?(x1+x2+1)/2:n/2, cy=zoom?Math.max(span/2-2,(y1+y2+1)/2):n/2;
    const px=col=>360+(col-cx)*scale, py=row=>360-(row-cy)*scale;
    ctx.clearRect(0,0,720,720);
    const border=new Set(region);
    u.valid.forEach((key,i)=>{
      const col=key%n,row=Math.floor(key/n),x=px(col),y=py(row+1);
      ctx.fillStyle=fleetColors[after&&moved.has(i)?0:patch.owner[i]];
      ctx.fillRect(x,y,scale+.4,scale+.4);
      if(zoom){ctx.strokeStyle="#0c223146";ctx.lineWidth=1;ctx.strokeRect(x,y,scale,scale)}
    });
    ctx.beginPath();
    for(const key of region){
      const x=key%n,y=Math.floor(key/n);
      for(const [other,a,b,c,d] of [[key-1,x,y,x,y+1],[key+1,x+1,y,x+1,y+1],
        [key-n,x,y,x+1,y],[key+n,x,y+1,x+1,y+1]]){
        if(border.has(other))continue;
        ctx.moveTo(px(a),py(b));ctx.lineTo(px(c),py(d));
      }
    }
    ctx.lineWidth=zoom?10:7;ctx.strokeStyle="#0b2231";ctx.stroke();
    ctx.lineWidth=zoom?5:3;ctx.strokeStyle="#fff";ctx.stroke();
    for(const uid of [8,0]){
      const available=u.valid.filter((k,i)=>patch.owner[i]===uid&&!moved.has(i)&&px(k%n)>30&&px(k%n)<680&&py(Math.floor(k/n))>35&&py(Math.floor(k/n))<680);
      if(!available.length)continue;
      const avg=f=>available.reduce((s,k)=>s+f(k),0)/available.length;
      const mx=avg(k=>k%n),my=avg(k=>Math.floor(k/n));
      const dist=k=>(k%n-mx)**2+(Math.floor(k/n)-my)**2;
      const p=available.reduce((a,b)=>dist(a)<dist(b)?a:b);
      const x=px(p%n+.5),y=py(Math.floor(p/n)+.5);
      ctx.font="bold 35px Microsoft YaHei";ctx.textAlign="center";ctx.textBaseline="middle";
      ctx.fillStyle="#09233a";ctx.fillText(String(uid),x,y);
    }
    for(const tr of $("mlEdit").rows)for(let j=1;j<3;j++)tr.cells[j].classList.toggle("mlActive",j===1+Number(after));
    $("mlChange").textContent=after?"交接后，0 号机接手白线内的 83 格，成了两机中较慢的一架。":"交接前，白线内的 83 格由 8 号机负责。它比 0 号机预计多用约 110 秒。";
  }
  const [left,right,focus]=$("mlPatchMode").children;
  let after=false;
  function update(){
    left.setAttribute("aria-pressed",!after);right.setAttribute("aria-pressed",after);
    focus.setAttribute("aria-pressed",zoom);focus.textContent=zoom?"查看全图":"放大边界";
    renderPatch(after);
  }
  left.onclick=()=>{after=false;update()};
  right.onclick=()=>{after=true;update()};
  focus.onclick=()=>{zoom=!zoom;update()};
  update();
}
learningLesson();
