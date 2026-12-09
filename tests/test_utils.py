"""Dashboard-ready transformation regression tests."""

import csv
import io
import math
import unittest

from itertools import accumulate

from ._support import (
    BASELINE,
    DEFAULT_FILTERS,
    EXPECTED_KPI_VALUES,
    EMPTY_SEARCH,
    QueryFilters,
    open_engine,
    numbers_equal,
    parse_csv_bytes,
    utils,
)


class TestUtils(unittest.TestCase):

    def test_calendar_moving_averages(self):

        with open_engine() as engine:

            raw = engine.query_window_trends()

        ready = utils.prepare_monthly_temporal(
            raw,
            windows=(3, 6, 12),
        )

        self.assertEqual(ready.height, 298)

        counts = raw["record_count"].to_list()

        eligible = raw["comparison_eligible"].to_list()

        periods = raw["period"].to_list()

        for window, expected_count in (
            (3, 266),
            (6, 260),
            (12, 248),
        ):

            with self.subTest(window=window):

                expected = []

                for index in range(raw.height):

                    first = index - window + 1

                    if first < 0:
                        expected.append(None)
                        continue

                    values = counts[first:index + 1]

                    flags = eligible[first:index + 1]

                    first_date = periods[first]
                    last_date = periods[index]

                    month_span = (
                        (last_date.year - first_date.year) * 12
                        + last_date.month
                        - first_date.month
                    )

                    if (
                        month_span == window - 1
                        and all(flags)
                        and all(v is not None for v in values)
                    ):

                        expected.append(sum(values) / window)

                    else:

                        expected.append(None)

                actual = ready[f"ma_{window}m"].to_list()

                self.assertEqual(len(actual), len(expected))

                self.assertTrue(
                    all(
                        numbers_equal(a, b)
                        for a, b in zip(actual, expected)
                    )
                )

                self.assertEqual(
                    sum(v is not None for v in actual),
                    expected_count,
                )

    def test_dashboard_kpi_presentation(self):

        with open_engine() as engine:

            source = engine.query_dashboard_kpi()

            monthly = engine.query_window_trends()

        monthly = utils.prepare_monthly_temporal(
            monthly,
            windows=(3, 6, 12),
        )

        ready = utils.format_dashboard_kpi(
            source,
            monthly,
            DEFAULT_FILTERS,
        )

        self.assertEqual(
            ready["presentation"]["Value"].to_list(),
            EXPECTED_KPI_VALUES,
        )

    def test_histogram_cumulative_values(self):

        with open_engine() as engine:

            raw = engine.query_histogram("mag")

        ready = utils.prepare_histogram(raw).sort(
            "bin_index"
        )

        records = ready["records"].to_list()

        total = sum(records)

        cumulative = list(accumulate(records))

        self.assertEqual(
            total,
            BASELINE["eligible_magnitude_records"],
        )

        self.assertEqual(
            ready["cumulative_records"].to_list(),
            cumulative,
        )

        self.assertTrue(
            all(
                numbers_equal(actual, count / total * 100)
                for actual, count in zip(
                    ready["cumulative_percentage"].to_list(),
                    cumulative,
                )
            )
        )

    def test_spatial_marker_and_sentinel_policy(self):

        with open_engine() as engine:

            raw_grid = engine.query_spatial_grid()

            points = engine.query_spatial_points(
                filters=QueryFilters(
                    min_magnitude=-9.99,
                    max_magnitude=-9.99,
                ),
                limit=5000,
            )

        grid = utils.prepare_spatial_grid(raw_grid)

        self.assertEqual(grid.height, 4622)

        maximum = grid["records"].max()

        for row in grid.iter_rows(named=True):

            self.assertTrue(
                numbers_equal(
                    row["marker_size"],
                    3 + 17 * math.sqrt(
                        row["records"] / maximum
                    ),
                )
            )

            self.assertTrue(
                numbers_equal(
                    row["marker_color"],
                    math.log10(row["records"]),
                )
            )

        excluded = utils.prepare_spatial_points(
            points,
            exclude_sentinel=True,
        )

        included = utils.prepare_spatial_points(
            points,
            exclude_sentinel=False,
        )

        self.assertEqual(excluded.height, 394)

        self.assertEqual(
            excluded["magnitude_for_plot"].null_count(),
            394,
        )

        self.assertTrue(
            all(
                numbers_equal(value, -9.99)
                for value in included[
                    "magnitude_for_plot"
                ].to_list()
            )
        )

    def test_empty_and_out_of_range_pagination(self):

        with open_engine() as engine:

            empty = engine.query_explorer_page_info(
                search=EMPTY_SEARCH
            )

            outside = engine.query_explorer_page_info(
                page=28026
            )

        self.assertEqual(
            utils.prepare_pagination_info(empty)["status"],
            "empty",
        )

        self.assertEqual(
            utils.prepare_pagination_info(outside)["status"],
            "out_of_range",
        )

    def test_spreadsheet_safe_csv(self):

        values = [
            "=1+1", "+1", "-1", "@SUM(1)",
            "  =1+1", "\ttext", "\ntext", "\rtext",
            "Normal location", 'Location, "quoted"',
            "Lokasi café", "",
        ]

        buffer = io.StringIO(newline="")

        writer = csv.DictWriter(
            buffer,
            fieldnames=["id", "place", "mag", "depth"],
        )

        writer.writeheader()

        for index, value in enumerate(values):

            writer.writerow({
                "id": f"fixture_{index}",
                "place": value,
                "mag": "-2.5",
                "depth": "-1.0",
            })

        original = buffer.getvalue().encode("utf-8")

        fixture = {
            "filename": "synthetic_export.csv",
            "mime": "text/csv",
            "data": original,
            "exported_records": len(values),
            "matching_records": len(values),
            "truncated": False,
            "size_bytes": len(original),
        }

        result = utils.prepare_export_download(
            fixture,
            text_columns=("id", "place"),
        )

        self.assertEqual(result["raw"]["data"], original)

        safe = result["spreadsheet_safe"]

        self.assertEqual(safe["escaped_cells"], 8)

        headers, rows = parse_csv_bytes(safe["data"])

        self.assertEqual(
            headers,
            ("id", "place", "mag", "depth"),
        )

        self.assertEqual(len(rows), len(values))

        for index, value in enumerate(values):

            with self.subTest(index=index):

                expected = (
                    "'" + value if index < 8 else value
                )

                self.assertEqual(
                    rows[index]["place"],
                    expected,
                )

                self.assertEqual(rows[index]["mag"], "-2.5")

                self.assertEqual(rows[index]["depth"], "-1.0")


if __name__ == "__main__":
    unittest.main()
