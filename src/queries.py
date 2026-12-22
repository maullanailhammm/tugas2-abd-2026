"""Reusable DuckDB query engine for Global Earthquake Analytics.

Source: validated notebook 06_duckdb_query_engine.ipynb.

The engine reads processed Parquet datasets and returns
bounded analytical results as Polars DataFrames.
"""

# Generated from validated notebook

from __future__ import annotations

import math
import csv

from io import StringIO
from pathlib import Path
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from calendar import monthrange
from typing import List, Optional

import duckdb
import polars as pl


PROCESSED_FILES = {
    "earthquake_events": "earthquake_features.parquet",
    "temporal_calendar": "temporal_calendar.parquet",
    "iqr_thresholds": "iqr_thresholds.parquet",
}


# Query filter and analytical configuration


@dataclass(frozen=True)
class QueryFilters:

    event_scope: str = "Earthquake"

    start_date: date | None = None

    end_date: date | None = None

    region_labels: tuple[str, ...] | None = None

    event_types: tuple[str, ...] | None = None

    magnitude_types: tuple[str, ...] | None = None

    min_magnitude: float | None = None

    max_magnitude: float | None = None

    min_depth: float | None = None

    max_depth: float | None = None


DEFAULT_FILTERS = QueryFilters()


VALID_EVENT_SCOPES = (
    "Earthquake",
    "Other Events",
    "All Events"
)


DEFAULT_EXCLUDE_SENTINEL = True


HISTOGRAM_WIDTHS = {
    "mag": 0.5,
    "depth": 25.0
}


MAX_SCATTER_POINTS = 5_000


VALID_DISTRIBUTION_COLUMNS = (
    "mag",
    "depth"
)


VALID_CATEGORY_COLUMNS = (
    "magnitude_category",
    "depth_category",
    "type",
    "magType",
    "magnitude_outlier_status",
    "depth_outlier_status"
)


OUTLIER_STATUSES = (
    "Lower Outlier",
    "Upper Outlier"
)


OUTLIER_STATUS_ORDER = (
    "Inlier",
    "Lower Outlier",
    "Upper Outlier",
    "Unknown"
)


SPATIAL_GRID_SIZE = 2.0


LATITUDE_GRID_COUNT = 90


LONGITUDE_GRID_COUNT = 180


MAXIMUM_GLOBAL_GRIDS = (

    LATITUDE_GRID_COUNT

    * LONGITUDE_GRID_COUNT
)


MAX_MAP_POINTS = 5_000


DEFAULT_TOP_REGIONS = 10


MAX_TOP_REGIONS = 100


DEFAULT_PAGE_SIZE = 100


MAX_PAGE_SIZE = 500


MAX_EXPORT_RECORDS = 50_000


MAX_SEARCH_LENGTH = 200


EXPLORER_COLUMNS = (

    "id",

    "time",

    "event_date",

    "type",

    "place",

    "region_label",

    "latitude",

    "longitude",

    "mag",

    "magType",

    "depth",

    "magnitude_category",

    "depth_category",

    "status",

    "sentinel_candidate",

    "negative_depth_flag",

    "extreme_depth_flag",

    "magnitude_outlier_status",

    "depth_outlier_status",

    "any_outlier"
)


EXPLORER_SORT_COLUMNS = (

    "time",

    "mag",

    "depth",

    "region_label",

    "id"
)


EXPLORER_SELECT = ", ".join(

    f'"{column}"'

    for column

    in EXPLORER_COLUMNS
)


# Parameterized query helpers


def validate_filters(filters):

    if not isinstance(filters, QueryFilters):

        raise TypeError(
            "filters must be a QueryFilters instance."
        )

    if filters.event_scope not in VALID_EVENT_SCOPES:

        raise ValueError(
            "Invalid event scope."
        )

    # Validate dates
    for field in [
        "start_date",
        "end_date"
    ]:

        value = getattr(filters, field)

        if value is not None:

            if (
                not isinstance(value, date)
                or isinstance(value, datetime)
            ):

                raise TypeError(
                    f"{field} must be a date."
                )

    if (
        filters.start_date is not None

        and filters.end_date is not None

        and filters.start_date > filters.end_date
    ):

        raise ValueError(
            "Start date must not exceed end date."
        )

    # Validate numeric filters
    numeric_fields = [
        "min_magnitude",
        "max_magnitude",
        "min_depth",
        "max_depth"
    ]

    for field in numeric_fields:

        value = getattr(filters, field)

        if value is not None:

            if (
                isinstance(value, bool)

                or not isinstance(value, (int, float))

                or not math.isfinite(value)
            ):

                raise ValueError(
                    f"Invalid numerical filter: {field}"
                )

    # Validate numerical ranges
    if (
        filters.min_magnitude is not None

        and filters.max_magnitude is not None

        and filters.min_magnitude
        > filters.max_magnitude
    ):

        raise ValueError(
            "Invalid magnitude range."
        )

    if (
        filters.min_depth is not None

        and filters.max_depth is not None

        and filters.min_depth
        > filters.max_depth
    ):

        raise ValueError(
            "Invalid depth range."
        )

    # Validate category selections
    for field in [
        "region_labels",
        "event_types",
        "magnitude_types"
    ]:

        values = getattr(filters, field)

        if values is None:
            continue

        if (
            not isinstance(values, tuple)
            or len(values) == 0
        ):

            raise ValueError(
                f"{field} must be a non-empty tuple "
                "or None."
            )

        if not all(
            isinstance(value, str)
            and value.strip()

            for value in values
        ):

            raise ValueError(
                f"Invalid category values: {field}"
            )

    return filters


