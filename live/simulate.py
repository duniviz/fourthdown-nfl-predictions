"""Reproducible 10,000-draw exploratory simulations of published NFL forecasts.

Distributions are assumptions pending historical calibration. No betting edges
or calibrated probabilities are claimed.
"""
import json
import math
import random
import hashlib
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from college.score_draw_summary import summary

DRAWS=10000
# Keep all draws for simulation statistics, but publish a compact empirical
# quantile grid for browser-side threshold exploration (max 501 points).
PUBLISHED_QUANTILES=501

def compact_draws(values):
    ordered=sorted(values)
    if len(ordered)<=PUBLISHED_QUANTILES:
        return [round(v,1) for v in ordered]
    return [round(ordered[round(i*(len(ordered)-1)/(PUBLISHED_QUANTILES-1))],1) for i in range(PUBLISHED_QUANTILES)]

# Integer markets need discrete outcomes: an NFL player cannot record 0.4
# receptions or 1.7 touchdowns. These are exploratory assumptions, not
# historically calibrated probability distributions.
COUNT_STATS={"attempts","completions","carries","receptions"}
TD_STATS={"passing_tds","rushing_tds","receiving_tds","interceptions"}

def poisson_draw(rng, rate):
    # Exact inverse-CDF method for typical NFL TD/INT rates.
    if rate<=0: return 0
    if rate>20:
        return max(0,round(rng.gauss(rate,math.sqrt(rate))))
    threshold=math.exp(-rate)
    product=1.0
    k=0
    while product>threshold:
        product*=rng.random()
        k+=1
    return k-1

def player_draws(rng,stat_key,mu,sigma):
    if stat_key in TD_STATS:
        return [poisson_draw(rng,mu) for _ in range(DRAWS)]
    if stat_key in COUNT_STATS:
        return [max(0,round(rng.gauss(mu,sigma))) for _ in range(DRAWS)]
    # Yardage is continuous and right-skewed.
    shape=max(.25,(mu/max(1,sigma))**2)
    scale=mu/shape if mu else 0
    return [rng.gammavariate(shape,scale) if mu else 0 for _ in range(DRAWS)]

def unique_mode(values):
    frequencies=Counter(values).most_common(2)
    return frequencies[0][0] if frequencies and (len(frequencies)==1 or frequencies[0][1]>frequencies[1][1]) else None

def quantile(values,p):
    v=sorted(values)
    return round(v[min(len(v)-1,max(0,int(p*(len(v)-1))))],1)

def game_quote(game, odds):
    """Find the same matchup and kickoff; never borrow another game's line."""
    kickoff=game.get("kickoff_utc")
    try:
        target=datetime.fromisoformat(str(kickoff).replace("Z","+00:00"))
    except (TypeError,ValueError):
        return None
    matches=[]
    for q in odds:
        if q.get("bookmaker")!="draftkings" or q.get("home")!=game.get("home") or q.get("away")!=game.get("away"):
            continue
        try:
            start=datetime.fromisoformat(str(q.get("commence_time")).replace("Z","+00:00"))
        except (TypeError,ValueError):
            continue
        if abs((start-target).total_seconds())<=3600:
            matches.append(q)
    return max(matches,key=lambda q:str(q.get("updated_at_utc") or "")) if matches else None

def valid_line(value):
    try:
        if value is None or value=="": return None
        v=float(value)
        return v if math.isfinite(v) else None
    except (ValueError,TypeError):
        return None

