"use strict";
(() => {
  const make=(tag,text,cls)=>{
    const node=document.createElement(tag);
    if(text!==undefined)node.textContent=text;
    if(cls)node.className=cls;
    return node;
  };
  const models=[["regular","Our projection"],["ml","ML projection"]];
  const markets=[["winner","Winner"],["spread","Spread"],["total","Over / under"]];
  const date=new Intl.DateTimeFormat("en-US",{weekday:"short",month:"short",day:"numeric",hour:"numeric",minute:"2-digit",timeZone:"America/Chicago",timeZoneName:"short"});
  const signs=(value,positive,negative)=>value>0?positive:value<0?negative:null;
  const book=g=>g.display_lines?.display_only ? g.display_lines : (g.lines||{});
  const validOdds=x=>Number.isFinite(x)&&Math.abs(x)>=100;
  const hasDkLine=g=>{
    const l=book(g);
    return Number.isFinite(l.home_spread)||(Number.isFinite(l.total)&&l.total>0)||
      [l.home_moneyline,l.away_moneyline].every(validOdds);
  };
  const signed=x=>(x>0?"+":"")+x;
  const limits=l=>({spread:Number.isFinite(l.home_spread)?l.home_spread:null,
    line:Number.isFinite(l.total)&&l.total>0?l.total:null});
  function compatible(margin,total,pick,spread,line,requireWinner=false) {
    const winner=signs(margin,"home","away");
    return !!winner&&((!requireWinner&&pick?.winner===undefined)||pick?.winner===winner)&&
      (spread===null||pick?.spread===signs(margin+spread,"home","away"))&&
      (line===null||pick?.total===signs(total-line,"over","under"));
  }
  function scoreFor(g,key,selector){
    const l=book(g), p=g[key], pick=g.picks?.[key], {spread,line}=limits(l);
    if(!p||![p.home_margin,p.total,p.away_points,p.home_points].every(Number.isFinite))return null;
    const seen=Date.parse(l.observed_at);
    const fresh=field=>{
      const age=seen-Date.parse(l[field+"_updated_at"]);
      return age>=0&&age<=7200000;
    };
    if(selector&&!l.display_only&&l.source==="DraftKings via ParlayAPI"&&
       typeof l.event_id==="string"&&l.event_id.trim()&&seen<Date.parse(g.kickoff)&&
       (spread===null||fresh("home_spread"))&&(line===null||fresh("total"))&&
       (spread!==null||line!==null||fresh("moneyline"))&&
       compatible(p.home_margin,p.total,pick,spread,line,true)){
      const example=selector.choose({margin:p.home_margin,total:p.total,spread,line});
      if(example)return {...example,label:"Example score"};
    }
    // Without a nearby verified example, only show rounded averages if they
    // preserve the model's winner, margin/total directions and the card picks.
    const away=Math.round(p.away_points),home=Math.round(p.home_points);
    if(away>=0&&home>=0&&Math.sign(home-away)===Math.sign(p.home_margin)&&
       compatible(home-away,home+away,pick,spread,line))return {away,home,label:"Rounded model average"};
    // An ESPN DraftKings line may constrain the illustration, not verify a
    // quote or make it gradeable. Keep an already-valid rounded score above.
    if(selector&&l.display_only===true&&l.source==="DraftKings via ESPN"&&
       Number.isFinite(seen)&&seen<Date.parse(g.kickoff)&&(spread!==null||line!==null)&&
       compatible(p.home_margin,p.total,pick,spread,line,true)){
      const example=selector.choose({margin:p.home_margin,total:p.total,spread,line});
      if(example&&compatible(example.home-example.away,example.home+example.away,pick,spread,line,true))
        return {...example,label:"Example score"};
    }
    return null;
  }
  const scoreGrids=new WeakMap();
  const scorePreviews=new WeakMap();
  const isClose=(g,model)=>Number.isFinite(g[model]?.home_margin)&&Math.abs(g[model].home_margin)<1;
  function updateScores(card,g,selector){
    const byModel=Object.fromEntries(models.map(([key])=>[key,scoreFor(g,key,selector)]));
    const preview=scorePreviews.get(card);
    if(preview){
      const badges=models.flatMap(([key])=>{
        const score=byModel[key], name=key==="regular"?"Our model":"ML";
        const winner=Number.isFinite(g[key]?.home_margin)?signs(g[key].home_margin,"home","away"):null;
        const near=isClose(g,key)||simFor(g,key,"winner",g.picks?.[key]?.winner??winner)?.close;
        if(!score&&!near)return [];
        const label=score?score.away+"–"+score.home+(near?" · Too close to call":""):"Too close to call";
        const chip=make("span",name+" "+label,"college-compact-score");
        chip.title=score?g.away+" "+score.away+" · "+g.home+" "+score.home:name+": projected margin under one point";
        return [chip];
      });
      preview.replaceChildren(...badges);
    }
    const grid=scoreGrids.get(card);
    const tiles=models.map(([key,label])=>{
      const tile=make("div",undefined,"college-score college-score-"+key);
      tile.append(make("strong",label,"college-score-label"));
      const score=byModel[key], projected=g[key];
      const win=globalThis.FDMatchupAnalysis?.winnerChance(g.simulation,key);
      if(!score&&Number.isFinite(projected?.home_margin)&&Number.isFinite(projected?.total)){
        const m=projected.home_margin, lead=m>0?g.home:m<0?g.away:null;
        const row=(label,val)=>{
          const r=make("div",undefined,"college-score-estimate");
          r.append(make("span",label),make("b",val));return r;
        };
        const pts=n=>String(Math.round(n*100)/100);
        tile.append(make("small","No whole-number score fits the forecast","college-score-kind"),
          row("Projected margin",isClose(g,key)?"Too close to call":lead?lead+" by "+pts(Math.abs(m)):"Even"),
          row("Projected total",pts(projected.total)));
        if(win)for(const side of ["away","home"])tile.append(make("small",g[side]+" · "+win[side]+" win","fd-college-score-chance"));
        if(win?.tie)tile.append(make("small",win.tie+" tie","fd-college-score-chance"));
        return tile;
      }
      const caption=make("small",score?"Projected Score":"Projection unavailable","college-score-kind");
      if(score)caption.title=score.label==="Example score"?"Plausible historical score pattern":"Rounded model average";
      tile.append(caption);
      for(const side of ["away","home"]){
        const row=make("div",undefined,"college-score-team");
        row.append(make("span",g[side]),make("b",score?String(score[side]):"—"));
        if(win)row.append(make("small",win[side]+" win","fd-college-score-chance"));
        tile.append(row);
      }
      if(win?.tie)tile.append(make("small",win.tie+" tie","fd-college-score-chance"));
      return tile;
    });
    grid.replaceChildren(...tiles);
  }
  function displayPick(g,key,pick){
    const l=book(g), {spread,line}=limits(l);
    if(key==="winner")return g[pick==="home"?"home":pick==="away"?"away":""]||"No lean";
    if(key==="spread"&&spread!==null&&(pick==="home"||pick==="away"))return g[pick]+" "+signed(pick==="home"?spread:-spread);
    if(key==="total"&&line!==null&&(pick==="over"||pick==="under"))return (pick==="over"?"Over ":"Under ")+line;
    return "No lean";
  }
  // Learned basketball picks are a separate model. Only display a prediction
  // when it belongs to the exact verified pregame market displayed on this card.
  function learnedFor(g,key,sport){
    if(sport!=="NCAAM"||!["winner","total"].includes(key))return null;
    const l=book(g), learned=g.ml_learned?.[key], q=learned?.quote;
    if(!learned||learned.market!==key||!q||l.display_only||
       l.source!=="DraftKings via ParlayAPI"||typeof l.event_id!=="string"||
       !l.event_id.trim()||l.event_id!==q.event_id||
       !Number.isFinite(learned.probability)||learned.probability<0||learned.probability>1)return null;
    const picks=key==="winner"?["home","away"]:["over","under"];
    if(!picks.includes(learned.pick))return null;
    const values=key==="winner"?[l.home_moneyline,l.away_moneyline]:[l.total];
    if(key==="winner"?!values.every(validOdds):!Number.isFinite(l.total)||l.total<=0)return null;
    if(!Array.isArray(q.values)||q.values.length!==values.length||
       q.values.some((v,i)=>v!==values[i]))return null;
    const field=key==="winner"?"moneyline":"total";
    const observed=Date.parse(l.observed_at), quoted=Date.parse(l[field+"_updated_at"]), kickoff=Date.parse(g.kickoff);
    if(!(quoted<=observed&&observed<kickoff&&observed-quoted<=7200000))return null;
    if(q.observed!==undefined&&Date.parse(q.observed)!==observed)return null;
    if(q.quoted!==undefined&&Date.parse(q.quoted)!==quoted)return null;
    return learned;
  }
  function quoteNote(l,key,now=Date.now()){
    const field=key==="winner"?"moneyline":key==="spread"?"home_spread":"total";
    const checked=Date.parse(l.observed_at), updated=Date.parse(l[field+"_updated_at"]);
    // A timestamp on a different market cannot establish when this quote changed.
    const marketKnown=Number.isFinite(updated)&&(!Number.isFinite(checked)||updated<=checked);
    const stamp=marketKnown?updated:checked;
    if(!Number.isFinite(stamp)||stamp>now)return "Quote time unavailable";
    const age=Math.floor((now-stamp)/60000);
    const relative=age<1?"just now":age<60?age+"m ago":age<1440?Math.floor(age/60)+"h ago":Math.floor(age/1440)+"d ago";
    return (marketKnown?"DK quote ":"DK checked ")+date.format(new Date(stamp))+" · "+relative;
  }
  function marketQuote(g,l,key){
    const {spread,line}=limits(l);
    const priced=(value,price)=>value+(validOdds(price)?" ("+signed(price)+")":"");
    if(key==="winner"){
      return ["away","home"].flatMap(side=>validOdds(l[side+"_moneyline"])?
        [g[side]+" "+signed(l[side+"_moneyline"])]:[]);
    }
    if(key==="spread"&&spread!==null){
      const withPrice=[l.away_spread_price,l.home_spread_price].some(validOdds);
      return withPrice?[priced(g.away+" "+signed(-spread),l.away_spread_price),
        priced(g.home+" "+signed(spread),l.home_spread_price)]:[g.home+" "+signed(spread)];
    }
    if(key==="total"&&line!==null){
      const withPrice=[l.over_price,l.under_price].some(validOdds);
      return withPrice?[priced("Over "+line,l.over_price),priced("Under "+line,l.under_price)]:[String(line)];
    }
    return [];
  }
  function simFor(g,model,key,lean){
    const s=g.simulation, l=book(g);
    if(!["home","away","over","under"].includes(lean)||s?.draws!==10000)return null;
    if(key==="spread"&&(!Number.isFinite(l.home_spread)||s.line?.home_spread!==l.home_spread))return null;
    if(key==="total"&&(!Number.isFinite(l.total)||s.line?.total!==l.total))return null;
    if(key!=="winner"&&s.source&&l.source&&s.source!==l.source)return null;
    const counts=s.models?.[model]?.[key];
    const choices=key==="total"?["over","under"]:["home","away"];
    if(!choices.includes(lean))return null;
    const other=choices.find(side=>side!==lean);
    const valid=n=>Number.isInteger(n)&&n>=0&&n<=s.draws;
    if(!valid(counts?.[lean])||!valid(counts?.[other])||
       !valid(counts.push??0)||counts[lean]+counts[other]+(counts.push??0)!==s.draws)return null;
    const pct=side=>(100*counts[side]/s.draws).toFixed(1)+"%";
    const decisive=counts[lean]+counts[other];
    return {chance:pct(lean),close:decisive>0&&Math.max(counts[lean],counts[other])<=.52*decisive,
      other:counts[other]>counts[lean]?displayPick(g,key,other)+" "+pct(other):null};
  }
  function logosFor(g){
    const index=globalThis.FDCollegeLogoIds;
    if(!index)return null;
    const logos=make("span",undefined,"college-matchup-logos");
    logos.setAttribute("aria-hidden","true");
    for(const team of [g.away,g.home]){
      const id=Object.hasOwn(index,team)?index[team]:null;
      if(!Number.isSafeInteger(id)||id<=0||id>9999999)continue;
      const logo=make("img",undefined,"college-team-logo");
      logo.alt="";logo.width=24;logo.height=24;logo.loading="lazy";logo.decoding="async";
      logo.referrerPolicy="no-referrer";
      logo.addEventListener("error",()=>{
        logo.remove();
        if(!logos.children.length)logos.remove();
      },{once:true});
      logo.src="https://a.espncdn.com/combiner/i?img=/i/teamlogos/ncaa/500-dark/"+id+".png&w=48&h=48";
      logos.append(logo);
    }
    return logos.children.length?logos:null;
  }
  function setTeamAccent(card,g){
    const ids=globalThis.FDCollegeLogoIds, colors=globalThis.FDCollegeTeamColors;
    if(!ids||!colors)return;
    const color=team=>{
      const value=Object.hasOwn(ids,team)?colors[ids[team]]:null;
      return typeof value==="string"&&/^#[0-9a-f]{6}$/i.test(value)?value:null;
    };
    const away=color(g.away),home=color(g.home);
    if(away&&home){
      card.setAttribute("style","--college-away-tint:"+away+";--college-home-tint:"+home);
      card.className+=" college-matchup-tinted";
    }
  }
  const publicLeanUrls = new Map([
    ["cf","https://www.actionnetwork.com/ncaaf/public-betting"],
    ["ncaam","https://www.actionnetwork.com/ncaab/public-betting"],
  ]);
  function render(g,selector,publicLeanUrl,sport){
    const card=make("details",undefined,"college-matchup");
    if(g.id!==undefined)card.setAttribute?.("data-game-id",String(g.id));
    setTeamAccent(card,g);
    const header=make("summary");
    const title=make("span",undefined,"college-matchup-heading");
    title.append(make("strong",g.away+" at "+g.home),
      make("small",date.format(new Date(g.kickoff))+(g.neutral?" · Neutral site":"")+
        (g.postseason_label?" · "+g.postseason_label:"")));
    const captured=Date.parse(g.locked_at),locked=Number.isFinite(captured)&&captured<Date.parse(g.kickoff)&&!book(g).display_only;
    const live=g.live_score;
    const badge=make("span",live?(live.stale?"Last known · "+(live.status||"In progress"):"Live · "+(live.status||"In progress")):g.started?"Awaiting score":g.final?"Final":locked?"Locked":"Upcoming",
      "fd-game-status-badge"+(live&&!live.stale?" is-live":g.final?" is-final":locked?" is-locked":""));
    title.append(badge);
    if(live){
      const actual=make("span",undefined,"college-live-score");
      actual.append(make("span",g.away+" "+(live.away.score??"—")),make("span",g.home+" "+(live.home.score??"—")));
      actual.setAttribute?.("aria-label",live.stale?"Last known actual score":"Actual live score");
      title.append(actual);
    }
    const preview=make("span",undefined,"college-compact-scores");
    scorePreviews.set(card,preview);
    if(!g.score_only)title.append(preview);
    const label=make("span",undefined,"college-matchup-label");
    const logos=logosFor(g);
    if(logos)label.append(logos);
    label.append(title);
    header.append(label);card.append(header);
    const panel=make("div",undefined,"college-matchup-panel");
    if(g.score_only){
      panel.append(make("p","Actual game score from ESPN. No saved pregame projection is available for this card.","college-source-note"));
      card.append(panel);return card;
    }
    const scores=make("div",undefined,"college-score-grid");
    scoreGrids.set(card,scores);
    updateScores(card,g,selector);
    panel.append(make("h3",g.started?"Pregame Score Prediction":"Score Prediction","fd-college-score-heading"),scores);
    panel.append(make("h3",g.started?"Saved pregame projections":"What the models predict"));
    if(g.started)panel.append(make("p","These are pregame forecasts, not live predictions or live betting lines.","college-source-note"));
    panel.append(make("p","The models can favor a side even if DraftKings hasn’t posted that market. Simulation percentages show how often each pick hit.","college-source-note"));
    if(["winner","total"].some(key=>learnedFor(g,key,sport)))
      panel.append(make("p","Learned ML chances come from a separate model trained on previous games. Score simulations are separate and may favor a different side.","college-source-note"));
    if(["winner","total"].some(key=>learnedFor(g,key,sport)))panel.append(make("p","Learned ML updates weekly from completed games. Its estimated chance is separate from the score simulations.","college-source-note"));
    const l=book(g), now=Date.now();
    const sourceNotes=Object.fromEntries(markets.map(([key])=>[key,marketQuote(g,l,key).length?quoteNote(l,key,now):null]));
    const populated=Object.values(sourceNotes).filter(Boolean);
    const commonNote=populated.length>1&&populated.every(note=>note===populated[0])?populated[0]:null;
    if(commonNote)panel.append(make("p",commonNote,"college-source-note college-quote-time"));
    const table=make("table",undefined,"college-matchup-picks");table.setAttribute?.("role","table");
    const head=make("thead"), headerRow=make("tr");
    for(const label of ["Market","DraftKings","Our Model","ML"]){
      const th=make("th",label);th.scope="col";headerRow.append(th);
    }
    head.append(headerRow);table.append(head);
    const body=make("tbody");
    markets.forEach(([key,label])=>{
      const row=make("tr"), th=make("th",label);th.scope="row";
      const quote=make("td",undefined,"college-quote");
      const lines=marketQuote(g,l,key);
      if(!lines.length)quote.append(make("span",key==="winner"?"No moneyline posted":"No line posted","college-quote-line college-quote-missing"));
      else{
        for(const line of lines)quote.append(make("span",line,"college-quote-line"));
        if(!commonNote)quote.append(make("small",sourceNotes[key],"college-quote-time"));
      }
      row.append(th,quote);
      for(const [model] of models){
        const lean=g.picks?.[model]?.[key];
        const cell=make("td");
        const projected=g[model],hasForecast=Number.isFinite(projected?.home_margin)&&Number.isFinite(projected?.total);
        const winner=Number.isFinite(projected?.home_margin)?signs(projected.home_margin,"home","away"):null;
        const winnerForecast=winner?g[winner]:null;
        const forecastText=hasForecast?(key==="spread"?
          (isClose(g,model)?"Too close to call":g[projected.home_margin>0?"home":"away"]+" by "+(Math.round(Math.abs(projected.home_margin)*10)/10)):
          "Projected "+(Math.round(projected.total*10)/10)+" pts"):"Forecast unavailable";
        const scoreLean=lean??(key==="winner"?winner:null);
        const pick=displayPick(g,key,lean), sim=simFor(g,model,key,scoreLean);
        const learned=model==="ml"?learnedFor(g,key,sport):null;
        if(learned){
          cell.append(make("span",displayPick(g,key,learned.pick),"college-model-lean"));
          cell.append(make("small","Learned ML chance "+(100*learned.probability).toFixed(1)+"%","college-lean-chance"));
          if(sim){
            cell.append(make("small","Score simulation: "+displayPick(g,key,scoreLean)+" "+sim.chance,"college-lean-chance"));
            if(sim.other)cell.append(make("small","Simulation leans "+sim.other,"college-lean-disagrees"));
          }else if(scoreLean){
            cell.append(make("small","Score model leans "+displayPick(g,key,scoreLean),"college-lean-chance"));
          }
          row.append(cell);
          continue;
        }
        const pointText=key==="winner"&&!lines.length?(winnerForecast?"Forecast: "+winnerForecast:
          hasForecast?"Even forecast":"Forecast unavailable"):!lines.length&&key!=="winner"?forecastText:
          pick==="No lean"&&!hasForecast?"Forecast unavailable":pick;
        if((key==="winner"&&isClose(g,model))||sim?.close){
          cell.append(make("span","Too close to call","college-model-lean"));
          if(pointText!=="No lean"&&pointText!=="Too close to call")
            cell.append(make("small",key==="winner"&&!lines.length?pointText:"Model leans "+pointText,"college-lean-chance"));
        }else cell.append(make("span",pointText,"college-model-lean"));
        if(sim){
          cell.append(make("small",sim.chance+" simulated chance","college-lean-chance"));
          if(sim.other)cell.append(make("small","Simulation leans "+sim.other,"college-lean-disagrees"));
        }
        row.append(cell);
      }
      body.append(row);
    });
    table.append(body);panel.append(table);
    if(publicLeanUrl){
      const link=make("a","Public Lean: college betting splits");
      link.href=publicLeanUrl;
      link.target="_blank";
      link.rel="noopener noreferrer";
      const source=make("p",undefined,"college-source-note");
      source.append(link,make("span"," · Action Network’s multi-book sample; game availability varies."));
      panel.append(source);
    }
    if(l.display_only)panel.append(make("p",l.source==="DraftKings last saved quote" ? "Last saved DraftKings line · "+date.format(new Date(l.observed_at))+" · not a pregame lock." : "DraftKings via ESPN, not used for grading.","college-source-note"));
    const missingPrice=(Number.isFinite(l.home_spread)&&![l.home_spread_price,l.away_spread_price].some(validOdds))||
      (Number.isFinite(l.total)&&l.total>0&&![l.over_price,l.under_price].some(validOdds));
    if(missingPrice)panel.append(make("p","Some DraftKings lines don’t include a price.","college-source-note"));
    const simulation=globalThis.collegeSim?.(g,{summary:"See all 10,000 simulation results",historySport:sport});
    if(globalThis.FDMatchupAnalysis){
      const facts=globalThis.FDMatchupAnalysis.collegeFacts(g,String(sport||"").toLowerCase()).filter(f=>f.label!=="Scoring outlook vs. DraftKings");
      if(facts.length){const host=make("div");host.innerHTML=globalThis.FDMatchupAnalysis.analysisHtml(facts);panel.append(host);}
    }
    if(simulation)panel.append(simulation);
    else{
      const empty=make("div",undefined,"college-matchup-empty");
      empty.append(make("p","Simulation results aren’t available for this matchup."));
      panel.append(empty);
    }
    card.append(panel);return card;
  }
  const calendar=new Intl.DateTimeFormat("en-CA",{year:"numeric",month:"2-digit",day:"2-digit",timeZone:"America/Chicago"});
  const dateKey=stamp=>{
    const parts=Object.fromEntries(calendar.formatToParts(new Date(stamp)).map(p=>[p.type,p.value]));
    return parts.year+"-"+parts.month+"-"+parts.day;
  };
  const dayLabel=new Intl.DateTimeFormat("en-US",{weekday:"long",month:"short",day:"numeric",timeZone:"America/Chicago"});
  const searchKey=value=>String(value??"").normalize("NFKD").replace(/[\u0300-\u036f]/g,"")
    .toLocaleLowerCase("en-US").replace(/[^a-z0-9]/g,"");
  function selectBoardGames(source,generatedAt,feed,now=Date.now()){
    const valid=r=>r&&Number.isFinite(Date.parse(r.kickoff));
    const rows=source.filter(valid),byId=new Map(rows.map(g=>[String(g.id),g]));
    const events=new Map((feed?.games||[]).filter(e=>e&&/^\d+$/.test(String(e.id))&&Number.isFinite(Date.parse(e.date))).map(e=>[String(e.id),e]));
    const result=[];
    for(const g of rows){
      const kick=Date.parse(g.kickoff),e=events.get(String(g.id));
      if(g.final||e?.state==="post"&&Date.parse(e.date)===kick)continue;
      if(kick>now&&!(e?.state==="in"&&Date.parse(e.date)===kick)&&hasDkLine(g))result.push(g);
      else if(kick<=now&&dateKey(kick)===dateKey(now)&&e?.state!=="in"&&hasDkLine(g)&&Date.parse(g.locked_at||generatedAt)<kick)result.push({...g,started:true});
    }
    for(const e of events.values()){
      if(e.state!=="in"||!e.away?.name||!e.home?.name||!Number.isFinite(Date.parse(e.date)))continue;
      const g=byId.get(String(e.id)),same=g&&Date.parse(g.kickoff)===Date.parse(e.date);
      const saved=same&&hasDkLine(g)&&!g.final&&Date.parse(g.locked_at||generatedAt)<Date.parse(g.kickoff);
      const base=saved?g:{id:e.id,away:same?g.away:e.away.name,home:same?g.home:e.home.name,kickoff:e.date,home_conference:same?g.home_conference:null,away_conference:same?g.away_conference:null,score_only:true};
      result.push({...base,started:true,live_score:{...e,stale:!!(feed.stale||e.stale)}});
    }
    return result;
  }
  function setupFilters(games,{prefix,target,defaultRange="all",now=Date.now(),liveCandidates=null,generatedAt=null}){
    let selector=null,range=defaultRange;
    const cards=new Map();
    const get=name=>document.getElementById(prefix+"-"+name);
    const conference=get("conference"),from=get("date-from"),through=get("date-through"),count=get("filter-count"),team=get("team-search");
    const presets=["next","today","week","all"].map(mode=>[mode,get("range-"+mode)]).filter(([,button])=>button);
    const grid=document.getElementById(target);
    const names=[...new Set(([...games,...(liveCandidates||[])]).flatMap(g=>[g.home_conference,g.away_conference]).filter(Boolean))]
      .sort((a,b)=>a.localeCompare(b));
    const allConferences=make("option","All conferences");allConferences.value="";
    conference.replaceChildren(allConferences);
    conference.disabled=!names.length;
    conference.title=names.length?"":"Conference labels aren’t in this feed yet";
    for(const name of names){const option=make("option",name);option.value=name;conference.append(option);}
    const today=dateKey(now);
    // Add calendar days rather than 24 local hours (a DST change can shift midnight).
    const lastWeekDay=new Date(Date.parse(today)+6*86400000).toISOString().slice(0,10);
    const pref=globalThis.fdFanPreferences;
    const saved=pref?.read(prefix+":filters",{})||{};
    const validDate=x=>typeof x==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&Number.isFinite(Date.parse(x));
    if(names.includes(saved.conference))conference.value=saved.conference;
    if(team&&typeof saved.team==="string")team.value=saved.team.slice(0,100);
    if(["next","today","week","all"].includes(saved.range)&&presets.some(([mode])=>mode===saved.range))range=saved.range;
    if(saved.range==="custom"&&(!saved.through||validDate(saved.through)&&saved.through>=today)){
      from.value=validDate(saved.from)?saved.from:"";
      through.value=validDate(saved.through)?saved.through:"";
      if(from.value||through.value)range="custom";
    }
    const favorite=pref?.mount(get("favorites"),prefix,apply);
    favorite?.setTeams(games.flatMap(g=>[g.away,g.home]));
    const currentCards=new Map();
    function apply(){
      const selected=conference.value,start=from.value,end=through.value,query=searchKey(team?.value);
      const matched=games.filter(g=>(!favorite||favorite.matches(g.away,g.home))&&(!selected||g.home_conference===selected||g.away_conference===selected)&&
        (!query||[g.home,g.away,g.away+" "+g.home].some(name=>searchKey(name).includes(query))));
      const next=range==="next"&&matched.length?matched.map(g=>dateKey(g.kickoff)).sort()[0]:null;
      const visible=matched.filter(g=>{
        const day=dateKey(g.kickoff);
        if(range==="next")return day===next;
        if(range==="today")return day===today;
        if(range==="week")return day>=today&&day<=lastWeekDay;
        return (!start||day>=start)&&(!end||day<=end);
      });
      for(const [mode,button] of presets)button.ariaPressed=String(range===mode);
      pref?.write(prefix+":filters",{conference:selected,team:team?.value||"",range,from:start,through:end});
      count.textContent="Showing "+visible.length+" of "+games.length+" games"+
        (games.length&&!names.length?" · Conference labels are unavailable.":"");
      const shown=[];
      let previousDay=null;
      for(const game of [...visible].sort((a,b)=>Date.parse(a.kickoff)-Date.parse(b.kickoff))){
        const day=dateKey(game.kickoff);
        if(day!==previousDay){
          shown.push(make("h3",day===today?"Today · "+dayLabel.format(new Date(game.kickoff)):
            dayLabel.format(new Date(game.kickoff)),"college-slate-day"));
          previousDay=day;
        }
        if(!cards.has(game)){
          const card=render(game,selector,publicLeanUrls.get(prefix),prefix==="cf"?"NCAAF":prefix==="ncaam"?"NCAAM":null);
          const old=currentCards.get(String(game.id));
          if(old?.open)card.open=true;
          cards.set(game,card);
        }
        currentCards.set(String(game.id),cards.get(game));
        shown.push(cards.get(game));
      }
      if(!shown.length){
        const nextGame=matched.filter(g=>Date.parse(g.kickoff)>Date.now()).sort((a,b)=>Date.parse(a.kickoff)-Date.parse(b.kickoff))[0];
        const empty=make("div",undefined,"college-slate-empty");
        const shortRange=range==="today"||range==="week";
        empty.append(make("p",!games.length?"No upcoming games have DraftKings lines yet.":!matched.length?"No games match those filters. Try changing your search or clearing filters.":
          shortRange?(range==="today"?"No games with DraftKings lines today.":"No games with DraftKings lines in the next 7 days."):
          "No games match those filters. Try All dates, change your search or clear filters."));
        if(shortRange&&nextGame)
          empty.append(make("p","Next up: "+nextGame.away+" at "+nextGame.home+" · "+date.format(new Date(nextGame.kickoff))));
        const allButton=presets.find(([mode])=>mode==="all")?.[1];
        if(shortRange&&allButton&&matched.length){
          const button=make("button","Show all dates");
          button.type="button";
          button.addEventListener("click",()=>{range="all";from.value="";through.value="";apply();});
          empty.append(button);
        }
        shown.push(empty);
      }
      grid.replaceChildren(...shown);
    }
    conference.addEventListener("change",apply);
    team?.addEventListener("input",apply);
    for(const control of [from,through])control.addEventListener("change",()=>{range=from.value||through.value?"custom":"all";apply();});
    for(const [mode,button] of presets)button.addEventListener("click",()=>{range=mode;from.value="";through.value="";apply();});
    get("filter-clear").addEventListener("click",()=>{
      conference.value="";from.value="";through.value="";if(team)team.value="";range="all";favorite?.clearFilter();apply();
    });
    apply();
    if(liveCandidates&&typeof window!=="undefined"&&window.addEventListener){
      const sport=prefix==="cf"?"ncaaf":"ncaam";
      const enriched=new Map(games.map(g=>[String(g.id),g]));
      const sources=liveCandidates.map(g=>enriched.get(String(g.id))||g);
      const sync=()=>{
        const feed=globalThis.fdCollegeLiveFeed;
        if(!feed||feed.sport!==sport)return;
        const previous=new Map(games.filter(g=>g.live_score).map(g=>[String(g.id),g.live_score]));
        const events=new Map(feed.games.map(e=>[String(e.id),e]));
        if(feed.partial)for(const [id,e] of previous)if(!events.has(id))events.set(id,{...e,stale:true});
        const next=selectBoardGames(sources,generatedAt,{...feed,games:[...events.values()]},Date.now());
        const oldById=new Map(games.map(g=>[String(g.id),g]));
        games=next.map(g=>{
          const old=oldById.get(String(g.id));
          return old&&JSON.stringify(old)===JSON.stringify(g)?old:g;
        });
        for(const game of cards.keys())if(!games.includes(game))cards.delete(game);
        favorite?.setTeams(games.flatMap(g=>[g.away,g.home]));
        apply();
      };
      window.addEventListener("fd-college-live-updated",sync);sync();
    }
    return value=>{selector=value;for(const [game,card] of cards)if(!game.score_only)updateScores(card,game,selector);};
  }
  globalThis.collegeMatchup={render,updateScores,hasDkLine,setupFilters,selectBoardGames};
})();
