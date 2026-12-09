"""Production cache behavior and consistency protection."""

import unittest

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from dataclasses import replace

import polars as pl

from ._support import (
    cache,
    GETTERS,
    QueryFilters,
    FILTERS_2020,
    equivalent,
    miss_counts,
)


class TestCache(unittest.TestCase):

    def setUp(self):

        cache.ensure_active_cache_snapshot()

        cache.clear_cache()

        self.addCleanup(cache.clear_cache)

    def test_all_five_cache_groups(self):

        for group, getter in GETTERS.items():

            with self.subTest(group=group):

                before = miss_counts()[group]

                uncached = cache.get_uncached_group(group)

                self.assertEqual(
                    miss_counts()[group],
                    before,
                )

                cold = getter()

                self.assertEqual(
                    miss_counts()[group],
                    before + 1,
                )

                warm = getter()

                self.assertEqual(
                    miss_counts()[group],
                    before + 1,
                )

                self.assertTrue(equivalent(uncached, cold))

                self.assertTrue(equivalent(cold, warm))

    def test_copy_isolation_and_manual_clear(self):

        group = "metadata_options"

        before = miss_counts()[group]

        original = cache.get_cached_metadata()

        returned = cache.get_cached_metadata()

        removed = next(iter(returned))

        returned.pop(removed)

        restored = cache.get_cached_metadata()

        self.assertIn(removed, restored)

        self.assertTrue(equivalent(original, restored))

        self.assertEqual(
            miss_counts()[group],
            before + 1,
        )

        cache.clear_cache(group)

        recomputed = cache.get_cached_metadata()

        self.assertTrue(
            equivalent(original, recomputed)
        )

        self.assertEqual(
            miss_counts()[group],
            before + 2,
        )

    def test_equivalent_filter_normalization(self):

        a = replace(
            FILTERS_2020,
            region_labels=("alaska", "ca", "alaska"),
            min_magnitude=4.0,
        )

        b = replace(
            FILTERS_2020,
            region_labels=("ca", "alaska"),
            min_magnitude=4,
        )

        self.assertEqual(
            cache.build_group_cache_key("kpi_temporal", a),
            cache.build_group_cache_key("kpi_temporal", b),
        )

        before = miss_counts()["kpi_temporal"]

        first = cache.get_cached_kpi_temporal(a)

        second = cache.get_cached_kpi_temporal(b)

        self.assertTrue(equivalent(first, second))

        self.assertEqual(
            miss_counts()["kpi_temporal"],
            before + 1,
        )

    def test_distinct_analytical_options(self):

        self.assertNotEqual(
            cache.build_group_cache_key(
                "kpi_temporal",
                exclude_sentinel=True,
            ),
            cache.build_group_cache_key(
                "kpi_temporal",
                exclude_sentinel=False,
            ),
        )

        self.assertNotEqual(
            cache.build_group_cache_key(
                "explorer",
                sort_direction="asc",
            ),
            cache.build_group_cache_key(
                "explorer",
                sort_direction="desc",
            ),
        )

    def test_invalid_payload_and_request_rejected(self):

        before = miss_counts()

        operations = {
            "lazy_frame":
                lambda: cache.validate_cache_payload(
                    pl.DataFrame({"x": [1]}).lazy(),
                    "metadata_options",
                ),

            "csv_bytes":
                lambda: cache.validate_cache_payload(
                    {"data": b"synthetic"},
                    "metadata_options",
                ),

            "invalid_page":
                lambda: cache.get_cached_explorer(page=0),

            "invalid_export_limit":
                lambda: cache.get_uncached_csv_export(
                    max_records=50001
                ),
        }

        for name, operation in operations.items():

            with self.subTest(case=name):

                with self.assertRaises(
                    (ValueError, TypeError, OverflowError)
                ):

                    operation()

        self.assertEqual(miss_counts(), before)

    def test_snapshot_guard_rejects_stale_access(self):

        original = cache.get_cached_metadata()

        before = miss_counts()

        with TemporaryDirectory(
            prefix="abd_regression_guard_"
        ) as directory:

            fixture = (
                Path(directory) / "snapshot.txt"
            ).resolve()

            fixture.write_text(
                "original",
                encoding="utf-8",
            )

            with patch.dict(
                cache.ACTIVE_CACHE_SNAPSHOT["stat_tokens"],
                {
                    str(fixture):
                        cache.file_stat_token(fixture)
                },
            ):

                self.assertTrue(
                    cache.snapshot_stats_unchanged(
                        cache.ACTIVE_CACHE_SNAPSHOT
                    )
                )

                fixture.write_text(
                    "modified synthetic fixture",
                    encoding="utf-8",
                )

                with self.assertRaisesRegex(
                    RuntimeError,
                    "Dataset or backend files changed",
                ):
                    cache.get_cached_metadata()

                with self.assertRaisesRegex(
                    RuntimeError,
                    "Dataset or backend files changed",
                ):
                    cache.get_uncached_group(
                        "metadata_options"
                    )

        cache.ensure_active_cache_snapshot()

        self.assertTrue(
            equivalent(
                original,
                cache.get_cached_metadata(),
            )
        )

        self.assertEqual(miss_counts(), before)


if __name__ == "__main__":
    unittest.main()
