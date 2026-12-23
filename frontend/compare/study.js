// 固定案例单独计时。画面只读取仿真逐步记录的观测结果，不根据线条猜测覆盖。
(() => {
  const {n, grid, dt, valid, runs} = JSON.parse($("caseData").textContent);
  const keys = dataset.meta.versions;
  const colors = ["#83ccff", "#ffa283", "#d4afff", "#71e4a9", "#ff86be",
    "#ffdb70", "#adaaff", "#51e4e1", "#e2f699"];
  const slider = $("studyTime"), layer = $("layer"), pilot = $("pilot");
  const side = n * 5;
  const base = document.createElement("canvas");
  base.width = base.height = n;
  const map = base.getContext("2d"), cells = map.createImageData(n, n);
  const offsets = valid.map(k => 4 * ((n - 1 - Math.floor(k / n)) * n + k % n));
  const unseen = [81, 88, 109], seen = [30, 67, 85], added = [38, 133, 131];
  const overlap = [255, 164, 87], revisit = [230, 134, 214];
  let tail = false;
  runs[keys[0]].tracks.forEach((_, i) => pilot.add(new Option(`${i} 号机`, i)));
  $("tracks").innerHTML = keys.map((v, i) => `
    <div class="caseRun">
      <div class="caseHead"><strong class="${"abc"[i]}">${v}　${names[i]}</strong><b></b></div>
      <canvas width="${side}" height="${side}" role="img"></canvas>
      <div class="caseInfo"></div>
    </div>`).join("");
  const cards = [...$("tracks").children];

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

  function paint() {
    const paths = layer.value === "path", again = layer.value === "reentered";
    const label = again ? "同机重访" : "跨机重叠";
    pilot.disabled = !paths;
    $("studyClock").textContent = (tail ? "+" : "") + clock(+slider.value);
    $("studyHint").textContent = (paths
      ? "每种线色代表一架飞机，圆点标出仍在搜索的飞机。选单机只过滤航迹，底图和统计始终按全队计算。"
      : `${again ? "粉" : "橙"}色表示${label}格，每格只记第一次发生的时刻。`) +
      (tail ? "各版从自己的 95% 时刻开始，青绿色是此后补上的格子，重叠和重访也只数此后首次发生的格子。"
        : "灰色是未搜格，蓝色是已搜格。重叠或重访占比的分母为当时已覆盖格数。") +
      "各版搜完即定格。";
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
          : !covered ? unseen : tail && t > start ? added : seen;
        cells.data.set(rgb, offsets[k]);
        cells.data[offsets[k] + 3] = 255;
      }
      map.putImageData(cells, 0, 0);
      const card = cards[i], canvas = card.querySelector("canvas"), ctx = canvas.getContext("2d");
      ctx.imageSmoothingEnabled = false;
      ctx.clearRect(0, 0, side, side);
      ctx.drawImage(base, 0, 0, side, side);
      if (paths) run.tracks.forEach((track, uid) => drawPath(ctx, track, uid, start, stop));
      card.querySelector("b").textContent = (stop === run.full ? "搜完 " : "") + clock(stop);
      const text = tail
        ? `收尾 ${clock(stop - start)}　补 ${fresh} 格　新增${label} ${marked} 格`
        : `覆盖 ${percent(100 * count / valid.length)}　${label} ${marked} 格（${count ? percent(100 * marked / count) : "—"}）`;
      card.querySelector(".caseInfo").textContent = text;
      canvas.setAttribute("aria-label", `${v} ${clock(stop)} ${text}`);
    });
  }

  function setRange() {
    slider.max = Math.max(...Object.values(runs).map(r => r.full - (tail ? r.t95 : 0)));
    slider.value = slider.max;
    $("tailOnly").setAttribute("aria-pressed", tail);
    paint();
  }
  $("tailOnly").onclick = () => { tail = !tail; setRange(); };
  slider.oninput = layer.onchange = pilot.onchange = paint;
  setRange();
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
