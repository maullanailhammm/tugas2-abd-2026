
"""
Dashboard Visualization Regression Tests.

Dataset-independent chart contract tests.
Does not import Streamlit.
"""

from datetime import date

import unittest

from src import dashboard_views as views


class TestDashboardViews(unittest.TestCase):

    # ========================================================
    # Temporal Coverage
    # ========================================================

    def test_monthly_missing_not_zero(self):

        rows = [

            dict(
                period=date(2020, month, 1),
                record_count=count,
                observed_month=observed,
                comparison_eligible=eligible,
                coverage_label=label,
            )

            for month, count, observed, eligible, label
            in [
                (1, 4, True, True, "Eligible"),
                (2, 0, False, False, "Missing"),
                (3, 0, True, True, "Eligible"),
                (4, 2, True, False, "Partial"),
            ]
        ]

        fig = views.temporal_monthly(rows)

        self.assertEqual(
            list(fig.data[0].y),
            [4, None, 0, 2],
        )

        self.assertFalse(
            fig.data[0].connectgaps
        )

        self.assertEqual(
            list(fig.data[1].y),
            [2],
        )


    def test_annual_missing_not_zero(self):

        rows = [

            dict(
                year_label="2014",
                record_count=0,
                observed_months=0,
                comparison_eligible=False,
            ),

            dict(
                year_label="2015",
                record_count=12,
                observed_months=7,
                comparison_eligible=False,
            ),
        ]

        fig = views.temporal_yearly(rows)

        self.assertEqual(
            list(fig.data[0].y),
            [None, 12],
        )


    def test_growth_and_moving_average_preserve_null(self):

        rows = [

            dict(
                period=date(2020, 1, 1),

                mom_change_pct=None,

                yoy_change_pct=0.0,

                mom_status="Unavailable",

                yoy_status="OK",

                ma_3m=None,

                ma_6m=None,

                ma_12m=None,
            ),
        ]

        growth = views.temporal_growth(rows)

        self.assertEqual(
            list(growth.data[0].y),
            [None],
        )

        self.assertEqual(
            list(growth.data[1].y),
            [0.0],
        )

        moving = views.temporal_moving(rows)

        self.assertTrue(

            all(
                list(trace.y) == [None]
                for trace in moving.data
            )
        )

    # ========================================================
    # Distribution Visualization
    # ========================================================

    def test_histogram_uses_preaggregated_counts(self):

        rows = [

            dict(
                bin_center=1.25,
                records=9,
                bin_width=0.5,
                bin_start=1.0,
                bin_end=1.5,
            ),
        ]

        fig = views.histogram(
            rows,
            "Magnitude",
        )

        self.assertEqual(
            list(fig.data[0].y),
            [9],
        )

        self.assertEqual(
            list(fig.data[0].width),
            [0.5],
        )


    def test_boxplot_uses_backend_summary(self):

        row = dict(
            measurement_count=10,
            q1=1,
            median=2,
            q3=3,
            lower_whisker=0,
            upper_whisker=4,
            mean=2,
        )

        fig = views.boxplot(
            row,
            "Magnitude",
        )

        self.assertEqual(
            list(fig.data[0].median),
            [2],
        )

        empty = views.boxplot(
            {"measurement_count": 0},
            "Magnitude",
        )

        self.assertEqual(
            len(empty.data),
            0,
        )

    # ========================================================
    # Spatial Visualization
    # ========================================================

    def test_grid_map_and_offline_fallback(self):

        rows = [

            dict(
                latitude_center=-7,
                longitude_center=113,
                records=100,
                marker_size=20.0,
                marker_color=2.0,
            ),
        ]

        geo = views.spatial_grid(
            rows,
            True,
        ).data[0]

        xy = views.spatial_grid(
            rows,
            False,
        ).data[0]

        self.assertEqual(
            list(geo.lon),
            list(xy.x),
        )

        self.assertEqual(
            list(geo.lat),
            list(xy.y),
        )

        self.assertEqual(
            list(geo.marker.color),
            [2.0],
        )


    def test_points_keep_missing_magnitude(self):

        row = dict(
            magnitude_status="Sentinel candidate",
            longitude=110.0,
            latitude=-7.0,
            id="id",
            magnitude_for_plot=None,
            depth=20.0,
        )

        fig = views.spatial_points(
            [row]
        )

        self.assertEqual(
            fig.data[0].customdata[0][0],
            None,
        )

    # ========================================================
    # Quality and Category Visualization
    # ========================================================

    def test_category_quality_and_region_charts(self):

        category_rows = [

            dict(
                category="Unknown",
                records=8,
            ),
        ]

        category_fig = views.categories(
            category_rows,
            "Category",
        )

        self.assertEqual(
            list(category_fig.data[0].y),
            [8],
        )

        quality_rows = [

            dict(
                records=9,
                quality_label="Missing",
                percentage_of_events=90.0,
            ),
        ]

        quality_fig = views.quality(
            quality_rows
        )

        self.assertEqual(
            list(quality_fig.data[0].x),
            [9],
        )

        region_rows = [

            dict(
                records=10,
                region_display="A",
                percentage=50.0,
            ),
        ]

        region_fig = views.top_regions(
            region_rows
        )

        self.assertEqual(
            list(region_fig.data[0].x),
            [10],
        )


    def test_scatter_and_reference_status(self):

        rows = [

            dict(
                id="A",
                mag=1.0,
                depth=10.0,
                outlier_label="Reference inlier",
            ),
        ]

        scatter = views.magnitude_depth(
            rows
        )

        self.assertEqual(
            list(scatter.data[0].x),
            [1.0],
        )

        reference = [

            dict(
                attribute="Magnitude",
                category="Unknown",
                records=3,
            ),
        ]

        fig = views.reference_outliers(
            reference
        )

        self.assertEqual(
            list(fig.data[0].y),
            [3],
        )

    # ========================================================
    # Empty Visualization Safety
    # ========================================================

    def test_empty_chart_inputs(self):

        functions = (

            views.temporal_monthly,

            views.temporal_yearly,

            views.temporal_growth,

            views.temporal_moving,

            views.spatial_grid,

            views.spatial_points,

            views.top_regions,

            views.quality,

            views.reference_outliers,

            views.magnitude_depth,
        )

        for function in functions:

            self.assertIsNotNone(
                function([]).to_json()
            )


if __name__ == "__main__":

    unittest.main()
