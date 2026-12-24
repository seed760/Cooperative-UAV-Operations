"use strict";
const $ = id => document.getElementById(id);
const dataset = JSON.parse($("dataset").textContent);
const {select, point} = comparison(dataset);
let versions, classes, stats, curve;
const names = ["逐机分配", "全队匹配", "联合选路", "自适应扫掠", "动态接力", "按工作量分区", "v1.5 固定分区", "联合改派", "协同收尾",
  "学习接力", "兼顾返航", "全局分区", "学习选开局", "预测相对收益", "工时调区"];
const versionColors = "abcdefghijklmno";
const defaultChoice = $("compare").value;
const versionName = v => names[dataset.meta.versions.indexOf(v)];
function fallbackNote() {
  const notes = [];
  if (versions.some(v => ["v2.0.0","v2.1.0"].includes(v))) notes.push("v2.0、v2.1 沿用 v1.9 的接力规则");
  if (versions.some(v => ["v2.3.0","v2.4.0","v2.5.0"].includes(v))) notes.push("v2.3 至 v2.5 沿用 v2.2");
  return notes.length ? "6 和 12 架时，" + notes.join("，") + "。" : "";
}
function chooseVersions() {
  const ids = [...$("compare").value].map(c => parseInt(c,36));
  versions = ids.map(i => dataset.meta.versions[i]);
  classes = ids.map(i => versionColors[i]);
  ({stats, curve} = comparison(dataset, versions));
  $("legend").innerHTML = ids.map((i,k) =>
    `<span class="${classes[k]}">${versions[k]} <em>${names[i]}</em></span>`).join("");
  document.documentElement.style.setProperty("--count", versions.length);
  document.body.classList.toggle("four", versions.length >= 4);
  document.body.classList.toggle("five", versions.length >= 5);
  document.body.classList.toggle("many", versions.length >= 6);
  document.body.classList.toggle("history", versions.length > 8);
  for (const button of $("timingChoices").children)
    button.setAttribute("aria-pressed", button.dataset.versions === $("compare").value);
}

function renderOverview(group, s, minute) {
  const a = versions[0], b = versions.at(-1);
  const pairs = group.filter(p => versions.every(v => {
    const t = p.runs[v].tFull;
    return t !== null && t <= minute * 60;
  }));
  $("summaryLabel").textContent = `${group[0].fleet} 架 · ${minute} 分钟 · 所选版本共同搜完 ${s.both} / ${s.n} 组`;
  if (!s.both) {
    $("summaryResult").textContent = "暂无共同完成的地图";
    $("summaryDetail").textContent = "";
    return;
  }
  const diffs = pairs.map(p => p.runs[a].tFull - p.runs[b].tFull);
  const wins = diffs.filter(d => d > 0).length, losses = diffs.filter(d => d < 0).length;
  const saving = diffs.reduce((sum, d) => sum + d, 0) / pairs.length;
  $("summaryResult").textContent = `${b} 比 ${a} ` + (saving === 0 ? "平均用时相同" :
    `平均${saving > 0 ? "快" : "慢"} ${fmt(Math.abs(saving),1)} 秒`);
  $("summaryDetail").textContent = `${wins} 胜　${pairs.length - wins - losses} 平　${losses} 负`;
}
const shapes = ["矩形", "L 形", "T 形", "U 形", "十字", "哑铃", "楔形", "星形",
  "靴形", "海岸", "峡谷", "双叶", "C 形", "箭头", "不规则", "矩形 II"];
const fmt = (n, d = 1) => Number(n.toFixed(d)).toString();
const percent = n => n < 100 && n > 99.99 ? ">99.99%" : `${fmt(n, 2)}%`;
function clock(seconds) {
  if (seconds === null) return "—";
  const total = Math.round(seconds);
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")}`;
}
const ratio = (x, n) => `${x}<small> / ${n}</small>`;
let metric = "tail", series, cursor = 0, coords;
for (const pair of dataset.pairs.filter(p => p.fleet === 9 && p.pause && p.smoke)) {
  $("seed").add(new Option(`${pair.seed} · ${shapes[pair.shape]}`, pair.seed));
}

function filters() {
  return {fleet: +$("fleet").value, seed: +$("seed").value,
    smoke: $("smoke").value === "1", pause: $("pause").value === "1"};
}

function renderCards(s) {
  const fields = [
    ["按时搜完", v => ratio(v.full, s.n)],
    ["搜完并返航", v => ratio(v.home, s.n)],
    ["前 10 分钟重点区覆盖", v => percent(v.high10)],
    ["跨机重叠占比", v => percent(v.overlap)],
  ];
  $("kpis").innerHTML = fields.map(([label, f]) =>
    `<article class="panel"><h3>${label}</h3><div>${s.versions.map((v, i) =>
      `<strong class="${classes[i]}"><small>${v.version}</small>${f(v)}</strong>`).join("")}</div></article>`).join("");
}

