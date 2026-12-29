"use strict";
(async () => {
  const root = document.getElementById("play-volume-results");
  try {
    const response = await fetch("data/nfl-play-volume-challenger.json", {cache:"no-store"});
    if (!response.ok) throw new Error("missing research data");
    const data = await response.json();
    const labels = {player_rec_yds:"Receiving yards", player_receptions:"Receptions"};
    const count = v => Number.isInteger(v) && v >= 0 ? String(v) : "Unavailable";
    const err = v => typeof v === "number" && Number.isFinite(v) ? v.toFixed(2) : "Not graded";
    root.replaceChildren();
    for (const [key,label] of Object.entries(labels)) {
      const x = data.summary?.[key];
      if (!x) continue;
      const card = document.createElement("section");
      card.className = "sport";
      const title = document.createElement("h2");title.textContent = label;card.append(title);
      for (const line of [
        count(x.frozen)+" frozen · "+count(x.graded)+" graded · "+count(x.pending)+" pending",
        "Same-line hits: Regular "+count(x.regular_hits)+"/"+count(x.paired_decisions)+" · challenger "+count(x.candidate_hits)+"/"+count(x.paired_decisions),
        "Average error: Regular "+err(x.regular_mae)+" · challenger "+err(x.candidate_mae),
        "Pushes: "+count(x.pushes)+" · No-picks Regular "+count(x.regular_no_pick)+" / challenger "+count(x.candidate_no_pick)
      ]) {const p=document.createElement("p");p.textContent=line;card.append(p);}
      root.append(card);
    }
    if (!root.children.length) root.textContent = "No prospective data yet.";
  } catch (_) { root.textContent = "Prospective research data unavailable. No pick results are inferred."; }
})();
