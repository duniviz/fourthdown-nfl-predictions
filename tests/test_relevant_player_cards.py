import unittest
from pathlib import Path

class RelevantPlayerCardsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = Path("index.html").read_text(encoding="utf-8")

    def test_default_relevant_with_all_qualified_option(self):
        self.assertIn('<option value="relevant">Relevant players', self.html)
        self.assertIn('<option value="all">All qualified players', self.html)
        self.assertIn("fd-show-all-props", self.html)

    def test_all_six_markets_have_minimums(self):
        for market,minimum in (
            ("passing_yards",125),("rushing_yards",20),
            ("receiving_yards",20),("player_pass_completions",12),
            ("player_rush_attempts",5),("player_receptions",2)):
            self.assertIn(f"{market}:{minimum}",self.html)

    def test_upstream_player_filter_does_not_require_dk_line(self):
        self.assertIn("const basePlayers=started?archivedPlayers:playerResearch.filter(", self.html)
        self.assertNotIn("&&!unavailablePlayer(x)&&x.dk_line!==null", self.html)

    def test_prop_analysis_is_short_and_without_duplicate_rankings(self):
        self.assertIn("FDPlayerProjectionWhy?.render", self.html)
        why = Path("assets/fd-player-projection-why.js").read_text(encoding="utf-8")
        self.assertIn("Why this projection?", why)
        self.assertIn("How Our Model got there", why)
        self.assertIn("not a separately measured effect", why)
        self.assertNotIn("ranking '+positionRank+' of '+positionTeams", self.html)
        self.assertNotIn("Defensive matchup source:", self.html)
        self.assertNotIn("Putting it together, our ", self.html)

    def test_no_changes_to_model_research(self):
        self.assertIn("Presentation-only relevance filter",self.html)
        self.assertIn("const allPropEntries=",self.html)
        self.assertIn("fd-low-priority",self.html)

if __name__=="__main__":
    unittest.main()
