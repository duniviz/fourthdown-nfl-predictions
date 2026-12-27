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
