"""Reusable Polars transformations for Global Earthquake Analytics.

Derived from validated notebook 07_polars_transformation.ipynb.

Production transformations operate on bounded DuckDB results.
Direct Parquet access should use scan_parquet_aman().

The original eager load_parquet_aman() is retained for
compatibility, but is not intended for the full fact dataset
in the dashboard.
"""

# Generated from validated Polars notebook

from __future__ import annotations

import math

from datetime import date, datetime
from pathlib import Path
from typing import Union

import polars as pl

from . import queries as query_module


DEFAULT_FILTERS = query_module.DEFAULT_FILTERS

DEFAULT_EXCLUDE_SENTINEL = (
    query_module.DEFAULT_EXCLUDE_SENTINEL
)


# Transformation configuration


DEFAULT_MOVING_AVERAGE_WINDOWS = (
    3,
    6,
    12
)


PERIOD_STATUS_LABELS = {

    "ok":
        "Comparison available",

    "no_eligible_month":
        "No eligible comparison month",

    "incomplete_date_filter":
        "Both start and end dates are required",

    "current_period_unavailable":
        "Current period has unavailable coverage",

    "previous_period_unavailable":
        "Previous period has unavailable coverage",

    "previous_count_zero":
        "Previous event count is zero",

    "previous_period_out_of_range":
        "Previous period outside supported date range"
}


CATEGORY_ORDERS = {

    "magnitude_category": (
        "Negative Magnitude",
        "0 to <2",
        "2 to <4",
        "4 to <6",
        "6 to <8",
        "8 and Above",
        "Sentinel Candidate",
        "Unknown"
    ),

    "depth_category": (
        "Negative Depth",
        "Shallow",
        "Intermediate",
        "Deep",
        "Unknown"
    ),

    "outlier_status": (
        "Inlier",
        "Lower Outlier",
        "Upper Outlier",
        "Unknown"
    )
}


QUALITY_LABELS = {

    "valid_coordinates": "Valid coordinates",

    "invalid_coordinates": "Invalid coordinates",

    "missing_magnitude": "Missing magnitude",

    "missing_depth": "Missing depth",

    "sentinel_candidates": "Sentinel candidates",

    "negative_depth": "Negative depth",

    "extreme_depth": "Extreme depth",

    "measurement_quality_flags":
        "Measurement quality flags",

    "updated_before_event":
        "Updated before event",

    "magnitude_outliers":
        "Magnitude reference outliers",

    "depth_outliers":
        "Depth reference outliers",

    "any_outliers":
        "Any reference outlier",

    "magnitude_outlier_unknown":
        "Unknown magnitude outlier status",

    "depth_outlier_unknown":
        "Unknown depth outlier status"
}


EXPLORER_TEXT_COLUMNS = (

    "id",

    "type",

    "place",

    "region_label",

    "magType",

    "magnitude_category",

    "depth_category",

    "status",

    "magnitude_outlier_status",

    "depth_outlier_status"
)


EXPLORER_DISPLAY_COLUMNS = (

    "time_display",

    "magnitude_display",

    "depth_display",

    "place_display",

    "region_display",

    "outlier_display"
)


# Original utility functions retained for compatibility


def format_rupiah(nilai: Union[int, float]) -> str:
    """Memformat nilai numerik menjadi representasi mata uang Rupiah Indonesia (Rp).

    Args:
        nilai: Angka numerik (integer atau float).

    Returns:
        str: String terformat seperti 'Rp 1.500.000'.
    """
    if nilai is None:
        return "Rp 0"
    return f"Rp {nilai:,.0f}".replace(",", ".")


def format_angka_ringkas(angka: Union[int, float]) -> str:
    """Memformat angka besar menjadi notasi ringkas (K, M, B).

    Args:
        angka: Nilai numerik.

    Returns:
        str: Notasi ringkas misal 1.2M, 500K.
    """
    if angka is None:
        return "0"
    abs_angka = abs(angka)
    if abs_angka >= 1_000_000_000:
        return f"{angka / 1_000_000_000:.2f} B"
    elif abs_angka >= 1_000_000:
        return f"{angka / 1_000_000:.2f} M"
    elif abs_angka >= 1_000:
        return f"{angka / 1_000:.1f} K"
    else:
        return f"{angka:.2f}"


def load_parquet_aman(filepath_glob: str) -> pl.DataFrame:
    """Membaca file Parquet menggunakan Polars scan lazy evaluation yang aman.

    Args:
        filepath_glob: Pola path file (misal 'data/*.parquet').

    Returns:
        pl.DataFrame: Hasil evaluasi DataFrame.
    """
    return pl.scan_parquet(filepath_glob).collect()


# Polars Filters