def build_where_clause(filters=None):

    if filters is None:
        filters = DEFAULT_FILTERS

    validate_filters(filters)

    conditions = []
    parameters = []

    # Event scope
    if filters.event_scope == "Earthquake":

        conditions.append(
            "type = ?"
        )

        parameters.append(
            "earthquake"
        )

    elif filters.event_scope == "Other Events":

        conditions.append(
            "type IS DISTINCT FROM ?"
        )

        parameters.append(
            "earthquake"
        )

    # Date range
    if filters.start_date is not None:

        conditions.append(
            "event_date >= ?"
        )

        parameters.append(
            filters.start_date
        )

    if filters.end_date is not None:

        conditions.append(
            "event_date <= ?"
        )

        parameters.append(
            filters.end_date
        )

    # Category filters
    category_filters = [
        ("region_label", filters.region_labels),
        ("type", filters.event_types),
        ("magType", filters.magnitude_types)
    ]

    for column, values in category_filters:

        if values is not None:

            placeholders = ", ".join(
                "?" for _ in values
            )

            conditions.append(
                f"{column} IN ({placeholders})"
            )

            parameters.extend(values)

    # Magnitude and depth filters
    numeric_filters = [
        ("mag", ">=", filters.min_magnitude),
        ("mag", "<=", filters.max_magnitude),
        ("depth", ">=", filters.min_depth),
        ("depth", "<=", filters.max_depth)
    ]

    for column, operator, value in numeric_filters:

        if value is not None:

            conditions.append(
                f"{column} {operator} ?"
            )

            parameters.append(value)

    # Build final SQL condition
    where_clause = (

        "WHERE " + " AND ".join(conditions)

        if conditions

        else ""
    )

    return where_clause, parameters


def magnitude_condition(
    exclude_sentinel=DEFAULT_EXCLUDE_SENTINEL
):

    if not isinstance(exclude_sentinel, bool):
        raise TypeError(
            "exclude_sentinel must be a boolean."
        )

    condition = "isfinite(mag)"

    if exclude_sentinel:

        condition += (
            " AND NOT sentinel_candidate"
        )

    return condition


def build_monthly_sql(
    filters=None,
    exclude_sentinel=DEFAULT_EXCLUDE_SENTINEL
):

    if filters is None:
        filters = DEFAULT_FILTERS

    validate_filters(filters)

    where_clause, parameters = (
        build_where_clause(filters)
    )

    valid_mag = magnitude_condition(
        exclude_sentinel
    )

    sql = f"""
        WITH bounds AS (

            SELECT
                CAST(? AS DATE) AS start_date,
                CAST(? AS DATE) AS end_date
        ),

        monthly_events AS (

            SELECT
                year_month AS period,

                COUNT(*) AS record_count,

                COUNT(*) FILTER (
                    WHERE {valid_mag}
                ) AS magnitude_records,

                SUM(mag) FILTER (
                    WHERE {valid_mag}
                ) AS magnitude_sum,

                AVG(mag) FILTER (
                    WHERE {valid_mag}
                ) AS average_magnitude,

                MAX(mag) FILTER (
                    WHERE {valid_mag}
                ) AS maximum_magnitude,

                COUNT(*) FILTER (
                    WHERE isfinite(depth)
                ) AS depth_records,

                SUM(depth) FILTER (
                    WHERE isfinite(depth)
                ) AS depth_sum,

                AVG(depth) FILTER (
                    WHERE isfinite(depth)
                ) AS average_depth

            FROM earthquake_events

            {where_clause}

            GROUP BY year_month
        )

        SELECT
            c."Period" AS period,

            c."File Present"
                AS file_present,

            c."Boundary Period"
                AS boundary_period,

            c."Event Record Present"
                AS observed_month,

            c."Period Status"
                AS period_status,

            c."Comparison Eligible"
                AS calendar_eligible,

            (
                (
                    b.start_date IS NULL
                    OR b.start_date <= c."Period"
                )
                AND
                (
                    b.end_date IS NULL
                    OR b.end_date >= LAST_DAY(c."Period")
                )
            ) AS full_selected_month,

            (
                c."Comparison Eligible"

                AND (
                    b.start_date IS NULL
                    OR b.start_date <= c."Period"
                )

                AND (
                    b.end_date IS NULL
                    OR b.end_date >= LAST_DAY(c."Period")
                )

            ) AS comparison_eligible,

            CASE
                WHEN c."Event Record Present"

                THEN COALESCE(
                    m.record_count,
                    CAST(0 AS BIGINT)
                )

                ELSE NULL

            END AS record_count,

            CASE
                WHEN c."Event Record Present"

                THEN COALESCE(
                    m.magnitude_records,
                    CAST(0 AS BIGINT)
                )

                ELSE NULL

            END AS magnitude_records,

            m.magnitude_sum,

            m.average_magnitude,

            m.maximum_magnitude,

            CASE
                WHEN c."Event Record Present"

                THEN COALESCE(
                    m.depth_records,
                    CAST(0 AS BIGINT)
                )

                ELSE NULL

            END AS depth_records,

            m.depth_sum,

            m.average_depth

        FROM temporal_calendar AS c

        CROSS JOIN bounds AS b

        LEFT JOIN monthly_events AS m

            ON c."Period" = m.period

        WHERE
            (
                b.start_date IS NULL
                OR LAST_DAY(c."Period") >= b.start_date
            )

            AND

            (
                b.end_date IS NULL
                OR c."Period" <= b.end_date
            )
    """

    return sql, [

        filters.start_date,

        filters.end_date,

        *parameters
    ]


def validate_bounded_integer(
    value,
    name,
    minimum,
    maximum
):

    if (
        isinstance(value, bool)

        or not isinstance(value, int)

        or not minimum <= value <= maximum
    ):

        raise ValueError(
            f"{name} must be an integer "
            f"between {minimum} and {maximum}."
        )

    return value


def add_where_condition(
    where_clause,
    condition
):

    if where_clause:

        return (
            where_clause
            + " AND ("
            + condition
            + ")"
        )

    return (
        "WHERE (" + condition + ")"
    )


def measurement_condition(
    attribute,
    exclude_sentinel=DEFAULT_EXCLUDE_SENTINEL
):

    if attribute not in VALID_DISTRIBUTION_COLUMNS:

        raise ValueError(
            "Unsupported measurement attribute."
        )

    if not isinstance(exclude_sentinel, bool):

        raise TypeError(
            "exclude_sentinel must be boolean."
        )

    if attribute == "mag":

        return magnitude_condition(
            exclude_sentinel
        )

    return "isfinite(depth)"


def build_explorer_where(
    filters=None,
    search=None
):

    where_clause, parameters = (
        build_where_clause(filters)
    )

    if search is None:

        return where_clause, parameters

    if not isinstance(search, str):

        raise TypeError(
            "Search must be a string or None."
        )

    search = search.strip()

    if len(search) > MAX_SEARCH_LENGTH:

        raise ValueError(
            "Search text is too long."
        )

    if not search:

        return where_clause, parameters

    search_condition = """
        (
            CONTAINS(
                LOWER(COALESCE(place, '')),
                LOWER(?)
            )

            OR CONTAINS(
                LOWER(COALESCE(region_label, '')),
                LOWER(?)
            )

            OR CONTAINS(
                LOWER(COALESCE(id, '')),
                LOWER(?)
            )
        )
    """

    where_clause = add_where_condition(

        where_clause,

        search_condition
    )

    parameters.extend([

        search,

        search,

        search
    ])

    return where_clause, parameters


