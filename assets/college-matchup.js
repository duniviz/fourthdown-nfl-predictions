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
    if(away<0||home<0||Math.sign(home-away)!==Math.sign(p.home_margin)||
       !compatible(home-away,home+away,pick,spread,line))return null;
    return {away,home,label:"Rounded model average"};
  }
  const scoreGrids=new WeakMap();
  function updateScores(card,g,selector){
    const grid=scoreGrids.get(card);
    const tiles=models.map(([key,label])=>{
      const tile=make("div",undefined,"college-score college-score-"+key);
      tile.append(make("strong",label,"college-score-label"));
      const score=scoreFor(g,key,selector);
      tile.append(make("small",score?.label??"No matching whole-number score","college-score-kind"));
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
  function render(g,selector){
    const card=make("details",undefined,"college-matchup");
    const header=make("summary");
    const title=make("span",undefined,"college-matchup-heading");
    title.append(make("strong",g.away+" at "+g.home),
      make("small",date.format(new Date(g.kickoff))+(g.neutral?" · Neutral site":"")+
        (g.postseason_label?" · "+g.postseason_label:"")+
        (g.locked_at&&!book(g).display_only?" · Locked pregame":"")));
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
    panel.append(make("h3","Suggested picks"));
    const table=make("table",undefined,"college-matchup-picks");
    const head=make("thead"), headerRow=make("tr");
    for(const label of ["Market","DraftKings","Our pick","ML pick"]){
      const th=make("th",label);th.scope="col";headerRow.append(th);
    }
    head.append(headerRow);table.append(head);
    const l=book(g),{spread,line}=limits(l);
    const quotes=[
      [l.away_moneyline,l.home_moneyline].every(validOdds)?
        g.away+" "+signed(l.away_moneyline)+" / "+g.home+" "+signed(l.home_moneyline):"—",
      spread===null?"—":g.home+" "+signed(spread),
      line===null?"—":String(line)
    ];
    const body=make("tbody");
    markets.forEach(([key,label],i)=>{
      const row=make("tr"), th=make("th",label);th.scope="row";
      row.append(th,make("td",quotes[i]));
      for(const [model] of models)row.append(make("td",displayPick(g,key,g.picks?.[model]?.[key])));
      body.append(row);
    });
    table.append(body);panel.append(table);
    if(l.display_only)panel.append(make("p","DraftKings via ESPN, not used for grading.","college-source-note"));
    const simulation=globalThis.collegeSim?.(g,{inline:true});
    if(simulation)panel.append(simulation);
    else{
      const empty=make("div",undefined,"college-matchup-empty");
      empty.append(make("h3","10,000 simulations"),make("p","Simulation stats aren’t available for this matchup."));
      panel.append(empty);
    }
    card.append(panel);return card;
  }
  globalThis.collegeMatchup={render,updateScores,hasDkLine};
})();
