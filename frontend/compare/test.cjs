// node frontend/compare/test.cjs
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const data = require("../../uav_swarm/experiments/exp07_paired/runs.json");
const study = require("../../uav_swarm/experiments/exp07_paired/u2003.json");
const holdout = require("../../uav_swarm/experiments/exp07_paired/holdout.json");
const comparison = require("./metrics.js");
const original = [...data.meta.versions];
assert.deepEqual(original, ["v1.1.0", "v1.2.0", "v1.3.0"]);
for (const [folder, v] of [["exp07_paired",4],["exp09_paired",5],["exp10_paired",6]]) {
  const extension = require(`../../uav_swarm/experiments/${folder}/runs_v1${v}.json`);
  const replay = require(`../../uav_swarm/experiments/${folder}/u2003_v1${v}.json`);
  assert.equal(extension.version, `v1.${v}.0`);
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
}
const pauseStudy = require("../../uav_swarm/experiments/exp09_paired/u2003_pause.json");
const v6study = require("../../uav_swarm/experiments/exp10_paired/u2003_pause.json");
for(const jobs of Object.values(v6study.run.opening)){
  const ids=jobs.flatMap(j=>j.cells), valid=new Set(v6study.valid);
  assert.equal(new Set(ids).size,ids.length);
  assert.ok(ids.every(k=>valid.has(k)));
  assert.equal(new Set(jobs.map(j=>j.uid)).size,9);
  assert.ok(jobs.every(j=>j.sweep>0 && j.pause>=0));
}
const v6cases = require("../../uav_swarm/experiments/exp10_paired/ablation.json");
const fixed = require("../../uav_swarm/experiments/exp10_paired/runs_fixed.json");
assert.equal(fixed.version,"480m");
data.meta.versions.push(fixed.version);
data.pairs.forEach(({runs,...conditions},i)=>{
  const {result,...actual} = fixed.pairs[i];
  assert.deepEqual(actual,conditions);
  runs[fixed.version]=result;
});
for (const k of ["digest","n","grid","dt","valid"]) assert.deepEqual(v6study[k],pauseStudy[k]);
pauseStudy.runs[v6study.version]=v6study.run;
study.pauseRuns = pauseStudy.runs;
const cross = study.cross = {runs:{}};
const scenarioKey = p => [p.seed,p.fleet,p.pause,p.smoke].join("/");
for(const [folder,v] of [["exp12_joint",8],["exp13_finish",9]]){
  const get = name => require(`../../uav_swarm/experiments/${folder}/${name}.json`);
  const version = `v1.${v}.0`, ext = get("runs_v1"+v);
  const archive = new Map(get("runs").pairs.filter(p=>p.sample !== "new").map(p=>[scenarioKey(p),p]));
  assert.equal(archive.size,192);
  assert.equal(ext.version,version);
  assert.equal(ext.pairs.length,192);
  data.meta.versions.push(version);
  data.pairs.forEach(({runs,...conditions},i)=>{
    const {result:r,...meta} = ext.pairs[i];
    assert.deepEqual(meta,conditions);
    const old = archive.get(scenarioKey(meta)), expected = old.runs.full;
    assert.equal(old.digest,meta.digest);
    assert.deepEqual(old.smokeHistory,meta.smokeHistory);
    assert.equal(r.samples.length,Math.ceil(r.end/60)+1);
    const last = r.samples.at(-1);
    assert.deepEqual([r.t95,r.tFull,r.tHome,last[0],last[3],last[5],last[8],
      last[2]/last[0],last[9]/last[0],r.samples[10][1]/meta.high],
      [expected.t95,expected.full,expected.home,expected.covered,expected.km,expected.sent,
       expected.zero,expected.shared,expected.repeat,expected.high600]);
    if(!meta.pause) assert.equal(last[4],0);
    runs[version] = r;
  });
  for (const [name,scene] of [["u2003",study],["u2003_pause",pauseStudy],["cross2004",cross]]){
    const replay = get(name+"_v1"+v);
    assert.equal(replay.version,version);
    for (const k of ["digest","n","grid","dt","valid"]){
      if (scene === cross && v === 8) scene[k] = replay[k];
      assert.deepEqual(replay[k],scene[k]);
    }
    scene.runs[version] = replay.run;
  }
}
const newer = require("../../uav_swarm/experiments/comparison_v2/runs.json");
assert.deepEqual(newer.versions, Array.from({length:6}, (_,i) => `v2.${i}.0`));
assert.equal(newer.pairs.length,192);
data.meta.versions.push(...newer.versions);
data.pairs.forEach(({runs, ...expected}, i) => {
  const {runs:results, ...meta} = newer.pairs[i];
  assert.deepEqual(meta,expected);
  for(const v of newer.versions) {
    const result = results[v];
    if (meta.fleet !== 9 && newer.versions.slice(3).includes(v)) {
      assert.deepEqual(result,{fallback:"v2.2.0"});
      runs[v] = {...results[result.fallback],...result};
    } else {
      assert.equal(result.samples.length, Math.ceil(result.end/60)+1);
      assert.equal(result.samples.at(-1)[0] === meta.valid, result.tFull !== null);
      if(!meta.pause) assert.equal(result.samples.at(-1)[4],0);
      if(meta.fleet !== 9 && v !== "v2.2.0") assert.deepEqual(result.samples,runs["v1.9.0"].samples);
      runs[v] = result;
    }
  }
});
// 核对另两次实验独立归档的同场景 U 形图。
const switches = require("../../uav_swarm/experiments/exp18_switch/runs.json").demo;
const boundaries = require("../../uav_swarm/experiments/exp19_boundary/runs.json").overlay.filter(p=>p.seed===2003);
assert.equal(boundaries.length,2);
for (const source of [...switches,...boundaries]) {
  const pair = data.pairs.find(p=>scenarioKey(p)===scenarioKey(source));
  assert.equal(pair.digest,source.digest);
  for (const [version,ref] of Object.entries(source.runs)) {
    const run = pair.runs[`v${version[1]}.${version[2]}.0`];
    assert.deepEqual([run.t95,run.tFull,run.tHome], [ref.t95,ref.full,ref.home]);
  }
}
const ablation = require("../../uav_swarm/experiments/exp09_paired/ablation.json");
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
assert.deepEqual(data.meta.versions, ["v1.1.0", "v1.2.0", "v1.3.0", "v1.4.0", "v1.5.0", "v1.6.0", "480m", "v1.8.0", "v1.9.0", ...newer.versions]);
assert.deepEqual(JSON.parse(page.match(/id="v6ablation">(.+?)<\/script>/s)[1]),
  v6cases.pairs.map(p=>({pause:p.pause,...p.runs})));