def build_explorer_order(
    sort_by="time",
    sort_direction="desc"
):

    if sort_by not in EXPLORER_SORT_COLUMNS:

        raise ValueError(
            "Unsupported sorting column."
        )

    if not isinstance(sort_direction, str):

        raise TypeError(
            "Sort direction must be a string."
        )

    direction = sort_direction.upper()

    if direction not in ("ASC", "DESC"):

        raise ValueError(
            "Invalid sorting direction."
        )

    order_clause = (

        f'ORDER BY "{sort_by}" '

        f'{direction} NULLS LAST'
    )

    # Stable tie-breaking for pagination.
    if sort_by != "id":

        order_clause += ', "id" ASC'

    return order_clause


class QueryEngine:
    """Independent connection and analytical query manager.

    Use from_parquet() to create an owned connection.
    A supplied connection remains owned by its caller.

    One engine should not execute concurrent queries
    on the same connection without synchronization.
    """

    def __init__(self, connection, *, owns_connection=False):

        if not isinstance(
            connection,
            duckdb.DuckDBPyConnection
        ):
            raise TypeError(
                "A DuckDB connection is required."
            )

        self._connection = connection
        self._owns_connection = owns_connection
        self._closed = False

    @classmethod
    def from_parquet(
        cls,
        processed_dir,
        *,
        memory_limit="4GB",
        threads=4
    ):
        """Create a connection and register the Parquet views."""

        validate_bounded_integer(
            threads,
            "DuckDB threads",
            1,
            128
        )

        processed_dir = Path(
            processed_dir
        ).resolve()

        paths = {
            view_name: processed_dir / filename
            for view_name, filename
            in PROCESSED_FILES.items()
        }

        for path in paths.values():

            if not path.is_file():

                raise FileNotFoundError(
                    f"Required Parquet file not found: {path}"
                )

        return cls._from_artifact_uris(
            {
                view_name: path.as_posix()
                for view_name, path in paths.items()
            },
            memory_limit=memory_limit,
            threads=threads,
        )

    @classmethod
    def from_data_source(
        cls,
        data_source,
        *,
        memory_limit="4GB",
        threads=4,
    ):
        """Create views from a configured local or remote data source."""
        validate_bounded_integer(
            threads,
            "DuckDB threads",
            1,
            128,
        )

        artifact_uris = {
            view_name: data_source.artifact_uri(filename)
            for view_name, filename in PROCESSED_FILES.items()
        }

        if not data_source.is_remote:
            for uri in artifact_uris.values():
                if not Path(uri).is_file():
                    raise FileNotFoundError(
                        f"Required Parquet file not found: {uri}"
                    )

        return cls._from_artifact_uris(
            artifact_uris,
            memory_limit=memory_limit,
            threads=threads,
            configure_connection=data_source.configure_connection,
        )

    @classmethod
    def _from_artifact_uris(
        cls,
        artifact_uris,
        *,
        memory_limit,
        threads,
        configure_connection=None,
    ):
        connection = duckdb.connect(
            database=":memory:",
            config={
                "memory_limit": memory_limit,
                "threads": threads,
                "TimeZone": "UTC"
            }
        )

        try:

            if configure_connection is not None:
                configure_connection(connection)

            for view_name, uri in artifact_uris.items():

                connection.read_parquet(
                    uri
                ).create_view(
                    view_name,
                    replace=True
                )

        except Exception:

            connection.close()
            raise

        return cls(
            connection,
            owns_connection=True
        )

    @property
    def closed(self):
        return self._closed

    def query_df(self, sql, params=None):
        """Execute trusted SQL with bound parameters."""

        if self._closed:

            raise RuntimeError(
                "The query engine is closed."
            )

        parameters = (
            list(params)
            if params is not None
            else []
        )

        return self._connection.sql(
            sql,
            params=parameters
        ).pl()

    def query_scalar(self, sql, params=None):

        return self.query_df(
            sql,
            params
        ).item()

    def close(self):

        if self._closed:
            return

        if self._owns_connection:
            self._connection.close()

        self._closed = True

    def __enter__(self):

        if self._closed:

            raise RuntimeError(
                "The query engine is closed."
            )

        return self

    def __exit__(
        self,
        exc_type,
        exc_value,
        traceback
    ):

        self.close()

        return False

    def query_event_count(self, filters=None):

        where_clause, parameters = (
            build_where_clause(filters)
        )

        return self.query_df(

            f"""
            SELECT COUNT(*) AS records
            FROM earthquake_events
            {where_clause}
            """,

            parameters
        )["records"].item()

    def query_kpi(self, 
        filters=None,
        exclude_sentinel=DEFAULT_EXCLUDE_SENTINEL
    ):

        where_clause, parameters = (
            build_where_clause(filters)
        )

        valid_mag = magnitude_condition(
            exclude_sentinel
        )

        sql = f"""
            SELECT
                COUNT(*) AS total_events,

                COUNT(*) FILTER (
                    WHERE type = 'earthquake'
                ) AS earthquake_events,

                COUNT(*) FILTER (
                    WHERE type IS DISTINCT FROM 'earthquake'
                ) AS other_events,

                COUNT(*) FILTER (
                    WHERE mag IS NULL
                ) AS missing_magnitude_records,

                COUNT(*) FILTER (
                    WHERE isfinite(mag)
                ) AS finite_magnitude_records,

                COUNT(*) FILTER (
                    WHERE sentinel_candidate
                ) AS sentinel_candidates,

                COUNT(*) FILTER (
                    WHERE {valid_mag}
                ) AS magnitude_records,

                AVG(mag) FILTER (
                    WHERE {valid_mag}
                ) AS average_magnitude,

                MAX(mag) FILTER (
                    WHERE {valid_mag}
                ) AS maximum_magnitude,

                MIN(mag) FILTER (
                    WHERE {valid_mag}
                ) AS minimum_magnitude,

                AVG(depth) FILTER (
                    WHERE isfinite(depth)
                ) AS average_depth

            FROM earthquake_events

            {where_clause}
        """

        return self.query_df(
            sql,
            parameters
        )

    def query_monthly_trend(self, 
        filters=None,
        exclude_sentinel=DEFAULT_EXCLUDE_SENTINEL
    ):

        sql, parameters = build_monthly_sql(
            filters,
            exclude_sentinel
        )

        return self.query_df(

            sql + "\nORDER BY period",

            parameters
        )

    def query_yearly_trend(self, 
        filters=None,
        exclude_sentinel=DEFAULT_EXCLUDE_SENTINEL
    ):

        monthly_sql, parameters = (
            build_monthly_sql(
                filters,
                exclude_sentinel
            )
        )

        sql = f"""
            WITH monthly AS (
                {monthly_sql}
            ),

            yearly AS (

                SELECT
                    CAST(
                        EXTRACT(YEAR FROM period)
                        AS INTEGER
                    ) AS year,

                    COUNT(*) AS calendar_months,

                    COUNT(*) FILTER (
                        WHERE observed_month
                    ) AS observed_months,

                    COUNT(*) FILTER (
                        WHERE NOT observed_month
                    ) AS missing_months,

                    COUNT(*) FILTER (
                        WHERE boundary_period
                    ) AS boundary_months,

                    COUNT(*) FILTER (
                        WHERE comparison_eligible
                    ) AS eligible_months,

                    CAST(
                        SUM(record_count)
                        AS BIGINT
                    ) AS record_count,

                    CAST(
                        SUM(magnitude_records)
                        AS BIGINT
                    ) AS magnitude_records,

                    SUM(magnitude_sum)
                    / NULLIF(
                        SUM(magnitude_records),
                        0
                    ) AS average_magnitude,

                    MAX(maximum_magnitude)
                        AS maximum_magnitude,

                    SUM(depth_sum)
                    / NULLIF(
                        SUM(depth_records),
                        0
                    ) AS average_depth

                FROM monthly

                GROUP BY 1
            )

            SELECT
                *,

                eligible_months = 12
                    AND calendar_months = 12
                    AS comparison_eligible,

                CASE

                    WHEN observed_months = 0

                    THEN 'No data available'

                    WHEN eligible_months = 12
                         AND calendar_months = 12

                    THEN 'Full eligible year'

                    ELSE 'Partial coverage'

                END AS coverage_status

            FROM yearly

            ORDER BY year
        """

        return self.query_df(
            sql,
            parameters
        )

    def query_window_trends(self, 
        filters=None,
        exclude_sentinel=DEFAULT_EXCLUDE_SENTINEL
    ):

        monthly_sql, parameters = (
            build_monthly_sql(
                filters,
                exclude_sentinel
            )
        )

        sql = f"""
            WITH monthly AS (

                {monthly_sql}
            ),

            windowed AS (

                SELECT
                    *,

                    LAG(period, 1) OVER (
                        ORDER BY period
                    ) AS previous_month,

                    LAG(record_count, 1) OVER (
                        ORDER BY period
                    ) AS previous_month_count,

                    LAG(comparison_eligible, 1) OVER (
                        ORDER BY period
                    ) AS previous_month_eligible,

                    LAG(period, 12) OVER (
                        ORDER BY period
                    ) AS previous_year_month,

                    LAG(record_count, 12) OVER (
                        ORDER BY period
                    ) AS previous_year_count,

                    LAG(comparison_eligible, 12) OVER (
                        ORDER BY period
                    ) AS previous_year_eligible,

                    CASE

                        WHEN observed_month

                        THEN CAST(

                            SUM(record_count) OVER (

                                ORDER BY period

                                ROWS BETWEEN
                                    UNBOUNDED PRECEDING
                                    AND CURRENT ROW
                            )

                            AS BIGINT
                        )

                        ELSE NULL

                    END AS cumulative_observed_records

                FROM monthly
            )

            SELECT
                *,

                CASE

                    WHEN comparison_eligible

                    AND previous_month_eligible

                    AND DATE_DIFF(
                        'month',
                        previous_month,
                        period
                    ) = 1

                    AND previous_month_count > 0

                    THEN (

                        record_count
                        - previous_month_count

                    ) * 100.0

                    / NULLIF(
                        previous_month_count,
                        0
                    )

                    ELSE NULL

                END AS mom_change_pct,

                CASE

                    WHEN comparison_eligible

                    AND previous_year_eligible

                    AND DATE_DIFF(
                        'month',
                        previous_year_month,
                        period
                    ) = 12

                    AND previous_year_count > 0

                    THEN (

                        record_count
                        - previous_year_count

                    ) * 100.0

                    / NULLIF(
                        previous_year_count,
                        0
                    )

                    ELSE NULL

                END AS yoy_change_pct

            FROM windowed

            ORDER BY period
        """

        return self.query_df(
            sql,
            parameters
        )

    def query_date_coverage(self, 
        start_date,
        end_date
    ):

        if start_date > end_date:

            raise ValueError(
                "Invalid coverage date range."
            )

        start_month = start_date.replace(
            day=1
        )

        end_month = end_date.replace(
            day=1
        )

        expected_months = (

            (end_month.year - start_month.year) * 12

            + end_month.month

            - start_month.month

            + 1
        )

        result = self.query_df("""

            SELECT
                COUNT(*) AS calendar_months,

                COUNT(*) FILTER (
                    WHERE "Comparison Eligible"
                ) AS eligible_months,

                COUNT(*) FILTER (
                    WHERE NOT "Event Record Present"
                ) AS missing_months,

                COUNT(*) FILTER (
                    WHERE "Boundary Period"
                ) AS boundary_months

            FROM temporal_calendar

            WHERE "Period" BETWEEN ? AND ?

        """, [

            start_month,

            end_month
        ]).row(0, named=True)

        coverage_valid = (

            result["calendar_months"]
            == expected_months

            and result["eligible_months"]
            == expected_months
        )

        return {

            "expected_months": expected_months,

            **result,

            "coverage_valid": coverage_valid
        }

    def query_period_change(self, filters=None):

        if filters is None:
            filters = DEFAULT_FILTERS

        validate_filters(filters)

        result = {

            "current_start": None,

            "current_end": None,

            "previous_start": None,

            "previous_end": None,

            "period_days": None,

            "current_count": None,

            "previous_count": None,

            "current_coverage_valid": None,

            "previous_coverage_valid": None,

            "period_change_pct": None,

            "comparison_mode": None,

            "status": None
        }

        # --------------------------------------------------------
        # D1. Resolve current comparison period
        # --------------------------------------------------------

        if (
            filters.start_date is None

            and filters.end_date is None
        ):

            latest_eligible_month = self.query_scalar("""

                SELECT MAX("Period")

                FROM temporal_calendar

                WHERE "Comparison Eligible"
            """)

            if latest_eligible_month is None:

                result["status"] = (
                    "no_eligible_month"
                )

                return result

            current_start = latest_eligible_month

            last_day = monthrange(

                current_start.year,

                current_start.month
            )[1]

            current_end = current_start.replace(
                day=last_day
            )

            result["comparison_mode"] = (
                "latest_eligible_month"
            )

        elif (
            filters.start_date is None

            or filters.end_date is None
        ):

            result["comparison_mode"] = (
                "custom_date_range"
            )

            result["status"] = (
                "incomplete_date_filter"
            )

            return result

        else:

            current_start = filters.start_date

            current_end = filters.end_date

            result["comparison_mode"] = (
                "custom_date_range"
            )

        # --------------------------------------------------------
        # D2. Equal-duration previous period
        # --------------------------------------------------------

        period_days = (
            current_end - current_start
        ).days + 1

        result.update({

            "current_start": current_start,

            "current_end": current_end,

            "period_days": period_days
        })

        if current_start.toordinal() <= period_days:

            result["status"] = (
                "previous_period_out_of_range"
            )

            return result

        previous_end = (

            current_start

            - timedelta(days=1)
        )

        previous_start = (

            current_start

            - timedelta(days=period_days)
        )

        result.update({

            "previous_start": previous_start,

            "previous_end": previous_end
        })

        # --------------------------------------------------------
        # D3. Coverage validation
        # --------------------------------------------------------

        current_coverage = self.query_date_coverage(
            current_start,
            current_end
        )

        previous_coverage = self.query_date_coverage(
            previous_start,
            previous_end
        )

        result["current_coverage_valid"] = (
            current_coverage["coverage_valid"]
        )

        result["previous_coverage_valid"] = (
            previous_coverage["coverage_valid"]
        )

        # --------------------------------------------------------
        # D4. Preserve non-date filters
        # --------------------------------------------------------

        current_filters = replace(

            filters,

            start_date=current_start,

            end_date=current_end
        )

        previous_filters = replace(

            filters,

            start_date=previous_start,

            end_date=previous_end
        )

        # Only report a comparison count when its
        # calendar coverage is eligible.

        if current_coverage["coverage_valid"]:

            result["current_count"] = (
                self.query_event_count(
                    current_filters
                )
            )

        if previous_coverage["coverage_valid"]:

            result["previous_count"] = (
                self.query_event_count(
                    previous_filters
                )
            )

        if not current_coverage["coverage_valid"]:

            result["status"] = (
                "current_period_unavailable"
            )

            return result

        if not previous_coverage["coverage_valid"]:

            result["status"] = (
                "previous_period_unavailable"
            )

            return result

        # --------------------------------------------------------
        # D5. Calculate period change
        # --------------------------------------------------------

        current_count = result["current_count"]

        previous_count = result["previous_count"]

        if previous_count == 0:

            result["status"] = (
                "previous_count_zero"
            )

            return result

        result["period_change_pct"] = (

            (current_count - previous_count)

            / previous_count

            * 100.0
        )

        result["status"] = "ok"

        return result

    def query_dashboard_kpi(self, 
        filters=None,
        exclude_sentinel=DEFAULT_EXCLUDE_SENTINEL
    ):

        if filters is None:
            filters = DEFAULT_FILTERS

        validate_filters(filters)

        kpi_result = self.query_kpi(

            filters,

            exclude_sentinel=exclude_sentinel

        ).row(0, named=True)

        period_result = self.query_period_change(
            filters
        )

        if filters.event_scope == "Earthquake":

            count_label = "Total Earthquakes"

        elif filters.event_scope == "Other Events":

            count_label = "Total Other Events"

        else:

            count_label = "Total Events"

        return {

            "count_label": count_label,

            "event_scope": filters.event_scope,

            "exclude_sentinel": exclude_sentinel,

            "kpi": kpi_result,

            "period_change": period_result
        }

    def query_histogram(self, 
        attribute,
        filters=None,
        exclude_sentinel=DEFAULT_EXCLUDE_SENTINEL
    ):

        condition = measurement_condition(
            attribute,
            exclude_sentinel
        )

        bin_width = HISTOGRAM_WIDTHS[attribute]

        where_clause, parameters = (
            build_where_clause(filters)
        )

        where_clause = add_where_condition(
            where_clause,
            condition
        )

        sql = f"""
            WITH histogram_bins AS (

                SELECT

                    CAST(
                        FLOOR(
                            {attribute} / {bin_width}
                        )
                        AS BIGINT
                    ) AS bin_index,

                    COUNT(*) AS records

                FROM earthquake_events

                {where_clause}

                GROUP BY 1
            )

            SELECT

                bin_index,

                bin_index * {bin_width}
                    AS bin_start,

                (bin_index + 1) * {bin_width}
                    AS bin_end,

                (bin_index + 0.5) * {bin_width}
                    AS bin_center,

                records

            FROM histogram_bins

            ORDER BY bin_index
        """

        return self.query_df(
            sql,
            parameters
        )

    def query_boxplot_stats(self, 
        attribute,
        filters=None,
        exclude_sentinel=DEFAULT_EXCLUDE_SENTINEL
    ):

        condition = measurement_condition(
            attribute,
            exclude_sentinel
        )

        where_clause, parameters = (
            build_where_clause(filters)
        )

        where_clause = add_where_condition(
            where_clause,
            condition
        )

        sql = f"""
            WITH measurements AS (

                SELECT
                    {attribute} AS measurement

                FROM earthquake_events

                {where_clause}
            ),

            quartiles AS (

                SELECT

                    COUNT(*) AS measurement_count,

                    MIN(measurement) AS minimum,

                    QUANTILE_CONT(
                        measurement, 0.25
                    ) AS q1,

                    QUANTILE_CONT(
                        measurement, 0.50
                    ) AS median,

                    QUANTILE_CONT(
                        measurement, 0.75
                    ) AS q3,

                    MAX(measurement) AS maximum,

                    AVG(measurement) AS mean

                FROM measurements
            ),

            bounds AS (

                SELECT
                    *,

                    q3 - q1 AS iqr,

                    q1 - 1.5 * (q3 - q1)
                        AS lower_bound,

                    q3 + 1.5 * (q3 - q1)
                        AS upper_bound

                FROM quartiles
            )

            SELECT

                b.measurement_count,

                b.minimum,

                b.q1,

                b.median,

                b.q3,

                b.maximum,

                b.mean,

                b.iqr,

                b.lower_bound,

                b.upper_bound,

                MIN(m.measurement) FILTER (

                    WHERE m.measurement
                        >= b.lower_bound

                    AND m.measurement
                        <= b.upper_bound

                ) AS lower_whisker,

                MAX(m.measurement) FILTER (

                    WHERE m.measurement
                        >= b.lower_bound

                    AND m.measurement
                        <= b.upper_bound

                ) AS upper_whisker,

                COUNT(m.measurement) FILTER (

                    WHERE m.measurement
                        < b.lower_bound

                ) AS lower_outliers,

                COUNT(m.measurement) FILTER (

                    WHERE m.measurement
                        > b.upper_bound

                ) AS upper_outliers

            FROM bounds AS b

            LEFT JOIN measurements AS m

                ON TRUE

            GROUP BY

                b.measurement_count,

                b.minimum,

                b.q1,

                b.median,

                b.q3,

                b.maximum,

                b.mean,

                b.iqr,

                b.lower_bound,

                b.upper_bound
        """

        return self.query_df(
            sql,
            parameters
        )

    def query_category_distribution(self, 
        attribute,
        filters=None
    ):

        if attribute not in VALID_CATEGORY_COLUMNS:

            raise ValueError(
                "Unsupported category attribute."
            )

        where_clause, parameters = (
            build_where_clause(filters)
        )

        sql = f"""
            SELECT

                {attribute} AS category,

                COUNT(*) AS records,

                COUNT(*) * 100.0

                / NULLIF(
                    SUM(COUNT(*)) OVER (),
                    0
                ) AS percentage

            FROM earthquake_events

            {where_clause}

            GROUP BY {attribute}

            ORDER BY
                records DESC,
                category ASC NULLS LAST
        """

        return self.query_df(
            sql,
            parameters
        )

    def query_quality_summary(self, filters=None):

        where_clause, parameters = (
            build_where_clause(filters)
        )

        sql = f"""
            SELECT

                COUNT(*) AS total_events,

                COUNT(*) FILTER (
                    WHERE coordinate_valid
                ) AS valid_coordinates,

                COUNT(*) FILTER (
                    WHERE NOT coordinate_valid
                ) AS invalid_coordinates,

                COUNT(*) FILTER (
                    WHERE NOT magnitude_available
                ) AS missing_magnitude,

                COUNT(*) FILTER (
                    WHERE NOT depth_available
                ) AS missing_depth,

                COUNT(*) FILTER (
                    WHERE sentinel_candidate
                ) AS sentinel_candidates,

                COUNT(*) FILTER (
                    WHERE negative_depth_flag
                ) AS negative_depth,

                COUNT(*) FILTER (
                    WHERE extreme_depth_flag
                ) AS extreme_depth,

                COUNT(*) FILTER (
                    WHERE measurement_quality_flag
                ) AS measurement_quality_flags,

                COUNT(*) FILTER (
                    WHERE updated_before_event
                ) AS updated_before_event,

                COUNT(*) FILTER (

                    WHERE magnitude_outlier_status IN (
                        'Lower Outlier',
                        'Upper Outlier'
                    )

                ) AS magnitude_outliers,

                COUNT(*) FILTER (

                    WHERE depth_outlier_status IN (
                        'Lower Outlier',
                        'Upper Outlier'
                    )

                ) AS depth_outliers,

                COUNT(*) FILTER (
                    WHERE any_outlier
                ) AS any_outliers,

                COUNT(*) FILTER (

                    WHERE magnitude_outlier_status
                        = 'Unknown'

                ) AS magnitude_outlier_unknown,

                COUNT(*) FILTER (

                    WHERE depth_outlier_status
                        = 'Unknown'

                ) AS depth_outlier_unknown

            FROM earthquake_events

            {where_clause}
        """

        return self.query_df(
            sql,
            parameters
        )

    def query_iqr_reference(self, event_scope=None):

        # None returns all six reference rows.
        # All Events returns the two event-specific scopes
        # used to classify individual records.

        sql = """
            SELECT
                "Scope",
                "Attribute",
                "Q1",
                "Q3",
                "IQR",
                "Lower Bound",
                "Upper Bound",
                "Finite",
                "Unknown"

            FROM iqr_thresholds
        """

        parameters = []

        if event_scope is None:

            pass

        elif event_scope == "All Events":

            sql += """
                WHERE "Scope" IN (?, ?)
            """

            parameters = [
                "Earthquake",
                "Other Events"
            ]

        elif event_scope in (
            "Earthquake",
            "Other Events"
        ):

            sql += """
                WHERE "Scope" = ?
            """

            parameters = [
                event_scope
            ]

        else:

            raise ValueError(
                "Invalid IQR event scope."
            )

        sql += """
            ORDER BY "Scope", "Attribute"
        """

        return self.query_df(
            sql,
            parameters
        )

    def query_magnitude_depth_sample(self, 
        filters=None,
        limit=MAX_SCATTER_POINTS,
        exclude_sentinel=DEFAULT_EXCLUDE_SENTINEL
    ):

        validate_bounded_integer(
            limit,
            "Scatter limit",
            1,
            MAX_SCATTER_POINTS
        )

        where_clause, parameters = (
            build_where_clause(filters)
        )

        condition = (

            magnitude_condition(
                exclude_sentinel
            )

            + " AND isfinite(depth)"
        )

        where_clause = add_where_condition(
            where_clause,
            condition
        )

        sql = f"""
            SELECT

                id,

                time,

                mag,

                depth,

                region_label,

                magnitude_category,

                depth_category,

                any_outlier

            FROM earthquake_events

            {where_clause}

            ORDER BY
                HASH(id),
                id

            LIMIT ?
        """

        return self.query_df(
            sql,
            [*parameters, limit]
        )

    def query_spatial_grid(self, 
        filters=None,
        exclude_sentinel=DEFAULT_EXCLUDE_SENTINEL
    ):

        where_clause, parameters = (
            build_where_clause(filters)
        )

        valid_mag = magnitude_condition(
            exclude_sentinel
        )

        where_clause = add_where_condition(

            where_clause,

            """
            coordinate_valid

            AND lat_bin BETWEEN 0 AND 89

            AND lon_bin BETWEEN 0 AND 179
            """
        )

        sql = f"""
            WITH grid_summary AS (

                SELECT

                    lat_bin,

                    lon_bin,

                    latitude_center,

                    longitude_center,

                    COUNT(*) AS records,

                    COUNT(*) FILTER (

                        WHERE {valid_mag}

                    ) AS magnitude_records,

                    AVG(mag) FILTER (

                        WHERE {valid_mag}

                    ) AS average_magnitude,

                    MAX(mag) FILTER (

                        WHERE {valid_mag}

                    ) AS maximum_magnitude,

                    AVG(depth) FILTER (

                        WHERE isfinite(depth)

                    ) AS average_depth,

                    COUNT(*) FILTER (

                        WHERE any_outlier

                    ) AS outlier_records

                FROM earthquake_events

                {where_clause}

                GROUP BY

                    lat_bin,

                    lon_bin,

                    latitude_center,

                    longitude_center
            )

            SELECT
                *,

                records * 100.0

                / NULLIF(

                    SUM(records) OVER (),

                    0

                ) AS percentage

            FROM grid_summary

            ORDER BY

                records DESC,

                lat_bin ASC,

                lon_bin ASC
        """

        return self.query_df(
            sql,
            parameters
        )

    def query_top_regions(self, 
        filters=None,
        top_n=DEFAULT_TOP_REGIONS,
        exclude_sentinel=DEFAULT_EXCLUDE_SENTINEL
    ):

        validate_bounded_integer(

            top_n,

            "Top regions",

            1,

            MAX_TOP_REGIONS
        )

        where_clause, parameters = (
            build_where_clause(filters)
        )

        valid_mag = magnitude_condition(
            exclude_sentinel
        )

        sql = f"""
            WITH region_summary AS (

                SELECT

                    region_label,

                    COUNT(*) AS records,

                    COUNT(*) FILTER (

                        WHERE NOT region_resolved

                    ) AS unresolved_records,

                    COUNT(*) FILTER (

                        WHERE {valid_mag}

                    ) AS magnitude_records,

                    AVG(mag) FILTER (

                        WHERE {valid_mag}

                    ) AS average_magnitude,

                    MAX(mag) FILTER (

                        WHERE {valid_mag}

                    ) AS maximum_magnitude,

                    AVG(depth) FILTER (

                        WHERE isfinite(depth)

                    ) AS average_depth,

                    COUNT(*) FILTER (

                        WHERE any_outlier

                    ) AS outlier_records

                FROM earthquake_events

                {where_clause}

                GROUP BY region_label
            )

            SELECT
                *,

                records * 100.0

                / NULLIF(

                    SUM(records) OVER (),

                    0

                ) AS percentage

            FROM region_summary

            ORDER BY

                records DESC,

                region_label ASC NULLS LAST

            LIMIT ?
        """

        return self.query_df(

            sql,

            [*parameters, top_n]
        )

    def query_spatial_points(self, 
        filters=None,
        limit=MAX_MAP_POINTS
    ):

        validate_bounded_integer(

            limit,

            "Map point limit",

            1,

            MAX_MAP_POINTS
        )

        where_clause, parameters = (
            build_where_clause(filters)
        )

        where_clause = add_where_condition(

            where_clause,

            "coordinate_valid"
        )

        sql = f"""
            SELECT

                id,

                time,

                latitude,

                longitude,

                mag,

                depth,

                place,

                region_label,

                magnitude_category,

                sentinel_candidate,

                any_outlier

            FROM earthquake_events

            {where_clause}

            ORDER BY

                HASH(id),

                id

            LIMIT ?
        """

        return self.query_df(

            sql,

            [*parameters, limit]
        )

    def query_explorer_count(self, 
        filters=None,
        search=None
    ):

        where_clause, parameters = (
            build_explorer_where(

                filters,

                search
            )
        )

        return self.query_scalar(

            f"""
            SELECT COUNT(*)

            FROM earthquake_events

            {where_clause}
            """,

            parameters
        )

    def query_data_page(self, 
        filters=None,
        search=None,
        page=1,
        page_size=DEFAULT_PAGE_SIZE,
        sort_by="time",
        sort_direction="desc"
    ):

        validate_bounded_integer(

            page,

            "Page",

            1,

            10_000_000
        )

        validate_bounded_integer(

            page_size,

            "Page size",

            1,

            MAX_PAGE_SIZE
        )

        where_clause, parameters = (
            build_explorer_where(

                filters,

                search
            )
        )

        order_clause = build_explorer_order(

            sort_by,

            sort_direction
        )

        offset = (

            page - 1

        ) * page_size

        sql = f"""
            SELECT

                {EXPLORER_SELECT}

            FROM earthquake_events

            {where_clause}

            {order_clause}

            LIMIT ?

            OFFSET ?
        """

        return self.query_df(

            sql,

            [
                *parameters,

                page_size,

                offset
            ]
        )

    def query_explorer_page_info(self, 
        filters=None,
        search=None,
        page=1,
        page_size=DEFAULT_PAGE_SIZE
    ):

        validate_bounded_integer(

            page,

            "Page",

            1,

            10_000_000
        )

        validate_bounded_integer(

            page_size,

            "Page size",

            1,

            MAX_PAGE_SIZE
        )

        total_records = self.query_explorer_count(

            filters,

            search
        )

        total_pages = (

            total_records + page_size - 1

        ) // page_size

        offset = (

            page - 1

        ) * page_size

        page_records = max(

            0,

            min(

                page_size,

                total_records - offset
            )
        )

        return {

            "total_records": total_records,

            "total_pages": total_pages,

            "page": page,

            "page_size": page_size,

            "page_records": page_records,

            "first_record": (

                offset + 1

                if page_records > 0

                else None
            ),

            "last_record": (

                offset + page_records

                if page_records > 0

                else None
            ),

            "has_previous": (

                page > 1

                and page_records > 0
            ),

            "has_next": (

                page < total_pages
            )
        }

    def query_csv_export(self, 
        filters=None,
        search=None,
        max_records=MAX_EXPORT_RECORDS,
        sort_by="time",
        sort_direction="desc"
    ):

        validate_bounded_integer(

            max_records,

            "Export record limit",

            1,

            MAX_EXPORT_RECORDS
        )

        where_clause, parameters = (
            build_explorer_where(

                filters,

                search
            )
        )

        order_clause = build_explorer_order(

            sort_by,

            sort_direction
        )

        matching_records = (
            self.query_explorer_count(

                filters,

                search
            )
        )

        export_frame = self.query_df(

            f"""
            SELECT

                {EXPLORER_SELECT}

            FROM earthquake_events

            {where_clause}

            {order_clause}

            LIMIT ?
            """,

            [*parameters, max_records]
        )

        # Keep data in memory for Streamlit download.
        # Do not create additional dataset files.

        csv_bytes = (

            export_frame

            .write_csv()

            .encode("utf-8")
        )

        return {

            "filename":
                "earthquake_events_filtered.csv",

            "mime":
                "text/csv",

            "data":
                csv_bytes,

            "matching_records":
                matching_records,

            "exported_records":
                export_frame.height,

            "truncated":

                matching_records
                > export_frame.height,

            "size_bytes":
                len(csv_bytes)
        }

    def query_region_summary_csv(self, 
        filters=None,
        top_n=DEFAULT_TOP_REGIONS,
        exclude_sentinel=DEFAULT_EXCLUDE_SENTINEL
    ):

        summary = self.query_top_regions(

            filters,

            top_n=top_n,

            exclude_sentinel=exclude_sentinel
        )

        csv_bytes = (

            summary

            .write_csv()

            .encode("utf-8")
        )

        return {

            "filename":
                "earthquake_region_summary.csv",

            "mime":
                "text/csv",

            "data":
                csv_bytes,

            "exported_records":
                summary.height,

            "top_n":
                top_n,

            "size_bytes":
                len(csv_bytes)
        }

    def query_region_options(self):
        return self.query_df('\n    SELECT\n        region_label,\n        COUNT(*) AS records\n    FROM earthquake_events\n    WHERE region_label IS NOT NULL\n    GROUP BY region_label\n    ORDER BY records DESC, region_label\n')

    def query_event_type_options(self):
        return self.query_df('\n    SELECT\n        type AS event_type,\n        COUNT(*) AS records\n    FROM earthquake_events\n    WHERE type IS NOT NULL\n    GROUP BY type\n    ORDER BY records DESC, event_type\n')

    def query_magnitude_type_options(self):
        return self.query_df('\n    SELECT\n        magType AS magnitude_type,\n        COUNT(*) AS records\n    FROM earthquake_events\n    WHERE magType IS NOT NULL\n    GROUP BY magType\n    ORDER BY records DESC, magnitude_type\n')

    def query_filter_bounds(self):
        return self.query_df('\n    SELECT\n        MIN(event_date) AS minimum_date,\n        MAX(event_date) AS maximum_date,\n        MIN(mag) AS minimum_magnitude,\n        MAX(mag) AS maximum_magnitude,\n        MIN(depth) AS minimum_depth,\n        MAX(depth) AS maximum_depth\n    FROM earthquake_events\n')


