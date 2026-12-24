// 固定案例单独计时。画面只读取仿真逐步记录的观测结果，不根据线条猜测覆盖。
(() => {
  const study = JSON.parse($("caseData").textContent);
  const {runs:staticRuns, pauseRuns} = study;
  let n, grid, dt, valid, side, cells, offsets, seed;
  let runs, keys, cards, first, latest, jumps, jump = null;
  const colors = ["#83ccff", "#ffa283", "#d4afff", "#71e4a9", "#ff86be",
    "#ffdb70", "#adaaff", "#51e4e1", "#e2f699"];
  const slider = $("studyTime"), layer = $("layer"), pilot = $("pilot");
  const base = document.createElement("canvas");
  const map = base.getContext("2d");
  const color = v => versionColors[dataset.meta.versions.indexOf(v)];
  const unseen = [81, 88, 109], remaining = [255, 141, 65], seen = [30, 67, 85], added = [38, 133, 131];
  const overlap = [255, 164, 87], revisit = [230, 134, 214];
  let tail = false, opening = false;
  staticRuns["v1.5.0"].tracks.forEach((_, i) => pilot.add(new Option(`${i} 号机`, i)));
  const deltaCell = seconds => `<td class="${seconds < 0 ? "b" : seconds > 0 ? "c" : ""}">${seconds > 0 ? "+" : ""}${seconds} 秒</td>`;
  function updateTable() {
    $("older").textContent = first + " 搜完";
    $("newer").textContent = latest + " 搜完";
    $("caseTimes").innerHTML = [[false,false],[false,true],[true,false],[true,true]].map(([smoke,pause]) => {
    const [pair] = select({seed, fleet:9, smoke, pause});
    const a = pair.runs[first], b = pair.runs[latest];
    const title = `${smoke ? "加重" : "静态"} · ${pause ? "停机" : "不停机"}`;
    const times = `<th scope="row">${title}</th><td class="${color(first)}">${clock(a.tFull)}</td><td class="${color(latest)}">${clock(b.tFull)}</td>`;
    if (a.tFull === null || b.tFull === null) return `<tr>${times}<td colspan="3">未共同完成</td></tr>`;
    const early = b.t95 - a.t95, total = b.tFull - a.tFull;
    return `<tr>${times}${deltaCell(early)}${deltaCell(total - early)}${deltaCell(total)}</tr>`;
  }).join("");
  }
  function loadCase() {
    const mode = $("scenario").value, cross = mode === "cross";
    const pause = ["pause","legacy","latest"].includes(mode);
    const scene = cross ? study.cross : study;
    ({n, grid, dt, valid} = scene);
    side = n * 5;
    base.width = base.height = n;
    cells = map.createImageData(n, n);
    offsets = valid.map(k => 4 * ((n - 1 - Math.floor(k / n)) * n + k % n));
    seed = cross ? 2004 : 2003;
    const shape = cross ? "十字图" : "U 形图";
    $("studyTitle").textContent = "航迹复盘 · " + shape;
    $("studyScene").textContent = `种子 ${seed} · ${cross || pause ? "第 10 分钟加烟" : "静态烟雾"} · ${pause ? "停机核实" : "不停机"}`;
    $("caseQuestion").textContent = `同一张${shape}，换个条件还会更快吗？`;
    const early = mode === "early", routePair = mode === "tail13";
    [first,latest] = early ? ["v1.1.0","v1.3.0"] :
      routePair ? ["v1.2.0","v1.3.0"] :
      mode === "sweep" ? ["v1.3.0","v1.4.0"] :
      mode === "legacy" ? ["v1.4.0","v1.5.0"] :
      mode === "pause" ? ["v1.5.0","v1.6.0"] : ["v1.8.0","v1.9.0"];
    const source = pause ? pauseRuns : scene.runs;
    runs = mode === "static" ? staticRuns :
      early ? {[first]:source[first], "v1.2.0":source["v1.2.0"], [latest]:source[latest]} :
      {[first]:source[first], [latest]:source[latest]};
    updateTable();
    keys = Object.keys(runs);
    $("tracks").classList.toggle("duo", keys.length === 2);
    $("tracks").innerHTML = keys.map(v => {
      const i = dataset.meta.versions.indexOf(v);
      return `<div class="caseRun">
        <div class="caseHead"><strong class="${color(v)}">${v}　${names[i]}</strong><b></b></div>
        <canvas width="${side}" height="${side}" role="img"></canvas>
        <div class="caseInfo"></div>
      </div>`;
    }).join("");
    cards = [...$("tracks").children];
    const a = runs[first], b = runs[latest], saved = a.full - b.full;
    $("caseDelta").textContent = `本局 ${latest} 比 ${first} ${saved === 0 ? "用时相同" : (saved > 0 ? "快 " : "慢 ") + Math.abs(saved) + " 秒"}。最后 5% 用时从 ${clock(a.full - a.t95)} 变为 ${clock(b.full - b.t95)}。`;
    [...$("caseTimes").rows].forEach((row, i) => row.classList.toggle("active", i === (cross ? 2 : pause ? 3 : 0)));
    jumps = [...(b.relays || []), ...(b.exits || [])].sort((x,y)=>x.t_s-y.t_s);
    opening = false;
    $("opening").hidden = $("scenario").value !== "pause";
    jump = null;
    $("relays").innerHTML = cross ? [
      [b.t95, latest+" 达到 95%"], [1360, "对比剩余格"], [b.full, latest+" 搜完"], [a.full, first+" 搜完"]
    ].map(([t, label]) => `<button data-time="${t}">${clock(t)}　${label}</button>`).join("") :
      (jumps.length ? `<span>${latest} · 跳到接力或出口调整</span>` : "") + jumps.map((e,i) => {
      if (e.old) return `<button class="exit" data-index="${i}">${clock(e.t_s)}　${e.uid} 号机改出口</button>`;
      const kind = e.kind === "partial" ? "拆分" : "整块";
      return `<button data-index="${i}">${clock(e.t_s)}　${e.from_uav_id} → ${e.to_uav_id} 号机 · ${kind} ${e.cells.length} 格</button>`;
    }).join("");
    layer.value = mode === "sweep" ? "reentered" : "path";
    pilot.value = "all";
    tail = false;
    setRange(cross ? 1360 : undefined);
  }

  function drawPath(ctx, track, uid, start, stop) {
    const from = start / dt, to = Math.min(stop / dt, track.length - 1);
    if (from > to || (pilot.value !== "all" && +pilot.value !== uid)) return;
    const scale = side / (n * grid);
    ctx.beginPath();
    for (let k = from; k <= to; k++) {
      const [x, y] = track[k];
      ctx.lineTo(x * scale, side - y * scale);
    }
    ctx.lineWidth = pilot.value === "all" ? 2.4 : 3.8;
    ctx.strokeStyle = colors[uid];
    ctx.stroke();
    if (stop / dt <= track.length - 1) {
      const [x, y] = track[to];
      ctx.beginPath();
      ctx.arc(x * scale, side - y * scale, 6, 0, 2 * Math.PI);
      ctx.fillStyle = colors[uid];
      ctx.fill();
      ctx.lineWidth = 2;
      ctx.strokeStyle = "#08101c";
      ctx.stroke();
    }
  }

  function drawOpening(card, v) {
    const ctx = card.querySelector("canvas").getContext("2d"), unit = side/n;
    const jobs = pauseRuns["v1.6.0"].opening[v];
    const selected = jobs.find(j=>j.uid===Number(pilot.value));
    ctx.clearRect(0,0,side,side);
    ctx.fillStyle = "#364156";
    const fill = k=>ctx.fillRect(k%n*unit,(n-1-Math.floor(k/n))*unit,unit,unit);
    valid.forEach(fill);
    for (const job of jobs) {
      ctx.globalAlpha = !selected || job===selected ? 1 : .25;
      ctx.fillStyle = colors[job.uid];
      job.cells.forEach(fill);
    }
    ctx.globalAlpha = 1;
    for (const job of jobs) {
      if (selected && selected!==job) continue;
      const xy = job.cells.map(k=>[k%n+.5,n-.5-Math.floor(k/n)]);
      const mean = i=>xy.reduce((sum,p)=>sum+p[i],0)/xy.length;
      const x=mean(0),y=mean(1), distance=p=>(x-p[0])**2+(y-p[1])**2;
      const center = xy.reduce((a,b)=>distance(a)<distance(b)?a:b);
      ctx.fillStyle = "#08101c";
      ctx.font = "bold 22px sans-serif";
      ctx.textAlign = "center";
      ctx.fillText(job.uid,center[0]*unit,center[1]*unit+7);
    }
    card.querySelector("b").textContent = "开局分工";
    const summary = selected
      ? `${selected.uid} 号机 · ${selected.cells.length} 格，预计扫掠 ${fmt(selected.sweep)} 秒，停机 ${fmt(selected.pause)} 秒`
      : `首次分配 ${jobs.reduce((n,j)=>n+j.cells.length,0)} 格 · 单机 ${Math.min(...jobs.map(j=>j.cells.length))}–${Math.max(...jobs.map(j=>j.cells.length))} 格`;
    card.querySelector(".caseInfo").textContent = summary;
    ctx.canvas.setAttribute("aria-label", v+" 开局分工 "+summary);
  }

  function markRelay(ctx, run, relay) {
    ctx.save();
    const unit = side / n;
    ctx.fillStyle = "#ffde75";
    for (const cell of relay.cells) {
      ctx.fillRect((cell % n)*unit, (n-1-Math.floor(cell/n))*unit, unit, unit);
    }
    if (relay.old) {
      const s = unit/grid;
      for (const [pt, color, letter, sign] of [[relay.old,"#ffa975","旧",-1],[relay.new,"#62f9c8","新",1]]) {
        const x = pt[0]*s, y = side-pt[1]*s;
        const lx = x+(x>side/2?-53:53);
        const dir = relay.old[1] >= relay.new[1] ? 1 : -1;
        const ly = Math.min(side-18,Math.max(18,y+dir*sign*30));
        ctx.strokeStyle = color;
        ctx.lineWidth = 3;
        ctx.beginPath();
        ctx.moveTo(x,y);
        ctx.lineTo(lx,ly);
        ctx.stroke();
        ctx.fillStyle = color;
        ctx.fillRect(x-3,y-3,6,6);
        ctx.strokeStyle = "#08101c";
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.arc(lx,ly,16,0,2*Math.PI);
        ctx.fill();
        ctx.stroke();
        ctx.fillStyle = "#08101c";
        ctx.font = "bold 20px sans-serif";
        ctx.textAlign = "center";
        ctx.fillText(letter,lx,ly+7);
      }
    }
    for (const uid of relay.old ? [relay.uid] : [relay.from_uav_id, relay.to_uav_id]) {
      const [x, y] = run.tracks[uid][relay.t_s / dt];
      const px = x * unit / grid, py = side - y * unit / grid;
      ctx.fillStyle = "#08101c";
      ctx.strokeStyle = colors[uid];
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.arc(px,py,15,0,2*Math.PI);
      ctx.fill();
      ctx.stroke();
      ctx.font = "bold 19px sans-serif";
      ctx.textAlign = "center";
      ctx.fillStyle = "#fff";
      ctx.fillText(uid,px,py+7);
    }
    ctx.restore();
  }

  function paint() {
    $("opening").setAttribute("aria-pressed", opening);
    $("opening").textContent = opening ? "返回航迹" : "看开局分工";
    slider.disabled = layer.disabled = $("tailOnly").disabled = opening;
    if (opening) {
      pilot.disabled = false;
      $("studyClock").textContent = "0:00";
      $("relayHint").textContent = "同色同机号，灰色尚未分配。选择一架飞机，查看两版给它的区域和预计耗时。";
      $("studyHint").textContent = "两版均用 v1.6 的分区公式估算格内工作量，未计进场、转弯和后续接力。实际耗时以执行结果为准。";
      for (const b of $("relays").querySelectorAll("button")) b.setAttribute("aria-pressed", false);
      keys.forEach((v,i)=>drawOpening(cards[i],v));
      return;
    }
    const paths = layer.value === "path", again = layer.value === "reentered";
    const label = again ? "同机重访" : "跨机重叠";
    const relay = seed !== 2004 && !tail && paths && pilot.value === "all" &&
      (jump?.t_s === +slider.value ? jump : jumps.find(r => r.t_s === +slider.value));
    $("relayHint").textContent = relay?.old
      ? `${clock(relay.t_s)} · ${relay.uid} 号机负责的区域已覆盖 ${percent(100*relay.progress)}，黄色为剩下的 ${relay.cells.length} 格。橙色为原出口，绿色为新出口。局部评分预计改善 ${fmt(relay.gain)} 秒，${relay.hit === null ? "此后未再领任务" : relay.hit ? "下一次领到了预测区域" : "下一次未领到预测区域"}。全队实际用时见上方。`
      : relay
      ? `${clock(relay.t_s)} · ${relay.paused ? "停机交接" : "主动分担"}　${relay.from_uav_id} 号机将黄色的 ${relay.cells.length} 格交给 ${relay.to_uav_id} 号机。拖动时间轴看后续航迹。`
      : "";
    if (seed === 2004 && !tail) {
      const missing = keys.map(v => runs[v].first.filter(t => t < 0 || t > +slider.value).length);
      $("relayHint").textContent = `${clock(+slider.value)}　待搜格数　${first} 还剩 ${missing[0]} 格　·　${latest} 还剩 ${missing[1]} 格`;
    }
    pilot.disabled = !paths;
    $("studyClock").textContent = (tail ? "+" : "") + clock(+slider.value);
    $("studyHint").textContent = (paths
      ? "每种线色代表一架飞机，圆点表示尚未返航的飞机，含停机核实。选单机只过滤航迹，底图和统计始终按全队计算。"
      : `${again ? "粉" : "橙"}色表示${label}格，每格只记第一次发生的时刻。`) +
      (tail ? "各版从自己的 95% 时刻开始，青绿色是此后补上的格子，重叠和重访也只数此后首次发生的格子。"
        : (seed === 2004 && paths ? "亮橙色" : "灰色") + "是未搜格，蓝色是已搜格。重叠或重访占比的分母为当时已覆盖格数。") +
      "各版搜完即定格。";
    for (const b of $("relays").querySelectorAll("button")) {
      b.setAttribute("aria-pressed", b.hasAttribute("data-time")
        ? !tail && +b.dataset.time === +slider.value : jumps[+b.dataset.index] === relay);
    }
    keys.forEach((v, i) => {
      const run = runs[v], start = tail ? run.t95 : 0;
      const stop = Math.min(run.full, start + +slider.value);
      const hits = again ? run.reentered : run.shared;
      let count = 0, marked = 0, fresh = 0;
      for (let k = 0; k < valid.length; k++) {
        const t = run.first[k], covered = t >= 0 && t <= stop;
        const highlight = hits[k] > start && hits[k] <= stop;
        count += covered;
        marked += highlight;
        fresh += covered && t > start;
        const rgb = !paths && highlight ? (again ? revisit : overlap)
          : !covered ? (seed === 2004 && paths && !tail ? remaining : unseen) : tail && t > start ? added : seen;
        cells.data.set(rgb, offsets[k]);
        cells.data[offsets[k] + 3] = 255;
      }
      map.putImageData(cells, 0, 0);
      const card = cards[i], canvas = card.querySelector("canvas"), ctx = canvas.getContext("2d");
      ctx.imageSmoothingEnabled = false;
      ctx.clearRect(0, 0, side, side);
      ctx.drawImage(base, 0, 0, side, side);
      if (paths) run.tracks.forEach((track, uid) => {
        ctx.globalAlpha = relay && v === latest && ![relay.uid,relay.from_uav_id,relay.to_uav_id].includes(uid) ? .24 : 1;
        drawPath(ctx, track, uid, start, stop);
      });
      ctx.globalAlpha = 1;
      if (relay && v === latest) markRelay(ctx, run, relay);
      card.querySelector("b").textContent = (stop === run.full ? "搜完 " : "") + clock(stop);
      const text = tail
        ? `收尾 ${clock(stop - start)}　补 ${fresh} 格　新增${label} ${marked} 格`
        : `覆盖 ${percent(100 * count / valid.length)}　${label} ${marked} 格（${count ? percent(100 * marked / count) : "—"}）`;
      card.querySelector(".caseInfo").textContent = text;
      canvas.setAttribute("aria-label", `${v} ${clock(stop)} ${text}`);
    });
  }

  function setRange(at) {
    slider.max = Math.max(...Object.values(runs).map(r => r.full - (tail ? r.t95 : 0)));
    slider.value = at ?? slider.max;
    $("tailOnly").setAttribute("aria-pressed", tail);
    paint();
  }
  $("tailOnly").onclick = () => { tail = !tail; setRange(); };
  $("opening").onclick = () => { opening = !opening; paint(); };
  slider.oninput = layer.onchange = pilot.onchange = paint;
  $("scenario").onchange = loadCase;
  $("demo").onclick = () => {
    $("compare").value = "78";
    $("seed").value = 2004;
    $("fleet").value = 9;
    $("pause").value = 0;
    $("smoke").value = 1;
    $("minutes").value = 70;
    chooseMetric("tail");
    render();
    $("scenario").value = "cross";
    loadCase();
    $("study").scrollIntoView();
  };
  $("relays").onclick = e => {
    if (e.target.hasAttribute("data-time")) {
      tail = false;
      setRange(+e.target.dataset.time);
      return;
    }
    if (!e.target.hasAttribute("data-index")) return;
    opening = false;
    jump = jumps[+e.target.dataset.index];
    layer.value = "path";
    pilot.value = "all";
    if (tail) { tail = false; setRange(); }
    slider.value = jump.t_s;
    paint();
  };
  // 课件里的链接同时恢复上方筛选与独立的固定回放。未知场景沿用默认页。
  const preset = new URLSearchParams(location.search).get("demo");
  const presets = new Map([
    ["baseline", ["01"]], ["summary", ["012"]], ["learn", ["89abcde"]],
    ["final", ["8e"]], ["start", ["012","early",600]],
    ["tail", ["12","tail13",486,true]], ["sweep", ["23","sweep"]],
    ["relay", ["34","legacy",1616]], ["partition", ["45","pause",0]]
  ]);
  if (presets.has(preset)) {
    const [group, scene, seconds, lastFive] = presets.get(preset);
    $("compare").value = group;
    if (scene) $("scenario").value = scene;
    // 扫掠演示保留上方 16 张加烟停机图的均值，下面独立回放静态 U 形图。
    if (scene && scene !== "sweep") {
      $("seed").value = 2003;
      $("smoke").value = ["early","tail13"].includes(scene) ? 0 : 1;
      $("pause").value = ["legacy","pause"].includes(scene) ? 1 : 0;
    }
    render();
    if (preset === "baseline") $("matches").open = true;
    loadCase();
    if (scene) {
      tail = !!lastFive;
      opening = scene === "pause";
      setRange(seconds);
    }
  } else {
    loadCase();
  }
})();

