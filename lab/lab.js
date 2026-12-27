"use strict";
(() => {
  const sports={
    nfl:{path:"live-v2"},
    ncaaf:{path:"college-football"},
    ncaam:{path:"college-basketball"},
  };
  const models={current:"Existing ML",ridge:"Ridge",random_forest:"Random forest",gradient_boosting:"Gradient boosting",xgboost:"XGBoost",research_efficiency_ridge_v1:"Research efficiency ridge"};
  const labels={game_margin_home:"Game margin",game_total:"Game total",passing_yards:"Passing yards",receiving_yards:"Receiving yards",rushing_yards:"Rushing yards",player_receptions:"Receptions",player_rushing_attempts:"Carries",player_passing_attempts:"Pass attempts",player_completions:"Completions",winner:"Winner",spread:"Spread",total:"Over / under",margin:"Margin"};
  const compact=new Intl.NumberFormat("en-US",{maximumFractionDigits:3}),date=new Intl.DateTimeFormat("en-US",{timeZone:"America/Chicago",month:"short",day:"numeric",hour:"numeric",minute:"2-digit",timeZoneName:"short"});
  const number=Number.isFinite, fmt=x=>number(x)?compact.format(x):"—";
  const stamp=x=>Number.isFinite(Date.parse(x))?date.format(new Date(x)):"date unavailable";
  const pretty=key=>labels[key]??String(key).replaceAll("_"," ").replace(/^./,s=>s.toUpperCase());
  function selectedNFL(feed, rotation, game) {
    if(rotation?.research_only!==true||!Array.isArray(rotation.candidates))return null;
    const found=[];
    for(const market of ["game_margin_home","game_total"]){
      // Reject any duplicate key, even when one duplicate has invalid source metadata.
      const matches=rotation.candidates.filter(r=>r?.game_id===game.game_id&&r.player_id==="GAME"&&r.market===market);
      if(matches.length!==1)return null;
      const row=matches[0],selected=row.selected;
      if(Date.parse(row.source_forecast_at_utc)!==Date.parse(feed.generated_at_utc)||
        Date.parse(row.kickoff_utc)!==Date.parse(game.kickoff_utc)||
        !(Date.parse(row.source_forecast_at_utc)<=Date.parse(row.generated_at_utc))||
        !(Date.parse(row.generated_at_utc)<Date.parse(game.kickoff_utc))||
        !Object.hasOwn(models,selected?.model)||!number(row.predictions?.[selected.model]))return null;
      if(selected.model==="research_efficiency_ridge_v1"){
        // Match the public rotation's approved expanded-margin proof checks. The
        // Lab additionally verifies teams and pregame proof timing; only the
        // source's same-refresh rotation row supplies the displayed forecast.
        const proof=row.expanded_margin_source;
        if(market!=="game_margin_home"||selected.reason!=="approved_expanded_margin"||!proof||
          !Number.isInteger(selected.samples)||selected.samples<150||proof.training_rows!==selected.samples||
          proof.game_id!==game.game_id||proof.home!==game.home||proof.away!==game.away||
          Date.parse(proof.kickoff_utc)!==Date.parse(row.kickoff_utc)||
          proof.projected_margin_home!==row.predictions[selected.model]||
          !(Date.parse(proof.source_forecast_at_utc)<=Date.parse(proof.forecast_at_utc))||
          !(Date.parse(proof.forecast_at_utc)<=Date.parse(proof.generated_at_utc))||
          !(Date.parse(proof.generated_at_utc)<=Date.parse(row.generated_at_utc)))return null;
      }
      found.push(row);
    }
    const [[margin,total],algorithms]=[
      found.map(r=>r.predictions[r.selected.model]),
      found.map(r=>models[r.selected.model])
    ];
    if(total<=0||Math.abs(margin)>total)return null;
    return {away:(total-margin)/2,home:(total+margin)/2,algorithms};
  }
  function pairedCollege(feed) {
    const result={};
    for(const key of ["winner","spread","total"]){
      const s=feed?.market_trial?.[key],p=s?.paired,our=s?.models?.regular,ml=s?.models?.ml;
      // Published 'paired' also involves the earlier-line blend. Do not present
      // it as the universe of comparable picks; the Results archive is canonical.
      if(!p||!our||!ml||![p.games,s.graded,s.captured].every(Number.isInteger))continue;
      result[key]={captured:s.captured,graded:s.graded};
    }
    return result;
  }
  function showTorvikShadow(root,data){
    const panel=el("div",undefined,"tile");
    panel.append(el("h3","Torvik ML challenger"),el("p","Research only. Same verified DraftKings locks as current ML; never replaces live picks.","muted"));
    const groups=data?.markets;
    if(!groups){panel.append(el("p","No verified challenger report published yet."));root.append(panel);return;}
    const grid=el("ul");
    for(const label of ["winner","spread","total"]){
      const m=groups[label];
      if(!m||![m.paired,m.ml_hits,m.shadow_hits,m.saved,m.pushes,m.no_pick].every(Number.isInteger))continue;
      grid.append(el("li",pretty(label)+": "+(m.paired ? "Current ML "+m.ml_hits+"/"+m.paired+" · Torvik ML "+m.shadow_hits+"/"+m.paired : "No comparable grades yet")+" · "+m.saved+" saved"+(m.pushes?" · "+m.pushes+" pushes/ties":"")));
    }
    panel.append(grid);
    root.append(panel);
  }
  if(typeof module!=="undefined"&&module.exports){module.exports={selectedNFL,pairedCollege};return;}
  const get=id=>document.getElementById(id);
  function el(tag,text,cls){
    const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;
  }
  function url(href){
    try{const u=new URL(href,location.href);return u.protocol==="https:"?u.href:null;}catch{return null;}
  }
  async function read(path, primary=true){
    const request=async p=>{const r=await fetch(p,{cache:"no-cache"});if(!r.ok)throw Error("snapshot unavailable");return r.json();};
    try{
      if(primary&&location.hostname==="duniviz.github.io") {
        try{return await request("https://raw.githubusercontent.com/duniviz/fourthdown-nfl-predictions/main/"+path);}
        catch{return await request("../"+path);}
      }
      return await request(primary?"../"+path:path);
    }catch{return null;}
  }
  function table(title, headers, rows){
    const wrap=el("div");
    wrap.append(el("h3",title)); const t=el("table",undefined,"data-table"), head=el("thead"), tr=el("tr");
    headers.forEach(h=>{const n=el("th",h);n.scope="col";tr.append(n);});head.append(tr);
    const body=el("tbody");
    for(const row of rows) {
      const r=el("tr");
      row.forEach((c,i)=>{const d=el(i?"td":"th");if(!i)d.scope="row";if(c instanceof Node)d.append(c);else d.textContent=c;r.append(d);});
      body.append(r);
    }
    t.append(head,body);wrap.append(t);return wrap;
  }
  function detail(title, child){
    const n=el("details");n.append(el("summary",title),child);return n;
  }
  function labeled(text,note,point=false){
    const n=el("span",text,point?"points":undefined);
    if(note)n.append(el("small",note,"table-note"));
    return n;
  }
  function score(away,home){return [away,home].every(number)?fmt(away)+" – "+fmt(home):"—";}
  function showProjections(root,id,feed,rotation){
    if(!feed){root.append(el("p","Published forecast unavailable.","muted"));return;}
    const nfl=id==="nfl", all=nfl?feed.games:feed.upcoming, time=g=>g.kickoff_utc??g.kickoff;
    const valid=(Array.isArray(all)?all:[]).filter(g=>!g?.final&&g?.home&&g?.away&&g.home!=="TBD"&&g.away!=="TBD"&&Date.parse(time(g))>Date.now())
      .sort((a,b)=>Date.parse(time(a))-Date.parse(time(b)));
    root.append(el("p","Forecast snapshot: "+stamp(feed.generated_at_utc??feed.generated_at)+
      (feed.model_version?" · "+feed.model_version:"")+(number(feed.training_games)?" · "+fmt(feed.training_games)+" training games":""),"muted"));
    if(!valid.length){root.append(el("p","No upcoming games in the published forecast.","muted"));return;}
    const row=g=>{
      const main=nfl?score(g.projected_away_score,g.projected_home_score):score(g.regular?.away_points,g.regular?.home_points);
      const cmp=nfl?selectedNFL(feed,rotation,g):null;
      const ml=nfl?score(cmp?.away,cmp?.home):score(g.ml?.away_points,g.ml?.home_points);
      const note=nfl?(cmp?cmp.algorithms.join(" margin / ")+" total":"No same-refresh ML published"):(g.ml_variant==="pace_v1"?"Drive and snap pace":"");
      return [labeled(g.away+" at "+g.home,stamp(time(g))),labeled(main,undefined,true),labeled(ml,note,true)];
    };
    const headers=["Away at home","Our model","ML comparison"];
    root.append(table("Next matchups",headers,valid.slice(0,8).map(row)),el("p",nfl?
      "NFL ML is the separate research view selected for each market. Rows require a match to the same published forecast, before kickoff. Scores are model averages.":
      "College ML is published alongside the regular forecast. Scores are model averages; this list can include games without DraftKings lines.", "muted"));
    if(valid.length>8){
      const more=el("details",undefined,"lab-more-games");
      more.append(el("summary","Show "+fmt(valid.length-8)+" more published matchups"));
      more.addEventListener("toggle",()=>{
        if(more.open&&more.children.length===1)more.append(table("Remaining upcoming matchups",headers,valid.slice(8).map(row)));
      });
      root.append(more);
    }
  }
  function showCollege(root,feed){
    if(!feed)return;
    const paired=pairedCollege(feed);
    if(Object.keys(paired).length) root.append(table("Verified college capture coverage",["Market","Captured","Finals with lock"],
      Object.entries(paired).map(([key,x])=>[pretty(key),fmt(x.captured),fmt(x.graded)])));
    const b=feed.backtest;
    if(b?.regular&&b?.ml){
      const hit=x=>fmt(x.winner_hits)+"/"+fmt(x.winner_decisions);
      const test=table("Held-out "+b.season+" backtest",["Metric","Our model","ML"],[
        ["Winner hits",hit(b.regular),hit(b.ml)],
        ["Average margin error",fmt(b.regular.margin_mae),fmt(b.ml.margin_mae)],
        ["Average total error",fmt(b.regular.total_mae),fmt(b.ml.total_mae)]
      ]);
      test.append(el("p",fmt(b.games)+" games; each model’s denominator is shown. No historical market-line grades.","muted"));
      root.append(detail("Historical football test",test));
    }
    if(number(feed.training_inputs?.trank_regular_games))root.append(el("p","Bart Torvik ratings were used by the regular model for "+fmt(feed.training_inputs.trank_regular_games)+" matchups in this snapshot.","muted"));
  }
  function showNFL(root, learn, weights, rotate, runtime){
    if(learn?.validation)root.append(table("NFL team learner · "+learn.season+" Week "+learn.week,["Target","Applied adjustment","Walk-forward error"],Object.entries(learn.validation).map(([key,m])=>[
      pretty(key),labeled(m.enabled?fmt(m.adjustment):"Disabled",fmt(m.walkforward_games)+" games"),
      fmt(m.baseline_mae)+" baseline / "+fmt(m.learner_mae)+" learner"
    ])));
    if(weights?.weights) {
      const t=table("Player residual weights",["Market","Saved weight","Evaluation"],Object.entries(weights.weights).map(([key,m])=>[
        pretty(key),labeled(fmt(m.weight),m.status==="baseline_retained"?"Baseline retained":String(m.status??"").replaceAll("_"," ")),
        labeled(fmt(m.baseline_mae)+" → "+fmt(m.candidate_mae)+" yd error",fmt(m.samples)+" samples · "+fmt(m.weeks)+" weeks")
      ]));
      t.append(el("p","As of "+stamp(weights.updated_at_utc)+". These are residual correction weights, not individual feature coefficients.","muted"));
      root.append(detail("Player correction weights",t));
    }
    if(rotate?.research_only&&rotate.decisions){
      const t=table("Selected research models",["Market","Selected","Test sample"],Object.entries(rotate.decisions).map(([key,m])=>[
        pretty(key),models[m.model]??pretty(m.model),labeled(fmt(m.samples)+" entries",fmt(m.mae)+" avg. absolute error · Wk "+fmt(m.week))
      ]));
      t.append(el("p","Selection snapshot: "+stamp(rotate.generated_at_utc)+". A selected research model is not a production promotion.","muted"));
      root.append(detail("NFL research selections",t));
    }
    if(runtime?.models&&runtime?.decisions){
      const t=table("Runtime challengers",["Target","Deployment","Matched evaluation"],Object.entries(runtime.models).map(([key,m])=>{
        const d=runtime.decisions[key]??{};
        return [pretty(key),labeled(d.active?"Active":"Not active",m.trained_season+" Wk "+m.trained_week),
          labeled(fmt(d.paired)+" paired",fmt(d.baseline_mae)+" baseline / "+fmt(d.candidate_mae)+" candidate error")];
      }));
      t.append(el("p","Runtime snapshot: "+stamp(runtime.generated_at_utc)+". See the NFL technical lab or artifact for coefficient definitions.","muted"));
      root.append(detail("NFL production challenger decisions",t));
    }
    if(!learn&&!weights&&!rotate&&!runtime)root.append(el("p","NFL learning and weight snapshots couldn’t be loaded.","muted"));
  }
  function catalogPanel(catalog){
    const data=Array.isArray(catalog?.sports)?catalog.sports:[];
    const labels={daily:"Daily schedule",weekly:"Weekly schedule","each refresh":"On eligible refresh",manual:"Manual / historical","cross-sport":"Shared report"};
    const stages=[["active","Scheduled / recurring research"],["awaiting-validation","Candidates awaiting more evidence"],["archive","Past tests and decisions"]];
    const tile=x=>{
      const t=el("div",undefined,"tile"),status=x.status??"research";
      const tag=el("span",status,"tag");tag.dataset.status=status;
      t.append(tag,el("h4",x.title),el("p",x.finding));
      const meta=[labels[x.cadence]??"Schedule unverified",x.evidence_type,x.date,x.sample].filter(Boolean).join(" · ");
      if(meta)t.append(el("p",meta,"muted"));
      for(const [name,linkValue] of [["Evidence",x.source],["Run / schedule",x.workflow]]){
        const href=linkValue&&url(linkValue);if(href){const link=el("a",name);link.href=href;t.append(link);}
      }
      return t;
    };
    function renderExperiments(root,experiments){
      if(!Array.isArray(experiments)||!experiments.length)return;
      for(const [stage,title] of stages){
        const selection=experiments.filter(x=>stage==="archive"?!["active","awaiting-validation"].includes(x.stage):x.stage===stage);
        if(!selection.length)continue;
        const grid=el("div",undefined,"grid");selection.forEach(x=>grid.append(tile(x)));
        if(stage==="active"){root.append(el("h3",title),grid);}
        else root.append(detail(title+" ("+selection.length+")",grid));
      }
    }
    get("catalog-status").textContent=data.length?
      "Research catalog reviewed "+stamp(catalog.generated_at)+". A schedule does not prove a new evaluation; check the evidence timestamp and sample.":
      "Experiment catalog unavailable. Published data snapshots are separate.";
    const shared=get("shared-catalog");
    if(shared)renderExperiments(shared,catalog?.shared_experiments);
    for(const {id,models:cards,experiments} of data){
      if(!Object.hasOwn(sports,id))continue;
      const root=get(id+"-catalog");
      if(Array.isArray(cards)&&cards.length){
        const grid=el("div",undefined,"grid");
        for(const card of cards){
          const t=el("div",undefined,"tile"),status=card.status??"unavailable";
          const tag=el("span",status,"tag");tag.dataset.status=status;
          t.append(tag,el("h4",card.name),el("p",card.note,"muted"));
          const w=Array.isArray(card.weights)?card.weights:[];
          if(w.length){
            const list=el("ul");
            for(const x of w)list.append(el("li",String(x.label)+": "+String(x.value)));
            t.append(list);
          }
          grid.append(t);
        }
        root.append(detail("Model inventory ("+cards.length+")",grid));
      }
      renderExperiments(root,experiments);
    }
  }
  for(const [id,info] of Object.entries(sports)){
    const root=get(id+"-live");
    const feed=read("data/"+info.path+".json");
    const extra = id==="nfl"?Promise.all(["game-learning-status","player-weight-learning","ml-card-rotation","game-ml-runtime"].map(x=>read("data/"+x+".json"))):Promise.resolve([]);
    Promise.all([feed,extra]).then(([f,[learn,weights,rotate,runtime]])=>{
      root.replaceChildren();
      const published=el("div");showProjections(published,id,f,rotate);
      root.append(detail("Published matchup forecasts",published));
      if(id==="nfl")showNFL(root,learn,weights,rotate,runtime);
      else {
        showCollege(root,f);
        if(id==="ncaam")read("lab/data/ncaam-torvik-shadow.json").then(data=>{const panel=el("div");showTorvikShadow(panel,data);root.append(detail("Torvik ML paired grades",panel));});
      }
    }).catch(()=>{root.textContent="This sport’s snapshots couldn’t be rendered.";});
  }
  read("data/catalog.json",false).then(catalogPanel);
})();