def spreadsheet_safe_csv(
    export_result,
    text_columns
):
    """Return a copy of a CSV export with text-cell escaping.

    Numeric columns are not changed. The original export
    and the underlying Parquet files remain unchanged.
    """

    input_buffer = StringIO(
        export_result["data"].decode("utf-8"),
        newline=""
    )

    reader = csv.DictReader(input_buffer)

    output_buffer = StringIO(newline="")

    writer = csv.DictWriter(
        output_buffer,
        fieldnames=reader.fieldnames
    )

    writer.writeheader()

    text_columns = set(text_columns)

    escaped_cells = 0

    for row in reader:

        for column in text_columns:

            value = row.get(column)

            if not isinstance(value, str):
                continue

            stripped = value.lstrip()

            suspicious = (
                stripped.startswith(
                    ("=", "+", "-", "@")
                )
                or value.startswith(
                    (chr(9), chr(10), chr(13))
                )
            )

            if suspicious:

                row[column] = "'" + value

                escaped_cells += 1

        writer.writerow(row)

    csv_bytes = output_buffer.getvalue().encode(
        "utf-8"
    )

    return {
        **export_result,
        "data": csv_bytes,
        "size_bytes": len(csv_bytes),
        "spreadsheet_safe": True,
        "escaped_cells": escaped_cells
    }