function plot(group, f, budget) {
  const tail = metric === "tail";
  const floor = tail ? 95 : 0;
  series = curve(group, tail ? "raw" : metric);
  const W = Math.max(236, $("plot").clientWidth), H = 252;
  const left = 43, right = W - 17, top = 17, bottom = H - 31;
  // 按可见的实际分钟采样缩放收尾，未达标的曲线仍展示到时限。
  const first95 = series.map(line => line.findIndex(v => v >= 95));
  const last100 = series.map(line => line.findIndex(v => v >= 100));
  const start = tail && first95.some(t => t >= 0) ?
    Math.max(0, Math.min(...first95.filter(t => t >= 0)) - 2) : 0;
  const end = tail && last100.every(t => t >= 0) ? Math.min(70, Math.max(...last100) + 2) : 70;
  const x = t => left + (right - left) * (t - start) / (end - start);
  const y = p => top + (bottom - top) * (100 - p) / (100 - floor);
  coords = {W, left, right, x, y, floor, start, end};
  const svg = [`<svg viewBox="0 0 ${W} ${H}" aria-hidden="true">
    <defs><clipPath id="bounds"><rect x="${left}" y="${top - 2}" width="${right-left}" height="${bottom-top+2}"/></clipPath></defs>`];
  for (let i = 0; i <= 5; i++) {
    const pct = floor + (100 - floor) * i / 5;
    svg.push(`<path d="M${left} ${y(pct)}H${right}" class="gridline"/>
      <text x="${left-8}" y="${y(pct)+4}" text-anchor="end">${pct}%</text>`);
  }
  const tick = tail ? Math.max(1,Math.ceil((end-start)/(W < 440 ? 5 : 9))) : 10;
  for (let t = start; t <= end; t += tick) {
    svg.push(`<text x="${x(t)}" y="${H-9}" text-anchor="middle">${t}</text>`);
  }
  if (f.smoke && start <= 10 && end >= 10) svg.push(`<path d="M${x(10)} ${top}V${bottom}" class="smoke"/>
    <text class="amber" x="${x(10)+5}" y="${top+14}">烟雾加重</text>`);
  const cutoff = Math.max(start,budget);
  if (cutoff < end) svg.push(`<rect x="${x(cutoff)}" y="${top}" width="${right-x(cutoff)}" height="${bottom-top}" fill="#07101a" opacity=".58"/>
    <path d="M${x(cutoff)} ${top}V${bottom}" class="cutoff"/>`);
  for (const [i, values] of series.entries()) {
    const path = values.map((p, m) => `${m ? "L" : "M"}${x(m).toFixed(2)} ${y(p).toFixed(2)}`).join("");
    svg.push(`<path clip-path="url(#bounds)" class="line ${classes[i]}" d="${path}"/>
      <circle r="4" class="${classes[i]}" id="dot${i}"/>`);
  }
  svg.push(`<path id="pointer" d="M0 ${top}V${bottom}" stroke="#cdd7ea" stroke-opacity=".48"/></svg>`);
  $("plot").innerHTML = svg.join("");
  const hints = {tail:`95% 至 100% 覆盖 · 第 ${start}–${end} 分钟`, high:"先验最高的 5% 有效格", raw:"全图有效格覆盖率",
    overlap:"跨机重叠格 ÷ 已覆盖格", revisit:"同一架机离开视场后再次观察的格 ÷ 已覆盖格",
    zero:"未扫到新格的搜索航程 ÷ 全部搜索航程"};
  $("curveHint").textContent = `${hints[metric]} · 每分钟累计值，按图平均${budget < start ? " · 图中时间均超预算" : budget < end ? " · 阴影为预算外" : ""}`;
  readCurve(budget);
}

function readCurve(m) {
  cursor = Math.max(coords.start, Math.min(coords.end, Math.round(m)));
  const {x, y, floor} = coords;
  $("pointer").setAttribute("transform", `translate(${x(cursor)} 0)`);
  $("readout").innerHTML = `<span>第 ${cursor} 分钟</span>` + series.map((line, i) => {
    const value = line[cursor], dot = $("dot" + i);
    dot.setAttribute("cx", x(cursor));
    dot.setAttribute("cy", y(value));
    dot.style.visibility = value >= floor ? "visible" : "hidden";
    return `<span class="${classes[i]}">${versions[i]}　${percent(value)}</span>`;
  }).join("");
}