assert.equal(v6cases.pairs.length,32);
v6cases.pairs.forEach(({runs,home,...conditions},i)=>{
  const {runs:prior,...expected}=ablation.pairs[i];
  assert.deepEqual(conditions,expected);
  assert.equal(runs.off,prior["v1.5.0"]);
  assert.equal("without_estimate_pauses" in runs,conditions.pause);
  for (const k in runs) assert.ok(home[k] >= runs[k] && runs[k] > 0);
});
assert.deepEqual(JSON.parse(page.match(/id="v5ablation">(.+?)<\/script>/s)[1]), ablation.pairs.map(p=>p.runs));
assert.equal(ablation.pairs.length,32);
const holdout08 = require("../../uav_swarm/experiments/exp08_paired/runs.json");
ablation.pairs.forEach(({runs,...meta},i)=>{
  const {runs:previous,...expected} = holdout08.pairs[i];
  assert.deepEqual(meta,expected);
  assert.equal(runs["v1.4.0"],previous["v1.4.0"].tFull);
  assert.equal("without_pause_decision" in runs,meta.pause);
});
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
const [storm] = select({seed:2003, fleet:9, smoke:true, pause:true});
assert.equal(storm.digest,pauseStudy.digest);
assert.equal(pauseStudy.runs["v1.5.0"].relays.length,6);
const dynamicRun = pauseStudy.runs["v1.5.0"];
const validIds = new Set(pauseStudy.valid);
for (const e of dynamicRun.relays) {
  assert.ok(e.cells.length && e.cells.every(k=>validIds.has(k)));
  assert.equal(new Set(e.cells).size, e.cells.length);
  for (const uid of [e.from_uav_id,e.to_uav_id]) assert.ok(dynamicRun.tracks[uid][e.t_s/pauseStudy.dt]);
}
const [demo] = select({seed:2004,fleet:9,smoke:true,pause:false});
assert.equal(demo.digest,cross.digest);
assert.deepEqual(Object.values(cross.runs).map(r=>[r.t95,r.full,r.first.filter(t=>t>1360).length]),
  [[1286,1502,298],[1276,1374,33]]);
const latest = comparison(data,["v1.8.0","v1.9.0"]).stats(data.pairs,70);
assert.equal(latest.both,192);
assert.equal((latest.versions[0].tFull-latest.versions[1].tFull).toFixed(2),"27.14");
for (const [scene,pair] of [[study,u],[pauseStudy,storm],[cross,demo]]) for (const v of Object.keys(scene.runs)) {
  const r = scene.runs[v], result = pair.runs[v];
  if(v==="v1.6.0"){
    assert.equal(r.exits.length,result.planning.exit_changes);
    assert.equal(r.exits.filter(e=>e.hit===true).length,result.planning.next_hits);
    for(const e of r.exits){
      assert.ok(e.progress >= .70 && e.gain>6 && r.tracks[e.uid][e.t_s/scene.dt]);
      assert.notDeepEqual(e.old,e.new);
      assert.ok(e.cells.every(k=>validIds.has(k) && r.first[scene.valid.indexOf(k)]>e.t_s));
    }
  }
  assert.equal(r.t95, result.t95);
  assert.equal(r.full, result.tFull);
  assert.equal(r.tracks.length, pair.fleet);
  assert.equal(Math.max(...r.tracks.map(t => (t.length - 1) * scene.dt)), r.full);
  for (const [key, col] of [["first", 0],["shared", 2],["reentered", 9]]) {
    assert.equal(r[key].length, pair.valid);
    result.samples.forEach((sample, i) => {
      assert.equal(r[key].filter(t => t >= 0 && t <= i * 60).length, sample[col]);
    });
  }
}
const choices = [...page.match(/<select id="compare".*?<\/select>/s)[0].matchAll(/value="([0-9a-z]+)"/g)].map(m => m[1]);
assert.deepEqual(choices, ["012345789abcde","89abcde","9abcde","8e","89","9a","ab","bc","cd","de","78","57","58","578","08","01234578","45","65","465","012345","35","25","15","05","34","01234","24","14","04","23","0123","13","03","012","12","02","01"]);
for (const ids of choices) {
  const chosen = [...ids].map(i => data.meta.versions[parseInt(i,36)]);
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
console.log(`v1.1–v2.5, U2003 and cross2004 replays match. All ${choices.length} selections × 12 groups × 61 deadlines passed.`);
