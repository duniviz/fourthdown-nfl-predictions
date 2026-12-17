"""Weekly self-learning corrections with chronological validation and fail-closed promotion.

Uses only timestamped pregame forecasts and completed prior weeks, preferring
the frozen game-day lock when one is available.
Adjusts current forecasts only when a market has demonstrated lower walk-forward MAE.
"""
import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from live.game_pregame_observations import dt

MIN_TRAIN=16
MIN_TEST=12
PRIOR=50.0
MAX_CORRECTION=3.0

def fit(history):
    return max(-MAX_CORRECTION,min(MAX_CORRECTION,sum(history)/(len(history)+PRIOR))) if len(history)>=MIN_TRAIN else 0.0

def evaluate(archive,schedules,target_season,target_week,official_locks=None):
    completed={str(g['game_id']):g for g in schedules if g.get('home_score') is not None and g.get('away_score') is not None}
    observations={}
    # Preserve first-published forecasts as a fallback, but prefer a valid
    # frozen pregame lock so learning grades the forecast preserved for game day.
    for g in archive:
        gid=str(g.get('game_id',''))
        published=dt(g.get('published_at_utc'))
        kickoff=dt(g.get('kickoff_utc'))
        if gid and published and kickoff and published<kickoff and gid not in observations:
            observations[gid]=g
    for lock in official_locks or []:
        if not isinstance(lock,dict) or lock.get('lock_status') not in ('official','forecast_only','last_available','early_pregame'):continue
        gid=str(lock.get('game_id',''))
        published=dt(lock.get('forecast_at_utc'))
        kickoff=dt(lock.get('kickoff_utc'))
        captured=dt(lock.get('captured_at_utc'))
        if (not gid or not published or not kickoff or not captured or published>=kickoff
                or captured>=kickoff or gid not in completed):continue
        try:
            margin=float(lock['projected_margin_home']);total=float(lock['projected_total'])
            season=int(lock['season']);week=int(lock['week'])
        except (KeyError,ValueError,TypeError):continue
        observations[gid]={**lock,'published_at_utc':published.isoformat(),
            'projected_margin_home':margin,'projected_total':total,'season':season,'week':week}
    grouped=defaultdict(list)
    for g in observations.values():
        gid=str(g.get('game_id',''))
        if gid not in completed:continue
        published=dt(g.get('published_at_utc'))
        kickoff=dt(g.get('kickoff_utc'))
        if not published or not kickoff or published>=kickoff:continue
        try:
            season,week=int(g['season']),int(g['week'])
            if (season,week)>=(target_season,target_week):continue
            actual=completed[gid]
            margin=float(actual['home_score'])-float(actual['away_score'])
            total=float(actual['home_score'])+float(actual['away_score'])
            grouped[(season,week)].append((float(g['projected_margin_home']),float(g['projected_total']),margin,total))
        except (ValueError,KeyError,TypeError):continue
    histories={'margin':[],'total':[]}
    trials={'margin':[],'total':[]}
    for key in sorted(grouped):
        corrections={name:fit(histories[name]) for name in histories}
        for pm,pt,am,at in grouped[key]:
            for name,pred,actual in [('margin',pm,am),('total',pt,at)]:
                if len(histories[name])>=MIN_TRAIN:
                    trials[name].append((abs(actual-pred),abs(actual-pred-corrections[name])))
        for pm,pt,am,at in grouped[key]:
            histories['margin'].append(am-pm)
            histories['total'].append(at-pt)
    decision={}
    for name in ('margin','total'):
        comparisons=trials[name]
        base=sum(x for x,_ in comparisons)/len(comparisons) if comparisons else None
        learned=sum(y for _,y in comparisons)/len(comparisons) if comparisons else None
        enabled=(len(comparisons)>=MIN_TEST and learned is not None and learned+0.05<base)
        decision[name]={'enabled':enabled,'adjustment':round(fit(histories[name]),3) if enabled else 0.,
                        'walkforward_games':len(comparisons),'baseline_mae':round(base,3) if base is not None else None,
                        'learner_mae':round(learned,3) if learned is not None else None}
    return decision

def comparison_runtime(runtime, season, week, schedule_loader):
    """Refit only when the weekly promotion artifact cannot cover this slate."""
    from live.game_ml_runtime import missing_markets,with_comparison_models
    if not missing_markets(runtime, season, week):
        return runtime
    try:
        from tools.train_deployable_game_ml import fit_models
        fitted = fit_models(schedule_loader(list(range(2016, season + 1))).to_dicts(), season, week)
        return with_comparison_models(runtime, fitted, season, week)
    except Exception as exc:
        # Missing provider/training data must not stop the Regular forecast.
        print(f'::warning::NFL ML comparison refit unavailable ({type(exc).__name__}): {exc}')
        return runtime


def comparison_window(game, now, locked_ids):
    kickoff = dt(game.get('kickoff_utc'))
    return (str(game.get('game_id')) not in locked_ids
            and kickoff is not None and now < kickoff - timedelta(minutes=15))


def main():
    import nflreadpy as nfl
    live_path=Path('data/live-v2.json')
    live=json.loads(live_path.read_text())
    season,week=int(live['season']),int(live['week'])
    archive=json.loads(Path('data/v2-history.json').read_text()).get('games',[])
    locks=json.loads(Path('data/game-official-pregame-locks.json').read_text()).get('records',[]) if Path('data/game-official-pregame-locks.json').exists() else []
    seasons=sorted({int(g['season']) for g in archive if int(g['season'])<=season})
    schedules=[g for s in seasons for g in nfl.load_schedules([s]).to_dicts()]
    decision=evaluate(archive,schedules,season,week,locks)
    from live.game_ml_runtime import load_runtime,apply
    game_ml=load_runtime()
    locked={str(r['game_id']) for r in locks if r.get('game_id')
            and r.get('lock_status') in ('official','forecast_only','last_available')}
    now=datetime.now(timezone.utc)
    comparison=(comparison_runtime(game_ml, season, week, nfl.load_schedules)
                if any(comparison_window(g, now, locked) for g in live['games']) else game_ml)
    now=datetime.now(timezone.utc)
    fresh_comparisons=0
    for game in live['games']:
        if game.get('weekly_learning'):continue
        margin=float(game['projected_margin_home'])+decision['margin']['adjustment']
        total=max(1.,float(game['projected_total'])+decision['total']['adjustment'])
        home=max(0.,(total+margin)/2);away=max(0.,(total-margin)/2)
        game.update(projected_home_score=round(home,1),projected_away_score=round(away,1),
                    projected_margin_home=round(home-away,2),projected_total=round(home+away,2),
                    predicted_winner=game['home'] if home>away else game['away'],
                    weekly_learning={'version':'bias-v1','margin_adjustment':decision['margin']['adjustment'],
                                     'total_adjustment':decision['total']['adjustment']})
        apply(game,comparison if comparison_window(game, now, locked) else game_ml)
        markets=game.get('game_ml_shadow',{}).get('markets',{})
        fresh_comparisons+=any(m.get('source')=='fresh_comparison_refit' for m in markets.values())
    live['weekly_learning']={'method':'chronological_shrunk_residual','validation':decision,
                             'note':'Validated margin and total bias corrections only; ATS/total probabilities are not calibrated.'}
    live_path.write_text(json.dumps(live,indent=2)+'\n')
    Path('data/game-learning-status.json').write_text(json.dumps({'season':season,'week':week,'validation':decision},indent=2)+'\n')
    print(f'NFL ML comparison-only refit: {fresh_comparisons} unlocked pregame games')
    print(json.dumps(decision,indent=2))
if __name__=='__main__':main()
