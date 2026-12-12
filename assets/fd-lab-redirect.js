/* Legacy links land on fixed Lab paths. Users cannot supply a destination URL. */
(() => {
  "use strict";
  const routes={
    "results":"lab/results.html",
    "nfl-detail":"lab/nfl-detail.html",
    "nfl-history":"lab/nfl-history.html"
  };
  const key=document.documentElement.dataset.labRoute;
  if(!Object.hasOwn(routes,key))return;
  const destination=new URL(routes[key],location.href);
  if(key==="results"){
    const sport=new URLSearchParams(location.search).get("sport");
    if(["nfl","ncaaf","ncaam"].includes(sport))destination.searchParams.set("sport",sport);
  }else{
    // The old NFL history view uses home/away query parameters; preserve old bookmarks.
    destination.search=location.search;
  }
  destination.hash=location.hash;
  location.replace(destination.href);
})();