def build_polars_filter(filters=None):

    if filters is None:

        filters = DEFAULT_FILTERS

    query_module.validate_filters(
        filters
    )

    conditions = []

    # Event scope
    if filters.event_scope == "Earthquake":

        conditions.append(

            pl.col("type") == "earthquake"
        )

    elif filters.event_scope == "Other Events":

        conditions.append(

            (
                pl.col("type") != "earthquake"
            ).fill_null(True)
        )

    # Date range
    if filters.start_date is not None:

        conditions.append(

            pl.col("event_date")
            >= filters.start_date
        )

    if filters.end_date is not None:

        conditions.append(

            pl.col("event_date")
            <= filters.end_date
        )

    # Category filters
    for column, values in [

        ("region_label", filters.region_labels),

        ("type", filters.event_types),

        ("magType", filters.magnitude_types)
    ]:

        if values is not None:

            conditions.append(

                pl.col(column).is_in(
                    list(values)
                )
            )

    # Numeric filters
    for column, minimum, maximum in [

        (
            "mag",
            filters.min_magnitude,
            filters.max_magnitude
        ),

        (
            "depth",
            filters.min_depth,
            filters.max_depth
        )
    ]:

        if minimum is not None:

            conditions.append(

                pl.col(column) >= minimum
            )

        if maximum is not None:

            conditions.append(

                pl.col(column) <= maximum
            )

    if not conditions:

        return pl.lit(True)

    return pl.all_horizontal(
        conditions
    )


def build_magnitude_expression(
    exclude_sentinel=DEFAULT_EXCLUDE_SENTINEL
):

    if not isinstance(
        exclude_sentinel,
        bool
    ):

        raise TypeError(
            "exclude_sentinel must be boolean."
        )

    valid_magnitude = (

        pl.col("mag").is_finite()
    )

    if exclude_sentinel:

        valid_magnitude = (

            valid_magnitude

            & ~pl.col("sentinel_candidate")
        )

    return valid_magnitude.fill_null(
        False
    )


def filter_polars_lazy(
    frame,
    filters=None
):

    if not isinstance(
        frame,
        pl.LazyFrame
    ):

        raise TypeError(
            "frame must be a Polars LazyFrame."
        )

    return frame.filter(

        build_polars_filter(
            filters
        )
    )


# Calendar and Moving Average


def require_columns(frame, columns):

    if not isinstance(frame, pl.DataFrame):
        raise TypeError("Expected a Polars DataFrame.")

    missing = set(columns) - set(frame.columns)

    if missing:
        raise ValueError(
            f"Missing required columns: {sorted(missing)}"
        )


def month_distance(current, previous):

    return (
        (current.year - previous.year) * 12
        + current.month
        - previous.month
    )


def validate_monthly_calendar(frame):

    require_columns(
        frame,
        [
            "period",
            "record_count",
            "comparison_eligible"
        ]
    )

    ordered = frame.sort("period")

    periods = ordered["period"].to_list()
    counts = ordered["record_count"].to_list()
    eligibility = ordered[
        "comparison_eligible"
    ].to_list()

    if any(
        not isinstance(period, date)
        or isinstance(period, datetime)
        or period.day != 1
        for period in periods
    ):
        raise ValueError(
            "Period must be a valid month-start date."
        )

    if len(set(periods)) != len(periods):
        raise ValueError(
            "Duplicate calendar periods detected."
        )

    if any(
        month_distance(current, previous) != 1
        for previous, current
        in zip(periods, periods[1:])
    ):
        raise ValueError(
            "Calendar periods must be consecutive."
        )

    for count, eligible in zip(
        counts, eligibility
    ):

        if not isinstance(eligible, bool):
            raise ValueError(
                "Eligibility must be boolean."
            )

        if count is not None and (
            isinstance(count, bool)
            or not isinstance(count, int)
            or count < 0
        ):
            raise ValueError(
                "Record counts must be non-negative integers."
            )

        if eligible and count is None:
            raise ValueError(
                "Eligible periods must have a record count."
            )

    return ordered


def validate_moving_average_windows(windows):

    if not isinstance(windows, (tuple, list)):
        raise TypeError(
            "Windows must be a tuple or list."
        )

    if not windows:
        raise ValueError(
            "At least one window is required."
        )

    if any(
        isinstance(window, bool)
        or not isinstance(window, int)
        or not 1 <= window <= 120
        for window in windows
    ):
        raise ValueError(
            "Window sizes must be integers from 1 to 120."
        )

    if len(set(windows)) != len(windows):
        raise ValueError(
            "Duplicate moving average windows."
        )

    return tuple(windows)


