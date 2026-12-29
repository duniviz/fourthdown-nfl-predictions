"""Research-only connected score and player scenario replay (nflverse PBP, CC BY 4.0).
No production, odds or lock writes. Run from repo root with --data and --out.
"""
import argparse, json, hashlib, re
from pathlib import Path
from collections import defaultdict
import numpy as np
import pandas as pd

DRAWS=10000
COLS='game_id season week season_type home_team away_team play_id posteam defteam fixed_drive qtr play_type pass_attempt rush_attempt sack complete_pass pass_touchdown rush_touchdown passer_player_id rusher_player_id receiver_player_id passing_yards rushing_yards receiving_yards total_home_score total_away_score home_score away_score spread_line total_line'.split()
# Each empirical drive carries actual points for both teams, qualifying scrimmage plays,
# attempts, completions, passing yards, passing TDs, rushes, rushing yards, rushing TDs, sacks.
FIELDS='own other plays attempts completions passing_yards passing_tds carries rushing_yards rushing_tds sacks'.split()
MARKETS={'passing':('attempts','completions','passing_yards','passing_tds'), 'rushing':('carries','rushing_yards','rushing_tds'),'receiving':('targets','receptions','receiving_yards','receiving_tds')}
def seed(x):return int.from_bytes(hashlib.sha256(x.encode()).digest()[:8],'big')
def avg(x,year):
    w=np.array([.85**(len(x)-i-1)*(.5 if r[0]!=year else 1.) for i,r in enumerate(x)])
    return np.average(np.stack([r[2] for r in x]),axis=0,weights=w)
def ingest(path):
    games=[];excluded=0
    for year in range(2021,2027):
        p=pd.read_parquet(path/f'{year}.parquet',columns=COLS)
        p=p[p.season_type.eq('REG') & ((p.week<=16) if year==2026 else True)]
        for gid,g in p.groupby('game_id',sort=False):
            g=g.sort_values('play_id').copy()
            h,a=g.home_team.iloc[0],g.away_team.iloc[0]; week=int(g.week.iloc[0])
            hscore=g.home_score.dropna();ascore=g.away_score.dropna()
            if hscore.empty or ascore.empty:excluded+=1;continue
            hs,aw=int(hscore.iloc[0]),int(ascore.iloc[0])
            hp=g.total_home_score.ffill().fillna(0).to_numpy();ap=g.total_away_score.ffill().fillna(0).to_numpy()
            if hp[-1]!=hs or ap[-1]!=aw:excluded+=1;continue
            g['dh']=np.diff(hp,prepend=0);g['da']=np.diff(ap,prepend=0)
            if g.loc[g.fixed_drive.isna(),['dh','da']].to_numpy().sum()!=0:excluded+=1;continue
            z=g.play_type.isin(['pass','run','qb_kneel','qb_spike'])
            g['plays']=z.astype(int)
            g['attempts']=(z & g.pass_attempt.eq(1)&~g.sack.eq(1)).astype(int)
            g['carries']=(z & g.rush_attempt.eq(1)).astype(int)
            g['sacks']=(z & g.sack.eq(1)).astype(int)
            g['completions']=g.attempts*g.complete_pass.fillna(0)
            g['passing_yards']=g.attempts*g.passing_yards.fillna(0)
            g['passing_tds']=g.attempts*g.pass_touchdown.fillna(0)
            g['rushing_yards']=g.carries*g.rushing_yards.fillna(0)
            g['rushing_tds']=g.carries*g.rush_touchdown.fillna(0)
            g['targets']=g.attempts*g.receiver_player_id.notna()
            g['receptions']=g.completions
            g['receiving_yards']=g.receiving_yards.fillna(0)*g.targets
            g['receiving_tds']=g.passing_tds*g.targets
            drives={h:[],a:[]};bad=False
            for _,d in g[g.fixed_drive.notna()].groupby('fixed_drive',sort=False):
                t=d.posteam.dropna()
                dh,da=int(d.dh.sum()),int(d.da.sum())
                if not len(t):
                    if dh or da:bad=True
                    continue
                t=t.iloc[0]
                if t not in drives or min(dh,da)<0 or max(dh,da)>8:bad=True;break
                # Attribute plays only to actual drive owner; unusual possession changes
                # with counted scrimmage plays are excluded rather than misallocated.
                if d.loc[d.posteam.ne(t),'plays'].sum():bad=True;break
                row=np.r_[[dh,da] if t==h else [da,dh],d[FIELDS[2:]].sum().to_numpy(float)]
                if row[4]>row[3] or row[6]>row[4] or row[9]>row[7] or 6*(row[6]+row[9])>row[0]:bad=True;break
                drives[t].append(row)
            if bad or min(map(len,drives.values()))<4:excluded+=1;continue
            dh,da=np.asarray(drives[h]),np.asarray(drives[a])
            if (dh[:,0].sum()+da[:,1].sum(),da[:,0].sum()+dh[:,1].sum())!=(hs,aw):excluded+=1;continue
            players={}
            for role,identity,mask in [('passing','passer_player_id',g.attempts>0),('rushing','rusher_player_id',g.carries>0),('receiving','receiver_player_id',g.targets>0)]:
                for (t,pid),x in g[mask & g[identity].notna()].groupby(['posteam',identity]):
                    if t not in drives:continue
                    players[(t,str(pid),role)]=x[list(MARKETS[role])].sum().to_numpy(float)
            games.append(dict(year=year,week=week,gid=gid,h=h,a=a,scores=(hs,aw),spread=float(g.spread_line.iloc[0]),total=float(g.total_line.iloc[0]),drives={h:dh,a:da},players=players))
        print('ingested',year,len(games),'excluded',excluded,flush=True)
    return sorted(games,key=lambda g:(g['year'],g['week'],g['gid'])),excluded

