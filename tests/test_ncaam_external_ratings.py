import io
from datetime import datetime, timezone
import unittest
from zipfile import ZipFile
from college_basketball.project import Game
from tools.ncaam_external_ratings import rating_projection, read_bundle, snapshot_for, name_key, _TORVIK_STATE_PREFIXES


def pack(csv):
    raw=io.BytesIO()
    with ZipFile(raw,"w") as z:z.writestr("2025_team_results_daily.csv",csv)
    return raw.getvalue()


class TRankStudy(unittest.TestCase):
    def test_joins_previous_day_only_and_ignores_final_columns(self):
        game=Game("game",2025,datetime(2025,1,10,tzinfo=timezone.utc),"Duke","North Carolina",True,(90,80))
        data=pack("date,team,adjoe,adjde,adjt,barthag,AdjOEFinal\n"
                  "20250109,Duke,115,93,68,.9,130\n"
                  "20250109,North Carolina,110,100,72,.7,110\n"
                  "20250110,Duke,140,91,68,.9,140\n")
        ratings=read_bundle(data)
        home,away=snapshot_for(game,ratings)
        self.assertEqual((115,93,68,.9),home)
        self.assertEqual((110,100,72,.7),away)
        self.assertIsNone(snapshot_for(game,{("20250110","duke"):home,("20250110","northcarolina"):away}))

    def test_conflicting_same_day_ratings_fail_closed(self):
        data=pack("date,team,adjoe,adjde,adjt,barthag\n"
                  "20250109,Duke,115,93,68,.9\n20250109,Duke,112,91,68,.9\n")
        self.assertNotIn(("20250109","duke"),read_bundle(data))

    def test_named_state_aliases_match_only_verified_suffix_identities(self):
        self.assertEqual(54,len(_TORVIK_STATE_PREFIXES))
        for prefix in _TORVIK_STATE_PREFIXES:
            self.assertEqual(name_key(prefix+" State"),name_key(prefix+" St."))
        self.assertEqual(name_key("San José State"),name_key("San Jose St."))
        self.assertNotEqual(name_key("Florida State"),name_key("Florida"))
        self.assertNotEqual(name_key("Saint John's"),name_key("Johns State"))
        self.assertNotEqual(name_key("Unlisted State"),name_key("Unlisted St."))
        data=pack("date,team,adjoe,adjde,adjt,barthag\n"
                  "20261221,Florida St.,116.9,102.98,72.76,.8\n"
                  "20261221,Bethune Cookman,106.24,107.67,69.09,.4\n"
                  "20261222,Florida St.,145,90,70,.99\n")
        game=Game("fsu",2027,datetime(2026,12,22,23,tzinfo=timezone.utc),
                  "Florida State","Bethune-Cookman",False,None)
        pair=snapshot_for(game,read_bundle(data))
        self.assertEqual(pair[0],(116.9,102.98,72.76,.8))
        self.assertEqual(pair[1],(106.24,107.67,69.09,.4))

    def test_other_verified_espn_torvik_names(self):
        pairs=(
            ("American University","American"),("App State","Appalachian St."),
            ("Cal State Bakersfield","Cal St. Bakersfield"),("Cal State Fullerton","Cal St. Fullerton"),
            ("Cal State Northridge","Cal St. Northridge"),("Florida International","FIU"),
            ("Grambling","Grambling St."),("IU Indianapolis","IU Indy"),("Kansas City","UMKC"),
            ("Long Island University","LIU"),("Loyola Maryland","Loyola MD"),("Nicholls","Nicholls St."),
            ("Omaha","Nebraska Omaha"),("Queens University","Queens"),
            ("SE Louisiana","Southeastern Louisiana"),("Sam Houston","Sam Houston St."),
            ("Seattle U","Seattle"),("South Carolina Upstate","USC Upstate"),
            ("Texas A&M-Corpus Christi","Texas A&M Corpus Chris"),("UAlbany","Albany"),
            ("UIC","Illinois Chicago"),("UL Monroe","Louisiana Monroe"),("UT Martin","Tennessee Martin"),
            ("LSU New Orleans","New Orleans"),("St. Bonaventure","St Bonaventure"),
        )
        for espn,torvik in pairs:
            with self.subTest(espn=espn,torvik=torvik):
                self.assertEqual(name_key(espn),name_key(torvik))
        self.assertNotEqual(name_key("Texas A&M"),name_key("Texas A&M-Corpus Christi"))
        self.assertNotEqual(name_key("LSU"),name_key("LSU New Orleans"))
        self.assertNotEqual(name_key("Bonny"),name_key("St. Bonaventure"))
        self.assertNotEqual(name_key("Southern California"),name_key("South Carolina Upstate"))
        self.assertNotEqual(name_key("UT Southern"),name_key("UT Martin"))
        self.assertNotEqual(name_key("Loyola Chicago"),name_key("Loyola Maryland"))
        self.assertNotEqual(name_key("Bowie State"),name_key("Boise St."))

    def test_state_alias_conflicting_values_remain_ambiguous(self):
        data=pack("date,team,adjoe,adjde,adjt,barthag\n"
                  "20261221,Florida St.,116,103,72,.8\n"
                  "20261221,Florida State,117,103,72,.8\n")
        self.assertNotIn(("20261221",name_key("Florida State")),read_bundle(data))

    def test_neutral_removes_home_adjustment(self):
        a,b=(110,95,68,.7),(106,97,67,.6)
        h, ht=rating_projection(a,b,False)
        n, nt=rating_projection(a,b,True)
        self.assertAlmostEqual(h-n,3.3)
        self.assertEqual(ht,nt)


if __name__=="__main__":unittest.main()
