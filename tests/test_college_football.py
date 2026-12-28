import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from college import project as p

T = datetime(2026, 12, 12, 20, tzinfo=timezone.utc)


def game(ident="1", time=T, scores=None, neutral=False):
    return p.Game(ident, 2026, "15", "regular", time, "349","2426","Army","Navy",neutral,scores)


def event(at, swapped=False):
    spread=[{"name":"Army Black Knights","point":-3.5},{"name":"Navy Midshipmen","point":3.5}]
    total=[{"name":"Over","point":45.5},{"name":"Under","point":45.5}]
    return {"id":"test","commence_time":T.isoformat(),
            "home_team":"Navy Midshipmen" if swapped else "Army Black Knights",
            "away_team":"Army Black Knights" if swapped else "Navy Midshipmen",
            "bookmakers":[{"key":"draftkings","markets":[
                {"key":"spreads","last_update":at.isoformat(),"outcomes":spread},
                {"key":"totals","last_update":at.isoformat(),"outcomes":total}]}]}


class CollegeForecast(unittest.TestCase):
    def test_recent_context_is_asof_same_season_and_does_not_use_future(self):
        old=game("old",T-timedelta(days=7),(31,28))
        too_recent=game("near",T-timedelta(hours=4),(70,0))
        target=game()
        past_season=p.replace(old,id="past",season=2025)
        future=game("future",T+timedelta(days=1),(80,0))
        now=T-timedelta(hours=1)
        context=p.recent_contexts([old,too_recent,target,past_season,future],[target],now,p.FINAL_GUARD,
                                  kickoff=lambda g:g.time,source="Completed FBS vs FBS schedule games")["1"]
        self.assertEqual(context["home"]["last_games"][0]["id"],"old")
        self.assertEqual(context["home"]["season_games"],1)
        self.assertEqual(context["away"]["last_games"][0]["scored"],28)
        self.assertEqual(context["away"]["last_games"][0]["allowed"],31)

    def test_schedule_retry_recovers_transient_503(self):
        error = HTTPError("https://example.invalid",503,"Backend.max_conn reached",{},None)
        with patch.object(p,"get",side_effect=[error,"fresh schedule"]) as fetch, patch.object(p.time,"sleep") as wait:
            self.assertEqual(p.schedule_text(2026),"fresh schedule")
            self.assertEqual(fetch.call_count,2)
            wait.assert_called_once_with(2)

    def test_schedule_retries_are_bounded_and_do_not_hide_failure(self):
        with patch.object(p,"get",side_effect=URLError("unavailable")) as fetch, patch.object(p.time,"sleep") as wait:
            with self.assertRaises(URLError):
                p.schedule_text(2026)
            self.assertEqual(fetch.call_count,3)
            self.assertEqual([c.args for c in wait.call_args_list],[(2,),(5,)])

    def test_schedule_respects_permanent_errors_and_long_retry_after(self):
        for code,headers in [(404,{}),(429,{}),(503,{"Retry-After":"120"})]:
            err=HTTPError("https://example.invalid",code,"Unavailable",headers,None)
            with self.subTest(code=code,headers=headers), patch.object(p,"get",side_effect=err) as fetch, patch.object(p.time,"sleep") as wait:
                with self.assertRaises(HTTPError):
                    p.schedule_text(2026)
                fetch.assert_called_once()
                wait.assert_not_called()

    def test_schedule_strips_padded_ids_without_accepting_malformed_ids(self):
        raw = ("game_id,home_id,away_id,home_division,away_division,start_date,"
               "start_time_tbd,completed,home_points,away_points,week,season_type,"
               "home_team,away_team,neutral_site\n"
               " 401856766 ,2628,  153,fbs,fbs,2026-08-29T16:00:00Z,"
               "FALSE,TRUE,10,15,1,regular,TCU,UNC,FALSE\n"
               "401856767,2628,1 53,fbs,fbs,2026-08-29T16:00:00Z,"
               "FALSE,TRUE,10,15,1,regular,TCU,UNC,FALSE\n")
        games = p.load_games(raw, 2026)
        self.assertEqual([(g.id, g.home_id, g.away_id, g.scores) for g in games],
                         [("401856766", "2628", "153", (10, 15))])

    def test_features_do_not_see_future_or_recent_unconfirmed_results(self):
        stable=game("0",T-timedelta(days=7),(20,7))
        near=game("2",T-timedelta(hours=4),(0,80))
        target=game()
        future=game("3",T+timedelta(days=1),(0,100))
        def row(gs):
            return next((x,r) for g,x,r in p.features(gs,T+timedelta(days=4)) if g.id=="1")
        self.assertEqual(row([stable,target]),row([stable,near,target,future]))
        old=game("2",T-timedelta(days=3),(0,80))
        self.assertNotEqual(row([stable,target]),row([stable,old,target]))

    def test_neutral_removes_home_edge(self):
        self.assertAlmostEqual(2.4,next(p.features([game()],T))[2][0] -
                               next(p.features([game(neutral=True)],T))[2][0])

    def test_ats_sign_total_push_and_missing_no_pick(self):
        forecast=p.prediction((4.0,48.0))
        line={"home_spread":-3.0,"total":45.0}
        self.assertEqual(p.picks(forecast,line),{"winner":"home","spread":"home","total":"over"})
        self.assertEqual(p.grade(forecast,line,(24,21)),{"winner":"hit","spread":"push","total":"push"})
        self.assertEqual(p.grade(forecast,{},(24,21))["total"],"unavailable")
        self.assertEqual(p.grade(p.prediction((3,48)),line,(31,21))["spread"],"no_pick")

    def test_explicit_short_school_names_never_match_non_state_school(self):
        from dataclasses import replace
        a=replace(game(),home="Arizona State",home_id="9",away="Arizona",away_id="12")
        b=replace(game("2"),home="Oklahoma State",home_id="197",away="Oklahoma",away_id="201")
        c=replace(game("3"),home="Oregon State",home_id="204",away="Oregon",away_id="2483")
        d=replace(game("4"),home="Texas State",home_id="326",away="Texas",away_id="251")
        e=replace(game("5"),home="Ole Miss",home_id="145",away="Mississippi State",away_id="344")
        f=replace(game("6"),home="SMU",home_id="2567",away="USC",away_id="30")
        identify=p.resolver([a,b,c,d,e,f])
        for label,id in (("Arizona St","9"),("Arizona","12"),("Oklahoma St","197"),
                         ("Oregon St","204"),("Texas St","326"),("Mississippi","145"),
                         ("Mississippi State Bulldogs","344"),("Southern Methodist University","2567"),
                         ("Southern California","30"),("University of Mississippi","145")):
            self.assertEqual(id,identify(label),label)
        self.assertIsNone(identify("Arizona St Unknown"))
        self.assertIsNone(identify("Mississippi Valley State Delta Devils"))
        self.assertIsNone(identify("Southern California State"))
        # A competing explicit school ID with the same exact name is rejected.
        collision=replace(game("7"),home="Arizona St",home_id="999")
        self.assertIsNone(p.resolver([a,collision])("Arizona St"))
        self.assertIsNone(p.resolver([replace(a,home="Navy",home_id="2426")])("Arizona St"))

    def test_verified_match_is_oriented_to_schedule_home_not_provider_order(self):
        g=game()
        now=T-timedelta(minutes=30)
        match=p.line_for(g,[event(now,swapped=True)],p.resolver([g]),now)
        self.assertEqual((match["home_spread"],match["total"]),(-3.5,45.5))
        self.assertEqual(match["source"],"DraftKings via ParlayAPI")

    def test_rejects_stale_ambiguous_wrong_book_and_heartbeat_only(self):
        g=game()
        now=T-timedelta(minutes=30)
        r=p.resolver([g])
        q=event(now)
        self.assertEqual({},p.line_for(g,[q,q],r,now))
        self.assertEqual({},p.line_for(g,[event(now-timedelta(hours=3))],r,now))
        book=q["bookmakers"][0]
        book["key"]="fanduel"
        self.assertEqual({},p.line_for(g,[q],r,now))
        book["key"]="draftkings"
        book["verified_at"]=now.isoformat()
        for market in book["markets"]: market.pop("last_update")
        self.assertEqual({},p.line_for(g,[q],r,now))

    def test_lock_keeps_both_versions_and_original_lines(self):
        now=T-timedelta(minutes=30)
        g=game()
        with patch.object(p,"train"),patch.object(p,"predict",side_effect=[[(7.0,44)],[(20,60)],[]]):
            first=p.publish([g],now,2026,{},[event(now)],"checked")
            second=p.publish([g],now+timedelta(minutes=5),2026,first,[],"unavailable")
            post=p.publish([game(scores=(28,21))],T+timedelta(hours=4),2026,second,[],"not_requested")
        self.assertEqual(first["locks"]["1"],second["locks"]["1"])
        self.assertEqual(second["upcoming"][0]["ml"]["home_margin"],7)
        self.assertEqual(post["results"][0]["grades"]["ml"],{"winner":"hit","spread":"hit","total":"miss"})

    def test_no_lock_at_or_after_kickoff_or_in_preview(self):
        with patch.object(p,"train"),patch.object(p,"predict",side_effect=[[],[(7,42)]]):
            self.assertFalse(p.publish([game()],T,2026,{},[],"checked")["locks"])
            self.assertFalse(p.publish([game()],T-timedelta(minutes=30),2026,{},[],"checked",False)["locks"])


if __name__=="__main__": unittest.main()
