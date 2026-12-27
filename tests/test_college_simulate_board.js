"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
const el=(tag)=>({tag,children:[],textContent:"",append(...nodes){this.children.push(...nodes);}});
const ctx={document:{createElement:el}};vm.createContext(ctx);vm.runInContext(fs.readFileSync("assets/college-sim.js","utf8"),ctx);
const game={home:"Iowa",away:"Wisconsin",display_lines:{display_only:true}};
const one={winner:{home:6200,away:3800},spread:{home:4900,away:5000,push:100},total:{over:5300,under:4600,push:100},total_range:[114,157],score_draw_summary:{median:{total:135,home:66,away:68},mode:{total:137}}};
const row={...game,simulation:{draws:10000,line:{home_spread:-3,total:137},models:{regular:one,ml:one}}};
const panel=ctx.collegeSim(row),serialized=JSON.stringify(panel);
assert.equal(panel.tag,"details");
for(const expected of ["10,000 simulations","Iowa wins","62.0%","Wisconsin +3 covers","Spread push","Under 137","Total push","Typical simulated total","135","Typical points by team","Wisconsin 68 · Iowa 66","Calculated separately for each team","Most common simulated total","The unique total","via ESPN"]){
 assert.ok(serialized.includes(expected),expected);
}
assert.equal(ctx.collegeSim(game),null);
assert.equal(ctx.collegeSim({...row,simulation:{...row.simulation,draws:9999}}),null);

assert.ok(!serialized.includes("114–157"),"wide range remains stored but is not shown");
const tied={...one,score_draw_summary:{median:{total:135},mode:{total:null}}};
const tiedView=JSON.stringify(ctx.collegeSim({...row,simulation:{...row.simulation,models:{regular:tied,ml:tied}}}));
assert.ok(!tiedView.includes("Most common simulated total"),"tied modes are never guessed");
const older={...one,score_draw_summary:undefined};
const olderView=JSON.stringify(ctx.collegeSim({...row,simulation:{...row.simulation,models:{regular:older,ml:older}}}));
assert.ok(!olderView.includes("Typical simulated total")&&!olderView.includes("Most common simulated total"));
assert.ok(olderView.includes("Under 137"),"existing O/U evidence remains visible");

// Exact probability ranges compare the majority of non-push simulations only.
const hist=ctx.FDHistoricalHitRate, now=Date.parse("2026-12-27T18:00:00Z"),kickoff="2026-12-28T18:00:00Z";
const bucket=hist.currentBucket({over:6300,under:2700,push:1000},"total");
assert.equal(bucket.probability,.7);assert.equal(bucket.side,"over");
assert.equal(JSON.stringify(bucket.range),"[70,75]");
assert.equal(hist.currentBucket({over:5000,under:5000,push:0},"total"),null);
assert.equal(hist.currentBucket({over:6000,under:4000},"total"),null);
assert.equal(hist.currentBucket({over:10000,under:0,push:0},"total").range[0],90);
const record={market:"total",model:"regular",decisive_picks:60,bins:[{range:[70,75],n:35,hits:20}]};
const report={schema:1,research_only:true,generated_at:"2026-12-27T16:00:00Z",reliability:{NCAAM:[record],NFL:[],NCAAF:[]}};
const e=hist.evidence(report,"NCAAM","regular","total",bucket,kickoff,now);
assert.equal(e.n,35);assert.equal(e.hits,20);assert.equal(e.small,false);
assert.equal(hist.evidence(report,"NFL","regular","total",bucket,kickoff,now),null);
assert.equal(hist.evidence(report,"NCAAM","ml","total",bucket,kickoff,now),null);
assert.equal(hist.evidence({...report,generated_at:kickoff},"NCAAM","regular","total",bucket,kickoff,now),null);
assert.equal(hist.evidence(report,"NCAAM","regular","total",bucket,kickoff,Date.parse(kickoff)),null);
const small={...report,reliability:{NCAAM:[{...record,bins:[{range:[70,75],n:4,hits:4}]}]}};
assert.equal(hist.evidence(small,"NCAAM","regular","total",bucket,kickoff,now).small,true);
const absent={...report,reliability:{NCAAM:[{...record,bins:[]}]}};
assert.equal(hist.evidence(absent,"NCAAM","regular","total",bucket,kickoff,now).n,0);
const q={kickoff,lines:{source:"DraftKings via ParlayAPI",event_id:"event",home_spread:-2.5,
    home_spread_updated_at:"2026-12-27T16:00:00Z",observed_at:"2026-12-27T17:00:00Z"},
    simulation:{source:"DraftKings via ParlayAPI",line:{home_spread:-2.5}}};
assert.equal(hist.eligibleCollege(q,"spread",now),true);
assert.equal(hist.eligibleCollege({...q,display_lines:{display_only:true}},"spread",now),false);
assert.equal(hist.eligibleCollege({...q,simulation:{...q.simulation,line:{home_spread:-3.5}}},"spread",now),false);
assert.equal(hist.eligibleCollege({...q,lines:{...q.lines,home_spread_updated_at:"2026-12-27T10:00:00Z"}},"spread",now),false);
assert.equal(hist.eligibleCollege(q,"winner",now),false);
console.log("Historical hit rates: exact counts, push exclusion, bucket boundaries, sample threshold, sport/model, quote and pregame receipt guards passed.");