def mix_probs(history,year):
    # One historical game receives a recency weight, then every drive in it
    # an equal share, so a high-possession game does not get extra weight.
    w=np.array([.85**(len(history)-i-1)*(.5 if x[0]!=year else 1.) for i,x in enumerate(history)])
    return np.concatenate([x[3] for x in history]),np.concatenate([np.full(len(x[3]),v/len(x[3])) for x,v in zip(history,w/w.sum())])
def draw_team(off,defn,counts,rng,year):
    x,p=mix_probs(off,year);y,q=mix_probs(defn,year)
    rows=np.vstack([x,y]);probs=np.r_[p/2,q/2]
    n=len(counts);width=int(counts.max()); ids=rng.choice(len(rows),size=(n,width),p=probs)
    return (rows[ids]*(np.arange(width)[None,:]<counts[:,None])[:,:,None]).sum(axis=1)
def allocations(count,weights,rng):
    count=np.asarray(count,dtype=int).copy()
    out=[];left=float(sum(weights))
    for w in weights[:-1]:
        draw=rng.binomial(count,min(1.,max(0.,w/max(left,1e-12))))
        out.append(draw);count-=draw;left-=w
    return np.column_stack(out+[count])
def constrained_tds(td,opps,weights,rng):
    remain=opps.copy();out=np.zeros_like(remain)
    for i in range(int(td.max(initial=0))):
        rows=np.where(td>i)[0]
        if not len(rows):break
        p=remain[rows]*np.asarray(weights)[None,:]
        # Players with zero previous TDs still have a modest opportunity-based chance.
        p+=remain[rows]*.01
        c=np.cumsum(p,axis=1); v=rng.random(len(rows))*c[:,-1]
        ind=(c<=v[:,None]).sum(axis=1)
        out[rows,ind]+=1;remain[rows,ind]-=1
    assert np.all(out<=opps) and np.array_equal(out.sum(axis=1),td)
    return out
def distribute_yards(total,opp,weights):
    w=opp*np.asarray(weights)[None,:]
    den=w.sum(axis=1); shares=np.divide(w,den[:,None],out=np.zeros_like(w,dtype=float),where=den[:,None]>0)
    # If prior records contain an exceptionally unusual yardage play with no
    # matching player opportunity, assign it to the explicit other bucket.
    shares[den==0,-1]=1
    return total[:,None]*shares

