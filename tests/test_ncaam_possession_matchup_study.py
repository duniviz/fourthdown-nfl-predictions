from datetime import datetime, timedelta, timezone
import unittest
from college_basketball.project import Game
from tools.ncaam_possession_matchup_study import espn_profiles, matchup_rows, profiles, rates, WIDTH


class PossessionStudyTest(unittest.TestCase):
    def test_conflicting_details_excluded(self):
        cols="Season,DayNum,WTeamID,LTeamID,WOR,WDR,WFTA,WFGA,WPF,LOR,LDR,LFTA,LFGA,LPF\n"
        row="2026,42,1,2,10,25,14,60,7,8,33,20,65,9\n"
        self.assertTrue(profiles(cols+row,cols+row))
        self.assertEqual(profiles(cols+row,cols+row.replace(",25,",",24,")),{})

    def test_espn_requires_reciprocal_match(self):
        header="game_id,team_id,opponent_team_id,offensive_rebounds,defensive_rebounds,free_throws_attempted,field_goals_attempted,fouls\n"
        rows="42,1,2,10,25,14,60,7\n42,2,1,8,33,20,65,9\n"
        self.assertEqual(set(espn_profiles(header+rows)["42"]),{"1","2"})
        self.assertEqual(espn_profiles(header+rows.replace("42,2,1,","42,2,3,")),{})

    def test_guard_and_missing_inputs(self):
        start=datetime(2026,11,1,tzinfo=timezone.utc)
        games=[Game(str(i),2027,start+timedelta(days=i),"H","A",False,(70,68),"1","2") for i in range(4)]
        proper={"1":(10,25,14,60,7),"2":(8,33,20,65,9)}
        observe={g.id:proper for g in games}
        early=Game("4",2027,games[-1].date+timedelta(hours=7),"H","A",False,None,"1","2")
        safe=Game("5",2027,games[-1].date+timedelta(hours=8),"H","A",False,None,"1","2")
        rows=list(matchup_rows(games+[early,safe],observe,safe.date))
        self.assertIsNone(rows[-2][1])
        self.assertEqual(len(rows[-1][1]),WIDTH)
        self.assertEqual(rows[-1][1][8:10],[4,4])
        changed=list(matchup_rows(games+[early,safe],{**observe,"5":proper},safe.date))
        self.assertEqual(rows,changed)


if __name__=="__main__":
    unittest.main()
