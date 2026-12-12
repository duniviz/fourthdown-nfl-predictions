/* Display-only. Never rewrites model points, market picks, odds, or grades. */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.FDHistoricalScoreline = factory();
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';
  const EPS = .000001;
  const dir = n => Math.abs(n) < EPS ? 0 : Math.sign(n);
  function makeSelector(counts, opts={}) {
    const {maxTotalGap=3.5,maxMarginGap=3.5,totalScale=2.75,marginScale=1.8}=opts;
    const actualPairs = (counts?.pairs || []).flatMap(([lo,hi,n]) => {
      // Both home/away orders use the same league-wide likelihood; the model
      // already accounts for which team is favored.
      const credit = .42*Math.log1p(n) + .4*(Math.log1p(counts.points[lo]) + Math.log1p(counts.points[hi]));
      const pair = (home,away) => ({home,away,margin:home-away,total:home+away,credit});
      return lo===hi ? [pair(lo,hi)] : [pair(hi,lo),pair(lo,hi)];
    });
    function choose({margin,total,spread=null,line=null}) {
      if (!Number.isFinite(margin)||!Number.isFinite(total)||total<0||Math.abs(margin)>total)
        return null;
      const wantedWinner=dir(margin);
      const wantedCover=Number.isFinite(spread)?dir(margin+spread):null;
      const wantedTotal=Number.isFinite(line)?dir(total-line):null;
      let best=null,cost=Infinity;
      for (const p of actualPairs) {
        const distanceTotal=Math.abs(p.total-total),distanceMargin=Math.abs(p.margin-margin);
        // An example should be close as well as consistent. If none is close,
        // leave the example blank instead of showing a conflicting score.
        if (distanceTotal>maxTotalGap||distanceMargin>maxMarginGap||dir(p.margin)!==wantedWinner)continue;
        if (wantedCover!==null&&dir(p.margin+spread)!==wantedCover)continue;
        if (wantedTotal!==null&&dir(p.total-line)!==wantedTotal)continue;
        const loss=(distanceTotal/totalScale)**2+(distanceMargin/marginScale)**2-p.credit;
        if(loss<cost-EPS){cost=loss;best={home:p.home,away:p.away};}
      }
      return best;
    }
    return {choose};
  }
  return {makeSelector};
});