# Original Polars helpers retained for Phase 2.8


def hitung_moving_average_polars(
    df: pl.DataFrame,
    col_name: str = "rata_nilai",
    window_size: int = 7
) -> pl.DataFrame:
    """Menghitung rata-rata bergerak (moving average) menggunakan Polars Expressions.

    Args:
        df: DataFrame input dengan kolom terurut.
        col_name: Nama kolom numerik target.
        window_size: Ukuran jendela geser (misal 7 hari).

    Returns:
        pl.DataFrame: DataFrame dengan kolom baru berisi nilai moving average.
    """
    return df.with_columns(
        pl.col(col_name)
        .rolling_mean(window_size=window_size)
        .round(2)
        .alias(f"ma_{window_size}d")
    )


def deteksi_anomali_iqr_polars(
    df: pl.DataFrame,
    col_name: str = "nilai_metrik",
    multiplier: float = 1.5
) -> pl.DataFrame:
    """Mendeteksi data pencilan (outlier) menggunakan metode Interquartile Range (IQR) di Polars.

    Args:
        df: DataFrame input.
        col_name: Nama kolom numerik.
        multiplier: Faktor pengali IQR (default 1.5).

    Returns:
        pl.DataFrame: DataFrame dengan kolom boolean 'is_outlier'.
    """
    q1 = df[col_name].quantile(0.25)
    q3 = df[col_name].quantile(0.75)
    iqr = q3 - q1
    lower_bound = q1 - (multiplier * iqr)
    upper_bound = q3 + (multiplier * iqr)

    return df.with_columns(
        ((pl.col(col_name) < lower_bound) | (pl.col(col_name) > upper_bound)).alias("is_outlier")
    )