def add_calendar_moving_averages(
    frame,
    windows=DEFAULT_MOVING_AVERAGE_WINDOWS
):

    windows = validate_moving_average_windows(
        windows
    )

    ordered = validate_monthly_calendar(frame)

    # Only eligible calendar periods enter the window.
    # Original record_count remains unchanged.

    temporal_lazy = (
        ordered.lazy()

        .with_columns(
            pl.when(
                pl.col("comparison_eligible")
            )
            .then(pl.col("record_count"))
            .otherwise(
                pl.lit(None, dtype=pl.Int64)
            )
            .alias("eligible_record_count")
        )

        .with_columns([
            pl.col("eligible_record_count")
            .cast(pl.Float64)
            .rolling_mean(window_size=window)
            .alias(f"ma_{window}m")

            for window in windows
        ])
    )

    return temporal_lazy.collect()


# Temporal Transformation


def monthly_coverage_expression():

    return (
        pl.when(
            ~pl.col("file_present")
        )
        .then(pl.lit("Missing data"))

        .when(
            ~pl.col("observed_month")
        )
        .then(pl.lit("No recorded source events"))

        .when(
            pl.col("boundary_period")
        )
        .then(pl.lit("Boundary period"))

        .when(
            ~pl.col("full_selected_month")
        )
        .then(pl.lit("Partial selected month"))

        .when(
            pl.col("comparison_eligible")
        )
        .then(pl.lit("Eligible month"))

        .otherwise(
            pl.lit("Ineligible month")
        )
    )


def growth_status_expression(
    previous_period,
    previous_count,
    previous_eligible,
    growth_column
):

    return (
        pl.when(
            ~pl.col("comparison_eligible")
        )
        .then(pl.lit("Current period ineligible"))

        .when(
            pl.col(previous_period).is_null()
        )
        .then(pl.lit("Previous period outside selection"))

        .when(
            ~pl.col(previous_eligible).fill_null(False)
        )
        .then(pl.lit("Previous period ineligible"))

        .when(
            pl.col(previous_count).is_null()
        )
        .then(pl.lit("Previous count unavailable"))

        .when(
            pl.col(previous_count) == 0
        )
        .then(pl.lit("Previous count zero"))

        .when(
            pl.col(growth_column).is_not_null()
        )
        .then(pl.lit("Available"))

        .otherwise(
            pl.lit("Comparison unavailable")
        )
    )


def prepare_monthly_temporal(
    frame,
    windows=DEFAULT_MOVING_AVERAGE_WINDOWS
):

    require_columns(
        frame,
        [
            "file_present",
            "observed_month",
            "boundary_period",
            "full_selected_month",
            "previous_month",
            "previous_month_count",
            "previous_month_eligible",
            "previous_year_month",
            "previous_year_count",
            "previous_year_eligible",
            "mom_change_pct",
            "yoy_change_pct"
        ]
    )

    return (
        add_calendar_moving_averages(
            frame,
            windows
        )

        .lazy()

        .with_columns([

            pl.col("period")
            .dt.strftime("%Y-%m")
            .alias("period_label"),

            monthly_coverage_expression()
            .alias("coverage_label"),

            growth_status_expression(
                "previous_month",
                "previous_month_count",
                "previous_month_eligible",
                "mom_change_pct"
            ).alias("mom_status"),

            growth_status_expression(
                "previous_year_month",
                "previous_year_count",
                "previous_year_eligible",
                "yoy_change_pct"
            ).alias("yoy_status")
        ])

        .collect()
    )


def prepare_yearly_temporal(frame):

    require_columns(
        frame,
        [
            "year",
            "record_count",
            "observed_months",
            "eligible_months",
            "comparison_eligible",
            "coverage_status"
        ]
    )

    ordered = frame.sort("year")

    years = ordered["year"].to_list()

    if any(
        year is None
        for year in years
    ):
        raise ValueError("Null year detected.")

    if len(years) != len(set(years)):
        raise ValueError("Duplicate year detected.")

    if any(
        current - previous != 1
        for previous, current
        in zip(years, years[1:])
    ):
        raise ValueError(
            "Yearly periods must be consecutive."
        )

    return (
        ordered.lazy()

        # Previous calendar year
        .with_columns([

            pl.col("year")
            .shift(1)
            .alias("previous_year"),

            pl.col("record_count")
            .shift(1)
            .alias("previous_year_count"),

            pl.col("comparison_eligible")
            .shift(1)
            .alias("previous_year_eligible"),

            (
                pl.col("observed_months")
                / 12.0 * 100
            ).alias("observed_months_pct_of_year"),

            (
                pl.col("eligible_months")
                / 12.0 * 100
            ).alias("eligible_months_pct_of_year")
        ])

        # Calculate annual growth only for eligible years.
        .with_columns(

            pl.when(
                pl.col("comparison_eligible")

                & pl.col(
                    "previous_year_eligible"
                ).fill_null(False)

                & (
                    pl.col("year")
                    - pl.col("previous_year") == 1
                )

                & (
                    pl.col("previous_year_count") > 0
                )
            )

            .then(
                (
                    pl.col("record_count").cast(pl.Float64)
                    - pl.col(
                        "previous_year_count"
                    ).cast(pl.Float64)
                )
                * 100.0
                / pl.col("previous_year_count")
            )

            .otherwise(
                pl.lit(None, dtype=pl.Float64)
            )

            .alias("annual_growth_pct")
        )

        .with_columns([

            pl.col("year")
            .cast(pl.String)
            .alias("year_label"),

            growth_status_expression(
                "previous_year",
                "previous_year_count",
                "previous_year_eligible",
                "annual_growth_pct"
            ).alias("annual_growth_status")
        ])

        .collect()
    )