def player_scenarios(team,draw,prior,year,rng):
    result={}
    for role,markets in MARKETS.items():
        # Candidate identities and shares only from prior appearances on this team.
        rows=[]
        for key,h in prior.items():
            if key=='_clock':continue
            t,pid,r=key
            if t!=team or r!=role or len(h)<3:continue
            last=h[-1]; target=prior['_clock']
            if last[0]*18+last[1] < target-2:continue
            v=avg(h[-5:],year)
            if v[0]>=.3:rows.append((pid,v))
        if not rows:continue
        ids=[p for p,_ in rows]+['OTHER']
        raw=np.stack([v for _,v in rows]);base=raw
        occ=raw[:,0]
        # Retain explicit other share: prior observed starters + new players,
        # no forced reallocation of all volume to named player props.
        ref=draw[:,3 if role in ('passing','receiving') else 7].mean()
        missing=max(.12*ref,ref-occ.sum())
        weights=np.r_[occ,missing]
        if role=='passing':
            attempts=draw[:,3].astype(int); comps=draw[:,4].astype(int)
            comp=allocations(comps,weights,rng);inc=allocations(attempts-comps,weights,rng)
            td=constrained_tds(draw[:,6].astype(int),comp,np.r_[raw[:,3]/np.maximum(raw[:,1],1),.04],rng)
            yards=distribute_yards(draw[:,5],comp,np.r_[np.maximum(raw[:,2]/np.maximum(raw[:,1],1),.1),10.])
            cols=[comp+inc,comp,yards,td]
        elif role=='rushing':
            opp=allocations(draw[:,7].astype(int),weights,rng)
            td=constrained_tds(draw[:,9].astype(int),opp,np.r_[raw[:,2]/np.maximum(raw[:,0],1),.025],rng)
            yards=distribute_yards(draw[:,8],opp,np.r_[np.maximum(raw[:,1]/np.maximum(raw[:,0],1),.1),4.])
            cols=[opp,yards,td]
        else:
            # Catch totals and receiving yards exactly equal the team's pass
            # completions and passing yards. Other includes throwaway targets.
            comps=draw[:,4].astype(int);att=draw[:,3].astype(int)
            cw=np.r_[raw[:,1],max(.12*comps.mean(),comps.mean()-raw[:,1].sum())]
            rec=allocations(comps,cw,rng);uncaught=allocations(att-comps,weights,rng)
            td=constrained_tds(draw[:,6].astype(int),rec,np.r_[raw[:,3]/np.maximum(raw[:,1],1),.04],rng)
            yards=distribute_yards(draw[:,5],rec,np.r_[np.maximum(raw[:,2]/np.maximum(raw[:,1],1),.1),10.])
            cols=[rec+uncaught,rec,yards,td]
        for k,x in enumerate(cols):
            assert np.allclose(x.sum(axis=1),draw[:,{'attempts':3,'completions':4,'passing_yards':5,'passing_tds':6,'carries':7,'rushing_yards':8,'rushing_tds':9,'targets':3,'receptions':4,'receiving_yards':5,'receiving_tds':6}[markets[k]]])
            for i,pid in enumerate(ids[:-1]):
                result[(pid,markets[k])]=(float(base[i,k]),float(x[:,i].mean()))
    return result

