"""Archived Prediction Tracker opening versus a fixed blend, research only."""
import urllib.request as u, collections, concurrent.futures as cf, csv, io, gzip, datetime, re, statistics, json, subprocess
def get(url):
 if url.startswith("https://www.thepredictiontracker.com/"):
  return subprocess.check_output(["curl","-fLsS","--retry","2","--max-time","12",url]).decode("utf-8-sig")
 for attempt in range(3):
  try:
   with u.urlopen(url,timeout=25) as f: b=f.read()
   return (gzip.decompress(b) if url.endswith('.gz') else b).decode("utf-8-sig")
  except OSError:
   if attempt==2: raise
from college import pace
from college import project as f
D='https://github.com/sportsdataverse/sportsdataverse-data/releases/download/espn_cfb_drives/drives_{}.csv.gz'
T='https://www.thepredictiontracker.com/ncaa{}.csv'
years=(2023,2024,2025)
def norm(n):
 n=re.sub(r'[^a-z0-9 ]','',n.lower()).strip()
 n=re.sub(r'\bst\b','state',n)
 return {'miami florida':'miami','miami fl':'miami','miami ohio':'miami oh','nc state':'north carolina state','louisiana lafayette':'louisiana','ul lafayette':'louisiana','ul monroe':'louisiana monroe','ulm':'louisiana monroe','texas san antonio':'utsa','central florida':'ucf','south florida':'usf','southern mississippi':'southern miss','pitt':'pittsburgh','connecticut':'uconn','massachusetts':'umass','brigham young':'byu','southern california':'usc','mississippi':'ole miss','appalachian state':'app state','florida international':'fiu','sam houston state':'sam houston'}.get(n,n)
def join(games,raw):
 lookup=collections.defaultdict(list)
 for g in games:
  if not g.scores: continue
  h,a=norm(g.home),norm(g.away)
  lookup[h,a,*g.scores].append((g.id,1));lookup[a,h,*g.scores[::-1]].append((g.id,-1))
 found=collections.defaultdict(list)
 for r in csv.DictReader(io.StringIO(raw)):
  op,cl,h,a=map(f.number,(r['lineopen'],r['line'],r['hscore'],r['vscore']))
  if op is None or abs(op)>60 or h is None or a is None:continue
  m=lookup[norm(r['Home']),norm(r['Road']),h,a]
  if len(m)==1:
   id,s=m[0];found[id].append((s*op,None if cl is None else s*cl))
 return {id:v[0] for id,v in found.items() if len(v)==1}
def measure(rows):
 ans={}
 for i,label in enumerate(('opening','regular','pace','blend50','closing')):
  data=[(a,b,z[i]) for a,b,z in rows if z[i] is not None]
  n=len(data); ats=[((m-cl)*(a-cl),m,cl,a) for a,cl,m in data if cl is not None]
  ans[label]=[n,sum(a*m>0 for a,_,m in data),round(statistics.mean(abs(a-m) for a,_,m in data),4),sum(m==0 for a,_,m in data),[sum(v>0 for v,*_ in ats),sum(v<0 for v,*_ in ats),sum(a==cl and m!=cl for v,m,cl,a in ats),sum(m==cl for v,m,cl,a in ats)]]
 return ans
def sched(y):return f.load_games(get(f.SCHEDULE.format(season=y)),y)
def main():
    with cf.ThreadPoolExecutor(max_workers=14) as pool:
     sj=[pool.submit(sched,y) for y in range(f.FIRST_SEASON,2026)]
     dj=[pool.submit(get,D.format(y)) for y in range(2014,2026)]
     tj={y:pool.submit(get,T.format(y)) for y in years}
     aj=pool.submit(f.load_advanced,range(2014,2026))
     gs=[g for j in sj for g in j.result()]
     match={g.id:{g.home_id,g.away_id} for g in gs}
     ms={y:join([g for g in gs if g.season==y],j.result()) for y,j in tj.items()}
     print('matches',[(y,len(x)) for y,x in ms.items()],flush=True)
     ds={g:v for j in dj for g,v in pace.parse_drives(j.result(),match).items()}
     adv=aj.result()
    now=datetime.datetime.now(datetime.timezone.utc)
    sp=pace.pace_by_game(gs,ds,now,f.FINAL_GUARD)
    rows=[r for r in f.features(gs,now,adv) if r[0].scores is not None]
    allr=[]
    for y in years:
     train=[r for r in rows if r[0].season<y]
     hold=[r for r in rows if r[0].season==y and r[0].id in ms[y] and r[0].id in sp]
     m=f.train(pace.extend(train,sp))
     preds=f.predict(m,pace.extend(hold,sp))
     rs=[]
     for (g,x,reg),pred in zip(hold,preds,strict=True):
      op,cl=ms[y][g.id]
      raw=f.prediction(pred)['home_margin']
      rs.append((g.scores[0]-g.scores[1],cl,(op,f.prediction(reg)['home_margin'],raw,(op+raw)/2,cl)))
     allr+=rs
     print(y,json.dumps(measure(rs)),flush=True)
    print('pooled',json.dumps(measure(allr)),flush=True)


if __name__=="__main__":
    main()