(() => {
  const all = JSON.parse($("v6ablation").textContent);
  const changes = [["off","全关 · v1.5"], ["480m","固定 480 米"], ["without_adaptive","关闭自适应分区"],
    ["without_late_exit","关闭延迟出口"], ["without_estimate_pauses","关闭停机成本估计"],
    ["without_separate_priority","恢复原优先级"]];
  function show() {
    const mode = $("pause6").value;
    const cases = all.filter(r=>mode==="all" || r.pause===(mode==="on"));
    $("v6effects").innerHTML = changes.map(([key,title])=>{
      const group = cases.filter(r=>Number.isFinite(r[key]) && Number.isFinite(r["v1.6.0"]));
      if (!group.length) return "";
      const avg = k=>group.reduce((sum,r)=>sum+r[k],0)/group.length;
      const a = avg("v1.6.0"), b = avg(key), d = b-a;
      return `<tr><th scope="row">${title}</th><td>${clock(a)}</td><td>${clock(b)}</td>
        <td class="${d>0?"b":"c"}">${d>0?"+":""}${fmt(d,2)} 秒</td>
        <td>${group.filter(r=>r[key]>r["v1.6.0"]).length} / ${group.length}</td></tr>`;
    }).join("");
  }
  $("pause6").onchange = show;
  show();
})();

