# Combined NFL totals signals — 2026-12-27 research only

Input exports from separately prior-only QBR, field-goal opportunity, pace, prior team penalties and fourth-down studies. Their origins and replay methods are in the individual research reports (#789, #788, QBR study, contextual totals #787 and penalty/referee #790). The JSON report records SHA256 of all input exports.

No live adjustments, no model/lock/grade changes. Predeclared 145 configurations on the exact common 216 2023 game sample only; holdouts 203/211/173 in 2024/25/26 (584 non-push). Control rich Ridge 289/584, selected best 2023 pair 289/584, selected QBR+FG 284/584, fixed full QBR alone 302/584, fixed full QBR+FG 304/584. QBR-only MAE 10.454, full pair 10.503. Both full candidates 26/60 exact Regular and 17/43 ML hits, baseline 23/60 and 17/43. Do not promote the tuned mix or infer independent validation from the fixed pair; prior standalone studies already inspected the holdout years. No use of actual referees, observed weather, untimestamped injuries, or market as a feature.

Run study.py with prior-only game-aligned exports using options --qbr (QBR JSON with rows and verified archive), --fg (FG CSV), --context (pace context CSV), --officials (prior team penalty CSV), --fourth (fourth-down CSV), --output. This script validates duplicate identities and exact score/line matches before combining residuals.
