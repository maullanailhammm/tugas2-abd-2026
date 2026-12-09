"""Query correctness, filtering, and connection lifecycle."""

import unittest

from datetime import date

from ._support import (
    BASELINE,
    QueryFilters,
    FILTERS_2020,
    SHALLOW_M4_2020,
    UNKNOWN_REGION,
    independent_population,
    open_engine,
)


class TestQueries(unittest.TestCase):

    def test_event_scope_counts(self):

        with open_engine() as engine:

            all_events = engine.query_event_count(
                QueryFilters(event_scope="All Events")
            )

            earthquakes = engine.query_event_count()

            other_events = engine.query_event_count(
                QueryFilters(event_scope="Other Events")
            )

            self.assertEqual(
                all_events,
                BASELINE["total_events"],
            )

            self.assertEqual(
                earthquakes,
                BASELINE["earthquake_events"],
            )

            self.assertEqual(
                other_events,
                BASELINE["other_events"],
            )

            self.assertEqual(
                earthquakes + other_events,
                all_events,
            )

    def test_independent_filtered_counts(self):

        cases = (
            (FILTERS_2020, False, 191407),
            (SHALLOW_M4_2020, True, 9251),
        )

        with open_engine() as engine:

            for filters, shallow, expected in cases:

                with self.subTest(shallow=shallow):

                    independent = independent_population(
                        date(2020, 1, 1),
                        date(2020, 12, 31),
                        shallow=shallow,
                    )

                    self.assertEqual(independent, expected)

                    self.assertEqual(
                        engine.query_event_count(filters),
                        independent,
                    )

    def test_sentinel_policy(self):

        with open_engine() as engine:

            excluded = engine.query_kpi(
                exclude_sentinel=True
            ).row(0, named=True)

            included = engine.query_kpi(
                exclude_sentinel=False
            ).row(0, named=True)

        self.assertEqual(
            excluded["total_events"],
            included["total_events"],
        )

        self.assertEqual(
            excluded["magnitude_records"],
            2766477,
        )

        self.assertEqual(
            included["magnitude_records"],
            2766871,
        )

        self.assertEqual(
            included["sentinel_candidates"],
            394,
        )

    def test_missing_and_zero_coverage(self):

        missing = QueryFilters(
            start_date=date(2014, 1, 1),
            end_date=date(2014, 12, 31),
        )

        observed_zero = QueryFilters(
            start_date=date(2020, 2, 1),
            end_date=date(2020, 2, 29),
            region_labels=(UNKNOWN_REGION,),
        )

        with open_engine() as engine:

            missing_frame = engine.query_window_trends(
                missing
            )

            zero_frame = engine.query_window_trends(
                observed_zero
            )

        self.assertEqual(missing_frame.height, 12)

        self.assertEqual(
            missing_frame["record_count"].null_count(),
            12,
        )

        self.assertEqual(zero_frame.height, 1)

        self.assertEqual(
            zero_frame["record_count"].item(),
            0,
        )

        self.assertTrue(
            zero_frame["observed_month"].item()
        )

    def test_invalid_inputs_rejected(self):

        with open_engine() as engine:

            operations = {
                "event_scope":
                    lambda: engine.query_event_count(
                        QueryFilters(event_scope="invalid")
                    ),

                "reversed_dates":
                    lambda: engine.query_event_count(
                        QueryFilters(
                            start_date=date(2021, 1, 1),
                            end_date=date(2020, 1, 1),
                        )
                    ),

                "nonfinite_magnitude":
                    lambda: engine.query_event_count(
                        QueryFilters(
                            min_magnitude=float("nan")
                        )
                    ),

                "page_size":
                    lambda: engine.query_data_page(
                        page_size=501
                    ),

                "sort_column":
                    lambda: engine.query_data_page(
                        sort_by="invalid"
                    ),
            }

            for name, operation in operations.items():

                with self.subTest(case=name):

                    with self.assertRaises(
                        (ValueError, TypeError, OverflowError)
                    ):
                        operation()

    def test_connection_lifecycle(self):

        with open_engine() as engine:

            self.assertFalse(engine.closed)

            self.assertEqual(
                engine.query_event_count(),
                BASELINE["earthquake_events"],
            )

        self.assertTrue(engine.closed)


if __name__ == "__main__":
    unittest.main()