def simulate_games(games, odds=()):
    output=[]
    for game in games:
        home=float(game["projected_home_score"])
        away=float(game["projected_away_score"])
        seed=int(hashlib.sha256(str(game["game_id"]).encode()).hexdigest()[:16],16)
        rng=random.Random(seed)
        # Restore the post-band and then pre-band score centers. The sum of
        # both common shifts uses the original integer-margin draw stream.
        from live.publish_regular_qbr import unshift
        from live.publish_regular_ppp import unshift as unshift_ppp
        qbr_total,qbr_home,qbr_away,ppp_delta=unshift_ppp(game) if game.get("regular_ppp_calibration") is not None else (game.get("projected_total"),home,away,0.0)
        pre_ppp={**game,"projected_total":qbr_total,"projected_home_score":qbr_home,"projected_away_score":qbr_away}
        post_band_total,post_band_home,post_band_away,qbr_delta=unshift(pre_ppp) if game.get("regular_qbr_calibration") is not None else (qbr_total,qbr_home,qbr_away,0.0)
        base_home,base_away,shift=post_band_home,post_band_away,(qbr_delta+ppp_delta)/2
        meta=game.get("regular_total_calibration")
        if isinstance(meta,dict) and meta.get("version")=="regular-total-band-v1":
            bh,ba,delta,total=(meta.get(k) for k in ("base_home_score","base_away_score","delta","base_total"))
            if (all(type(v) in (int,float) and math.isfinite(v) for v in (bh,ba,delta,total))
                    and min(bh,ba)>=0 and abs(delta)<=4.0
                    and abs(post_band_home-round(bh+delta/2,1))<1e-8
                    and abs(post_band_away-round(ba+delta/2,1))<1e-8
                    and abs(post_band_total-(total+delta))<0.011):
                base_home,base_away,shift=bh,ba,(delta+qbr_delta+ppp_delta)/2
            else:
                raise ValueError("Invalid Regular total calibration evidence for "+str(game.get("game_id")))
        # Independent stochastic round of the common score shift; the original
        # RNG stream and every sampled integer scoring margin stay identical.
        shift_rng=random.Random(seed ^ 0x6F4A54B3)
        home_scores=[];away_scores=[];totals=[];margins=[]
        wins=ties=0
        for _ in range(DRAWS):
            # Shared pace/game environment introduces positive scoring correlation.
            pace=rng.gauss(0,3.0)
            h=max(0,round(rng.gauss(base_home+pace,10.0)))
            a=max(0,round(rng.gauss(base_away+pace,10.0)))
            if shift:
                common=math.floor(shift)+(shift_rng.random()<shift-math.floor(shift))
                common=max(common,-min(h,a))
                h+=common
                a+=common
            home_scores.append(h);away_scores.append(a);totals.append(h+a);margins.append(h-a)
            wins+=h>a
            ties+=h==a
        quote=game_quote(game,odds)
        market={}
        raw_counts={"winner":{"home":wins,"away":DRAWS-wins-ties,"push":ties}}
        if quote:
            total_line=valid_line(quote.get("total"))
            home_spread=valid_line(quote.get("home_spread"))
            if total_line is not None:
                raw_counts["total"]={"over":sum(v>total_line for v in totals),
                    "under":sum(v<total_line for v in totals),"push":sum(v==total_line for v in totals)}
                market.update(dk_total=total_line,
                    over_cover_pct=round(100*sum(v>total_line for v in totals)/DRAWS,1),
                    under_cover_pct=round(100*sum(v<total_line for v in totals)/DRAWS,1),
                    total_push_pct=round(100*sum(v==total_line for v in totals)/DRAWS,1))
            if home_spread is not None:
                raw_counts["spread"]={"home":sum(v+home_spread>0 for v in margins),
                    "away":sum(v+home_spread<0 for v in margins),"push":sum(v+home_spread==0 for v in margins)}
                market.update(dk_home_spread=home_spread,
                    home_cover_pct=round(100*sum(v+home_spread>0 for v in margins)/DRAWS,1),
                    away_cover_pct=round(100*sum(v+home_spread<0 for v in margins)/DRAWS,1),
                    spread_push_pct=round(100*sum(v+home_spread==0 for v in margins)/DRAWS,1))
            market["dk_quote_updated_at_utc"]=quote.get("updated_at_utc")
            market["dk_quote_kickoff_utc"]=quote.get("commence_time")
            for field in ("home_spread","total"):
                market[field+"_verified_at_utc"]=quote.get(field+"_last_verified_at_utc") or quote.get("updated_at_utc")
                market[field+"_observed_at_utc"]=(quote.get(field+"_observed_at_utc") or
                                                  quote.get("observed_at_utc") or quote.get("updated_at_utc"))
        output.append(dict(game_id=game["game_id"],home=game["home"],away=game["away"],
            kickoff_utc=game.get("kickoff_utc"),forecast_points=[home,away],raw_counts=raw_counts,
            simulations=DRAWS,score_draw_summary=summary(list(zip(home_scores,away_scores))),home_win_pct=round(wins/DRAWS*100,1),
            away_win_pct=round((DRAWS-wins-ties)/DRAWS*100,1),
            tie_pct=round(ties/DRAWS*100,1),
            home_score_median=quantile(home_scores,.5),away_score_median=quantile(away_scores,.5),
            total_median=quantile(totals,.5),total_p10=quantile(totals,.1),
            total_p90=quantile(totals,.9),margin_home_p10=quantile(margins,.1),
            margin_home_p90=quantile(margins,.9),**market))
    return output

