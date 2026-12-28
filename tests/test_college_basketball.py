import unittest
from datetime import datetime, timezone, timedelta

from college_basketball import project as basketball


class WeekdayOddsRefreshTests(unittest.TestCase):
    def test_weekday_afternoon_window_and_daylight_time(self):
        dt = datetime.fromisoformat
        for start, too_early, end in (
            ("2026-12-14T21:15:00+00:00", "2026-12-14T21:14:59+00:00", "2026-12-14T23:45:00+00:00"),
            ("2027-03-15T20:15:00+00:00", "2027-03-15T20:14:59+00:00", "2027-03-15T22:45:00+00:00"),
        ):
            with self.subTest(start=start):
                self.assertTrue(basketball.weekday_odds_refresh_due(dt(start), dt(too_early)))
                self.assertFalse(basketball.weekday_odds_refresh_due(dt(start), dt(start)))
                self.assertFalse(basketball.weekday_odds_refresh_due(dt(too_early), None))
                self.assertFalse(basketball.weekday_odds_refresh_due(dt(end), None))

    def test_weekend_does_not_get_an_extra_refresh(self):
        saturday = datetime(2026, 12, 19, 21, 19, tzinfo=timezone.utc)
        self.assertFalse(basketball.weekday_odds_refresh_due(saturday, None))


class CollegeBasketballHistoryTests(unittest.TestCase):
    def test_recent_context_matches_espn_ids_and_does_not_include_later_games(self):
        tip=datetime(2026,12,30,tzinfo=timezone.utc)
        old=basketball.Game("1",2027,tip-timedelta(days=3),"A","B",False,(65,72),"1","2")
        wrong=basketball.Game("2",2027,tip-timedelta(days=4),"A","B",False,(150,10),"9","8")
        target=basketball.Game("3",2027,tip,"B","A",False,None,"2","1")
        context=basketball.recent_contexts([old,wrong,target],[target],tip-timedelta(hours=1),basketball.GUARD,
                         kickoff=lambda g:g.date,source="Completed ESPN college basketball schedule games")["3"]
        self.assertEqual(context["home"]["last_games"][0]["scored"],72)
        self.assertEqual(context["away"]["last_games"][0]["allowed"],72)
        self.assertEqual(context["away"]["season_games"],1)

    def test_kaggle_day_zero_date_format_is_accepted(self):
        self.assertEqual(
            basketball.dt("10/29/1984"),
            datetime(1984, 10, 29, tzinfo=timezone.utc),
        )

    def test_neutral_history_orientation_does_not_follow_the_winner(self):
        teams = "TeamID,TeamName\n1101,Alpha\n1102,Beta\n"
        seasons = "Season,DayZero\n2025,10/28/2024\n"
        regular = (
            "Season,DayNum,WTeamID,WScore,LTeamID,LScore,WLoc,NumOT\n"
            "2025,10,1102,70,1101,60,N,0\n"
            "2025,11,1101,72,1102,65,N,0\n"
        )
        games = basketball.historical(regular, "", teams, seasons)
        self.assertEqual(len(games), 2)
        self.assertEqual([(g.home_id, g.away_id) for g in games], [("1101", "1102")] * 2)
        self.assertEqual([g.scores for g in games], [(60, 70), (72, 65)])
        self.assertTrue(all(g.neutral for g in games))

    def test_neutral_schedule_uses_same_team_id_orientation(self):
        raw = (
            "id,start_date,home_location,away_location,neutral_site,status_type_completed,"
            "status_type_state,home_score,away_score,home_team_id,away_team_id\n"
            "game-1,2026-11-20T00:00:00Z,Beta,Alpha,true,true,post,70,60,1102,1101\n"
        )
        (game,) = basketball.current_schedule(raw, 2026)
        self.assertEqual((game.home, game.away), ("Alpha", "Beta"))
        self.assertEqual((game.home_id, game.away_id), ("1101", "1102"))
        self.assertEqual(game.scores, (60, 70))

    def test_neutral_odds_match_after_schedule_orientation_normalizes(self):
        now = datetime(2026, 11, 19, 20, tzinfo=timezone.utc)
        game = basketball.Game(
            "g", 2026, datetime(2026, 11, 20, 0, tzinfo=timezone.utc),
            "Alpha", "Beta", True, None, "1101", "1102",
        )
        events = [{
            "commence_time": "2026-11-20T00:00:00Z",
            "home_team": "Beta", "away_team": "Alpha",
            "bookmakers": [{
                "key": "draftkings", "markets": [
                    {"key": "spreads", "last_update": "2026-11-19T20:00:00Z", "outcomes": [
                        {"name": "Beta", "point": -2.5}, {"name": "Alpha", "point": 2.5},
                    ]},
                    {"key": "h2h", "last_update": "2026-11-19T20:00:00Z", "outcomes": [
                        {"name": "Beta", "price": -135}, {"name": "Alpha", "price": 115},
                    ]},
                ],
            }],
        }]
        lines = basketball.match_lines(game, events, now)
        self.assertEqual(lines["home_spread"], 2.5)
        self.assertEqual(lines["home_moneyline"], 115)
        self.assertEqual(lines["away_moneyline"], -135)


if __name__ == "__main__":
    unittest.main()
