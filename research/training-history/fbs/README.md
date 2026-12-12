# FourthDown FBS training-window replay (Dec 12, 2026)

**Recommendation: keep current 2001+ training with seven-season half-life.**
The live main feed used 18,245 game labels, including all 774 settled 2026 FBS-v-FBS games as of this check. No candidate earned a live change; do not remove older raw records. No verified DraftKings receipt is available to claim ATS or O/U hit improvement from these tests.

## Season-forward holdouts, 2023–26

3,172 games, same input rows, model family, recency decay and production pace/fallback rule; only past training *labels* are cut. All-history, feature-era, last 5, 8 and 10 use the same prior-game features/pre-kickoff states. Exact windows contain N prior completed seasons before each test season.

| History | Correct winners on paired picks (all-history vs challenger) | 2026 winner delta | Avg. absolute margin error | Avg. absolute total error |
|---|---:|---:|---:|---:|
| All 2001+ | 2,249 / 3,171 | baseline 554 / 774 | 12.809 | 12.828 |
| Since 2014 | 2,248 vs 2,259 / 3,168 | +1 / 773 | 12.753 | 12.812 |
| Last 10 | 2,249 vs 2,254 / 3,170 | −4 / 774 | 12.749 | 12.811 |
| Last 8 | 2,249 vs 2,262 / 3,171 | +3 / 774 | 12.785 | 12.811 |
| Last 5 | 2,249 vs 2,257 / 3,171 | −5 / 774 | 12.754 | 12.812 |

No-picks excluded from winner comparisons only. Score errors use all 3,172. No winner edge is statistically persuasive using the discordant hit/miss pairs. The same 2026 games are used below for a **sensitivity check**, not independent evidence.

## Update-in-season replay

Three disjoint 2026 blocks starting Sep 28, Oct 26 and Nov 23, using all earlier available season games plus finalized 2026 labels up to eight hours before each fit. A rolling 10-season window includes 2017–26 (2026 partial), and rolling five includes 2022–26.

| History | Correct winners (559 games) | Avg. absolute margin error | Avg. absolute total error |
|---|---:|---:|---:|
| All 2001+ | 392 | 12.289 | 12.766 |
| Since 2014 | 391 | 12.241 | 12.708 |
| Last 10 | 388 | 12.277 | 12.741 |
| Last 5 | 390 | 12.241 | 12.715 |

## Reproduce

Run from the repo root with Python 3.12/scikit-learn 1.8.0 (production requirements). No signups or keys needed.

```bash
python -m pip install -r college/requirements.txt
D=research/training-history/fbs
W=$(mktemp -d)
bash "$D/fetch_fbs_history.sh" "$W/cache"
(cd "$W" && sha256sum -c "$OLDPWD/$D/fbs_history_input_sha256.txt")
PYTHONPATH=".:$D" python -m unittest -v test_fbs_history
PYTHONPATH=. LOKY_MAX_CPU_COUNT=2 python "$D/fbs_history.py" --cache "$W/cache" --output "$W/fbs_history_results_10.json"
PYTHONPATH=. LOKY_MAX_CPU_COUNT=2 python "$D/rolling2026.py" --cache "$W/cache" --output "$W/fbs_history_rolling2026_10.json"
```

Sources: [cfbfastR-data production 2001+ schedule CSVs](https://github.com/sportsdataverse/cfbfastR-data/tree/main/schedules/csv), [SportsDataverse 2014+ matchup input](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/cfb_matchup_features) and [pace drives](https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/espn_cfb_drives). Source revisions can cause checksum drift. Held-out uses season-forward or four-week-cadence training, not an exact reconstruction of the daily live publisher. Public [CollegeFootballData](https://api.collegefootballdata.com/data-availability) goes back to 1869 for scores, but those are not the pre-2001 timed team-ID/advanced-feature coverage required by this experiment. No claim that only 26 seasons of game results exist.
