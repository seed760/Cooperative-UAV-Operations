// 每张地图等权。只有时间拆解限制在同一批双方均完成的地图。
function comparison(data) {
  const {meta, pairs} = data;
  const [a, b] = meta.versions;
  const mean = values => values.length ? values.reduce((x, y) => x + y, 0) / values.length : null;
  const reached = (time, budget) => time !== null && time <= budget;

  function point(pair, version, minute) {
    const run = pair.runs[version];
    const budget = minute * 60;
    const i = Math.floor(budget / meta.sampleSeconds);
    const [covered, priority, shared, km, pauses, sent, verified] =
      run.samples[Math.min(i, run.samples.length - 1)];
    const full = reached(run.tFull, budget);
    const returned = reached(run.tHome, budget);
    return {
      raw: 100 * covered / pair.valid, high: 100 * priority / pair.high,
      overlap: covered ? 100 * shared / covered : 0, missing: pair.valid - covered,
      full, home: full && returned, km, pauses, sent, verified,
      t95: reached(run.t95, budget) ? run.t95 : null,
      tFull: full ? run.tFull : null, tHome: returned && full ? run.tHome : null,
    };
  }

  function select({fleet, pause, smoke, seed}) {
    return pairs.filter(p => p.fleet === fleet && p.pause === pause &&
      p.smoke === smoke && (!seed || p.seed === seed));
  }

  function stats(group, minute) {
    if (!group.length) throw Error("没有与筛选条件匹配的实验");
    const rows = group.map(p => meta.versions.map(v => point(p, v, minute)));
    const both = rows.filter(([x, y]) => x.full && y.full);
    const fleetHome = rows.filter(([x, y]) => x.home && y.home);
    const tail = {total:0, oneToOne:0};
    rows.forEach(([x, y], i) => {
      if (!x.full || !y.full) return;
      const batches = group[i].runs[b].tailMatches;
      tail.total += batches.total;
      tail.oneToOne += batches.oneToOne;
    });
    const versions = meta.versions.map((version, i) => {
      const byVersion = rows.map(r => r[i]);
      const avg = key => mean(byVersion.map(r => r[key]));
      return {
        version,
        full: byVersion.filter(r => r.full).length, home: byVersion.filter(r => r.home).length,
        raw: avg("raw"), missing: avg("missing"), overlap: avg("overlap"), km: avg("km"),
        pauses: avg("pauses"), sent: avg("sent"), verified: avg("verified"),
        high10: mean(group.map(p => point(p, version, 10).high)),
        t95: mean(both.map(r => r[i].t95)),
        tFull: mean(both.map(r => r[i].tFull)),
        tail: mean(both.map(r => r[i].tFull - r[i].t95)),
        tFullBeforeHome: mean(fleetHome.map(r => r[i].tFull)),
        tHome: mean(fleetHome.map(r => r[i].tHome)),
      };
    });
    return {n: rows.length, both: both.length, fleetHome: fleetHome.length, versions, tail};
  }

  function curve(group, metric) {
    return [a, b].map(version => Array.from({length: meta.horizon / 60 + 1}, (_, m) =>
      mean(group.map(p => point(p, version, m)[metric]))));
  }
  return {point, select, stats, curve};
}

if (typeof module !== "undefined") module.exports = comparison;
