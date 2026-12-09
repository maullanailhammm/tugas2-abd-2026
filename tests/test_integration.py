"""End-to-end production backend regression testing."""

import math
import unittest

from ._support import (
    BASELINE,
    FILTERS_2020,
    EMPTY_SEARCH,
    cache,
    utils,
    open_engine,
    independent_population,
    equivalent,
    miss_counts,
    parse_csv_bytes,
)


class TestIntegration(unittest.TestCase):

    @classmethod
    def setUpClass(cls):

        cache.ensure_active_cache_snapshot()

        cls.population = independent_population(
            FILTERS_2020.start_date,
            FILTERS_2020.end_date,
        )

        cls.temporal = cache.get_uncached_group(
            "kpi_temporal",
            filters=FILTERS_2020,
        )

        cls.distribution = cache.get_uncached_group(
            "distribution_quality",
            filters=FILTERS_2020,
            limit=1000,
        )

        cls.spatial = cache.get_uncached_group(
            "spatial",
            filters=FILTERS_2020,
            limit=1000,
        )

        cls.explorer = cache.get_uncached_group(
            "explorer",
            filters=FILTERS_2020,
            page=1,
            page_size=100,
        )

    def test_filtered_kpi_and_temporal_population(self):

        self.assertEqual(
            self.population,
            BASELINE["earthquake_2020"],
        )

        self.assertEqual(
            self.temporal["kpi_source"]["kpi"]["total_events"],
            self.population,
        )

        self.assertEqual(
            self.temporal["monthly"]["record_count"].sum(),
            self.population,
        )

        self.assertEqual(
            self.temporal["yearly"]["record_count"].sum(),
            self.population,
        )

    def test_filtered_distribution_population(self):

        self.assertEqual(
            self.distribution["quality_source"][
                "total_events"
            ].item(),
            self.population,
        )

        self.assertEqual(
            self.distribution["magnitude_categories"][
                "records"
            ].sum(),
            self.population,
        )

        self.assertEqual(
            self.distribution["magnitude_histogram"][
                "records"
            ].sum(),
            self.temporal["kpi_source"]["kpi"][
                "magnitude_records"
            ],
        )

    def test_filtered_spatial_population(self):

        self.assertEqual(
            self.spatial["spatial_grid"]["records"].sum(),
            self.population,
        )

        self.assertEqual(
            self.spatial["top_regions"].height,
            10,
        )

        self.assertGreater(
            self.spatial["spatial_points"].height,
            0,
        )

        self.assertLessEqual(
            self.spatial["spatial_points"].height,
            1000,
        )

    def test_filtered_explorer_and_pagination(self):

        info = self.explorer["page_info"]

        self.assertEqual(
            info["total_records"],
            self.population,
        )

        self.assertEqual(
            info["total_pages"],
            math.ceil(self.population / 100),
        )

        self.assertEqual(
            self.explorer["page_data"].height,
            100,
        )

        with open_engine() as engine:

            direct = engine.query_data_page(
                filters=FILTERS_2020,
                page=1,
                page_size=100,
            )

        expected = utils.prepare_explorer_page(direct)

        self.assertTrue(
            equivalent(
                expected,
                self.explorer["page_data"],
            )
        )

    def test_uncached_csv_matches_explorer(self):

        before = miss_counts()

        exported = cache.get_uncached_csv_export(
            filters=FILTERS_2020,
            max_records=100,
        )

        raw = exported["raw"]

        safe = exported["spreadsheet_safe"]

        raw_headers, raw_rows = parse_csv_bytes(raw["data"])

        safe_headers, safe_rows = parse_csv_bytes(safe["data"])

        self.assertEqual(raw["exported_records"], 100)

        self.assertEqual(raw_headers, safe_headers)

        self.assertEqual(len(raw_rows), 100)

        self.assertEqual(len(safe_rows), 100)

        self.assertEqual(
            [row["id"] for row in raw_rows],
            self.explorer["page_data"]["id"].to_list(),
        )

        self.assertEqual(miss_counts(), before)

    def test_empty_explorer_and_export(self):

        before = miss_counts()

        explorer = cache.get_uncached_group(
            "explorer",
            search=EMPTY_SEARCH,
        )

        exported = cache.get_uncached_csv_export(
            search=EMPTY_SEARCH,
            max_records=100,
        )

        self.assertEqual(
            explorer["page_data"].height,
            0,
        )

        self.assertEqual(
            explorer["pagination"]["status"],
            "empty",
        )

        headers, rows = parse_csv_bytes(
            exported["raw"]["data"]
        )

        self.assertTrue(headers)

        self.assertEqual(rows, [])

        self.assertEqual(
            exported["raw"]["exported_records"],
            0,
        )

        self.assertEqual(miss_counts(), before)


if __name__ == "__main__":
    unittest.main()