# KPI Presentation


def format_metric(
    value,
    decimals=0,
    suffix="",
    signed=False
):

    if value is None:
        return "N/A"

    if not math.isfinite(float(value)):
        return "N/A"

    sign = "+" if signed else ""

    return (
        f"{value:{sign},.{decimals}f}"
        + suffix
    )


def format_period_range(start_date, end_date):

    if start_date is None or end_date is None:
        return "N/A"

    return (
        f"{start_date:%d %b %Y}"
        f" - {end_date:%d %b %Y}"
    )


def summarize_temporal_coverage(
    frame,
    filters=None
):

    ordered = validate_monthly_calendar(frame)

    require_columns(
        ordered,
        [
            "file_present",
            "observed_month",
            "boundary_period",
            "full_selected_month"
        ]
    )

    if filters is None:
        filters = DEFAULT_FILTERS

    query_module.validate_filters(filters)

    calendar_months = ordered.height

    observed_months = int(
        ordered["observed_month"].sum() or 0
    )

    missing_months = int(
        (~ordered["file_present"]).sum() or 0
    )

    boundary_months = int(
        ordered["boundary_period"].sum() or 0
    )

    eligible_months = int(
        ordered["comparison_eligible"].sum() or 0
    )

    partial_selected_months = int(
        (~ordered["full_selected_month"]).sum()
        or 0
    )

    # Detect explicit date filters that extend
    # outside the returned dataset calendar.

    outside_calendar = calendar_months == 0

    if calendar_months > 0:

        first_month = ordered["period"].min()
        last_month = ordered["period"].max()

        if filters.start_date is not None:

            requested_start = (
                filters.start_date.replace(day=1)
            )

            outside_calendar |= (
                requested_start < first_month
            )

        if filters.end_date is not None:

            requested_end = (
                filters.end_date.replace(day=1)
            )

            outside_calendar |= (
                requested_end > last_month
            )

    if observed_months == 0:

        status = "No data available"

    elif (
        missing_months > 0
        or boundary_months > 0
        or outside_calendar
        or observed_months < calendar_months
    ):

        status = "Limited coverage"

    elif partial_selected_months > 0:

        status = "Partial month selection"

    elif eligible_months < calendar_months:

        status = "Limited comparison coverage"

    else:

        status = "Full eligible months"

    return {

        "calendar_months": calendar_months,

        "observed_months": observed_months,

        "missing_months": missing_months,

        "boundary_months": boundary_months,

        "eligible_months": eligible_months,

        "partial_selected_months":
            partial_selected_months,

        "outside_calendar":
            bool(outside_calendar),

        "coverage_status": status,

        "has_observed_data":
            observed_months > 0
    }


def format_dashboard_kpi(
    payload,
    monthly_frame,
    filters=None
):

    kpi = payload["kpi"]
    period_change = payload["period_change"]

    coverage = summarize_temporal_coverage(
        monthly_frame,
        filters
    )

    has_data = coverage["has_observed_data"]

    count_display = (
        format_metric(kpi["total_events"])
        if has_data
        else "N/A"
    )

    magnitude_policy = (
        "Finite magnitudes; sentinel candidates excluded"
        if payload["exclude_sentinel"]
        else "All finite magnitudes"
    )

    current_period = format_period_range(
        period_change["current_start"],
        period_change["current_end"]
    )

    previous_period = format_period_range(
        period_change["previous_start"],
        period_change["previous_end"]
    )

    period_status = PERIOD_STATUS_LABELS.get(
        period_change["status"],
        "Comparison unavailable"
    )

    period_note = (
        f"{period_status}. "
        f"Current: {current_period}. "
        f"Previous: {previous_period}."
    )

    coverage_note = (
        f"{coverage['coverage_status']}; "
        f"{coverage['observed_months']}/"
        f"{coverage['calendar_months']} "
        "returned calendar months observed."
    )

    presentation = pl.DataFrame([

        {
            "Metric": payload["count_label"],

            "Value": count_display,

            "Note": coverage_note
        },

        {
            "Metric": "Average Magnitude",

            "Value": format_metric(
                kpi["average_magnitude"]
                if has_data else None,
                decimals=2
            ),

            "Note": magnitude_policy
        },

        {
            "Metric": "Maximum Magnitude",

            "Value": format_metric(
                kpi["maximum_magnitude"]
                if has_data else None,
                decimals=1
            ),

            "Note": magnitude_policy
        },

        {
            "Metric": "Period Change",

            "Value": format_metric(
                period_change["period_change_pct"]
                if period_change["status"] == "ok"
                else None,
                decimals=2,
                suffix="%",
                signed=True
            ),

            "Note": period_note
        }
    ])

    return {

        "presentation": presentation,

        "coverage": coverage,

        "current_period_label": current_period,

        "previous_period_label": previous_period
    }


