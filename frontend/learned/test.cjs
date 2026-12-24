"use strict";
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const assert = require("node:assert/strict");
const code = fs.readFileSync(path.join(__dirname,"pareto.js"),"utf8");
const html = fs.readFileSync(path.join(__dirname,"../learned.html"),"utf8");
assert.ok(html.includes(code.trim()), "请重建离线页");
const parse = id=>JSON.parse(html.split('id="'+id+'"')[1].split("</script>")[0].replace(/^[^>]*>/,""));
const {scenes,maps,experiments} = parse("pfData");
const {cases,study,history,location_cases,boundary} = parse("data");
const all = [...cases,...study,...history,...location_cases,...boundary];
const {frontier} = vm.runInNewContext(code+"\n({frontier})");
assert.equal(scenes.length,196);
assert.equal(boundary.length,64);
const archive=JSON.parse(fs.readFileSync(path.join(__dirname,"../../uav_swarm/experiments/exp19_boundary/runs.json"),"utf8"));
assert.deepEqual(boundary,archive.pairs);
for(const [i,p] of [...cases,...study,...history].entries()){
  assert.equal(archive.overlay[i].digest,p.digest);
  for(const key of ["mean","full","home","edits","shifts"])assert.deepEqual(p.runs.v25[key],archive.overlay[i].runs.v25[key]);
}
assert.equal(study.length,64);
assert.equal(history.length,64);
assert.deepEqual(experiments.map(t=>t.changes),[62,12,6,0]);
assert.deepEqual(experiments.map(t=>t.breaches),[60,15,10,10]);
assert.ok(study.every(p=>p.seed>=66000 && p.seed<66016));
assert.ok(history.every(p=>p.seed>=63000 && p.seed<63016));
assert.equal(new Set(scenes.map(s=>s.source)).size,all.length);
assert.deepEqual(maps.near.starts,maps.far.starts);
assert.deepEqual(maps.near.mask,maps.far.mask);
assert.equal(maps.near.count,maps.far.count);
assert.ok(maps.near.distance<maps.far.distance);
const a={mean:1,full:2},b={...a};
const tied=frontier([a,b,{mean:2,full:2},{mean:1,full:3}],"mean");
assert.equal(tied.length,2);
assert.ok(tied.includes(a)&&tied.includes(b));
const demo=JSON.parse(fs.readFileSync(path.join(__dirname,"locations.json"),"utf8")).demos;
let wins=0,on=0,fresh=0;
for(const [index,s] of scenes.entries()){
  const p=all[s.source];
  const m=maps[s.map];
  assert.equal(m.hot.reduce((total,r)=>total+r[2],0),p.high);
  assert.equal(m.mask.reduce((total,r)=>total+r[2],0),p.valid);
  const result=s.points.find(point=>point.tag==="v2.5");
  for(const field of ["full","mean","p90","last"])assert.equal(result[field],p.runs.v25[field]);
  if(s.group==="boundary"){
    assert.equal(s.points.length,6);
    for(const [j,v] of Object.values(p.runs).entries()){
      for(const field of ["full","mean","p90","last"])assert.equal(s.points[j][field],v[field]);
    }
  }else{
  const selected=s.points.find(point=>point.tag.includes("v2.3"));
  const current=s.points.find(point=>point.tag.includes("v2.4"));
  assert.equal(current,s.points[p.switch.chosen]);
  assert.equal(s.picks[3],p.switch.chosen);
  assert.ok(s.picks.every(j=>j>=0&&j<p.options.length));
  assert.equal(s.points.filter(q=>!q.ref).length,p.options.length+1);
  const base=s.points.find(point=>point.tag.includes("v2.2"));
  for(const field of ["full","mean","p90","last"]){
    assert.equal(current[field],p.runs.v24[field]);
    assert.equal(selected[field],p.runs.v23[field]);
    assert.equal(base[field],p.runs.v22[field]);
    s.points.forEach((v,i)=>{
      const source=v===result?p.runs.v25:i<p.options.length ? p.options[i].actual :
        v.name.startsWith("v1.9") ? p.runs.v19 : (p.nine||demo[index].nine);
      assert.equal(v[field],source[field]);
    });
  }
  }
  for(const field of ["mean","p90","last"])for(const refs of [false,true]){
    const pts=s.points.filter(v=>refs||!v.ref);
    const found=frontier(pts,field);
    // 独立判定，某点只要在任一方向上被严格改善且另一方向不变差即可淘汰。
    for(const q of pts){
      const minT=Math.min(...pts.filter(v=>v[field]<=q[field]).map(v=>v.full));
      const minX=Math.min(...pts.filter(v=>v.full<=q.full).map(v=>v[field]));
      assert.equal(found.includes(q),minT===q.full && minX===q[field]);
    }
    const old=frontier(pts.filter(q=>q!==result),field);
    if(s.group==="test"&&field==="mean"&&!refs)fresh+=Number(old.includes(s.points[p.switch.chosen]));
    if(s.group==="history"&&field==="mean"&&!refs){
      on+=Number(old.includes(s.points[p.chosen]));
      wins+=Number(old.length===1);
    }
  }
}
assert.deepEqual([on,wins],[32,2]);
assert.equal(fresh,35);
assert.equal(scenes.filter(s=>{
  if(s.group!=="test")return false;
  const v=s.points[s.picks[3]];
  return s.points.some(p=>!p.ref && p.tag!=="v2.5" && p.full<v.full && p.mean<v.mean && p.mean<=240);
}).length,24);
console.log("196 scenes × 3 time metrics × 2 reference settings passed. v2.4 on candidate frontier",fresh,"/ 64.");
