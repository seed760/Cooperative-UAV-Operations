// node frontend/compare/test.cjs
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const data = require("../../uav_swarm/experiments/exp06_paired/runs.json");
const comparison = require("./metrics.js");
const {select, stats, point, curve} = comparison(data);
const page = fs.readFileSync(path.join(__dirname, "../index.html"), "utf8");
const embedded = page.match(/<script type="application\/json" id="dataset">(.+?)<\/script>/s);
assert.deepEqual(JSON.parse(embedded[1]), data);
for (const name of ["app.js", "metrics.js", "style.css"]) {
  const normalize = s => s.replaceAll("\r\n", "\n");
  assert.ok(normalize(page).includes(normalize(fs.readFileSync(path.join(__dirname, name), "utf8"))));
}
assert.deepEqual(data.meta.versions, ["v1.1.0", "v1.2.0"]);
assert.deepEqual(data.meta.columns, ["covered","priority","shared","km","pauses","sent","verified"]);
const selected = {fleet:9, pause:true, smoke:true};
const group = select(selected);
const s = stats(group, 70);
assert.deepEqual([s.n, s.both, s.fleetHome], [16,13,11]);
assert.deepEqual(s.versions.map(v => [v.full, v.home]), [[16,16],[13,11]]);
assert.deepEqual(s.tail, {total:1284,oneToOne:1027});
assert.equal(s.versions[0].tail, 902);
assert.equal(s.versions[1].high10.toFixed(2), "84.98");
assert.equal(stats(group, 35).versions[1].tFull, null);
const one = stats(select({...selected, seed:2002}),70);
assert.deepEqual(one.versions.map(v=>v.missing), [0,147]);
assert.equal(one.versions[0].tFull, null);
assert.equal(one.versions[0].full, 1);
assert.equal(point(group[0],"v1.1.0",70).raw,100);
assert.equal(point(group[0],"v1.1.0",44).home,false);
assert.equal(point(group[0],"v1.1.0",45).home,true);
for (const fleet of [6,9,12]) for (const smoke of [true,false]) for (const pause of [true,false]) {
  const g = select({fleet,smoke,pause});
  const lines = curve(g, "raw");
  for (let minute = 10; minute <= 70; minute++) {
    const r = stats(g,minute);
    for (const [i,v] of r.versions.entries()) {
      assert.equal(v.raw,lines[i][minute]);
      assert.ok(v.home <= v.full && v.full <= r.n && r.both <= v.full);
      assert.ok(v.tFull === null || Math.abs(v.t95 + v.tail - v.tFull) < 1e-8);
      assert.ok(v.tHome === null || v.tHome >= v.tFullBeforeHome);
      assert.ok(v.tHome === null || v.tHome <= minute*60);
    }
  }
}
console.log("Offline package matches Exp06. All 12 groups × 61 deadlines passed.");