def simulate_players(players):
    output=[]
    for player in players:
        if player.get("stat_key")=="anytime_td":
            probability=max(0,min(1,float(player.get("projection_probability") or 0)))
            seed=int(hashlib.sha256((str(player.get("game_id"))+str(player.get("player_id"))+"anytime_td").encode()).hexdigest()[:16],16)
            rng=random.Random(seed)
            vals=[1 if rng.random()<probability else 0 for _ in range(DRAWS)]
            output.append(dict(game_id=player.get("game_id"),player_id=player.get("player_id"),
                stat_key="anytime_td",player=player.get("player"),simulations=DRAWS,
                mean_projection=round(probability*100,1),anytime_td_probability=round(probability*100,1),
                sorted_draws=compact_draws(vals)))
            continue
        stat_key=str(player.get("stat_key") or "")
        mu=max(0,float(player.get("projection") or 0))
        sigma=max(.25,float(player.get("uncertainty") or player.get("uncertainty_yards") or mu*.5))
        seed=int(hashlib.sha256((str(player.get("game_id"))+str(player.get("player_id"))+stat_key).encode()).hexdigest()[:16],16)
        rng=random.Random(seed)
        vals=player_draws(rng,stat_key,mu,sigma)
        entry=dict(game_id=player.get("game_id"),player_id=player.get("player_id"),
            stat_key=stat_key,player=player.get("player"),
            simulations=DRAWS,mean_projection=round(mu,1),median=quantile(vals,.5),
            p10=quantile(vals,.1),p90=quantile(vals,.9))
        line=player.get("dk_line")
        if line is not None and line!="" and math.isfinite(float(line)):
            threshold=float(line)
            entry["dk_line"]=threshold
            entry["over_pct"]=round(100*sum(x>threshold for x in vals)/DRAWS,1)
            entry["under_pct"]=round(100*sum(x<threshold for x in vals)/DRAWS,1)
            entry["push_pct"]=round(100*sum(x==threshold for x in vals)/DRAWS,1)
        entry["sorted_draws"]=compact_draws(vals)
        if stat_key in COUNT_STATS: entry["mode"]=unique_mode(vals)

        # Research ML candidates currently provide alternate yardage point estimates,
        # but no model-specific residual distribution. Reuse the current model's
        # uncertainty width while centering the same outcome distribution on the ML
        # candidate, and label this basis in the published feed for transparency.
        shadow=player.get("player_ml_shadow") or {}
        candidate=shadow.get("candidate")
        if candidate is not None:
            try:
                ml_mu=float(candidate)
            except (TypeError,ValueError):
                ml_mu=float("nan")
            if math.isfinite(ml_mu) and ml_mu>=0:
                ml_seed=int(hashlib.sha256((str(player.get("game_id"))+str(player.get("player_id"))+stat_key+"|ml-candidate").encode()).hexdigest()[:16],16)
                ml_rng=random.Random(ml_seed)
                ml_vals=player_draws(ml_rng,stat_key,ml_mu,sigma)
                entry.update(ml_candidate_projection=round(ml_mu,1),
                    ml_simulations=DRAWS,ml_uncertainty_basis="shared_current_model_width",
                    ml_median=quantile(ml_vals,.5),ml_p10=quantile(ml_vals,.1),ml_p90=quantile(ml_vals,.9),
                    ml_sorted_draws=compact_draws(ml_vals))
                if stat_key in COUNT_STATS: entry["ml_mode"]=unique_mode(ml_vals)
        output.append(entry)
    return output

def main():
    forecast=json.loads(Path("data/live-v2.json").read_text())
    games=forecast["games"]
    player_feed=json.loads(Path("data/player-research.json").read_text())
    players=player_feed["players"]
    try:
        odds=json.loads(Path("data/dk-game-odds.json").read_text()).get("games",[])
    except (OSError,ValueError):
        odds=[]
    result=dict(forecast_generated_at_utc=forecast.get("generated_at_utc"),
        player_forecast_generated_at_utc=player_feed.get("generated_at_utc"),simulations=DRAWS,
        status="exploratory_uncalibrated",distribution_note="Correlated Gaussian game scores, gamma yardage, discrete count and Poisson TD/INT simulations; historical calibration pending",
        games=simulate_games(games,odds),players=simulate_players(players))
    result["generated_at_utc"]=datetime.now(timezone.utc).isoformat()
    Path("data/simulations.json").write_text(json.dumps(result,separators=(",",":"))+"\n")
    print(f"Simulated {len(result['games'])} games and {len(result['players'])} player markets {DRAWS} times each")
if __name__=="__main__": main()