# Distribution Transformation


def record_share_expression(
    numerator,
    denominator
):

    return (
        pl.when(denominator > 0)

        .then(
            numerator.cast(pl.Float64)
            / denominator.cast(pl.Float64)
            * 100.0
        )

        .otherwise(
            pl.lit(None, dtype=pl.Float64)
        )
    )


def prepare_histogram(frame):

    require_columns(
        frame,
        [
            "bin_index",
            "bin_start",
            "bin_end",
            "bin_center",
            "records"
        ]
    )

    if frame["bin_index"].n_unique() != frame.height:
        raise ValueError("Duplicate histogram bins.")

    if frame["records"].null_count() > 0:
        raise ValueError("Null histogram count.")

    if (frame["records"] < 0).any():
        raise ValueError("Negative histogram count.")

    total_records = int(
        frame["records"].sum() or 0
    )

    denominator = pl.lit(total_records)

    return (
        frame.lazy()

        .sort("bin_index")

        .with_columns([

            (
                pl.col("bin_end")
                - pl.col("bin_start")
            ).alias("bin_width"),

            pl.col("records")
            .cum_sum()
            .alias("cumulative_records"),

            record_share_expression(
                pl.col("records"),
                denominator
            ).alias("measurement_percentage")
        ])

        .with_columns(
            record_share_expression(
                pl.col("cumulative_records"),
                denominator
            ).alias("cumulative_percentage")
        )

        .collect()
    )


def prepare_category_distribution(
    frame,
    category_type
):

    require_columns(
        frame,
        ["category", "records", "percentage"]
    )

    if category_type not in CATEGORY_ORDERS:
        raise ValueError("Unsupported category type.")

    if frame["category"].n_unique() != frame.height:
        raise ValueError("Duplicate categories.")

    if frame["records"].null_count() > 0:
        raise ValueError("Null category count.")

    if (frame["records"] < 0).any():
        raise ValueError("Negative category count.")

    order = CATEGORY_ORDERS[category_type]

    order_lookup = pl.DataFrame({

        "category": list(order),

        "category_order": list(
            range(1, len(order) + 1)
        )
    })

    transformed = (

        frame.lazy()

        .join(
            order_lookup.lazy(),
            on="category",
            how="left"
        )

        .with_columns([

            pl.col("category_order")
            .fill_null(len(order) + 1),

            pl.col("category")
            .fill_null("Unknown")
            .alias("category_label"),

            pl.col("percentage")
            .round(2)
            .alias("percentage_display")
        ])

        .sort(
            ["category_order", "category"],
            nulls_last=True
        )

        .collect()
    )

    # Do not insert categories with fabricated counts.
    # Keep categories exactly as returned by DuckDB.

    return transformed


def prepare_boxplot(
    frame,
    attribute
):

    if attribute not in ("mag", "depth"):
        raise ValueError("Unsupported boxplot attribute.")

    require_columns(
        frame,
        [
            "measurement_count",
            "minimum",
            "q1",
            "median",
            "q3",
            "maximum",
            "mean",
            "iqr",
            "lower_whisker",
            "upper_whisker",
            "lower_outliers",
            "upper_outliers"
        ]
    )

    if frame.height != 1:
        raise ValueError(
            "Boxplot must contain one summary row."
        )

    result = frame.row(0, named=True)

    count = result["measurement_count"]

    if (
        count is None
        or count < 0
        or result["lower_outliers"] is None
        or result["upper_outliers"] is None
        or result["lower_outliers"] < 0
        or result["upper_outliers"] < 0
        or (
            result["lower_outliers"]
            + result["upper_outliers"]
        ) > count
    ):
        raise ValueError("Invalid boxplot counts.")

    if count > 0:

        quantiles = [
            result["minimum"],
            result["q1"],
            result["median"],
            result["q3"],
            result["maximum"]
        ]

        if (
            any(
                value is None
                or not math.isfinite(float(value))
                for value in quantiles
            )
            or quantiles != sorted(quantiles)
        ):
            raise ValueError(
                "Invalid boxplot quantile order."
            )

    return (

        frame.lazy()

        .with_columns([

            pl.lit(attribute)
            .alias("attribute"),

            pl.lit(
                "Magnitude"
                if attribute == "mag"
                else "Depth (km)"
            ).alias("attribute_label"),

            (
                pl.col("lower_outliers")
                + pl.col("upper_outliers")
            ).alias("boxplot_outlier_records")
        ])

        .with_columns(
            record_share_expression(
                pl.col("boxplot_outlier_records"),
                pl.col("measurement_count")
            ).alias("boxplot_outlier_percentage")
        )

        .collect()
    )