def run(games):
    off=defaultdict(list);de=defaultdict(list);pr=defaultdict(list); team_rows=[];player_rows=[]
    # Fixed 50/50 blend, not selected from the holdouts. First 3 years warm up.
    # Build a team-indexed list of players to prevent scanning whole league per game.
    proles=defaultdict(dict)
    from itertools import groupby
    for (year,week),batch in groupby(games,key=lambda g:(g['year'],g['week'])):
        batch=list(batch)
        if year>=2024:
            for g in batch:
                h,a=g['h'],g['a'];gid=g['gid'];hs,aw=g['scores']
                if min(len(off[h]),len(off[a]),len(de[h]),len(de[a]))<4:continue
                rng=np.random.default_rng(seed(gid))
                hh,ha=off[h][-12:],off[a][-12:]; dh,da=de[h][-12:],de[a][-12:]
                # Shared drive count residual: one game environment; small side-specific variation.
                n_h=.5*(np.mean([len(x[3]) for x in hh])+np.mean([len(x[3]) for x in da]))
                n_a=.5*(np.mean([len(x[3]) for x in ha])+np.mean([len(x[3]) for x in dh]))
                common=rng.normal(0,1.1,DRAWS)
                ns=[np.rint(n+common+rng.normal(0,.7,DRAWS)).clip(4,20).astype(int) for n in [n_h,n_a]]
                x=draw_team(hh,da,ns[0],rng,year);y=draw_team(ha,dh,ns[1],rng,year)
                sh=x[:,0]+y[:,1];sa=y[:,0]+x[:,1]
                assert np.all(sh>=6*(x[:,6]+x[:,9])) and np.all(sa>=6*(y[:,6]+y[:,9]))
                base_h=.5*(avg(hh,year)[0]+avg(da,year)[0])+.6
                base_a=.5*(avg(ha,year)[0]+avg(dh,year)[0])-.6
                # avg history points: def records store points conceded.
                full_h,full_a=sh.mean(),sa.mean()
                team_rows.append(dict(gid=gid,year=year,week=week,actual_h=hs,actual_a=aw,base_h=base_h,base_a=base_a,full_h=full_h,full_a=full_a,line=g['total'],spread=g['spread'],plays_h=x[:,2].mean(),plays_a=y[:,2].mean(),actual_plays_h=g['drives'][h][:,2].sum(),actual_plays_a=g['drives'][a][:,2].sum()))
                for t,draw in [(h,x),(a,y)]:
                    hist=dict(proles[t]);hist['_clock']=year*18+week
                    pred=player_scenarios(t,draw,hist,year,rng)
                    for (tt,pid,role),actual in g['players'].items():
                        if tt!=t:continue
                        for i,m in enumerate(MARKETS[role]):
                            if (pid,m) in pred:
                                b,f=pred[(pid,m)]
                                player_rows.append(dict(gid=gid,year=year,week=week,pid=pid,market=m,actual=actual[i],base=b,full=f))
            print('tested',year,week,'games',len(team_rows),'players',len(player_rows),flush=True)
        # Strictly update after all games in this week were forecast.
        for g in batch:
            h,a=g['h'],g['a'];year,week=g['year'],g['week']
            for t,o,s in [(h,a,g['scores'][0]),(a,h,g['scores'][1])]:
                d=g['drives'][t]
                r=(year,week,np.asarray([s]),d)
                off[t].append(r);de[o].append(r)
            for k,v in g['players'].items():
                pr[k].append((year,week,v));proles[k[0]][k]=pr[k]
    return pd.DataFrame(team_rows),pd.DataFrame(player_rows)