function renderFleets(f, minute) {
  const target = $("target").value;
  $("fleetHint").textContent = `同一批地图 · ${minute} 分钟内 · ${f.pause ? "停机核实" : "不停机"}` +
    (fallbackNote() ? "。" + fallbackNote() : "");
  $("fleets").innerHTML = [6, 9, 12].map(k => {
    const s = stats(select({...f, fleet: k}), minute);
    return `<button class="fleet" data-fleet="${k}" aria-pressed="${k === f.fleet}">
      <b>${k} 架</b><span>${s.versions.map((v, i) =>
        `<span class="bar ${classes[i]}" aria-label="${v.version} ${v[target]} 局">
          <em>${v.version}</em>
          <span><i style="width:${100*v[target]/s.n}%"></i></span>${v[target]} / ${s.n}</span>`).join("")}</span></button>`;
  }).join("");
}

function renderTimes(s, minute, f) {
  const scope = ["seed","fleet","pause","smoke"].map(id => $(id).selectedOptions[0].textContent);
  $("timingContext").textContent = [...scope, minute + " 分钟"].join(" · ") +
    "　仅对所选版本在预算内都搜完的地图取平均，用时不含返航。";
  $("fallback").hidden = !fallbackNote() || f.fleet === 9;
  $("fallback").textContent = fallbackNote() + "切换到 9 架可查看学习决策。";
  $("both").textContent = `共同完成 ${s.both} / ${s.n}`;
  $("batches").textContent = s.versions.filter(v=>v.batches.total).map(({version,batches:b}) =>
    `${version} 收尾时 ${b.oneToOne} / ${b.total} 次有效匹配只有一架空闲机和一个候选区。`).join(" ");
  $("matches").hidden = !$("batches").textContent;
  if (!s.both) {
    $("stages").innerHTML = `<p>当前预算内没有所选版本都搜完的地图。</p>`;
    $("finding").textContent = "可查看未覆盖格数，或调整时间预算。";
    return;
  }
  const scale = Math.ceil(Math.max(...s.versions.map(v => v.tFull))/60)*60;
  $("stages").innerHTML = `<div class="stageKey"><span>前 95%</span><span>最后 5%</span><span>分:秒　·　0 至 ${scale/60} 分钟</span></div>
    <div class="stageColumns"><span>版本与改动</span><span></span><span>前 95%</span><span>最后 5%</span><span>总用时</span></div>` +
    s.versions.map((v, i) =>
      `<div class="stage ${classes[i]}"><b>${v.version}<em>${versionName(v.version)}</em></b><div>
       <div style="width:${100*v.t95/scale}%"></div><div style="width:${100*v.tail/scale}%"></div>
       </div><span><small>前 95% </small>${clock(v.t95)}</span>
       <span><small>最后 5% </small>${clock(v.tail)}</span><b>${clock(v.tFull)}</b></div>`).join("");
  const a = s.versions[0], b = s.versions.at(-1);
  const compare = d => Math.abs(d) < .05 ? "相近" : `${d > 0 ? "多" : "少"}用 ${fmt(Math.abs(d))} 秒`;
  $("finding").textContent = `${b.version} 相比 ${a.version}，平均搜完${compare(b.tFull - a.tFull)}。前 95% ${compare(b.t95 - a.t95)}，最后 5% ${compare(b.tail - a.tail)}。`;
}

function renderFactors(f, minute) {
  const key = $("factor").value;
  const timing = key === "high10" ? "第 10 分钟，烟雾刚要加重" : `${minute} 分钟`;
  $("factorLabel").textContent = `${f.fleet} 架 · ${timing} · 点选一行切换条件`;
  $("conditions").innerHTML = `<div class="condition"><span>条件</span>${versions.map((v,i)=>`<span class="${classes[i]}">${v}</span>`).join("")}</div>` +
    [[0,0],[1,0],[0,1],[1,1]].map(([pause, smoke]) => {
      const s = stats(select({...f, pause: !!pause, smoke: !!smoke}), minute);
      return `<button class="condition" data-pause="${pause}" data-smoke="${smoke}"
        aria-pressed="${f.pause === !!pause && f.smoke === !!smoke}">
        <span>${pause ? "停机" : "不停机"} · ${smoke ? "加重" : "静态"}</span>` +
        s.versions.map((v, i) => `<b class="${classes[i]}">${key === "full" ? ratio(v.full,s.n) : percent(v[key])}</b>`).join("") + "</button>";
    }).join("");
}

function renderMaps(f, minute) {
  const maps = select({...f,seed:0});
  const at = v => `${v.tFull / (minute * 60) * 100}%`;
  $("mapHint").textContent = `${f.fleet} 架 · ${minute} 分钟`;
  $("mapList").innerHTML = `<div class="mapRow"><span>种子 / 形状</span><span class="timeScale">0 — ${minute} 分钟</span>
    ${versions.map((v,i)=>`<b class="${classes[i]}">${v}</b>`).join("")}</div>` + maps.map(p => {
    const points = versions.map(v => point(p,v,minute));
    const dots = points.map((v,i) => v.full ? `<i class="${classes[i]}" style="left:${at(v)}"></i>` : "").join("");
    const labels = points.map((v,i) => `<b class="${classes[i]}">${v.full ? clock(v.tFull) : `漏 ${v.missing} 格`}</b>`).join("");
    return `<button class="mapRow" data-seed="${p.seed}" aria-pressed="${p.seed === f.seed}">
      <span>${p.seed} · ${shapes[p.shape]}</span><span class="timeScale track">${dots}</span>${labels}</button>`;
  }).join("");
}

