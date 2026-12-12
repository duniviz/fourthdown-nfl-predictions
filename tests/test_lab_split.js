"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
const source=fs.readFileSync("assets/fd-lab-redirect.js","utf8");
function redirect(key,href){
  const loc=new URL(href);let out=null;loc.replace=x=>{out=x;};
  vm.runInNewContext(source,{URL,URLSearchParams,location:loc,document:{documentElement:{dataset:{labRoute:key}}}});
  return out;
}
const root="https://duniviz.github.io/fourthdown-nfl-predictions/";
assert.equal(redirect("results",root+"results.html?sport=ncaam"),root+"lab/results.html?sport=ncaam");
assert.equal(redirect("results",root+"results.html?sport=https://example.com"),root+"lab/results.html");
assert.equal(redirect("nfl-history",root+"history.html?home=KC&away=CIN"),root+"lab/nfl-history.html?home=KC&away=CIN");
assert.equal(redirect("nfl-detail",root+"model-lab.html#weekly-results"),root+"lab/nfl-detail.html#weekly-results");
assert.equal(redirect("constructor",root+"results.html"),null);
const publicPages=["index.html","bets.html","college-football.html","college-basketball.html"];
for(const file of publicPages)assert.doesNotMatch(fs.readFileSync(file,"utf8"),/href=(?:"|')(?:(?:\.\/)?lab\/|model-lab\.html|pipeline-health\.html|history\.html|results\.html)/,file);
for(const file of ["lab/index.html","lab/results.html","lab/nfl-detail.html","lab/nfl-history.html"])assert.match(fs.readFileSync(file,"utf8"),/name="robots" content="noindex, nofollow"/,file);
console.log("Public boards have no Dev Lab links and established research bookmarks retain their context.");