(() => {
  const cases = JSON.parse($("v5ablation").textContent);
  const changes = [["share_work","主动分担"],["pause_decision","停机交接决策"],["next_area","出口前瞻"]];
  $("v5effects").innerHTML = changes.map(([feature, label]) => {
    const key = "without_" + feature, full = "v1.5.0";
    const both = cases.filter(c => Number.isFinite(c[key]) && Number.isFinite(c[full]));
    if (!both.length) return `<tr><th>${label}</th><td colspan="4">无共同完成配对</td></tr>`;
    const mean = k => both.reduce((a,c) => a + c[k], 0) / both.length;
    const delta = mean(key) - mean(full);
    const wins = both.filter(c => c[key] > c[full]).length;
    return `<tr><th scope="row">${label}</th><td>${clock(mean(full))}</td><td>${clock(mean(key))}</td>
      <td class="${delta > 0 ? "c" : "b"}">${delta > 0 ? "+" : ""}${fmt(delta,2)} 秒</td><td>${wins} / ${both.length}</td></tr>`;
  }).join("");
})();

(() => {
  const cases = JSON.parse($("holdout").textContent);
  const changes = [
    ["fixed_direction", "固定扫掠方向"],
    ["without_forecast", "取消 45 秒空闲预判"],
    ["without_exit", "忽略出口到下一站的距离"],
    ["without_repeat", "取消进场重复惩罚"],
    ["sweep_holes", "两格以上的漏格也按条带扫"],
  ];
  const average = values => values.reduce((a,b) => a+b, 0) / values.length;
  function show(group) {
    const rows = cases.filter(p => group === "all" || p.pause === (group === "on")).map(p => p.times);
    const full = "v1.3.0", baseline = rows.map(t => t[full]).filter(Number.isFinite);
    for (const b of $("pauseChoice").children) b.setAttribute("aria-pressed", b.dataset.group === group);
    $("baseline").textContent = `完整版搜完 ${baseline.length} / ${rows.length} 组，平均用时 ${baseline.length ? clock(average(baseline)) : "—"}。`;
    $("effects").innerHTML = changes.map(([key, title]) => {
      const both = rows.filter(t => Number.isFinite(t[full]) && Number.isFinite(t[key]));
      if (!both.length) return `<tr><th scope="row">${title}</th><td>—</td><td>—</td><td>—</td></tr>`;
      const delta = average(both.map(t => t[key] - t[full]));
      const wins = both.filter(t => t[full] < t[key]).length;
      return `<tr><th scope="row">${title}</th><td>${clock(average(both.map(t=>t[key])))}</td>
        <td class="${delta > 0 ? "c" : "b"}">${delta > 0 ? "+" : ""}${fmt(delta,2)} 秒</td>
        <td>${wins} / ${both.length}</td></tr>`;
    }).join("");
  }
  $("pauseChoice").onclick = e => {
    if (e.target.dataset.group) show(e.target.dataset.group);
  };
  show("all");
})();