function renderTable(s) {
  const integer = n => fmt(n, 2);
  const fields = [
    ["全图覆盖率", "raw", percent], ["未覆盖格数", "missing", integer],
    ["实际派机数", "sent", integer], ["机队总航程（km）", "km", integer],
    ["搜索航程（km）", "searchKm", integer], ["零新增航程（km）", "zeroKm", integer],
    ["零新增航程占比", "zero", percent], ["跨机重叠格占比", "overlap", percent],
    ["同机重访格占比", "revisit", percent],
    ["核实停机次数", "pauses", integer], ["已核实点数（共 20 个）", "verified", integer],
    ["搜完全图（分:秒）", "tFull", clock, s.both],
    ["返航配对 · 搜完时刻（分:秒）", "tFullBeforeHome", clock, s.fleetHome],
    ["返航配对 · 全员返航时刻（分:秒）", "tHome", clock, s.fleetHome],
  ];
  $("headings").innerHTML = `<th>指标</th>${versions.map((v,i)=>`<th class="${classes[i]}">${v}</th>`).join("")}<th>配对数</th>`;
  $("metrics").innerHTML = fields.map(([label,key,format,n = s.n]) =>
    `<tr><th scope="row">${label}</th>${s.versions.map((v,i) =>
      `<td class="${classes[i]}">${format(v[key])}</td>`).join("")}<td>${n}</td></tr>`).join("");
  $("sample").textContent = `按地图求均值 · 时间只计共同达标的配对`;
}

function render() {
  chooseVersions();
  const f = filters(), minute = +$("minutes").value;
  const group = select(f), s = stats(group, minute);
  $("limit").textContent = `${minute} 分钟`;
  $("subtitle").textContent = `${s.n} 组同图配对 · ${f.seed ? `${fmt(group[0].valid * .0004, 2)} km²` : "每图 5–8 km²"} · 同起点、同目标、同烟雾计划`;
  renderOverview(group, s, minute);
  renderCards(s);
  plot(group, f, minute);
  renderFleets(f, minute);
  renderTimes(s, minute, f);
  renderFactors(f, minute);
  renderMaps(f, minute);
  renderTable(s);
}

function chooseMetric(key) {
  metric = key;
  for (const b of $("metric").querySelectorAll("button")) b.setAttribute("aria-pressed", b.dataset.key === key);
}
for (const id of ["fleet","seed","pause","smoke","target","factor","compare"]) $(id).onchange = render;
$("minutes").oninput = render;
$("metric").onclick = e => {
  if (!e.target.dataset.key) return;
  chooseMetric(e.target.dataset.key);
  render();
};
$("fleets").onclick = e => {
  const b = e.target.closest("button");
  if (!b) return;
  $("fleet").value = b.dataset.fleet;
  render();
};
$("conditions").onclick = e => {
  const b = e.target.closest("button");
  if (!b) return;
  $("pause").value = b.dataset.pause;
  $("smoke").value = b.dataset.smoke;
  render();
};
$("mapList").onclick = e => {
  const b = e.target.closest("button");
  if (!b) return;
  $("seed").value = b.dataset.seed;
  render();
  $("seed").focus({preventScroll:true});
  document.querySelector(".heading").scrollIntoView();
};
$("plot").onpointermove = $("plot").onpointerdown = e => {
  const rect = $("plot").getBoundingClientRect();
  readCurve(coords.start + ((e.clientX-rect.left)*coords.W/rect.width-coords.left)*
    (coords.end-coords.start)/(coords.right-coords.left));
};
$("plot").onpointerleave = () => readCurve(+$("minutes").value);
$("plot").onkeydown = e => {
  if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
    e.preventDefault();
    readCurve(cursor + (e.key === "ArrowRight" ? 1 : -1));
  }
};
function resetFilters() {
  for (const [id, value] of Object.entries({compare:defaultChoice,fleet:9,seed:0,pause:1,smoke:1,minutes:70,target:"home",factor:"full"})) $(id).value = value;
  chooseMetric("tail");
  render();
}
$("timingChoices").onclick = e => {
  if (!e.target.dataset.versions) return;
  $("compare").value = e.target.dataset.versions;
  render();
};
$("reset").onclick = () => {
  resetFilters();
  $("scenario").value = "cross";
  $("scenario").dispatchEvent(new Event("change"));
};
window.addEventListener("resize", render);
render();
