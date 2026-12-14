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
for(const file of publicPages){
  const html=fs.readFileSync(file,"utf8");
  const footerLink='<p><a href="lab/">Dev Lab</a></p>';
  let publicContent=html;
  if(file==="index.html"){
    const footer=html.match(/<footer\b[^>]*>[\s\S]*?<\/footer>/)?.[0]??"";
    assert.ok(footer.includes(footerLink),"Dev Lab shortcut belongs in the NFL footer");
    assert.equal(new URL("lab/",root).href,root+"lab/");
    publicContent=html.replace(footerLink,"");
  }
  assert.doesNotMatch(publicContent,/href=(?:"|')(?:(?:\.\/)?lab\/|model-lab\.html|pipeline-health\.html|history\.html|results\.html)/,file);
  const menu=html.match(/<nav class="fd-public-sports"[^>]*>(.*?)<\/nav>/s)?.[1]??"";
  const labels=[...menu.matchAll(/<a\b[^>]*>(.*?)<\/a>/g)].map(x=>x[1]);
  assert.deepEqual(labels,["NFL","NCAAF","NCAAM","NFL Props"],file+" sport menu");
  assert.equal((menu.match(/aria-current=/g)??[]).length,1,file+" active destination");
  assert.doesNotMatch(html,/>How to read picks<\/a>/,file+" duplicate help shortcut");
}
for(const file of ["lab/index.html","lab/results.html","lab/nfl-detail.html","lab/nfl-history.html"])assert.match(fs.readFileSync(file,"utf8"),/name="robots" content="noindex, nofollow"/,file);
console.log("Only the NFL footer links to Dev Lab; research bookmarks retain their context.");