def prepare_magnitude_depth_sample(frame):

    require_columns(
        frame,
        ["id", "mag", "depth", "any_outlier"]
    )

    if frame.height > query_module.MAX_SCATTER_POINTS:
        raise ValueError("Scatter sample exceeds limit.")

    if frame["id"].n_unique() != frame.height:
        raise ValueError("Duplicate sample IDs.")

    if frame.height > 0 and not (

        frame["mag"]
        .is_finite()
        .fill_null(False)
        .all()

        and frame["depth"]
        .is_finite()
        .fill_null(False)
        .all()
    ):
        raise ValueError(
            "Scatter measurements must be finite."
        )

    return (
        frame.lazy()

        .with_columns([

            pl.when(pl.col("any_outlier"))
            .then(pl.lit("Reference outlier"))

            .when(pl.col("any_outlier").is_null())
            .then(pl.lit("Unknown"))

            .otherwise(pl.lit("Reference inlier"))

            .alias("outlier_label"),

            pl.col("mag")
            .round(2)
            .alias("magnitude_display"),

            pl.col("depth")
            .round(2)
            .alias("depth_display")
        ])

        .collect()
    )


# Quality and Spatial Transformation


def prepare_quality_summary(frame):

    require_columns(
        frame,
        ["total_events", *QUALITY_LABELS]
    )

    if frame.height != 1:
        raise ValueError(
            "Quality summary must contain one row."
        )

    result = frame.row(0, named=True)

    total = result["total_events"]

    if total is None or total < 0:
        raise ValueError("Invalid total event count.")

    if any(
        result[key] is None
        or not 0 <= result[key] <= total
        for key in QUALITY_LABELS
    ):
        raise ValueError("Invalid quality flag count.")

    quality_long = pl.DataFrame({

        "quality_key": list(QUALITY_LABELS),

        "quality_label": list(
            QUALITY_LABELS.values()
        ),

        "records": [
            int(result[key])
            for key in QUALITY_LABELS
        ],

        "total_events": [
            int(total)
        ] * len(QUALITY_LABELS)
    })

    return (

        quality_long.lazy()

        .with_columns(
            record_share_expression(
                pl.col("records"),
                pl.col("total_events")
            ).alias("percentage_of_events")
        )

        .with_columns(
            pl.col("percentage_of_events")
            .round(2)
            .alias("percentage_display")
        )

        .collect()
    )


def prepare_reference_outliers(
    magnitude_frame,
    depth_frame
):

    magnitude = (
        prepare_category_distribution(
            magnitude_frame,
            "outlier_status"
        )

        .with_columns(
            pl.lit("Magnitude")
            .alias("attribute")
        )
    )

    depth = (
        prepare_category_distribution(
            depth_frame,
            "outlier_status"
        )

        .with_columns(
            pl.lit("Depth")
            .alias("attribute")
        )
    )

    return pl.concat(
        [magnitude, depth],
        how="vertical_relaxed"
    )


def prepare_iqr_reference(frame):

    require_columns(
        frame,
        [
            "Scope",
            "Attribute",
            "Q1",
            "Q3",
            "IQR",
            "Lower Bound",
            "Upper Bound",
            "Finite",
            "Unknown"
        ]
    )

    if frame.select(
        pl.struct(["Scope", "Attribute"]).n_unique()
    ).item() != frame.height:

        raise ValueError("Duplicate IQR reference rows.")

    return (

        frame.lazy()

        .with_columns([

            (
                pl.col("Upper Bound")
                - pl.col("Lower Bound")
            ).alias("fence_span"),

            (
                pl.col("Finite")
                + pl.col("Unknown")
            ).alias("reference_records"),

            pl.when(
                pl.col("Attribute") == "mag"
            )
            .then(pl.lit("Magnitude"))

            .when(
                pl.col("Attribute") == "depth"
            )
            .then(pl.lit("Depth (km)"))

            .otherwise(pl.col("Attribute"))

            .alias("attribute_label")
        ])

        .sort(["Scope", "Attribute"])

        .collect()
    )


