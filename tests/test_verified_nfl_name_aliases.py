import unittest
from datetime import datetime, timezone, timedelta
from live.dk_identity import QuoteIndex, canonical_player, quote_key
from scripts.capture_pregame_snapshots import capture
from live.qb_starter_eligibility import verified_qb_starter, unique_starter
from live.player_research import current_roster_team

NOW=datetime(2026,12,22,17,tzinfo=timezone.utc)
KICK=NOW+timedelta(days=2)
def q(name,line=57.5,**kw):
    return dict(player=name,market_key="player_rec_yds",home_team="NYG",away_team="PHI",
        commence_time=KICK.isoformat(),last_update=NOW.isoformat(),bookmaker="draftkings",line=line,**kw)
def p(name,pid="one",team="NYG",opp="PHI"):
    return dict(player=name,player_id=pid,game_id="week16",team=team,opponent=opp,
        market_key="receiving_yards",projection=60,generated_at_utc=NOW.isoformat())

class NameAliasTests(unittest.TestCase):
    def test_four_identity_pairs_forward_and_reverse(self):
        for left,right in (("Cam Skattebo","Cameron Skattebo"),("Chig Okonkwo","Chigoziem Okonkwo"),
            ("Jacory Croskey-Merritt","Jacory Merritt"),("KC Concepcion","Kevin Concepcion")):
            with self.subTest(left=left,right=right):
                self.assertEqual(canonical_player(left),canonical_player(right))
                self.assertNotEqual(quote_key(q(left)),quote_key(q(right))) # raw history not rewritten
                for a,b in [(left,right),(right,left)]:
                    self.assertEqual(QuoteIndex([q(a)],NOW).find(p(b),KICK)[3],57.5)
                    cap=capture([], [p(b)], [q(a)],{"week16":KICK},NOW)
                    self.assertEqual(cap[0]["dk_line"],57.5)
                    self.assertEqual(cap[0]["player"],b)
                    self.assertIsNone(QuoteIndex([q(a)],NOW).find(p(b,team="GB",opp="CHI"),KICK))

    def test_ambiguous_owner_and_conflicting_quote_fail_closed(self):
        self.assertIsNone(QuoteIndex([q("Cam Skattebo",55),q("Cameron Skattebo",65)],NOW).find(p("Cam Skattebo"),KICK))
        cap=capture([], [p("Cam Skattebo"),p("Cameron Skattebo","different","PHI","NYG")],
                    [q("Cam Skattebo")],{"week16":KICK},NOW)
        self.assertTrue(all(r["dk_line"] is None for r in cap))
        self.assertIsNone(QuoteIndex([q("Alex Smith Sr."),q("Alex Smith Jr.")],NOW).find(p("Alex Smith"),KICK))
        self.assertIsNone(QuoteIndex([q("Alex Smith Sr.")],NOW).find(p("Alex Smith Jr."),KICK))

    def test_verified_starter_missing_suffix_and_competing_names(self):
        row={"player":"Anthony Richardson Sr.","status":"projected","depth_rank":1}
        starters={("game","IND","QB"):[row]}
        self.assertEqual(verified_qb_starter(starters,"game","IND","Anthony Richardson"),row)
        self.assertIsNone(verified_qb_starter(starters,"game","IND","Anthony Richardson Jr."))
        self.assertEqual(current_roster_team(starters,"Anthony Richardson"),"IND")
        starters[("game","IND","QB")].append({"player":"Anthony Richardson Jr.","status":"projected","depth_rank":2})
        self.assertIsNone(verified_qb_starter(starters,"game","IND","Anthony Richardson"))
        self.assertEqual(unique_starter(starters[("game","IND","QB")],"Anthony Richardson Sr."),row)

if __name__=="__main__":
    unittest.main()
