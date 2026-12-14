import unittest
from tools.ncaam_market_pilot import by_market, quote, source_quotes


def row():
    def side(id,pts,ml):
        q={"pointSpread":{"value":1.9,"american":str(pts)},"moneyLine":{"american":str(ml)}}
        return {"team":{"$ref":f"https://site.test/seasons/2026/teams/{id}?lang=en"},
                "open":q,"close":q,"current":{"pointSpread":{"american":"999"}}}
    return {"provider":{"name":"DraftKings"},"homeTeamOdds":side(10,-3.5,-160),
            "awayTeamOdds":side(24,3.5,140),"open":{"total":{"american":"141.5"}},
            "close":{"total":{"american":"146.5"}}}


class MarketPilot(unittest.TestCase):
    def test_explicit_open_closing_and_team_orientation(self):
        v=row()
        o,c=source_quotes({"items":[v]},"draftkings","10","24")
        self.assertEqual(-3.5,o["home_spread"])
        self.assertEqual(146.5,c["total"])
        self.assertIsNone(source_quotes({"items":[v]},"draftkings","24","10"))
        self.assertIsNone(source_quotes({"items":[v,v]},"draftkings","10","24"))

    def test_ignores_live_and_rejects_conflicting_spread(self):
        v=row()
        self.assertIsNone(source_quotes({"items":[dict(v,provider={"name":"DraftKings Live Odds"})]},
                                         "draftkings","10","24"))
        v["awayTeamOdds"]["open"]={"pointSpread":{"american":"+4.5"}}
        self.assertIsNone(quote(v,"open")["home_spread"])

    def test_rates_skip_push_and_use_moneyline_favorite(self):
        op,cl=source_quotes({"items":[row()]},"draftkings","10","24")
        res=by_market([("foo",(80,73),(-2,150),op,cl)])
        self.assertEqual(1,res["winner"]["market_favorite"])
        self.assertEqual(0,res["winner"]["fourthdown"])
        self.assertEqual(1,res["winner"]["hybrid"])
        self.assertEqual(1,res["total"]["fourthdown"])
        self.assertEqual(0,res["total"]["hybrid"])


if __name__=="__main__":unittest.main()
