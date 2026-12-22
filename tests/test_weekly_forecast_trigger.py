"""The weekly ML workflow must prove completion before waking a forecast."""
import unittest
from pathlib import Path

WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/publish-v2.yml"


class WeeklyForecastTriggerTests(unittest.TestCase):
    def test_arm_and_serialized_writer_check_exact_upstream_run(self):
        text = WORKFLOW.read_text()
        arm, writer = text.split("\n  forecast:", 1)
        verify = 'python -m scripts.weekly_cycle_guard forecast-trigger --trigger-run-id "$WORKFLOW_RUN_ID"'
        receipt_id = "WORKFLOW_RUN_ID: ${{ github.event.workflow_run.id }}"
        self.assertIn(receipt_id, arm)
        self.assertIn(receipt_id, writer)
        self.assertLess(arm.index(verify), arm.index("python -m scripts.pregame_window_wait --role forecast"))
        weekly = writer.split('if [[ "${{ github.event.workflow_run.name }}" == "FOURTHDOWN unified weekly ML cycle" ]]; then', 1)[1]
        self.assertLess(weekly.index(verify), weekly.index('echo "run=true"'))
        self.assertIn('echo "run=false" >> "$GITHUB_OUTPUT"', weekly[:weekly.index('echo "run=true"')])

    def test_other_forecast_triggers_remain_available(self):
        text = WORKFLOW.read_text()
        for trigger in ("Daily DraftKings player prop refresh", "Publish ESPN scoreboard backup", "workflow_dispatch:"):
            self.assertIn(trigger, text)
        self.assertIn("scripts.stale_forecast_recovery", text)
        self.assertIn("scripts.daily_forecast_refresh_window", text)


if __name__ == "__main__":
    unittest.main()
