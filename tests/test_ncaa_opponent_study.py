import unittest
from datetime import datetime,timedelta,timezone

from college.project import Game
from tools.ncaa_opponent_study import Adjusted, combine, line_index, market_result, opponent_rows, pair_data, valid_lines

T=datetime(2025,11,1,17,tzinfo=timezone.utc)


def game(i, time=T, home="h", away="a", scores=None, neutral=False):
    return Game(i,2025,"10","regular",time,home,away,home,away,neutral,scores)


class OpponentStudy(unittest.TestCase):
    def test_results_enter_only_after_guard_and_future_perturbation_does_not_leak(self):
        prior=game("prior",T-timedelta(days=7),scores=(38,13))
        near=game("near",T-timedelta(hours=3),scores=(5,90))
        target=game("target")
        after=game("after",T+timedelta(days=1),scores=(7,54))
        def find(games):
            return next(r[1:] for r in opponent_rows(games,T+timedelta(days=2),"football") if r[0].id=="target")
        self.assertEqual(find([prior,target]),find([after,near,target,prior]))
        self.assertNotEqual(find([prior,target]),find([target]))

    def test_same_scoring_gets_more_credit_against_stronger_defense(self):
        rating=Adjusted(27,0,35,.10)
        for _ in range(5):
            rating.update("strong","other",2024,True,(30,5))
            rating.update("weak","other",2024,True,(30,50))
        rating.update("x","strong",2024,True,(30,20))
        rating.update("y","weak",2024,True,(30,20))
        self.assertGreater(rating.prior("x",2024).attack,rating.prior("y",2024).attack)

    def test_neutral_and_offseason_shrink(self):
        rating=Adjusted(27,2.4,35,.10)
        rating.update("h","a",2024,True,(55,10))
        h,a=(rating.prior(team,2025) for team in ("h","a"))
        self.assertAlmostEqual(h.attack,rating.prior("h",2024).attack*.60)
        home=rating.expected(h,a,False)
        neutral=rating.expected(h,a,True)
        self.assertAlmostEqual((home[0]-home[1])-(neutral[0]-neutral[1]),2.4)
        self.assertEqual((2,40),combine((2,40),(20,60),0))

    def test_market_requires_same_game_verified_quote_and_excludes_push(self):
        g=game("target")
        row={"game_id":g.id,"sport":"football","bookmaker":"draftkings","kickoff":T.isoformat(),
             "observed_at":(T-timedelta(minutes=35)).isoformat(),
             "captured_at":(T-timedelta(minutes=30)).isoformat(),"home_spread":-3,"total":50}
        self.assertEqual({"home_spread":-3,"total":50},valid_lines("football",g,line_index([row])))
        for changes in ({"bookmaker":"fanduel"},{"captured_at":T.isoformat()},
                        {"observed_at":T.isoformat()},{"kickoff":(T+timedelta(hours=1)).isoformat()}):
            self.assertEqual({},valid_lines("football",g,line_index([{**row,**changes}])))
        self.assertEqual("push",market_result("spread",5,40,3,47,{"home_spread":-3}))
        self.assertEqual("no_pick",market_result("total",5,47,3,51,{"total":47}))
        with self.assertRaises(ValueError):line_index([row,row])

    def test_unlined_game_counts_as_unavailable_not_a_miss(self):
        g=game("target",scores=(24,20))
        predictions={k:(5,43) for k in ("regular","regular_adjusted","ml","ml_adjusted")}
        result=pair_data([(g,[],(5,43))],[predictions],"football",{})
        self.assertEqual(1,result["markets"]["winner"]["ml:current_hits"])
        self.assertEqual(1,result["markets"]["total"]["ml:unavailable"])
        self.assertNotIn("ml:paired",result["markets"]["total"])

if __name__=="__main__":unittest.main()
