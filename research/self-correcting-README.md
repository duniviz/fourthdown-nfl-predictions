# Self-correcting game research (not production)
The daily research-only job reads frozen incumbent forecasts and independently saved finals. Models are capped error corrections, not independent game forecasts or promoted weights. A fixed bias shrinkage, ridge, boosted residual and equal-model blend are compared on identical available games. Training only sees results after a conservative eight-hour final guard, and before the next prediction cutoff. An insufficient training sample abstains. The NCAAF historical seed uses out-of-sample prior-season proxy forecasts and is explicitly different from learning on actual frozen live cards. It is only scored prospectively, never retroactively.

Historical results in `lab/data/self-correcting-history.json` are dated, reproducible proxy comparisons, not saved live bets. The baseline model code fits only earlier seasons, while the residual correction updates monthly on earlier available results. The NFL score-history Ridge is not today's expanded margin model; men's basketball history lacks the live dated Torvik overlay. Raw game inputs are from the existing free nflverse and sportsdataverse/college model sources, with input SHA256s in the report. The historical forecast count is out-of-sample baseline rows; residual holdout count excludes initial warm-up. No odds were reconstructed for history.

To regenerate on a trusted local machine from the repository root:

```
python -m research.prepare_self_correcting_inputs --cache /tmp/fd-residual-inputs --as-of 2026-12-22T18:30:00+00:00
python -m research.self_correcting_historical nfl --cache /tmp/fd-residual-inputs
python -m research.self_correcting_historical ncaaf --cache /tmp/fd-residual-inputs
python -m research.self_correcting_historical ncaam --cache /tmp/fd-residual-inputs
```

Live research runs only write the two Lab JSONs; production projections, locks, history, odds, and promotion settings are untouched. A research snapshot is saved once per game-market, within 24 hours before kickoff, using the then-current verified DraftKings line. Later changes do not overwrite it. It is a separate early research forecast, not an official lock. Final comparisons are published only when an independently matched final exists.
