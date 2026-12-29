"use strict";
globalThis.collegeSim = (game, options={}) => {
  const s=game.simulation;
  if(s?.draws!==10000 || !s.models?.regular || (!options.allowPartial&&!s.models?.ml)) return null;
  const el=(tag,txt)=>{const e=document.createElement(tag);if(txt!==undefined)e.textContent=txt;return e;};
  const pct=n=>(100*n/s.draws).toFixed(1)+"%";
  const signed=n=>n>0?"+"+n:String(n);
  const details=el(options.inline?"div":"details");details.className="college-sim";
  details.append(el(options.inline?"h3":"summary",options.summary||"10,000 simulations"));
  const note=el("p",options.nflWinnerDisplay?"Score draws and estimated game outcomes, not guarantees.":"How often each outcome happened in the simulation. These are estimates, not guarantees.");note.className="college-sim-note";
  if(!options.summary)details.append(note);
  for(const text of options.notes||[]){
    const n=el("p",text); n.className="college-sim-note"; details.append(n);
  }
  if(game.display_lines?.display_only){
    const source=el("p",game.display_lines.source==="DraftKings last saved quote"?"Spread and total use the last saved DraftKings line, not a current lock.":"Spread and total use the DraftKings line shown via ESPN.");source.className="college-sim-note";
    details.append(source);
  }
  const wrap=el("div");wrap.className="college-sim-grid";
  for(const [m,name] of [["regular","Our projection"],["ml","ML projection"]]){
    const x=s.models[m]; if(!x)continue;
    const section=el("section");
    section.append(el("h4",name));
    const list=el("dl");
    function add(label,value,explanation,wide=false){const term=el("dt",label),detail=el("dd",value);if(explanation)term.title=explanation;if(wide){term.className="college-sim-wide-label";detail.className="college-sim-wide-value";}list.append(term,detail);}
    if(x.winner){
      const e=options.nflWinnerDisplay?x.winner_estimate:null;
      if(e?.method==="nfl-ot-winner-v1"){
        const chance=n=>(100*n).toFixed(1)+"%";
        add(game.away+" wins (est.)",chance(e.away));
        add(game.home+" wins (est.)",chance(e.home));
        add("Final tie (est.)",chance(e.tie));
      }else{
        const suffix=options.nflWinnerDisplay?" ahead in draws":" wins";
        add(game.away+suffix,pct(x.winner.away));
        add(game.home+suffix,pct(x.winner.home));
        if(options.winnerPushLabel&&x.winner.push)add(options.winnerPushLabel,pct(x.winner.push));
      }
    }
    if(x.spread){
      add(game.away+" "+signed(-s.line.home_spread)+" covers",pct(x.spread.away));
      add(game.home+" "+signed(s.line.home_spread)+" covers",pct(x.spread.home));
      if(x.spread.push)add("Spread push",pct(x.spread.push));
    }
    if(x.total){
      add("Over "+s.line.total,pct(x.total.over));add("Under "+s.line.total,pct(x.total.under));
      if(x.total.push)add("Total push",pct(x.total.push));
    }
    const med=x.score_draw_summary?.median;
    if(Number.isFinite(med?.total))add("Typical simulated total",String(med.total),"The midpoint (median) of all simulated game totals.");
    if(Number.isFinite(med?.home)&&Number.isFinite(med?.away))add("Typical points by team",game.away+" "+med.away+" · "+game.home+" "+med.home,"Calculated separately for each team. These two scores may not add up to the typical game total.",true);
    const mode=x.score_draw_summary?.mode;
    if(Number.isFinite(mode?.total))add("Most common simulated total",String(mode.total),"The unique total that occurred most often. Tied most-common totals are not shown.");
    section.append(list);wrap.append(section);
  }
  details.append(wrap);
  const history=globalThis.FDHistoricalHitRate?.render(game,options);
  if(history)details.append(history);
  return details;
};


