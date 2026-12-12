from dataclasses import replace
from datetime import timedelta
import unittest
import fbs_new_replay as experiment
from college.project import Game
class Chronology(unittest.TestCase):
    def case(self):
        games=[Game(str(i),2026,str(i),'regular',experiment.NOW-timedelta(days=50-i*7),
                    '1','2','Home','Away',False,(21,14)) for i in range(8)]
        facts={g.id:{'1':(.60,.22),'2':(.34,.06)} for g in games}
        return games,facts
    def test_current_future_games_cannot_affect_pregame_features(self):
        games,facts=self.case()
        prior=experiment.build_signals(games,facts)
        new={**facts,**{g.id:{'1':(.30,.08),'2':(.90,.40)} for g in games[4:]}}
        test=experiment.build_signals(games,new)
        self.assertTrue(set(prior)==set(test)=={'3','4','5','6','7'})
        self.assertEqual(prior['4'],test['4'])
        self.assertNotEqual(prior['5'],test['5'])
    def test_uses_guard_and_complete_two_sided_recent_input(self):
        games,facts=self.case()
        moved=replace(games[3],time=games[2].time+timedelta(hours=7))
        self.assertNotIn('3',experiment.build_signals([*games[:3],moved,*games[4:]],facts))
        facts.pop('1')
        self.assertEqual(experiment.build_signals(games,facts),{})
    def test_no_future_game_import(self):
        games,facts=self.case()
        moved=replace(games[7],time=experiment.NOW+timedelta(days=1))
        self.assertNotIn('3',experiment.build_signals([replace(g,scores=None) for g in games[:3]]+[moved]+games[3:7],facts))
if __name__=='__main__':unittest.main()
