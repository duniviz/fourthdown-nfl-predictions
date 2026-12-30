import copy,os,unittest
from datetime import timedelta
from unittest.mock import patch
from test_regular_ppp_total import fixture,NOW,KICK,GID
from live.publish_regular_ppp import prepare
from research.select_combined_total import apply,valid_selection,MODEL,corrected
from tools.weekly_card_comparison import batch_value
from live.game_simulation_receipts import selected

def rows():
    live,s,p=fixture();assert prepare(live,s,p,[],NOW)==1
    g=live["games"][0]
    adv={k:g[k] for k in ("game_id","home","away","season","week","kickoff_utc")}
    adv.update(model_total=52.0,training_games=1600,trained_before=[2026,16],generated_at_utc=(NOW-timedelta(hours=4)).isoformat(),
       published_at_utc=(NOW-timedelta(hours=3)).isoformat(),artifact_commit="a"*40,artifact_sha256="b"*64)
    batch=[]
    for m,raw in [("game_total",48.123),("game_margin_home",4.1)]:
        batch.append(dict(game_id=GID,player_id="GAME",market=m,kickoff_utc=KICK.isoformat(),source_forecast_at_utc=NOW.isoformat(),
            generated_at_utc=NOW.isoformat(),selected={"model":"ridge","samples":12,"season":2026,"week":15},
            predictions={"current":48. if m=="game_total" else 4., "ridge":raw,"random_forest":49.,"gradient_boosting":50.,"xgboost":51.}))
    return live,batch,{GID:adv}
class CombinedTests(unittest.TestCase):
    def test_update_selected_only_and_valid_receipt(self):
        live,batch,adv=rows();old=copy.deepcopy((live,batch))
        updated=apply(batch,live,adv,[],NOW)
        total,margin=updated
        self.assertTrue(valid_selection(total))
        self.assertEqual(total["selected"]["model"],MODEL)
        self.assertAlmostEqual(total["predictions"][MODEL],50.56) # base 48.12; average(54,52)=53; half shift 2.44
        self.assertEqual({k:v for k,v in total["predictions"].items() if k!=MODEL},batch[0]["predictions"])
        self.assertEqual(margin,batch[1]);self.assertEqual((live,batch),old)
        # Saved selected value replaces only the card, not the incumbent shadow.
        total={**total,"source_commit":"c"*40,"published_at_utc":(NOW+timedelta(minutes=1)).isoformat()}
        margin={**margin,"source_commit":"c"*40,"published_at_utc":(NOW+timedelta(minutes=1)).isoformat()}
        saved=NOW+timedelta(minutes=90)
        self.assertEqual(batch_value(total,48.,NOW,saved,KICK),(50.56,"Combined scoring ML"))
        lock={"game_id":GID,"game_ml_card_evidence":{"game_total":total,"game_margin_home":margin}}
        evidence=selected(lock,NOW,KICK,saved)
        self.assertEqual(evidence["game_total"]["base_total"],48.123)
        self.assertEqual(evidence["game_total"]["candidate"],50.56)
    def test_gate_invalid_and_rollback(self):
        live,batch,adv=rows()
        self.assertEqual(apply(batch,live,adv,[{"game_id":GID,"lock_status":"official"}],NOW),batch)
        self.assertEqual(apply(batch,live,adv,[],KICK),batch)
        with patch.dict(os.environ,{"FOURTHDOWN_ML_COMBINED_TOTAL":"off"}):self.assertEqual(apply(batch,live,adv,[],NOW),batch)
        bad=copy.deepcopy(adv);bad[GID]["published_at_utc"]=(NOW+timedelta(minutes=1)).isoformat()
        self.assertEqual(apply(batch,live,bad,[],NOW),batch)
        bad=copy.deepcopy(adv);bad[GID]["trained_before"]=[2026,17];self.assertEqual(apply(batch,live,bad,[],NOW),batch)
        bad=copy.deepcopy(live);bad["games"][0]["regular_ppp_input"]["candidate_total"]=99
        self.assertEqual(apply(batch,bad,adv,[],NOW),batch)
        changed=apply(batch,live,adv,[],NOW);self.assertEqual(apply(changed,live,adv,[],NOW),changed)
        broken=copy.deepcopy(changed[0]);broken["predictions"][MODEL]=80;self.assertFalse(valid_selection(broken))
        self.assertEqual(corrected(40,60,60),44)
if __name__=="__main__":unittest.main()
