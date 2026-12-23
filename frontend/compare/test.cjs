// node frontend/compare/test.cjs
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const data = require("../../uav_swarm/experiments/exp07_paired/runs.json");
const study = require("../../uav_swarm/experiments/exp07_paired/u2003.json");
const holdout = require("../../uav_swarm/experiments/exp07_paired/holdout.json");
const comparison = require("./metrics.js");
const extension = require("../../uav_swarm/experiments/exp07_paired/runs_v14.json");
const replay = require("../../uav_swarm/experiments/exp07_paired/u2003_v14.json");
const original = [...data.meta.versions];
assert.deepEqual(original, ["v1.1.0", "v1.2.0", "v1.3.0"]);
assert.equal(extension.version, "v1.4.0");
assert.equal(extension.pairs.length, 192);
assert.equal(data.pairs.length, extension.pairs.length);
data.meta.versions.push(extension.version);
data.pairs.forEach(({runs, ...conditions}, i) => {
  const {result, ...actual} = extension.pairs[i];
  assert.deepEqual(actual, conditions);
  assert.equal(result.samples.at(-1)[0] === conditions.valid, result.tFull !== null);
  assert.equal(result.samples.length, Math.ceil(result.end / 60) + 1);
  if (!conditions.pause) assert.equal(result.samples.at(-1)[4], 0);
  runs[extension.version] = result;
});
assert.equal(replay.version, extension.version);
for (const k of ["digest", "n", "grid", "dt", "valid"]) assert.deepEqual(replay[k], study[k]);
study.runs[replay.version] = replay.run;
const {select, stats, point} = comparison(data, original);
const page = fs.readFileSync(path.join(__dirname, "../index.html"), "utf8");
const embedded = page.match(/<script type="application\/json" id="dataset">(.+?)<\/script>/s);
assert.deepEqual(JSON.parse(embedded[1]), data);
const embeddedCase = page.match(/<script type="application\/json" id="caseData">(.+?)<\/script>/s);
assert.deepEqual(JSON.parse(embeddedCase[1]), study);
const cases = JSON.parse(page.match(/<script type="application\/json" id="holdout">(.+?)<\/script>/s)[1]);
assert.deepEqual(cases, holdout.pairs.map(p => ({seed:p.seed, pause:p.pause,
  times:Object.fromEntries(Object.entries(p.runs).map(([k,r]) => [k, r.tFull]))})));
for (const name of ["app.js", "metrics.js", "study.js", "style.css"]) {
  const normalize = s => s.replaceAll("\r\n", "\n");
  assert.ok(normalize(page).includes(normalize(fs.readFileSync(path.join(__dirname, name), "utf8"))));
}
assert.deepEqual(data.meta.versions, ["v1.1.0", "v1.2.0", "v1.3.0", "v1.4.0"]);
assert.deepEqual(data.meta.columns, ["covered","priority","shared","km","pauses","sent","verified",
  "searchKm","zeroKm","reentered"]);
const selected = {fleet:9, pause:true, smoke:true};
const group = select(selected);
const s = stats(group, 70);
assert.deepEqual([s.n, s.both, s.fleetHome], [16,13,11]);
assert.deepEqual(s.versions.map(v => [v.full, v.home]), [[16,16],[13,11],[16,16]]);
assert.deepEqual(s.versions[1].batches, {total:1284,oneToOne:1027});
assert.equal(s.versions[0].tail, 902);
assert.equal(s.versions[1].high10.toFixed(2), "84.98");
assert.equal(stats(group, 35).versions[1].tFull, null);
const one = stats(select({...selected, seed:2002}),70);
assert.deepEqual(one.versions.map(v=>v.missing), [0,147,0]);
assert.equal(one.versions[0].tFull, null);
assert.equal(one.versions[0].full, 1);
assert.equal(point(group[0],"v1.1.0",70).raw,100);
assert.equal(point(group[0],"v1.1.0",44).home,false);
assert.equal(point(group[0],"v1.1.0",45).home,true);
const [u] = select({seed:2003, fleet:9, smoke:false, pause:false});
assert.equal(study.digest, u.digest);
const uavTimes = data.pairs.filter(p=>p.seed===2003 && p.fleet===9).map(p=>{
  const a=p.runs["v1.3.0"], b=p.runs["v1.4.0"];
  return [p.smoke, p.pause, b.t95-a.t95, b.tFull-a.tFull];
});
assert.deepEqual(uavTimes, [[false,false,-134,-460],[false,true,-6,-132],
  [true,false,-100,-118],[true,true,-136,66]]);
assert.equal(new Set(study.valid).size, u.valid);
for (const v of data.meta.versions) {
  const r = study.runs[v], result = u.runs[v];
  assert.equal(r.t95, result.t95);
  assert.equal(r.full, result.tFull);
  assert.equal(r.tracks.length, u.fleet);
  assert.equal(Math.max(...r.tracks.map(t => (t.length - 1) * study.dt)), r.full);
  for (const [key, col] of [["first", 0],["shared", 2],["reentered", 9]]) {
    assert.equal(r[key].length, u.valid);
    result.samples.forEach((sample, i) => {
      assert.equal(r[key].filter(t => t >= 0 && t <= i * 60).length, sample[col]);
    });
  }
}
const choices = [...page.match(/<select id="compare".*?<\/select>/s)[0].matchAll(/value="(\d+)"/g)].map(m => m[1]);
assert.deepEqual(choices, ["23","0123","13","03","012","12","02","01"]);
for (const ids of choices) {
  const chosen = [...ids].map(i => data.meta.versions[i]);
  const {stats, curve} = comparison(data, chosen);
  for (const fleet of [6,9,12]) for (const smoke of [true,false]) for (const pause of [true,false]) {
    const g = select({fleet,smoke,pause});
    const lines = curve(g, "raw");
    for (let minute = 10; minute <= 70; minute++) {
      const r = stats(g,minute);
      assert.deepEqual(r.versions.map(v=>v.version), chosen);
      assert.equal(r.both, g.filter(p=>chosen.every(v=>point(p,v,minute).full)).length);
      for (const [i,v] of r.versions.entries()) {
        assert.equal(v.raw,lines[i][minute]);
        for (const k of ["revisit","overlap","zero"]) assert.ok(v[k] >= 0 && v[k] <= 100);
        assert.ok(v.home <= v.full && v.full <= r.n && r.both <= v.full);
        assert.ok(v.tFull === null || Math.abs(v.t95 + v.tail - v.tFull) < 1e-8);
        assert.ok(v.tHome === null || v.tHome >= v.tFullBeforeHome);
        assert.ok(v.tHome === null || v.tHome <= minute*60);
      }
    }
  }
}
console.log("Exp07 and U2003 match. All 8 selections × 12 groups × 61 deadlines passed.");
