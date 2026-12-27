import unittest
import pandas as pd
import study

class StudyTest(unittest.TestCase):
    def test_grade_push_and_no_pick(self):
        m=study.metric([41,47,50,43,44],[40,48,48,43,42],[42,46,50,40,42])
        self.assertEqual((m['hits'],m['misses'],m['no_pick'],m['pushes']),(3,0,1,1))
    def test_current_week_cannot_change_features(self):
        schedule=[];players=[]
        for week in range(1,5):
            gid=str(week)
            schedule.append(dict(season=2025,week=week,game_id=gid,home_team='H',away_team='A',home_score=25,away_score=21,total=46,total_line=47,div_game=0,roof='outdoors',home_rest=7,away_rest=7))
            for team in ('H','A'):
                players.append(dict(game_id=gid,team=team,passing_epa=3,rushing_epa=2,attempts=34,carries=28,sacks_suffered=3,passing_yards=250,rushing_yards=100,passing_first_downs=12,rushing_first_downs=8,passing_interceptions=1,fumbles_lost_total=0))
        schedule=pd.DataFrame(schedule);players=pd.DataFrame(players)
        before=study.features(schedule,players).iloc[-1]
        schedule.loc[schedule.game_id=='4',['home_score','away_score','total','total_line']]=[99,0,99,80]
        players.loc[players.game_id=='4','passing_epa']=1000
        after=study.features(schedule,players).iloc[-1]
        for field in ('base','stat','hf','af','pace','scripted'):
            self.assertEqual(before[field],after[field])

if __name__=='__main__':unittest.main()
