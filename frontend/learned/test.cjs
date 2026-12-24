"use strict";
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const assert = require("node:assert/strict");
const code = fs.readFileSync(path.join(__dirname,"pareto.js"),"utf8");
const html = fs.readFileSync(path.join(__dirname,"../learned.html"),"utf8");
assert.ok(html.includes(code.trim()), "请重建离线页");
const parse = id=>JSON.parse(html.split('id="'+id+'"')[1].split("</script>")[0].replace(/^[^>]*>/,""));
const {scenes,maps} = parse("pfData");
const {cases,study,location_cases} = parse("data");
const all = [...cases,...study,...location_cases];
const {frontier} = vm.runInNewContext(code+"\n({frontier})");
assert.equal(scenes.length,68);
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
let wins=0,on=0;
for(const [index,s] of scenes.entries()){
  const p=all[s.source];
  const m=maps[s.map];
  assert.equal(m.hot.reduce((total,r)=>total+r[2],0),p.high);
  assert.equal(m.mask.reduce((total,r)=>total+r[2],0),p.valid);
  const selected=s.points.find(point=>point.tag.includes("v2.3"));
  const base=s.points.find(point=>point.tag.includes("v2.2"));
  for(const field of ["full","mean","p90","last"]){
    assert.equal(selected[field],p.runs.v23[field]);
    assert.equal(base[field],p.runs.v22[field]);
    s.points.forEach((v,i)=>{
      const source=i<p.options.length ? p.options[i].actual :
        v.name.startsWith("v1.9") ? p.runs.v19 : (p.nine||demo[index].nine);
      assert.equal(v[field],source[field]);
    });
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
    if(index>=4&&field==="mean"&&!refs){
      on+=Number(found.includes(selected));
      wins+=Number(found.length===1);
    }
  }
}
assert.deepEqual([on,wins],[32,2]);
console.log("68 scenes × 3 time metrics × 2 reference settings passed. v2.3 on candidate frontier",on,"/ 64.");
