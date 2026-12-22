"""
Advanced Analytics Dashboard Regression Tests.

Dataset-independent tests for model report validation,
visualizations and dynamic analytical insights.
"""

import json
import tempfile
import unittest

from datetime import date
from pathlib import Path

from src import dashboard_story as story


# ============================================================
# Lightweight Test Frame
# ============================================================

class Frame:

    def __init__(self, rows):

        self.rows = rows

    def to_dicts(self):

        return self.rows


# ============================================================
# Automated Test Suite
# ============================================================

class TestDashboardStory(unittest.TestCase):

    def setUp(self):

        self.temp = tempfile.TemporaryDirectory()

        self.addCleanup(self.temp.cleanup)

        self.root = Path(self.temp.name)

        self.path = self.root / "result.json"

        # ----------------------------------------------------
        # Synthetic Dataset Identity
        # ----------------------------------------------------

        calendar = b"synthetic calendar identity"

        reference = {

            "filename": "temporal_calendar.parquet",

            "size_bytes": len(calendar),

            "sha256": story.sha256(calendar),
        }

        metadata = json.dumps(

            {
                "files": {
                    "temporal_calendar.parquet":
                        reference
                }
            }

        ).encode()

        (
            self.root / "temporal_calendar.parquet"

        ).write_bytes(calendar)

        (
            self.root / "metadata.json"

        ).write_bytes(metadata)

        # ----------------------------------------------------
        # Synthetic Holdout Predictions
        # ----------------------------------------------------

        periods = [

            date(year, month, 1).isoformat()

            for year in range(2023, 2026)

            for month in range(1, 13)

            if (year, month) <= (2025, 9)
        ]

        rows = [

            dict(

                period=period,

                actual=100 + index,

                naive_lag_1=99 + index,

                seasonal_naive_lag_12=98 + index,

                ridge=100 + index,

                ridge_residual=0,
            )

            for index, period in enumerate(periods)
        ]

        variance = (33**2 - 1) / 12

        metrics = [

            dict(

                model=name,

                samples=33,

                mae=error,

                rmse=error,

                r2=1 - error**2 / variance,
            )

            for (name, _), error in zip(

                story.MODELS,

                (1, 2, 0),
            )
        ]

        self.report = dict(

            schema_version="1.0.0",

            scope="Earthquake",

            source_calendar=reference,

            source_metadata_sha256=(
                story.sha256(metadata)
            ),

            modeling_samples=246,

            models=[
                name
                for name, _ in story.MODELS
            ],

            train=dict(
                samples=213,
                start="2002-02-01",
                end="2022-12-01",
            ),

            test=dict(
                samples=33,
                start="2023-01-01",
                end="2025-09-01",
            ),

            predictions=rows,

            metrics=metrics,
        )

    def load(self):

        self.path.write_text(

            json.dumps(self.report),

            encoding="utf-8",
        )

        return story.load_model_results(

            self.path,

            self.root,
        )

    # ========================================================
    # Model Report Integrity Tests
    # ========================================================

    def test_valid_report(self):

        self.assertEqual(

            len(self.load()["predictions"]),

            33,
        )

    def test_stale_calendar(self):

        (
            self.root
            / "temporal_calendar.parquet"

        ).write_bytes(b"changed")

        with self.assertRaises(ValueError):

            self.load()

    def test_invalid_metrics(self):

        self.report["metrics"][0]["mae"] += 1

        with self.assertRaises(ValueError):

            self.load()

    def test_invalid_periods(self):

        self.report["predictions"][1]["period"] = (
            "2023-01-01"
        )

        with self.assertRaises(ValueError):

            self.load()

    # ========================================================
    # Visualization Tests
    # ========================================================

    def test_model_figures(self):

        line, bar, residual = story.model_figures(

            self.load()
        )

        self.assertEqual(
            len(line.data),
            4,
        )

        self.assertEqual(
            len(bar.data),
            2,
        )

        self.assertEqual(
            len(residual.data[0].y),
            33,
        )

    # ========================================================
    # Analytical Insights Fixture
    # ========================================================

    def result(
        self,
        observed=True,
        count=12,
    ):

        return {

            "kpi": {

                "coverage": dict(

                    observed_months=(
                        12 if observed else 0
                    ),

                    calendar_months=12,

                    missing_months=(
                        0 if observed else 12
                    ),

                    has_observed_data=observed,
                ),

                "presentation": Frame(

                    [
                        {
                            "Metric": "Average Magnitude",
                            "Value": "2.00",
                        },

                        {
                            "Metric": "Maximum Magnitude",
                            "Value": "5.0",
                        },

                        {
                            "Metric": "Period Change",
                            "Value": "-10.00%",
                        },
                    ]
                ),

                "current_period_label": "Current",

                "previous_period_label": "Previous",
            },

            "kpi_source": {

                "kpi": {
                    "total_events": count,
                },
            },

            "monthly": Frame(

                [

                    dict(

                        period=date(2020, 1, 1),

                        observed_month=True,

                        comparison_eligible=True,

                        record_count=10,
                    ),

                    dict(

                        period=date(2020, 2, 1),

                        observed_month=True,

                        comparison_eligible=False,

                        record_count=99,
                    ),
                ]
            ),

            "yearly": Frame(

                [

                    dict(

                        year_label="2020",

                        observed_months=12,

                        comparison_eligible=True,

                        record_count=12,
                    ),
                ]
            ),
        }

    # ========================================================
    # Analytical Insight Tests
    # ========================================================

    def test_missing_coverage(self):

        items = dict(

            story.overview_insights(

                self.result(
                    observed=False
                )
            )
        )

        self.assertIn(
            "Unavailable observations",
            items,
        )

        self.assertNotIn(
            "Recorded events",
            items,
        )

    def test_zero_matching_records(self):

        items = dict(

            story.overview_insights(

                self.result(
                    count=0
                )
            )
        )

        self.assertIn(

            "0 records",

            items["Recorded events"],
        )

        self.assertNotIn(
            "Monthly concentration",
            items,
        )

    def test_eligible_insights(self):

        items = dict(

            story.overview_insights(
                self.result()
            )
        )

        self.assertEqual(
            len(items),
            6,
        )

        self.assertIn(

            "2020-01",

            items["Monthly concentration"],
        )

        self.assertNotIn(

            "99 records",

            items["Monthly concentration"],
        )


if __name__ == "__main__":

    unittest.main()
