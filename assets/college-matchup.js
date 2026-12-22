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
  function updateScores(card,g,selector){
    const grid=scoreGrids.get(card);
    const tiles=models.map(([key,label])=>{
      const tile=make("div",undefined,"college-score college-score-"+key);
      tile.append(make("strong",label,"college-score-label"));
      const score=scoreFor(g,key,selector), projected=g[key];
      if(!score&&Number.isFinite(projected?.home_margin)&&Number.isFinite(projected?.total)){
        const m=projected.home_margin, lead=m>0?g.home:m<0?g.away:null;
        const row=(label,val)=>{
          const r=make("div",undefined,"college-score-team");
          r.append(make("span",label),make("b",val));return r;
        };
        const pts=n=>String(Math.round(n*100)/100);
        tile.append(make("small","No matching whole-number score","college-score-kind"),
          row("Projected margin",lead?lead+" by "+pts(Math.abs(m)):"Even"),
          row("Projected total",pts(projected.total)));
        return tile;
      }
      const caption=make("small",score?"Projected Score":"Projection unavailable","college-score-kind");
      if(score)caption.title=score.label==="Example score"?"Plausible historical score pattern":"Rounded model average";
      tile.append(caption);
      for(const side of ["away","home"]){
        const row=make("div",undefined,"college-score-team");
        row.append(make("span",g[side]),make("b",score?String(score[side]):"—"));
        tile.append(row);
      }
      return tile;
    });
    grid.replaceChildren(...tiles);
  }
  function displayPick(g,key,pick){
    const l=book(g), {spread,line}=limits(l);
    if(key==="winner")return g[pick==="home"?"home":pick==="away"?"away":""]||"No pick";
    if(key==="spread"&&spread!==null&&(pick==="home"||pick==="away"))return g[pick]+" "+signed(pick==="home"?spread:-spread);
    if(key==="total"&&line!==null&&(pick==="over"||pick==="under"))return (pick==="over"?"Over ":"Under ")+line;
    return "No pick";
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
    return {chance:pct(lean),other:counts[other]>counts[lean]?displayPick(g,key,other)+" "+pct(other):null};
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
  function render(g,selector,publicLeanUrl){
    const card=make("details",undefined,"college-matchup");
    setTeamAccent(card,g);
    const header=make("summary");
    const title=make("span",undefined,"college-matchup-heading");
    title.append(make("strong",g.away+" at "+g.home),
      make("small",date.format(new Date(g.kickoff))+(g.neutral?" · Neutral site":"")+
        (g.postseason_label?" · "+g.postseason_label:"")));
    const captured=Date.parse(g.locked_at),locked=Number.isFinite(captured)&&captured<Date.parse(g.kickoff)&&!book(g).display_only;
    const badge=make("span",g.final?"Final":locked?"Locked":"Upcoming",
      "fd-game-status-badge"+(g.final?" is-final":locked?" is-locked":""));
    title.append(badge);
    const label=make("span",undefined,"college-matchup-label");
    const logos=logosFor(g);
    if(logos)label.append(logos);
    label.append(title);
    header.append(label);card.append(header);
    const panel=make("div",undefined,"college-matchup-panel");
    const scores=make("div",undefined,"college-score-grid");
    scoreGrids.set(card,scores);
    updateScores(card,g,selector);
    panel.append(scores);
    panel.append(make("h3","What the models predict"));
    panel.append(make("p","Each pick is based on the projected score. The percentages show how often it happened in 10,000 simulations.","college-source-note"));
    const table=make("table",undefined,"college-matchup-picks");
    const head=make("thead"), headerRow=make("tr");
    for(const label of ["Market","DraftKings","Our Model","ML"]){
      const th=make("th",label);th.scope="col";headerRow.append(th);
    }
    head.append(headerRow);table.append(head);
    const l=book(g);
    const body=make("tbody");
    markets.forEach(([key,label])=>{
      const row=make("tr"), th=make("th",label);th.scope="row";
      const quote=make("td",undefined,"college-quote");
      const lines=marketQuote(g,l,key);
      if(!lines.length)quote.append(make("span","—","college-quote-line"));
      else{
        for(const line of lines)quote.append(make("span",line,"college-quote-line"));
        quote.append(make("small",quoteNote(l,key),"college-quote-time"));
      }
      row.append(th,quote);
      for(const [model] of models){
        const lean=g.picks?.[model]?.[key];
        const cell=make("td");
        cell.append(make("span",displayPick(g,key,lean),"college-model-lean"));
        const sim=simFor(g,model,key,lean);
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
    if(l.display_only)panel.append(make("p","DraftKings via ESPN, not used for grading.","college-source-note"));
    const missingPrice=(Number.isFinite(l.home_spread)&&![l.home_spread_price,l.away_spread_price].some(validOdds))||
      (Number.isFinite(l.total)&&l.total>0&&![l.over_price,l.under_price].some(validOdds));
    if(missingPrice)panel.append(make("p","Some DraftKings lines don’t include a price.","college-source-note"));
    const simulation=globalThis.collegeSim?.(g,{inline:true});
    if(simulation)panel.append(simulation);
    else{
      const empty=make("div",undefined,"college-matchup-empty");
      empty.append(make("h3","10,000 simulations"),make("p","Simulation stats aren’t available for this matchup."));
      panel.append(empty);
    }
    card.append(panel);return card;
  }
  const calendar=new Intl.DateTimeFormat("en-CA",{year:"numeric",month:"2-digit",day:"2-digit",timeZone:"America/Chicago"});
  const dateKey=stamp=>{
    const parts=Object.fromEntries(calendar.formatToParts(new Date(stamp)).map(p=>[p.type,p.value]));
    return parts.year+"-"+parts.month+"-"+parts.day;
  };
  const searchKey=value=>String(value??"").normalize("NFKD").replace(/[\u0300-\u036f]/g,"")
    .toLocaleLowerCase("en-US").replace(/[^a-z0-9]/g,"");
  function setupFilters(games,{prefix,target,defaultRange="all",now=Date.now()}){
    let selector=null,range=defaultRange;
    const cards=new Map();
    const get=name=>document.getElementById(prefix+"-"+name);
    const conference=get("conference"),from=get("date-from"),through=get("date-through"),count=get("filter-count"),team=get("team-search");
    const presets=["next","today","week","all"].map(mode=>[mode,get("range-"+mode)]).filter(([,button])=>button);
    const grid=document.getElementById(target);
    const names=[...new Set(games.flatMap(g=>[g.home_conference,g.away_conference]).filter(Boolean))]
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
      const shown=visible.map(game=>{
        if(!cards.has(game))cards.set(game,render(game,selector,publicLeanUrls.get(prefix)));
        return cards.get(game);
      });
      grid.replaceChildren(...(shown.length?shown:[make("p",games.length?
        "No games match those filters. Try All dates, change your search or clear filters.":"No upcoming games with DraftKings lines yet.","empty")]));
    }
    conference.addEventListener("change",apply);
    team?.addEventListener("input",apply);
    for(const control of [from,through])control.addEventListener("change",()=>{range=from.value||through.value?"custom":"all";apply();});
    for(const [mode,button] of presets)button.addEventListener("click",()=>{range=mode;from.value="";through.value="";apply();});
    get("filter-clear").addEventListener("click",()=>{
      conference.value="";from.value="";through.value="";if(team)team.value="";range="all";favorite?.clearFilter();apply();
    });
    apply();
    return value=>{selector=value;for(const [game,card] of cards)updateScores(card,game,selector);};
  }
  globalThis.collegeMatchup={render,updateScores,hasDkLine,setupFilters};
})();
