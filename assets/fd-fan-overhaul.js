/* Fan-first page order and clear sport navigation. */
(() => {
  const apply=()=>{
    const main=document.querySelector("main.wrap");
    if(!main)return;
    const nav=document.querySelector(".top .links");
    if(nav){
      nav.setAttribute("aria-label","Choose a sport or section");
      nav.innerHTML='<a href="index.html" aria-current="page">NFL Picks</a><a href="college-football.html">College Football</a><a href="bets.html">Player Props</a><a href="history.html">Results</a><a href="model-lab.html">Model Lab</a>';
    }
    const badge=document.querySelector(".top .pill");
    if(badge)badge.textContent="PICKS • SCORES • RESULTS";
    const board=document.getElementById("fd-betting-board");
    if(board){
      const title=board.querySelector("h1");
      if(title)title.textContent="Top picks this week";
      const lede=board.querySelector(".fd-bb-lede");
      if(lede)lede.textContent="See our clearest picks against the current lines. Open a game for the matchup details; ML projections are shown as a separate comparison.";
    }
    const oldNav=main.querySelector(".fd-section-tabs");
    if(oldNav)oldNav.remove();
    const oldMoreButton=main.querySelector("#fd-more");
    if(oldMoreButton)oldMoreButton.remove();
    const intro=document.createElement("div");
    intro.className="fan-intro";
    intro.innerHTML='<div class="eyebrow">FourthDown • Game day</div><h1>NFL picks, made easy.</h1><p>Start with the picks, see the matchup, and check how past calls turned out.</p>';
    const primary=document.createElement("div");
    primary.className="fan-primary";
    const first=board||main.firstElementChild;
    if(first){
      const parent=first.parentNode;
      parent.insertBefore(intro,first);
      parent.insertBefore(primary,first);
    }
    const visible=["fd-betting-board","fd-top-picks","fd-watch","scoreboard","tracking"];
    for(const id of visible){const node=document.getElementById(id);if(node)primary.appendChild(node);}
    const more=document.createElement("details");
    more.className="fan-more";
    more.innerHTML='<summary>More stats &amp; past picks</summary><div class="fan-more-body"></div>';
    primary.after(more);
    const body=more.querySelector(".fan-more-body");
    const secondary=["fd-slate-pulse","fd-opportunities","reading-guide","model-v2","picks","markets","props","parlays","confidence-pool"];
    for(const id of secondary){const node=document.getElementById(id);if(node)body.appendChild(node);}
    const legacyHero=main.querySelector(".hero");
    if(legacyHero)legacyHero.remove();
  };
  if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",apply,{once:true});
  else apply();
})();