// Optional descriptive context: compare the current simulation majority to the
// same historical probability bucket, never turn an observed hit rate into a forecast.
(() => {
  const SPORTS=["NFL","NCAAF","NCAAM"],MODELS=["regular","ml"],MARKETS={winner:"Winner",spread:"Spread",total:"Over / under"};
  const BOUNDS=[50,55,60,65,70,75,80,90,100],MIN=30,MAX_QUOTE_AGE=7200000;
  function currentBucket(counts,key){
    const [pos,neg]=key==="total"?["over","under"]:["home","away"];
    const a=counts?.[pos],b=counts?.[neg],push=counts?.push;
    if(![a,b,push].every(n=>Number.isInteger(n)&&n>=0)||a+b+push!==10000||a===b)return null;
    const p=Math.max(a,b)/(a+b);
    const low=BOUNDS.slice(0,-1).find((v,i)=>p>=v/100&&(p<BOUNDS[i+1]/100||p===1&&BOUNDS[i+1]===100));
    if(low===undefined)return null;
    return {side:a>b?pos:neg,probability:p,range:[low,BOUNDS[BOUNDS.indexOf(low)+1]]};
  }
  function evidence(report,sport,model,market,bucket,kickoff,now=Date.now()){
    const t=Date.parse(report?.generated_at),k=Date.parse(kickoff);
    if(report?.schema!==1||report?.research_only!==true||!SPORTS.includes(sport)||
       !MODELS.includes(model)||!Object.hasOwn(MARKETS,market)||!Number.isFinite(t)||!Number.isFinite(k)||t>now||t>=k||now>=k||!bucket)return null;
    const rows=report.reliability?.[sport];
    if(!Array.isArray(rows))return null;
    const matches=rows.filter(r=>r?.market===market&&r?.model===model);
    if(matches.length!==1)return null;
    const row=matches[0], bins=row.bins;
    if(!Array.isArray(bins)||!Number.isInteger(row.decisive_picks)||row.decisive_picks<0)return null;
    const same=bins.filter(b=>b?.range?.[0]===bucket.range[0]&&b?.range?.[1]===bucket.range[1]);
    if(same.length>1)return null;
    if(!same.length)return {n:0,small:true};
    const hit=same[0];
    if(!Number.isInteger(hit.n)||!Number.isInteger(hit.hits)||hit.n<=0||hit.hits<0||hit.hits>hit.n||hit.n>row.decisive_picks)return null;
    return {n:hit.n,hits:hit.hits,small:hit.n<MIN};
  }
  const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
  function eligibleCollege(game,market,now){
    const l=game.lines,sim=game.simulation,k=Date.parse(game.kickoff);
    if(game.display_lines?.display_only||l?.source!=="DraftKings via ParlayAPI"||!l.event_id||
       sim?.source!==l.source)return false;
    const field=market==="winner"?"moneyline":market==="spread"?"home_spread":"total";
    if(market==="winner"){
      // A winner forecast can exist without moneyline prices. The archived
      // calibration sample was restricted to verified winner markets.
      if(![l.home_moneyline,l.away_moneyline].every(p=>Number.isFinite(p)&&Math.abs(p)>=100))return false;
    }else if(!Number.isFinite(l[field])||sim.line?.[field]!==l[field])return false;
    const seen=Date.parse(l.observed_at),quote=Date.parse(l[field+"_updated_at"]);
    return quote<=seen&&seen<=now&&seen<k&&seen-quote<=MAX_QUOTE_AGE;
  }
  function render(game,options={}){
    const sport=options.historySport,kickoff=options.historyKickoff||game.kickoff,now=Date.now(),k=Date.parse(kickoff);
    if(!SPORTS.includes(sport)||!Number.isFinite(k)||now>=k||game.final||options.historyLocked||!document.addEventListener)return null;
    const data=[];
    for(const model of MODELS){
      for(const market of Object.keys(MARKETS)){
        const exact=sport==="NFL"?options.historyMarkets?.[model]?.includes(market):eligibleCollege(game,market,now);
        const bucket=exact?currentBucket(game.simulation.models?.[model]?.[market],market):null;
        if(!bucket)continue;
        const side=bucket.side==="home"?game.home:bucket.side==="away"?game.away:bucket.side==="over"?"Over":"Under";
        data.push({model,market,side,bucket});
      }
    }
    const details=el("details",undefined,"fd-historical-hit-rate");
    details.setAttribute("data-hit-sport",sport);details.setAttribute("data-hit-kickoff",kickoff);
    details.setAttribute("data-hit-markets",JSON.stringify(data));
    details.append(el("summary","Historical hit rates"),el("p","Open to compare the current simulated lean with older, verified picks in the same chance range.","college-sim-note"));
    return details;
  }
  let reportPromise;
  function report(){
    // Lazy, one shared request per page, never blocks live predictions. Clear a
    // failed request so reopening the panel can retry.
    if(!reportPromise)reportPromise=fetch("lab/data/team-simulation-summary.json",{cache:"no-cache"}).then(r=>{
      if(!r.ok)throw Error("History unavailable");return r.json();
    }).catch(e=>{reportPromise=null;throw e;});
    return reportPromise;
  }
  function fill(details,d,now=Date.now()){
    const sport=details.getAttribute("data-hit-sport"),kickoff=details.getAttribute("data-hit-kickoff");
    if(now>=Date.parse(kickoff)){
      details.replaceChildren(details.firstElementChild,el("p","Historical context is shown before kickoff only.","college-sim-note"));return;
    }
    const data=JSON.parse(details.getAttribute("data-hit-markets"));
    const content=el("div",undefined,"fd-hit-history-content");
    const foot=el("p","Past hit rates are not calibrated chances or guarantees. Same sport, model card and chance range; actual pushes and 50/50 leans are excluded. Models can change over time.","college-sim-note");
    if(!data.length)content.append(el("p","No verified moneyline or matching simulation line with a decisive lean is available for this comparison.","college-sim-note"));
    else if(!d?.reliability||!Number.isFinite(Date.parse(d.generated_at))||Date.parse(d.generated_at)>now||Date.parse(d.generated_at)>=Date.parse(kickoff))
      content.append(el("p","A valid pregame historical report is not available.","college-sim-note"));
    else{
      for(const market of Object.keys(MARKETS)){
        const group=data.filter(x=>x.market===market);if(!group.length)continue;
        const section=el("div",undefined,"fd-hit-history-market");section.append(el("strong",MARKETS[market]));
        const grid=el("div",undefined,"fd-hit-history-grid");
        for(const r of group){
          const card=el("div",undefined,"fd-hit-history-model");
          card.append(el("small",r.model==="regular"?"Our model":"ML"));
          const chance=(r.bucket.probability*100).toFixed(1);
          card.append(el("span",r.side+" · "+chance+"% of decisive simulations"));
          const [low,high]=r.bucket.range;
          card.append(el("small",low+"–"+high+"% historical range"));
          const result=evidence(d,sport,r.model,market,r.bucket,kickoff,now);
          if(!result)card.append(el("b","History not available"));
          else if(result.small)card.append(el("b",result.n?result.n+" graded · too few to judge":"No graded picks in range"));
          else card.append(el("b",result.hits+"/"+result.n+" hit ("+Math.round(result.hits/result.n*100)+"%)"));
          grid.append(card);
        }
        section.append(grid);content.append(section);
      }
    }
    if(sport==="NFL")content.append(el("p","Player-prop historical probability ranges are not available yet; exact saved pregame counts are missing.","college-sim-note"));
    content.append(foot);
    details.replaceChildren(details.firstElementChild,content);
    // Allows retry when a pregame report has not yet arrived.
    if(d?.reliability)details.setAttribute("data-hit-loaded","true");
  }
  globalThis.FDHistoricalHitRate={currentBucket,evidence,eligibleCollege,render,fill};
  if(typeof document!=="undefined"&&document.addEventListener){
    // Delegated capture is needed for NFL: the renderer serializes to outerHTML,
    // then inserts a new DOM node. No closure or per-node event handler survives.
    document.addEventListener("toggle",e=>{
      const details=e.target;
      if(!details?.classList?.contains("fd-historical-hit-rate")||!details.open||details.getAttribute("data-hit-loaded"))return;
      if(Date.now()>=Date.parse(details.getAttribute("data-hit-kickoff")))return fill(details,null);
      if(details.getAttribute("data-hit-loading"))return;
      details.setAttribute("data-hit-loading","true");
      details.replaceChildren(details.firstElementChild,el("p","Loading historical hit rates…","college-sim-note"));
      report().then(d=>{if(details.isConnected)fill(details,d);}).catch(()=>{if(details.isConnected)fill(details,null);})
        .finally(()=>details.removeAttribute("data-hit-loading"));
    },true);
  }
})();
