import { metrics, pairRows, compare } from "./metrics.js";

const $ = selector => document.querySelector(selector);
const selection = $("#seed");
const plot = $("#plot");
const keys = Object.keys(metrics);
const names = { region: "A2 区域认领", nearest: "最近优先" };
let pairs;
let metric = "auc_c";

function format(value, key, single) {
  if (!Number.isFinite(value)) return "—";
  if (key !== "auc_c" && (single || (key === "t_first" && Number.isInteger(value)))) return String(value);
  return value.toFixed(2);
}

function lead(delta, key, single) {
  if (delta === null) return "不可比";
  if (delta === 0) return "持平";
  const who = delta > 0 ? "A2" : "最近优先";
  const verb = { auc_c: "高", t_first: "早", confirmed: "多" }[key];
  return `${who} ${verb} ${format(Math.abs(delta), key, single)} ${metrics[key].unit}`;
}

function showMetrics(group, single) {
  const stats = keys.map(key => compare(group, key));
  const differences = stats.map((s, i) => lead(s.delta, keys[i], single));
  const context = single ? `种子 ${group[0].seed}` : `${group.length} 组同图配对均值`;
  const phrases = ["时间平均已确认人数", "首确认时间", "最终确认人数"].map((label, i) => {
    const { delta } = stats[i];
    if (delta === null || delta === 0) return `${label}${differences[i]}`;
    const who = delta > 0 ? "A2" : "最近优先";
    const amount = format(Math.abs(delta), keys[i], single);
    return [`${who} 的时间平均已确认人数高 ${amount} 人`, `${who} 早 ${amount} 秒确认首人`,
      `${who} 最终多确认 ${amount} 人`][i];
  });
  $("#summary").textContent = `${context}：${phrases[1]}，${phrases[2]}；${phrases[0]}。`;
  $("#scope").textContent = single ? `种子 ${group[0].seed}` : `${group.length} 组均值`;
  $("#values").innerHTML = Object.entries(names).map(([policy, name]) => {
    const cells = keys.map((key, i) => {
      const value = single ? group[0][policy][key] : stats[i][policy];
      return `<td>${format(value, key, single)}</td>`;
    });
    return `<tr><th scope="row" class="key ${policy}">${name}</th>${cells.join("")}</tr>`;
  }).join("") + `<tr><th scope="row">差值</th>${stats.map(({ delta }, i) =>
    `<td class="${delta > 0 ? "region" : delta < 0 ? "nearest" : ""}">${differences[i]}</td>`).join("")}</tr>`;
  $("#missing").hidden = stats.every(s => s.count === group.length);
  $("#missing").textContent = "有效配对：" + stats.map((s, i) => `${metrics[keys[i]].label} ${s.count}/${group.length}`).join("，");
}

function rule(top, label) {
  return `<div class="rule ${label === 0 ? "zero" : ""}" style="top:${top}%"><span>${label}</span></div>`;
}

function showBars() {
  const { direction, unit, label } = metrics[metric];
  const { deltas, count } = compare(pairs, metric);
  const a = deltas.filter(v => v > 0).length;
  const b = deltas.filter(v => v < 0).length;
  const missing = pairs.length - count;
  $("#chart-title").textContent = `各地图的配对差值（${unit}）`;
  $("#legend").innerHTML = `<span class="key region">A2 占优 ${a} 组</span>
    <span class="key nearest">最近优先占优 ${b} 组</span><span class="ties">持平 ${count - a - b} 组</span>
    ${missing ? `<span>缺失 ${missing} 组</span>` : ""}`;
  $("#caption").textContent = `横轴为地图种子，点击柱形查看单局。${label}差值 = ${direction > 0 ? "A2 − 最近优先" : "最近优先 − A2"}，正值表示 A2 占优。`;
  for (const button of $("#tabs").children) {
    button.setAttribute("aria-pressed", button.dataset.key === metric);
  }
  const peak = Math.max(1, ...deltas.filter(Number.isFinite).map(Math.abs));
  const step = metric === "t_first" ? 50 : 1;
  const limit = Math.ceil(peak / step) * step;
  let grid = "";
  for (let v = limit; v >= -limit; v -= step) {
    grid += rule(50 - v / limit * 50, v > 0 ? `+${v}` : v);
  }
  const bars = pairs.map(({ seed, region, nearest }, i) => {
    const d = deltas[i];
    const height = d === null ? 0 : Math.abs(d) / limit * 50;
    const top = d > 0 ? 50 - height : 50;
    const color = d > 0 ? "region" : d < 0 ? "nearest" : "ties";
    const mark = d === null ? "—" : `<span class="mark ${color}" style="top:${top}%;height:max(2px,${height}%)"></span>`;
    const info = [`种子 ${seed} · ${label}`, `A2：${format(region[metric], metric, true)}`,
      `最近优先：${format(nearest[metric], metric, true)}`, lead(d, metric, true)];
    return `<button class="bar" data-seed="${seed}" aria-label="${info.join("，")}">
      ${mark}<span class="tip">${info.join("<br>")}</span><span class="xlabel">${seed}</span></button>`;
  });
  plot.innerHTML = `${grid}<div class="bars">${bars.join("")}</div>`;
}

