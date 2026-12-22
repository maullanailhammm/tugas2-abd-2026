"""Network-backed parity tests for the pinned public HF dataset."""

import os
import math
from pathlib import Path
import tempfile
import unittest
from datetime import date

import polars as pl

from src.dashboard_story import load_model_results
from src.data_source import resolve_data_source
from src.queries import QueryFilters
from src.queries import QueryEngine
from src.runtime_config import resolve_profile


ROOT = Path(__file__).resolve().parents[1]
FILTERS_2020 = QueryFilters(
    event_scope="Earthquake",
    start_date=date(2020, 1, 1),
    end_date=date(2020, 12, 31),
)
SHALLOW_M4_2020 = QueryFilters(
    event_scope="Earthquake",
    start_date=date(2020, 1, 1),
    end_date=date(2020, 12, 31),
    min_magnitude=4,
    min_depth=0,
    max_depth=70,
)


def equivalent(left, right):
    if type(left) is not type(right):
        return False
    if isinstance(left, pl.DataFrame):
        return left.equals(right)
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(
            equivalent(left[key], right[key])
            for key in left
        )
    if isinstance(left, (tuple, list)):
        return len(left) == len(right) and all(
            equivalent(a, b)
            for a, b in zip(left, right)
        )
    if isinstance(left, float):
        return (
            math.isnan(left) and math.isnan(right)
        ) or math.isclose(
            left,
            right,
            rel_tol=1e-9,
            abs_tol=1e-9,
        )
    return left == right


BASELINE = {
    "total_events": 2_864_890,
    "earthquake_events": 2_802_491,
    "other_events": 62_399,
    "earthquake_2020": 191_407,
    "shallow_m4_2020": 9_251,
}


REMOTE_TESTS_ENABLED = (
    os.environ.get("ABD_DATA_SOURCE", "local") == "remote"
)


@unittest.skipUnless(
    REMOTE_TESTS_ENABLED,
    "Set ABD_DATA_SOURCE=remote to run live Hugging Face parity checks.",
)
class TestRemoteParity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        profile = resolve_profile()
        cls.local_source = resolve_data_source(mode="local")

        cls.missing_local_root = tempfile.TemporaryDirectory(
            prefix="abd_remote_without_local_data_"
        )
        cls.remote_source = resolve_data_source(
            mode="remote",
            processed_dir=(
                Path(cls.missing_local_root.name)
                / "processed-data-does-not-exist"
            ),
        )

        cls.local_engine = QueryEngine.from_data_source(
            cls.local_source,
            memory_limit=profile.memory_limit,
            threads=profile.threads,
        )
        cls.remote_engine = QueryEngine.from_data_source(
            cls.remote_source,
            memory_limit=profile.memory_limit,
            threads=profile.threads,
        )

    @classmethod
    def tearDownClass(cls):
        cls.local_engine.close()
        cls.remote_engine.close()
        cls.missing_local_root.cleanup()

    def assert_local_remote_equal(self, operation):
        local_result = operation(self.local_engine)
        remote_result = operation(self.remote_engine)
        self.assertTrue(
            equivalent(local_result, remote_result),
            msg="Pinned remote result differs from local result.",
        )
        return remote_result

    def test_population_and_dashboard_baselines_match(self):
        self.assertFalse(
            self.remote_source.processed_dir.exists(),
            "Remote source must not need a local processed directory.",
        )

        for scope, expected in (
            ("All Events", BASELINE["total_events"]),
            ("Earthquake", BASELINE["earthquake_events"]),
            ("Other Events", BASELINE["other_events"]),
        ):
            with self.subTest(scope=scope):
                result = self.assert_local_remote_equal(
                    lambda engine: engine.query_event_count(
                        QueryFilters(event_scope=scope)
                    )
                )
                self.assertEqual(result, expected)

        kpi = self.assert_local_remote_equal(
            lambda engine: engine.query_dashboard_kpi()
        )
        self.assertEqual(
            kpi["kpi"]["total_events"],
            BASELINE["earthquake_events"],
        )
        self.assertAlmostEqual(
            kpi["kpi"]["average_magnitude"],
            1.72,
            places=2,
        )
        self.assertEqual(
            kpi["kpi"]["maximum_magnitude"],
            9.1,
        )
        self.assertAlmostEqual(
            kpi["period_change"]["period_change_pct"],
            -4.70,
            places=2,
        )

        self.assertEqual(
            self.assert_local_remote_equal(
                lambda engine: engine.query_event_count(
                    FILTERS_2020
                )
            ),
            BASELINE["earthquake_2020"],
        )
        self.assertEqual(
            self.assert_local_remote_equal(
                lambda engine: engine.query_event_count(
                    SHALLOW_M4_2020
                )
            ),
            BASELINE["shallow_m4_2020"],
        )

    def test_five_dashboard_menu_query_groups_match(self):
        operations = {
            "Temporal Analysis": (
                lambda engine: engine.query_window_trends(
                    FILTERS_2020
                ),
                lambda engine: engine.query_yearly_trend(
                    FILTERS_2020
                ),
            ),
            "Distribution & Quality": (
                lambda engine: engine.query_histogram(
                    "mag",
                    filters=FILTERS_2020,
                ),
                lambda engine: engine.query_boxplot_stats(
                    "depth",
                    filters=FILTERS_2020,
                ),
                lambda engine: engine.query_category_distribution(
                    "magnitude_category",
                    filters=FILTERS_2020,
                ),
                lambda engine: engine.query_quality_summary(
                    FILTERS_2020
                ),
                lambda engine: engine.query_iqr_reference(
                    event_scope="Earthquake"
                ),
            ),
            "Spatial Analysis": (
                lambda engine: engine.query_spatial_grid(
                    FILTERS_2020
                ),
                lambda engine: engine.query_top_regions(
                    FILTERS_2020,
                    top_n=10,
                ),
                lambda engine: engine.query_spatial_points(
                    FILTERS_2020,
                    limit=100,
                ),
            ),
            "Data Explorer": (
                lambda engine: engine.query_data_page(
                    FILTERS_2020,
                    page=1,
                    page_size=100,
                ),
                lambda engine: engine.query_explorer_page_info(
                    FILTERS_2020,
                    page=1,
                    page_size=100,
                ),
                lambda engine: engine.query_csv_export(
                    FILTERS_2020,
                    max_records=100,
                ),
            ),
        }

        for menu, menu_operations in operations.items():
            for index, operation in enumerate(menu_operations):
                with self.subTest(menu=menu, operation=index):
                    self.assert_local_remote_equal(operation)

    def test_advanced_analytics_evidence_matches_remote_references(self):
        report_path = (
            ROOT
            / "docs"
            / "model_results"
            / "advanced_analytics_results.json"
        )
        local_report = load_model_results(
            report_path,
            self.local_source.processed_dir,
        )
        remote_report = load_model_results(
            report_path,
            data_source=self.remote_source,
        )

        self.assertEqual(local_report, remote_report)


if __name__ == "__main__":
    unittest.main()