def prepare_spatial_grid(frame):

    require_columns(
        frame,
        [
            "lat_bin",
            "lon_bin",
            "latitude_center",
            "longitude_center",
            "records",
            "percentage",
            "average_magnitude",
            "maximum_magnitude",
            "average_depth",
            "outlier_records"
        ]
    )

    if frame.height > 16_200:
        raise ValueError("Spatial grid exceeds limit.")

    if frame.select(
        pl.struct(["lat_bin", "lon_bin"]).n_unique()
    ).item() != frame.height:

        raise ValueError("Duplicate spatial grids.")

    if frame.height > 0 and not (

        frame["latitude_center"]
        .is_between(-90, 90)
        .fill_null(False)
        .all()

        and frame["longitude_center"]
        .is_between(-180, 180)
        .fill_null(False)
        .all()

        and frame["records"]
        .gt(0)
        .fill_null(False)
        .all()
    ):
        raise ValueError("Invalid occupied spatial grid.")

    return (

        frame.lazy()

        .sort(
            ["records", "lat_bin", "lon_bin"],
            descending=[True, False, False]
        )

        .with_row_index(
            "grid_rank",
            offset=1
        )

        .with_columns([

            (
                3.0

                + 17.0 * (

                    pl.col("records").cast(pl.Float64)

                    / pl.col("records").max()

                ).sqrt()

            ).alias("marker_size"),

            pl.col("records")
            .cast(pl.Float64)
            .log10()
            .alias("marker_color"),

            record_share_expression(
                pl.col("outlier_records"),
                pl.col("records")
            ).alias("grid_outlier_percentage"),

            pl.col("percentage")
            .round(2)
            .alias("percentage_display")
        ])

        .collect()
    )


def prepare_top_regions(frame):

    require_columns(
        frame,
        [
            "region_label",
            "records",
            "percentage",
            "average_magnitude",
            "maximum_magnitude",
            "average_depth",
            "outlier_records"
        ]
    )

    if frame["region_label"].n_unique() != frame.height:
        raise ValueError("Duplicate region labels.")

    return (

        frame.lazy()

        .sort(
            ["records", "region_label"],
            descending=[True, False],
            nulls_last=True
        )

        .with_row_index(
            "rank",
            offset=1
        )

        .with_columns([

            pl.col("region_label")
            .fill_null("Unknown")
            .alias("region_display"),

            pl.col("percentage")
            .round(2)
            .alias("percentage_display"),

            record_share_expression(
                pl.col("outlier_records"),
                pl.col("records")
            ).alias("region_outlier_percentage")
        ])

        .collect()
    )


def prepare_spatial_points(
    frame,
    exclude_sentinel=DEFAULT_EXCLUDE_SENTINEL
):

    require_columns(
        frame,
        [
            "id",
            "latitude",
            "longitude",
            "mag",
            "depth",
            "sentinel_candidate",
            "any_outlier"
        ]
    )

    if frame.height > query_module.MAX_MAP_POINTS:
        raise ValueError("Spatial sample exceeds limit.")

    if frame["id"].n_unique() != frame.height:
        raise ValueError("Duplicate spatial point IDs.")

    if frame.height > 0 and not (

        frame["latitude"]
        .is_between(-90, 90)
        .fill_null(False)
        .all()

        and frame["longitude"]
        .is_between(-180, 180)
        .fill_null(False)
        .all()
    ):
        raise ValueError("Invalid spatial coordinates.")

    valid_mag = build_magnitude_expression(
        exclude_sentinel
    )

    return (

        frame.lazy()

        .with_columns([

            pl.when(valid_mag)
            .then(pl.col("mag"))
            .otherwise(
                pl.lit(None, dtype=pl.Float64)
            )
            .alias("magnitude_for_plot"),

            pl.when(
                pl.col("sentinel_candidate")
            )
            .then(pl.lit("Sentinel candidate"))

            .when(
                ~pl.col("mag")
                .is_finite()
                .fill_null(False)
            )
            .then(pl.lit("Magnitude unavailable"))

            .otherwise(pl.lit("Finite magnitude"))

            .alias("magnitude_status"),

            pl.when(pl.col("any_outlier"))
            .then(pl.lit("Reference outlier"))

            .when(pl.col("any_outlier").is_null())
            .then(pl.lit("Unknown"))

            .otherwise(pl.lit("Reference inlier"))

            .alias("outlier_label")
        ])

        .collect()
    )


# Explorer and Export