function showSeries(pair) {
  $("#chart-title").textContent = "累计已确认人数（人）";
  $("#legend").innerHTML = '<span class="key region">A2 区域认领 · 实线</span><span class="key nearest">最近优先 · 虚线</span>';
  $("#caption").textContent = "横轴为经过时间（秒）。阶梯线按原始采样点绘制，止于各自最后一次记录。首确认时间以表中事件时间为准。";
  const runs = [pair.region, pair.nearest];
  if (runs.some(r => !r.series_t?.length || r.series_t.length !== r.series_conf?.length ||
      !r.series_t.every(Number.isFinite) || !r.series_conf.every(Number.isFinite))) {
    plot.textContent = "采样记录不完整，无法对比曲线。";
    return;
  }
  const xmax = Math.max(...runs.map(r => r.series_t.at(-1)), 1);
  const ymax = Math.max(...runs.map(r => r.n_real), 1);
  let grid = "";
  for (let v = 0; v <= ymax; v += 2) grid += rule(100 - v / ymax * 100, v);
  for (let t = 0; t <= xmax; t += 300) {
    grid += `<span class="xlabel" style="left:${100 * t / xmax}%">${t}</span>`;
  }
  const paths = runs.map(({ policy, series_t, series_conf }) => {
    let d = `M${series_t[0]},${ymax - series_conf[0]}`;
    for (let i = 1; i < series_t.length; i++) {
      if (series_conf[i] !== series_conf[i - 1]) d += ` H${series_t[i]} V${ymax - series_conf[i]}`;
    }
    return `<path class="${policy}" d="${d} H${series_t.at(-1)}"/>`;
  });
  plot.innerHTML = `${grid}<svg role="img" aria-label="两种策略的累计已确认人数" viewBox="0 0 ${xmax} ${ymax}"
    preserveAspectRatio="none" overflow="visible">${paths.join("")}</svg>`;
}

function render() {
  const index = selection.selectedIndex;
  const single = index > 0;
  const pair = pairs[index - 1];
  $("#prev").disabled = index <= 1;
  $("#next").disabled = index === pairs.length;
  $("#back").hidden = !single;
  $("#tabs").hidden = single;
  showMetrics(single ? [pair] : pairs, single);
  if (single) showSeries(pair);
  else showBars();
}

async function load() {
  try {
    const archive = $("#archive");
    if (archive) {
      const file = new Blob([archive.textContent], {type:"application/json"});
      $("#data").href = URL.createObjectURL(file);
      $("#data").download = "runs.json";
      pairs = pairRows(JSON.parse(archive.textContent).rows);
    } else {
      const response = await fetch($("#data").href);
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      pairs = pairRows((await response.json()).rows);
    }
    if (!pairs.length) throw new Error("没有可配对的种子。");
    selection.add(new Option(`全部种子（${pairs.length} 组）`, ""));
    for (const { seed } of pairs) selection.add(new Option(`种子 ${seed}`, seed));
    selection.onchange = render;
    $("#prev").onclick = () => { selection.selectedIndex--; render(); };
    $("#next").onclick = () => { selection.selectedIndex++; render(); };
    $("#back").onclick = () => { selection.selectedIndex = 0; render(); selection.focus(); };
    for (const button of $("#tabs").children) {
      button.onclick = () => { metric = button.dataset.key; showBars(); };
    }
    plot.onclick = event => {
      const bar = event.target.closest(".bar");
      if (!bar) return;
      selection.value = bar.dataset.seed;
      render();
      $("#back").focus({ preventScroll: true });
      $("#summary").scrollIntoView({ block: "nearest" });
    };
    render();
    $(".controls").hidden = false;
    $("#results").hidden = false;
  } catch (error) {
    $("#summary").textContent = `实验数据加载失败（${error.message}）。请从仓库根目录启动静态服务，确认 runs.json 可访问后刷新。`;
  }
}

load();