def summarize(t,p,weekly,roster):
    report={'research_only':True,'production_changed':False,'draws':DRAWS,'holdouts':[2024,2025,2026],
            'method':'Empirical drive bootstrap: prior 12 games offense and opponent defensive drives; common possession variation; allocate all opportunities and TDs using recent prior-week player workload. 50% blend predetermined. Independent baseline is simple historical prior average, not production. Game score includes defensive/special-team points recorded within drive; no explicit overtime model. All player rows conditional on an observed opportunity and >=3 prior appearances. Targets include untargeted passes in other bucket approximation. Results are counterfactual, not frozen forecasts.'}
    def calc(a,b,line=None):
        d={'mae':round(float(np.mean(np.abs(a-b))),4),'n':len(a)}
        if line is not None:
            a,b,line=np.asarray(a),np.asarray(b),np.asarray(line);eligible=np.isfinite(line)&(a!=line)&(b!=line)
            d.update(hits=int((((a-line)*(b-line))>0)[eligible].sum()),decisions=int(eligible.sum()))
        return d
    report['team']={};report['player']={}
    for year,g in t.groupby('year'):
        a=g.actual_h+g.actual_a; m=g.actual_h-g.actual_a
        row={}
        for name,bh,ba in [('baseline',g.base_h,g.base_a),('blended',(g.base_h+g.full_h)/2,(g.base_a+g.full_a)/2),('connected',g.full_h,g.full_a)]:
            total=bh+ba;margin=bh-ba
            row[name]={'team_mae':round(float(np.mean(np.r_[abs(bh-g.actual_h),abs(ba-g.actual_a)])),4),'total':calc(a,total,g.line),'margin':calc(m,margin,g.spread),'winner':calc(m,margin,np.zeros(len(g)))}
        report['team'][int(year)]=row
    for (year,m),g in p.groupby(['year','market']):
        report['player'].setdefault(m,{})[int(year)]={name:calc(g.actual,b) for name,b in [('baseline',g.base),('blended',(g.base+g.full)/2),('connected',g.full)]}
    norm=lambda x:re.sub(r'[^a-z0-9]','',str(x).lower())
    roster=pd.read_csv(roster,low_memory=False).dropna(subset=['gsis_id','display_name'])
    ids=defaultdict(set)
    for r in roster.itertuples():ids[norm(r.display_name)].add(r.gsis_id)
    teams=t[t.year==2026].set_index('gid');props=p[p.year==2026].set_index(['gid','pid','market'])
    rows=[];exc=defaultdict(int)
    for w in json.loads(weekly.read_text())['weeks']:
        if w['season']!=2026:continue
        for m in w['markets']:
            for d in m.get('details',[]):
                if d.get('evidence_source')!='official_lock' or d.get('dk_line') is None:continue
                market=m['market'];gid=d['game_id']
                if market in ('game_margin_home','game_total'):
                    if gid not in teams.index:exc['game_not_matched']+=1;continue
                    a=teams.loc[gid]
                    if market=='game_margin_home':b=a.base_h-a.base_a;f=a.full_h-a.full_a;actual=a.actual_h-a.actual_a;line=-float(d['dk_line'])
                    else:b=a.base_h+a.base_a;f=a.full_h+a.full_a;actual=a.actual_h+a.actual_a;line=float(d['dk_line'])
                    if actual!=d['actual']:exc['game_actual_mismatch']+=1;continue
                    adjustment=f-b
                else:
                    candidates=ids[norm(d['label'])]
                    if len(candidates)!=1:exc['ambiguous_player']+=1;continue
                    k=(gid,next(iter(candidates)),market)
                    if k not in props.index:exc['player_unmatched']+=1;continue
                    a=props.loc[k]
                    if isinstance(a,pd.DataFrame) or abs(a.actual-d['actual'])>1e-8:exc['player_actual_mismatch']+=1;continue
                    b=a.base;f=a.full;actual=a.actual;line=float(d['dk_line'])
                    # Conservative bounded residual adjustment, not a claim of an exact
                    # connected replay of the incumbent's proprietary player centers.
                    adjustment=f-b
                rows.append(dict(market=market,actual=actual,line=line,regular=d['regular'],ml=d['ml'],connected=f,blend_regular=d['regular']+.5*adjustment,blend_ml=d['ml']+.5*adjustment))
    r=pd.DataFrame(rows);report['saved_line_exclusions']=dict(exc);report['saved_line']={}
    for m,g in r.groupby('market'):
        z=g[g.actual!=g.line]
        report['saved_line'][m]={'paired_rows':len(g),'pushes':len(g)-len(z),**{name:calc(z.actual,z[name],z.line) for name in ['regular','ml','blend_regular','blend_ml','connected']}}
    return report

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--data',type=Path,required=True);a.add_argument('--out',type=Path,required=True);a.add_argument('--weekly',type=Path,default=Path('data/weekly-card-comparison.json'));a.add_argument('--roster',type=Path,required=True);args=a.parse_args()
    games,excluded=ingest(args.data); t,p=run(games)
    result=summarize(t,p,args.weekly,args.roster);result.update(source_games=len(games),excluded_games=excluded)
    args.out.write_text(json.dumps(result,indent=2)+'\n')
