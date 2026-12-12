/* The NFL version uses prior completed NFL score combinations only. */
(function (root, factory) {
  if (typeof module === 'object' && module.exports)
    module.exports = factory(require('./fd-historical-scoreline'),require('./fd-nfl-scoreline-counts'));
  else root.FDNFLPlausibleScore = factory(root.FDHistoricalScoreline,root.FDNFLScorelineCounts);
})(typeof globalThis !== 'undefined' ? globalThis : this, function (helper, counts) {
  'use strict';
  return helper.makeSelector(counts);
});
