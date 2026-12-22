const assert=require('node:assert/strict');
const {create,prune}=require('../assets/fd-nfl-expanded-margin');
const now=Date.parse('2026-12-22T15:00:00Z');
const live={season:2026,week:16,generated_at_utc:'2026-12-22T14:30:00Z',games:[{game_id:'2026_16_NE_KC',home:'KC',away:'NE',season:2026,week:16,kickoff_utc:'2026-12-22T18:00:00Z'}]};
const feed={schema_version:1,status:'verified_future_slate',target_season:2026,target_week:16,generated_at_utc:'2026-12-22T14:45:00Z',source_forecast_at_utc:'2026-12-22T14:00:00Z',model:'research_efficiency_ridge_v1',minimum_lead_minutes:30,source_commit:'a'.repeat(40),games:[{game_id:'2026_16_NE_KC',home:'KC',away:'NE',kickoff_utc:'2026-12-22T18:00:00Z',projected_margin_home:6.8,forecast_at_utc:'2026-12-22T14:40:00Z',training_rows:100,pbp_prior_coverage:1}]};
const label=t=>t==='KC'?'Chiefs':'Patriots';
const p={...live.games[0],home:'Chiefs',away:'Patriots'};
const fixture=(f=feed,l=live,g=p,t=now)=>create(f,l,label)(g,t);
assert.match(fixture(),/Chiefs by 6\.8 pts/);
assert.match(fixture(),/Research only/);
const changeRow=(o)=>({...feed,games:[{...feed.games[0],...o}]});
assert.match(fixture(changeRow({projected_margin_home:-6.1})),/Patriots by 6\.1 pts/);
assert.match(fixture(changeRow({projected_margin_home:0})),/Projected tie/);
assert.match(fixture(changeRow({pbp_prior_coverage:.6})),/Chiefs by 6\.8 pts/);
assert.match(fixture(changeRow({projected_margin_home:0.01})),/Chiefs by &lt;0\.1 pts/);
for(const f of [null,{}, {...feed,target_week:15},{...feed,target_season:2025},{...feed,model:'other'},{...feed,status:'other'},{...feed,minimum_lead_minutes:0},{...feed,source_commit:undefined},{...feed,source_commit:'q'.repeat(40)},{...feed,source_commit:'a'.repeat(39)},changeRow({training_rows:0}),changeRow({training_rows:1.1}),changeRow({training_rows:'100'}),changeRow({pbp_prior_coverage:0.59}),changeRow({pbp_prior_coverage:NaN}),changeRow({pbp_prior_coverage:'0.9'}),changeRow({pbp_prior_coverage:1.1}),{...feed,games:[]},{...feed,games:[...feed.games,...feed.games]}, {...feed,source_forecast_at_utc:'2026-12-18T10:00:00Z'},{...feed,source_forecast_at_utc:'2026-12-22T14:31:00Z'},{...feed,generated_at_utc:'2026-12-22T15:01:00Z'}, {...feed,generated_at_utc:'2026-12-22T17:31:00Z'},changeRow({projected_margin_home:null}),changeRow({projected_margin_home:'6.8'}),changeRow({projected_margin_home:NaN}),changeRow({home:'NE'}),changeRow({away:'KC'}),changeRow({game_id:'other'}),changeRow({forecast_at_utc:'2026-12-22T13:59:00Z'}),changeRow({forecast_at_utc:'2026-12-22T14:46:00Z'}),changeRow({kickoff_utc:'2026-12-22T18:01:00Z'})]){
 assert.equal(fixture(f),'');
}
assert.equal(fixture(feed, live, p, Date.parse(p.kickoff_utc)),'');
assert.equal(fixture(feed, live, {...p,away:'Jets'}),'');
assert.equal(fixture(feed, live, {...p,week:15}),'');
assert.equal(fixture(feed, {...live,games:[...live.games,...live.games]}),'');
let n=0;const dom={querySelectorAll:()=>[{getAttribute:()=>String(now),remove:()=>n++},{getAttribute:()=>String(now+1),remove:()=>n++}]};
prune(dom,now);assert.equal(n,1);
console.log('Expanded NFL margin fixture tests passed');
