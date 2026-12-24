'use strict';

(() => {
  const $ = id => document.getElementById(id);
  const {pairs, cases} = JSON.parse($('data').textContent);
  const clock = t => Number.isFinite(t)
    ? Math.floor(t / 60) + '′' + String(t % 60).padStart(2, '0') + '″' : '—';
  function replay(study, initialTime = study.event.t) {
    const {event, cells, n, grid, start, dt, skip, full} = study;
    const sides = [skip, full];
    const colors = ['#67c4ff', '#67ebbd'];
    const labels = {SEARCH:'搜索', VERIFY:'核实', BROADCAST:'广播', RTB:'返航'};
    const old = new Set(event.old[0]), next = new Set(event.new[0]);
    const panels = [...document.querySelectorAll('article')];
    const slider = $('time');
    const end = start + (full.tracks.length - 1) * dt;
    const xy = cells.map(i => [(i % n + .5) * grid, (Math.floor(i / n) + .5) * grid]);
    // 两幅图共用相同的坐标范围。离开局部区域后再扩大视野。
    const ranges = [];
    const bounds = [0,1].map(k => {
      const values = xy.map(p => p[k]);
      return [Math.min(...values)-grid, Math.max(...values)+grid];
    });
    for (let i=0; i<full.tracks.length; i++) {
      for (const s of sides) for (const point of s.tracks[i]) {
        bounds.forEach((r,k) => {
          r[0] = Math.min(r[0],point[k]-grid);
          r[1] = Math.max(r[1],point[k]+grid);
        });
      }
      ranges.push(bounds.map(r => r.slice()));
    }
    slider.min = start;
    slider.max = end;
    slider.step = dt;
    slider.value = initialTime;
    $('scene').textContent = '第 '+event.t+' 秒，'+(event.paused?'3 号机停下来核实':'两架搜索中的飞机重新划界');
    $('firstId').textContent = '● '+event.ids[0]+' 号机';
    $('secondId').textContent = '● '+event.ids[1]+' 号机';
    $('caseInfo').textContent = '共 '+event.moved+' 格变更归属。按 '+event.ids.join(' / ')+' 号机顺序，预计剩余用时从 '
      + event.before.map(Math.round).join(' / ') + ' 秒变为 ' + event.after.map(Math.round).join(' / ')
      + ' 秒。拖动时间轴，看这 ' + cells.length + ' 格何时全部搜完。';
    const effect = d => d===0 ? '同时完成' : (d>0?'提前 ':'推迟 ')+Math.abs(d)+' 秒';
    $('headline').textContent = '执行改派后，局部搜完'+effect(Math.max(...skip.first)-Math.max(...full.first))
      + '，全图搜完'+effect(skip.full-full.full)+'，全员返航'+effect(skip.home-full.home)+'。';
    $('headline').style.color = full.full>skip.full ? 'var(--amber)' : 'var(--mint)';
    $('detail').textContent = '两边使用 v1.8，左图只跳过第 '+event.t+' 秒这次决定。底色固定为决策时的任务归属，格子随全队观测变暗。两图同步缩放，回放第 '
      +start+' 至 '+end+' 秒的局部航迹。两个分支都允许后续改派。';
    ['aTitle','bTitle'].forEach((id,i) => {
      $(id).textContent = '全图搜完 ' + clock(sides[i].full);
    });

    function draw(panel, side) {
      const time = +slider.value;
      const run = sides[side];
      const index = (time - start) / dt;
      const canvas = panel.querySelector('canvas');
      const w = canvas.clientWidth, h = canvas.clientHeight;
      const ratio = window.devicePixelRatio || 1;
      canvas.width = Math.round(w * ratio);
      canvas.height = Math.round(h * ratio);
      const ctx = canvas.getContext('2d');
      ctx.scale(ratio,ratio);
      const [[x0,x1],[y0,y1]] = ranges[index];
      const scale = Math.min((w-28)/(x1-x0), (h-44)/(y1-y0));
      const X = x => w/2 + (x - (x0+x1)/2)*scale;
      const Y = y => h/2 - (y - (y0+y1)/2)*scale;
      const size = grid*scale;
      const assigned = side && time >= event.t ? next : old;
      let left = 0;
      xy.forEach(([x,y],i) => {
        const id = cells[i];
        const unswept = run.first[i] < 0 || run.first[i] > time;
        if (unswept) left++;
        ctx.fillStyle = colors[assigned.has(id) ? 0 : 1];
        ctx.globalAlpha = unswept ? .73 : .17;
        const a = X(x)-size/2, b = Y(y)-size/2;
        ctx.fillRect(a,b,size-.5,size-.5);
        if (time >= event.t && old.has(id) !== next.has(id)) {
          ctx.globalAlpha = unswept ? 1 : .4;
          ctx.strokeStyle = '#ffc479';
          ctx.lineWidth = Math.max(1, size*.22);
          ctx.beginPath();
          ctx.moveTo(a+.1*size,b+.9*size);
          ctx.lineTo(a+.9*size,b+.1*size);
          ctx.stroke();
        }
      });
      ctx.globalAlpha = 1;
      ctx.fillStyle = '#a0b5cc';
      ctx.font = '12px Segoe UI';
      ctx.fillRect(12,h-15,100*scale,2);
      ctx.fillText('100 m',12,h-21);
      ctx.textAlign = 'right';
      ctx.fillText(event.ids.join(' / ')+' 号机  ·  ' + assigned.size + ' / ' + (cells.length-assigned.size) + ' 格',w-10,16);
      run.tracks[index].forEach(([x,y,state],j) => {
        ctx.beginPath();
        for (let k = 0; k <= index; k++) {
          const [px,py] = run.tracks[k][j];
          ctx.lineTo(X(px),Y(py));
        }
        ctx.lineJoin = 'round';
        ctx.lineWidth = 4;
        ctx.strokeStyle = '#071626';
        ctx.stroke();
        ctx.lineWidth = 2;
        ctx.strokeStyle = colors[j];
        ctx.stroke();
        ctx.beginPath();
        ctx.arc(X(x),Y(y),9,0,Math.PI*2);
        ctx.fillStyle = '#0a1421';
        ctx.fill();
        if (state !== 'SEARCH') ctx.strokeStyle = '#ffc479';
        ctx.stroke();
        ctx.fillStyle = colors[j];
        ctx.font = 'bold 12px Segoe UI';
        ctx.textAlign = 'center';
        ctx.fillText(event.ids[j],X(x),Y(y)+4);
      });
      const message = run.tracks[index].map((p,i) => event.ids[i]+' 号'+(labels[p[2]] || p[2]));
      panel.querySelector('.live').textContent = message.join(' · ') + '　'
        + (time < event.t ? '改派前航迹' : left ? '还剩 '+left+' 格' : '区域已于 '+Math.max(...run.first)+' 秒搜完');
    }
    function render() {
      $('clock').textContent = slider.value + ' 秒';
      panels.forEach(draw);
    }
    let frame = 0;
    function stop() {
      cancelAnimationFrame(frame);
      frame = 0;
      $('play').textContent = '▶ 播放';
    }
    function seek(t) {
      stop();
      slider.value = t;
      render();
    }
    $('play').onclick = () => {
      if (frame) return stop();
      if (+slider.value === end) seek(start);
      let last = performance.now(), cursor = +slider.value;
      $('play').textContent = 'Ⅱ 暂停';
      function tick(now) {
        cursor += (now-last) * parseFloat($('speed').value) / 1000;
        last = now;
        const t = Math.min(end, start + Math.floor((cursor-start)/dt)*dt);
        if (+slider.value !== t) {
          slider.value = t;
          render();
        }
        if (t >= end) stop();
        else frame = requestAnimationFrame(tick);
      }
      frame = requestAnimationFrame(tick);
    };
    slider.oninput = () => seek(slider.value);
    $('start').onclick = () => seek(start);
    $('decision').onclick = () => seek(event.t);
    $('last').onclick = () => seek(end);
    window.addEventListener('resize', render);
    render();
    return () => {
      stop();
      window.removeEventListener('resize',render);
    };
  }

  const names = {base:'v1.6.0',route:'仅路线',joint:'仅分区',full:'v1.8.0'};
  const avg = values => values.length ? values.reduce((s,v) => s+v,0)/values.length : null;
  const fmt = (v,d=1) => Number.isFinite(v) ? v.toFixed(d) : '—';
  const gain = v => v == null ? '—' : v > 0 ? '快 '+v+' 秒' : v < 0 ? '慢 '+(-v)+' 秒' : '持平';
  const fields = [
    ['full','搜完 / 秒'],['home','返航 / 秒'],['t95','95% / 秒'],['km','总里程 / km'],
    ['zero','无新增 / km'],['shared','跨机重叠','%'],['repeat','同机重访','%'],
    ['high600','10 分钟重点覆盖','%'],['balance','里程标准差 / km'],
    ['moves','联合改派 / 次'],['route_changes','换路线 / 次'],['extra','新增计算 / 秒']
  ];
  function table(rows) {
    const groups = Object.keys(names).map(k => {
      const runs = rows.map(p => p.runs[k]);
      const means = fields.map(([key]) => avg(runs.map(r => r[key]).filter(Number.isFinite)));
      return {k,means,done:runs.filter(r => r.full != null).length,home:runs.filter(r => r.home != null).length};
    });
    const best = Math.min(...groups.map(g => g.done === rows.length ? g.means[0] : Infinity));
    $('summary').innerHTML = '<table><thead><tr><th>策略</th>'
      + fields.map(([,label]) => '<th>'+label+'</th>').join('')+'<th>搜完 / 返航</th></tr></thead><tbody>'
      + groups.map(({k,means,done,home}) => '<tr class="'+(done===rows.length && means[0]===best?'best':'')
        +'"><td>'+names[k]+'</td>'+means.map((v,i) => '<td>'+(fields[i][2] && v!=null ? fmt(v*100,2)+'%' :
          fmt(v,i<3?1:2))+'</td>').join('')+'<td>'+done+' / '+home+'</td></tr>').join('')+'</tbody></table>';
  }
  const bars = $('bars');
  function refresh() {
    const filter = (id,v) => $(id).value === '' || +$(id).value === +v;
    const rows = pairs.filter(p => filter('fleet',p.fleet) && filter('smokeFilter',p.smoke)
      && filter('verify',p.pause)).sort((a,b) => a.seed-b.seed || a.fleet-b.fleet ||
        a.smoke-b.smoke || a.pause-b.pause);
    const key = $('target').value;
    const data = rows.map(p => {
      const a = p.runs.base.full, b = p.runs[key].full;
      const diff = a==null || b==null ? null : a-b;
      const label = p.seed+' · '+p.fleet+' 架 · '+(p.smoke?'加烟':'静态烟雾')+' · '
        +(p.pause?'核实停机':'不停机')+'　v1.6.0 '+clock(a)+' → '+names[key]+' '+clock(b)+'　'+gain(diff);
      return {diff,label};
    });
    const valid = data.filter(d => d.diff != null);
    const diffs = valid.map(d => d.diff);
    const mean = avg(diffs);
    const tally = pred => diffs.filter(pred).length;
    const cards = [
      [names[key]+' 平均搜完',fmt(avg(rows.map(p => p.runs[key].full).filter(Number.isFinite)))+' 秒'],
      ['较 v1.6.0 '+(mean<0?'平均多用':'平均节省'),fmt(mean==null?null:Math.abs(mean))+' 秒'],
      ['更快 / 持平 / 更慢',[tally(d=>d>0),tally(d=>d===0),tally(d=>d<0)].join(' / ')],
      ['全员正常返航',rows.filter(p => p.runs[key].home!=null).length+' / '+rows.length+' 局']
    ];
    $('scores').innerHTML = cards.map(([title,value]) => '<div>'+title+'<b>'+value+'</b></div>').join('');
    $('count').textContent = rows.length+' 组 · '+valid.length+' 组可比较搜完时间 · 各列为单局均值或计数';
    table(rows);
    const amplitude = Math.max(1,...diffs.map(Math.abs));
    const low = data.findIndex(x => x.diff === Math.min(...diffs));
    const high = data.findIndex(x => x.diff === Math.max(...diffs));
    bars.replaceChildren();
    let selected;
    function select(i) {
      if (selected) selected.setAttribute('aria-pressed','false');
      selected = bars.children[i];
      selected.setAttribute('aria-pressed','true');
      $('note').textContent = data[i].label;
    }
    data.forEach(({diff,label},i) => {
      const button = document.createElement('button');
      button.title = label;
      button.setAttribute('aria-label',label);
      button.setAttribute('aria-pressed','false');
      const bar = document.createElement('i');
      bar.style[diff<0?'top':'bottom'] = '50%';
      bar.style.height = (diff==null ? 4 : 48*Math.abs(diff)/amplitude)+'%';
      bar.style.background = diff==null?'#c7b5fa':diff>0?'var(--mint)':diff<0?'var(--amber)':'#96a8c2';
      button.append(bar);
      button.onclick = () => select(i);
      bars.append(button);
    });
    $('worst').disabled = $('best').disabled = !valid.length;
    $('worst').onclick = () => select(low);
    $('best').onclick = () => select(high);
    const study = cases[+$('example').value];
    select(Math.max(0,rows.findIndex(p => p.seed===study.seed && p.fleet===9 && p.smoke && p.pause===study.event.paused)));
  }
  const params = new URLSearchParams(location.search);
  const index = Math.max(0, cases.findIndex(c => String(c.seed) === params.get('seed')));
  const study = cases[index];
  $('example').value = String(index);
  const t = Number(params.get('t'));
  const step = (t - study.start) / study.dt;
  const validTime = Number.isInteger(step) && step >= 0 && step < study.full.tracks.length;
  let dispose = replay(study, validTime ? t : study.event.t);
  $('example').onchange = () => {
    dispose();
    dispose = replay(cases[+$('example').value]);
    refresh();
  };
  for (const id of ['fleet','smokeFilter','verify','target']) $(id).onchange = refresh;
  refresh();
})();