def prepare_explorer_page(frame):

    require_columns(
        frame,
        [
            "id",
            "time",
            "mag",
            "depth",
            "place",
            "region_label",
            "sentinel_candidate",
            "any_outlier"
        ]
    )

    if frame.height > query_module.MAX_PAGE_SIZE:
        raise ValueError("Explorer page exceeds limit.")

    if frame["id"].n_unique() != frame.height:
        raise ValueError("Duplicate explorer IDs.")

    # Formatting is restricted to the bounded page.
    # Raw columns remain available for numeric sorting.

    magnitude_labels = [

        (
            f"{format_metric(mag, decimals=2)} (sentinel)"

            if sentinel

            else format_metric(mag, decimals=2)
        )

        for mag, sentinel in frame.select([
            "mag",
            "sentinel_candidate"
        ]).iter_rows()
    ]

    depth_labels = [

        format_metric(
            depth,
            decimals=2,
            suffix=" km"
        )

        for depth in frame["depth"]
    ]

    return (

        frame.lazy()

        .with_columns([

            pl.col("time")

            .dt.convert_time_zone("UTC")

            .dt.strftime(
                "%Y-%m-%d %H:%M:%S%.3f UTC"
            )

            .fill_null("N/A")

            .alias("time_display"),

            pl.col("place")
            .fill_null("N/A")
            .alias("place_display"),

            pl.col("region_label")
            .fill_null("Unknown")
            .alias("region_display"),

            pl.when(pl.col("any_outlier"))
            .then(pl.lit("Reference outlier"))

            .when(pl.col("any_outlier").is_null())
            .then(pl.lit("Unknown"))

            .otherwise(pl.lit("Reference inlier"))

            .alias("outlier_display")
        ])

        .collect()

        .with_columns([

            pl.Series(
                "magnitude_display",
                magnitude_labels,
                dtype=pl.String
            ),

            pl.Series(
                "depth_display",
                depth_labels,
                dtype=pl.String
            )
        ])
    )


def prepare_pagination_info(page_info):

    required_keys = {

        "total_records",

        "total_pages",

        "page",

        "page_size",

        "page_records",

        "first_record",

        "last_record",

        "has_previous",

        "has_next"
    }

    missing = required_keys - set(page_info)

    if missing:
        raise ValueError(
            f"Missing pagination keys: {sorted(missing)}"
        )

    total = page_info["total_records"]

    page = page_info["page"]

    pages = page_info["total_pages"]

    if total < 0 or page < 1 or pages < 0:
        raise ValueError("Invalid pagination values.")

    if total == 0:

        status = "empty"

        record_label = "No matching records"

        page_label = "Page 0 of 0"

    elif page > pages:

        status = "out_of_range"

        record_label = "Page outside available range"

        page_label = (
            f"Page {format_metric(page)} "
            f"of {format_metric(pages)}"
        )

    else:

        status = "available"

        record_label = (

            f"Showing "

            f"{format_metric(page_info['first_record'])}"

            f"–{format_metric(page_info['last_record'])}"

            f" of {format_metric(total)} records"
        )

        page_label = (

            f"Page {format_metric(page)} "

            f"of {format_metric(pages)}"
        )

    return {

        **page_info,

        "status": status,

        "record_label": record_label,

        "page_label": page_label
    }


def prepare_export_download(
    export_result,
    text_columns=EXPLORER_TEXT_COLUMNS
):

    required_keys = {

        "filename",

        "mime",

        "data",

        "exported_records",

        "size_bytes"
    }

    missing = required_keys - set(export_result)

    if missing:
        raise ValueError(
            f"Missing export keys: {sorted(missing)}"
        )

    if not isinstance(export_result["data"], bytes):
        raise TypeError("CSV data must be bytes.")

    if len(export_result["data"]) != (
        export_result["size_bytes"]
    ):
        raise ValueError("CSV size mismatch.")

    if export_result["exported_records"] < 0:
        raise ValueError("Invalid exported record count.")

    raw_export = dict(export_result)

    safe_export = query_module.spreadsheet_safe_csv(
        raw_export,
        text_columns=text_columns
    )

    filename = Path(
        raw_export["filename"]
    )

    safe_export["filename"] = (

        f"{filename.stem}_spreadsheet_safe.csv"
    )

    exported = raw_export["exported_records"]

    matching = raw_export.get(
        "matching_records"
    )

    truncated = raw_export.get(
        "truncated",
        False
    )

    if truncated:

        message = (

            f"Export limited to "

            f"{format_metric(exported)} of "

            f"{format_metric(matching)} matching records."
        )

    elif exported == 0:

        message = (
            "No matching records. "
            "CSV contains headers only."
        )

    elif matching is not None:

        message = (
            f"All {format_metric(exported)} "
            "matching records exported."
        )

    else:

        message = (
            f"{format_metric(exported)} "
            "summary records exported."
        )

    return {

        "raw": raw_export,

        "spreadsheet_safe": safe_export,

        "message": message
    }


# Additional production helpers


def scan_parquet_aman(filepath_glob):
    """Return a lazy Parquet scan without materializing data."""
    return pl.scan_parquet(filepath_glob)


def prepare_plotly_numeric(frame, columns):
    """Convert selected numeric columns to Float64 for plotting.

    The input DataFrame is preserved. This helper is intended
    for bounded visualization data, including Decimal bins.
    """
    require_columns(frame, columns)

    return frame.with_columns([
        pl.col(column).cast(pl.Float64, strict=True)
        for column in columns
    ])
