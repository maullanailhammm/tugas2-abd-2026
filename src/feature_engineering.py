"""
Reusable Feature Engineering Module
===================================

Project:
    Global Earthquake Analytics Dashboard

Course:
    Analisis Big Data 2026

Description:
    Reusable feature engineering pipeline for the
    cleaned USGS Global Earthquake Catalog.

Input:
    Polars LazyFrame with 22 original attributes.

Output:
    Polars LazyFrame with 50 attributes.

Processing principles:
    - Preserve original records and attributes.
    - Use conservative feature transformation.
    - Preserve sentinel candidates and outliers.
    - Use scope-specific IQR thresholds.
    - Avoid unnecessary full dataset materialization.
"""

from __future__ import annotations

import math

import polars as pl

from . import data_cleaning as cleaning_module


# ============================================================
# 1. Original Dataset Schema
# ============================================================

EXPECTED_COLUMNS = list(
    cleaning_module.EXPECTED_COLUMNS
)

TARGET_SCHEMA = dict(
    cleaning_module.TARGET_SCHEMA
)


# ============================================================
# 2. Temporal Feature Schema
# ============================================================

DATE_TIME_FEATURE_SCHEMA = {
    "event_date": pl.Date,
    "year": pl.Int32,
    "month": pl.Int8,
    "day": pl.Int8,
    "hour": pl.Int8
}

CALENDAR_FEATURE_SCHEMA = {
    "quarter": pl.Int8,
    "year_month": pl.Date,
    "day_of_week": pl.Int8
}

TEMPORAL_FEATURE_SCHEMA = {
    **DATE_TIME_FEATURE_SCHEMA,
    **CALENDAR_FEATURE_SCHEMA
}

TEMPORAL_FEATURE_COLUMNS = list(
    TEMPORAL_FEATURE_SCHEMA
)


# ============================================================
# 3. Magnitude and Depth Feature Schema
# ============================================================

SENTINEL_MAGNITUDE_CANDIDATE = -9.99

MAGNITUDE_DEPTH_FEATURE_SCHEMA = {
    "magnitude_category": pl.String,
    "depth_category": pl.String,
    "magnitude_available": pl.Boolean,
    "depth_available": pl.Boolean
}

MAGNITUDE_DEPTH_FEATURE_COLUMNS = list(
    MAGNITUDE_DEPTH_FEATURE_SCHEMA
)


# ============================================================
# 4. Regional Feature Schema
# ============================================================

REGIONAL_FEATURE_SCHEMA = {
    "region_label": pl.String,
    "region_method": pl.String,
    "region_resolved": pl.Boolean
}

REGIONAL_FEATURE_COLUMNS = list(
    REGIONAL_FEATURE_SCHEMA
)

REGION_UNRESOLVED_LABELS = [
    "unknown",
    "unresolved"
]

REGION_DISTANCE_PATTERN = (
    r"(?i)^\d+(?:\.\d+)?\s*km\s+"
)


# ============================================================
# 5. Spatial Feature Schema
# ============================================================

SPATIAL_GRID_SIZE = 2.0

LATITUDE_GRID_COUNT = int(
    180 / SPATIAL_GRID_SIZE
)

LONGITUDE_GRID_COUNT = int(
    360 / SPATIAL_GRID_SIZE
)

MAXIMUM_GLOBAL_GRIDS = (
    LATITUDE_GRID_COUNT
    * LONGITUDE_GRID_COUNT
)

SPATIAL_FEATURE_SCHEMA = {
    "lat_bin": pl.Int32,
    "lon_bin": pl.Int32,
    "latitude_center": pl.Float64,
    "longitude_center": pl.Float64
}

SPATIAL_FEATURE_COLUMNS = list(
    SPATIAL_FEATURE_SCHEMA
)


# ============================================================
# 6. Quality Feature Schema
# ============================================================

QUALITY_FEATURE_SCHEMA = {
    "coordinate_valid": pl.Boolean,
    "sentinel_candidate": pl.Boolean,
    "negative_depth_flag": pl.Boolean,
    "extreme_depth_flag": pl.Boolean,
    "measurement_quality_flag": pl.Boolean,
    "updated_before_event": pl.Boolean
}

QUALITY_FEATURE_COLUMNS = list(
    QUALITY_FEATURE_SCHEMA
)

MEASUREMENT_REVIEW_COLUMNS = [
    "nst",
    "gap",
    "dmin",
    "rms",
    "horizontalError",
    "depthError",
    "magError",
    "magNst"
]


# ============================================================
# 7. Statistical Outlier Schema
# ============================================================

OUTLIER_FEATURE_SCHEMA = {
    "magnitude_outlier_status": pl.String,
    "depth_outlier_status": pl.String,
    "any_outlier": pl.Boolean
}

OUTLIER_FEATURE_COLUMNS = list(
    OUTLIER_FEATURE_SCHEMA
)

OUTLIER_STATUS_ORDER = [
    "Inlier",
    "Lower Outlier",
    "Upper Outlier",
    "Unknown"
]

DETECTED_OUTLIER_STATUSES = [
    "Lower Outlier",
    "Upper Outlier"
]

OUTLIER_STATUS_COLUMNS = {
    "mag": "magnitude_outlier_status",
    "depth": "depth_outlier_status"
}

QUALITY_SCOPES = [
    "All Events",
    "Earthquake",
    "Other Events"
]

IQR_ATTRIBUTES = [
    "mag",
    "depth"
]

IQR_MULTIPLIER = 1.5

IQR_FLOAT_FIELDS = [
    "Q1",
    "Q3",
    "IQR",
    "Lower Bound",
    "Upper Bound"
]


# ============================================================
# 8. Final Feature Schema
# ============================================================

FINAL_FEATURE_GROUPS = {
    "Original Attributes": TARGET_SCHEMA,
    "Temporal Features": TEMPORAL_FEATURE_SCHEMA,
    "Magnitude & Depth Features":
        MAGNITUDE_DEPTH_FEATURE_SCHEMA,
    "Regional Features": REGIONAL_FEATURE_SCHEMA,
    "Spatial Features": SPATIAL_FEATURE_SCHEMA,
    "Quality Features": QUALITY_FEATURE_SCHEMA,
    "Statistical Outlier Features":
        OUTLIER_FEATURE_SCHEMA
}

FINAL_FEATURE_SCHEMA = {
    column: dtype

    for group_schema
    in FINAL_FEATURE_GROUPS.values()

    for column, dtype
    in group_schema.items()
}

FINAL_FEATURE_COLUMNS = list(
    FINAL_FEATURE_SCHEMA
)

ADDITIONAL_FEATURE_COLUMNS = [
    column

    for column in FINAL_FEATURE_COLUMNS

    if column not in EXPECTED_COLUMNS
]

EXPECTED_ORIGINAL_COLUMNS = 22

EXPECTED_ADDITIONAL_FEATURES = 28

EXPECTED_FINAL_COLUMNS = 50


# ============================================================
# 9. Schema Validation
# ============================================================

class FeatureSchemaError(ValueError):
    """Raised when the feature schema is inconsistent."""


def validate_schema(
    lazy_frame: pl.LazyFrame,
    expected_schema: dict,
    stage: str
) -> None:
    """
    Validate column names, order, and data types.
    """

    if not isinstance(lazy_frame, pl.LazyFrame):

        raise TypeError(
            f"{stage} requires a Polars LazyFrame."
        )

    actual_schema = lazy_frame.collect_schema()

    expected_columns = list(
        expected_schema
    )

    actual_columns = actual_schema.names()

    missing_columns = [
        column

        for column in expected_columns

        if column not in actual_schema
    ]

    unexpected_columns = [
        column

        for column in actual_columns

        if column not in expected_schema
    ]

    wrong_types = {
        column: {
            "expected": str(dtype),
            "actual": str(actual_schema[column])
        }

        for column, dtype
        in expected_schema.items()

        if (
            column in actual_schema

            and actual_schema[column] != dtype
        )
    }

    if (
        missing_columns

        or unexpected_columns

        or wrong_types

        or actual_columns != expected_columns
    ):

        raise FeatureSchemaError(
            f"{stage} schema validation failed. "
            f"Missing columns: {missing_columns}. "
            f"Unexpected columns: {unexpected_columns}. "
            f"Wrong data types: {wrong_types}. "
            f"Column order valid: "
            f"{actual_columns == expected_columns}."
        )


def validate_input_schema(
    lazy_frame: pl.LazyFrame
) -> None:
    """
    Validate the cleaned dataset schema.
    """

    validate_schema(
        lazy_frame,
        TARGET_SCHEMA,
        stage="Feature Engineering Input"
    )


def validate_feature_schema(
    lazy_frame: pl.LazyFrame
) -> None:
    """
    Validate the final 50-attribute schema.
    """

    validate_schema(
        lazy_frame,
        FINAL_FEATURE_SCHEMA,
        stage="Feature Engineering Output"
    )


# ============================================================
# 10. Temporal Feature Engineering
# ============================================================

def build_date_time_features(
    lazy_frame: pl.LazyFrame
) -> pl.LazyFrame:

    event_time = pl.col("time")

    return lazy_frame.with_columns([

        event_time
        .dt.date()
        .alias("event_date"),

        event_time
        .dt.year()
        .cast(pl.Int32)
        .alias("year"),

        event_time
        .dt.month()
        .cast(pl.Int8)
        .alias("month"),

        event_time
        .dt.day()
        .cast(pl.Int8)
        .alias("day"),

        event_time
        .dt.hour()
        .cast(pl.Int8)
        .alias("hour")
    ])


def build_calendar_features(
    lazy_frame: pl.LazyFrame
) -> pl.LazyFrame:

    event_time = pl.col("time")

    return lazy_frame.with_columns([

        event_time
        .dt.quarter()
        .cast(pl.Int8)
        .alias("quarter"),

        event_time
        .dt.truncate("1mo")
        .dt.date()
        .alias("year_month"),

        event_time
        .dt.weekday()
        .cast(pl.Int8)
        .alias("day_of_week")
    ])


def build_temporal_features(
    lazy_frame: pl.LazyFrame
) -> pl.LazyFrame:

    return build_calendar_features(
        build_date_time_features(
            lazy_frame
        )
    )


# ============================================================
# 11. Magnitude Category Engineering
# ============================================================

def build_magnitude_category_expression(
    column: str = "mag"
) -> pl.Expr:

    mag = pl.col(column)

    return (
        pl.when(
            ~mag.is_finite().fill_null(False)
        )
        .then(pl.lit("Unknown"))

        .when(
            mag == SENTINEL_MAGNITUDE_CANDIDATE
        )
        .then(pl.lit("Sentinel Candidate"))

        .when(mag < 0)
        .then(pl.lit("Negative Magnitude"))

        .when(mag < 2)
        .then(pl.lit("0 to <2"))

        .when(mag < 4)
        .then(pl.lit("2 to <4"))

        .when(mag < 6)
        .then(pl.lit("4 to <6"))

        .when(mag < 8)
        .then(pl.lit("6 to <8"))

        .otherwise(
            pl.lit("8 and Above")
        )

        .alias("magnitude_category")
    )


# ============================================================
# 12. Depth Category Engineering
# ============================================================

def build_depth_category_expression(
    column: str = "depth"
) -> pl.Expr:

    depth = pl.col(column)

    return (
        pl.when(
            ~depth.is_finite().fill_null(False)
        )
        .then(pl.lit("Unknown"))

        .when(depth < 0)
        .then(pl.lit("Negative Depth"))

        .when(depth < 70)
        .then(pl.lit("Shallow"))

        .when(depth < 300)
        .then(pl.lit("Intermediate"))

        .otherwise(pl.lit("Deep"))

        .alias("depth_category")
    )


def build_measurement_availability_expression(
    column: str,
    alias: str
) -> pl.Expr:

    return (
        pl.col(column)
        .is_finite()
        .fill_null(False)
        .alias(alias)
    )


def build_magnitude_depth_features(
    lazy_frame: pl.LazyFrame
) -> pl.LazyFrame:

    return lazy_frame.with_columns([

        build_magnitude_category_expression(),

        build_depth_category_expression(),

        build_measurement_availability_expression(
            "mag",
            "magnitude_available"
        ),

        build_measurement_availability_expression(
            "depth",
            "depth_available"
        )
    ])


# ============================================================
# 13. Regional Feature Engineering
# ============================================================

def build_region_label_expression(
    column: str = "place"
) -> pl.Expr:

    place_text = (
        pl.col(column)
        .str.strip_chars()
    )

    place_missing = (
        place_text.is_null()

        | place_text.eq("").fill_null(False)
    )

    place_has_comma = (
        place_text
        .str.contains(
            ",",
            literal=True
        )
        .fill_null(False)
    )

    place_distance_description = (
        place_text
        .str.contains(
            REGION_DISTANCE_PATTERN
        )
        .fill_null(False)
    )

    candidate = (
        pl.when(place_missing)
        .then(pl.lit("unknown"))

        .when(place_has_comma)
        .then(
            place_text
            .str.split(",")
            .list.last()
            .str.strip_chars()
        )

        .when(place_distance_description)
        .then(pl.lit("unresolved"))

        .otherwise(place_text)

        .str.to_lowercase()
    )

    return (
        pl.when(
            candidate.is_null()

            | candidate.eq("").fill_null(False)
        )

        .then(pl.lit("unknown"))

        .otherwise(candidate)

        .alias("region_label")
    )


def build_region_method_expression(
    column: str = "place"
) -> pl.Expr:

    place_text = (
        pl.col(column)
        .str.strip_chars()
    )

    place_missing = (
        place_text.is_null()

        | place_text.eq("").fill_null(False)
    )

    place_has_comma = (
        place_text
        .str.contains(
            ",",
            literal=True
        )
        .fill_null(False)
    )

    place_distance_description = (
        place_text
        .str.contains(
            REGION_DISTANCE_PATTERN
        )
        .fill_null(False)
    )

    return (
        pl.when(place_missing)
        .then(pl.lit("Missing Place"))

        .when(place_has_comma)
        .then(pl.lit("Comma Suffix"))

        .when(place_distance_description)
        .then(pl.lit("Unresolved Description"))

        .otherwise(
            pl.lit("Original Place")
        )

        .alias("region_method")
    )


def build_region_resolved_expression() -> pl.Expr:

    label = pl.col("region_label")

    return (
        label.is_not_null()

        & label.ne("").fill_null(False)

        & ~label.is_in(
            REGION_UNRESOLVED_LABELS
        ).fill_null(True)

    ).alias("region_resolved")


def build_regional_features(
    lazy_frame: pl.LazyFrame
) -> pl.LazyFrame:

    return (
        lazy_frame

        .with_columns([
            build_region_label_expression(),
            build_region_method_expression()
        ])

        .with_columns(
            build_region_resolved_expression()
        )
    )


# ============================================================
# 14. Spatial Feature Engineering
# ============================================================

def build_spatial_valid_coordinate_expression() -> pl.Expr:

    return (
        cleaning_module

        .valid_coordinate_expression()

        .fill_null(False)
    )


def build_normalized_longitude_expression() -> pl.Expr:

    longitude = pl.col("longitude")

    return (
        pl.when(longitude == 180.0)

        .then(pl.lit(-180.0))

        .otherwise(longitude)
    )


def build_latitude_bin_expression() -> pl.Expr:

    valid = (
        build_spatial_valid_coordinate_expression()
    )

    latitude = (
        pl.when(valid)

        .then(pl.col("latitude"))

        .otherwise(
            pl.lit(
                None,
                dtype=pl.Float64
            )
        )
    )

    return (
        (
            (latitude + 90.0)
            / SPATIAL_GRID_SIZE
        )

        .floor()

        .cast(
            pl.Int32,
            strict=False
        )

        .clip(
            0,
            LATITUDE_GRID_COUNT - 1
        )

        .alias("lat_bin")
    )


def build_longitude_bin_expression() -> pl.Expr:

    valid = (
        build_spatial_valid_coordinate_expression()
    )

    longitude = (
        pl.when(valid)

        .then(
            build_normalized_longitude_expression()
        )

        .otherwise(
            pl.lit(
                None,
                dtype=pl.Float64
            )
        )
    )

    return (
        (
            (longitude + 180.0)
            / SPATIAL_GRID_SIZE
        )

        .floor()

        .cast(
            pl.Int32,
            strict=False
        )

        .clip(
            0,
            LONGITUDE_GRID_COUNT - 1
        )

        .alias("lon_bin")
    )


def build_spatial_grid_indices(
    lazy_frame: pl.LazyFrame
) -> pl.LazyFrame:

    return lazy_frame.with_columns([

        build_latitude_bin_expression(),

        build_longitude_bin_expression()
    ])


def build_grid_center_expressions() -> list:

    return [

        (
            -90.0
            + (
                pl.col("lat_bin")
                .cast(pl.Float64)
                + 0.5
            ) * SPATIAL_GRID_SIZE
        )

        .cast(pl.Float64)

        .alias("latitude_center"),

        (
            -180.0
            + (
                pl.col("lon_bin")
                .cast(pl.Float64)
                + 0.5
            ) * SPATIAL_GRID_SIZE
        )

        .cast(pl.Float64)

        .alias("longitude_center")
    ]


def build_spatial_features(
    lazy_frame: pl.LazyFrame
) -> pl.LazyFrame:

    return (
        build_spatial_grid_indices(
            lazy_frame
        )

        .with_columns(
            build_grid_center_expressions()
        )
    )


# ============================================================
# 15. Quality Flag Engineering
# ============================================================

def qo_finite(
    column: str
) -> pl.Expr:

    return (
        pl.col(column)
        .is_finite()
        .fill_null(False)
    )


def qo_scope_masks() -> dict:

    earthquake = (
        pl.col("type") == "earthquake"
    ).fill_null(False)

    return {
        "All Events": (
            pl.col("type").is_null()

            | pl.col("type").is_not_null()
        ),

        "Earthquake": earthquake,

        "Other Events": ~earthquake
    }


def build_measurement_review_rules() -> dict:

    rules = {}

    for column in MEASUREMENT_REVIEW_COLUMNS:

        rules[f"Negative {column}"] = (

            qo_finite(column)

            & (pl.col(column) < 0)

        ).fill_null(False)

    rules["GAP Above 360"] = (

        qo_finite("gap")

        & (pl.col("gap") > 360)

    ).fill_null(False)

    for column in ("nst", "magNst"):

        rules[f"Fractional {column}"] = (

            qo_finite(column)

            & (
                pl.col(column)
                != pl.col(column).floor()
            )

        ).fill_null(False)

    return rules


def build_measurement_nonfinite_expression() -> pl.Expr:

    return pl.any_horizontal([

        (
            pl.col(column).is_not_null()

            & ~qo_finite(column)

        ).fill_null(False)

        for column
        in MEASUREMENT_REVIEW_COLUMNS
    ])


def build_quality_flag_expressions() -> list:

    mag = pl.col("mag")

    depth = pl.col("depth")

    review_rules = (
        build_measurement_review_rules()
    )

    return [

        cleaning_module
        .valid_coordinate_expression()
        .fill_null(False)
        .alias("coordinate_valid"),

        (
            qo_finite("mag")

            & (
                mag
                == SENTINEL_MAGNITUDE_CANDIDATE
            )
        )
        .fill_null(False)
        .alias("sentinel_candidate"),

        (
            qo_finite("depth")

            & (depth < 0)
        )
        .fill_null(False)
        .alias("negative_depth_flag"),

        (
            qo_finite("depth")

            & (depth > 700)
        )
        .fill_null(False)
        .alias("extreme_depth_flag"),

        pl.any_horizontal([
            *review_rules.values(),

            build_measurement_nonfinite_expression()
        ])
        .alias("measurement_quality_flag"),

        (
            pl.col("updated")

            < pl.col("time")
        )
        .alias("updated_before_event")
    ]


def build_quality_features(
    lazy_frame: pl.LazyFrame
) -> pl.LazyFrame:

    return lazy_frame.with_columns(
        build_quality_flag_expressions()
    )


# ============================================================
# 16. IQR Threshold Calculation
# ============================================================

def calculate_iqr_thresholds(
    lazy_frame: pl.LazyFrame
) -> pl.DataFrame:
    """
    Calculate reference IQR thresholds for three scopes.

    Only aggregated statistics are collected.
    """

    expressions = []

    for scope, mask in qo_scope_masks().items():

        expressions.append(
            mask.sum()
            .alias(f"{scope}::records")
        )

        for column in IQR_ATTRIBUTES:

            valid = (
                mask
                & qo_finite(column)
            )

            values = (
                pl.col(column)
                .filter(valid)
            )

            prefix = f"{scope}::{column}"

            expressions.extend([

                valid.sum()
                .alias(f"{prefix}::finite"),

                values.quantile(
                    0.25,
                    interpolation="linear"
                )
                .alias(f"{prefix}::q1"),

                values.quantile(
                    0.75,
                    interpolation="linear"
                )
                .alias(f"{prefix}::q3")
            ])

    statistics = (
        lazy_frame
        .select(expressions)
        .collect()
        .row(0, named=True)
    )

    rows = []

    for scope in QUALITY_SCOPES:

        for column in IQR_ATTRIBUTES:

            prefix = f"{scope}::{column}"

            q1 = statistics[
                f"{prefix}::q1"
            ]

            q3 = statistics[
                f"{prefix}::q3"
            ]

            finite = statistics[
                f"{prefix}::finite"
            ]

            iqr = (
                None

                if q1 is None or q3 is None

                else q3 - q1
            )

            rows.append({

                "Scope": scope,

                "Attribute": column,

                "Q1": q1,

                "Q3": q3,

                "IQR": iqr,

                "Lower Bound": (
                    None

                    if iqr is None

                    else q1 - IQR_MULTIPLIER * iqr
                ),

                "Upper Bound": (
                    None

                    if iqr is None

                    else q3 + IQR_MULTIPLIER * iqr
                ),

                "Finite": finite,

                "Unknown": (
                    statistics[f"{scope}::records"]

                    - finite
                )
            })

    return pl.DataFrame(
        rows,

        schema_overrides={
            field: pl.Float64

            for field in IQR_FLOAT_FIELDS
        }
    )


# ============================================================
# 17. IQR Reference Validation
# ============================================================

def build_iqr_threshold_lookup(
    threshold_table: pl.DataFrame
) -> dict:
    """
    Convert and validate a reference threshold table.

    Empty scopes may have null lower and upper bounds.
    """

    if not isinstance(
        threshold_table,
        pl.DataFrame
    ):

        raise TypeError(
            "IQR reference must be a Polars DataFrame."
        )

    required_columns = {
        "Scope",
        "Attribute",
        "Lower Bound",
        "Upper Bound"
    }

    if not required_columns.issubset(
        threshold_table.columns
    ):

        raise ValueError(
            "Invalid IQR reference columns."
        )

    expected_keys = {

        (scope, attribute)

        for scope in QUALITY_SCOPES

        for attribute in IQR_ATTRIBUTES
    }

    lookup = {}

    for row in threshold_table.iter_rows(
        named=True
    ):

        key = (
            row["Scope"],
            row["Attribute"]
        )

        if key in lookup:

            raise ValueError(
                f"Duplicate IQR reference: {key}"
            )

        lower = row["Lower Bound"]

        upper = row["Upper Bound"]

        if lower is None and upper is None:

            pass

        elif (
            lower is None

            or upper is None

            or not math.isfinite(lower)

            or not math.isfinite(upper)

            or lower > upper
        ):

            raise ValueError(
                f"Invalid IQR boundaries: {key}"
            )

        lookup[key] = row

    if set(lookup) != expected_keys:

        raise ValueError(
            "Incomplete or unexpected IQR scopes "
            "and attributes."
        )

    return lookup


# ============================================================
# 18. Statistical Outlier Engineering
# ============================================================

def build_outlier_status_expression(
    column: str,
    thresholds: dict,
    pooled: bool = False
) -> pl.Expr:

    value = pl.col(column)

    earthquake = (
        qo_scope_masks()["Earthquake"]
    )

    def bound(field: str) -> pl.Expr:

        if pooled:

            return pl.lit(

                thresholds[
                    ("All Events", column)
                ][field],

                dtype=pl.Float64
            )

        return (
            pl.when(earthquake)

            .then(
                pl.lit(

                    thresholds[
                        ("Earthquake", column)
                    ][field],

                    dtype=pl.Float64
                )
            )

            .otherwise(
                pl.lit(

                    thresholds[
                        ("Other Events", column)
                    ][field],

                    dtype=pl.Float64
                )
            )
        )

    lower = bound("Lower Bound")

    upper = bound("Upper Bound")

    return (
        pl.when(

            ~qo_finite(column)

            | lower.is_null()

            | upper.is_null()
        )
        .then(pl.lit("Unknown"))

        .when(value < lower)
        .then(pl.lit("Lower Outlier"))

        .when(value > upper)
        .then(pl.lit("Upper Outlier"))

        .otherwise(pl.lit("Inlier"))

        .alias(
            OUTLIER_STATUS_COLUMNS[column]
        )
    )


def build_any_outlier_expression() -> pl.Expr:

    mag = pl.col(
        "magnitude_outlier_status"
    )

    depth = pl.col(
        "depth_outlier_status"
    )

    return (
        pl.when(

            mag.is_in(
                DETECTED_OUTLIER_STATUSES
            )

            | depth.is_in(
                DETECTED_OUTLIER_STATUSES
            )
        )
        .then(pl.lit(True))

        .when(

            (mag == "Unknown")

            & (depth == "Unknown")
        )
        .then(
            pl.lit(
                None,
                dtype=pl.Boolean
            )
        )

        .otherwise(pl.lit(False))

        .alias("any_outlier")
    )


def build_statistical_outlier_features(
    lazy_frame: pl.LazyFrame,
    thresholds: dict,
    pooled: bool = False
) -> pl.LazyFrame:

    return (
        lazy_frame

        .with_columns([

            build_outlier_status_expression(
                column,
                thresholds,
                pooled=pooled
            )

            for column in IQR_ATTRIBUTES
        ])

        .with_columns(
            build_any_outlier_expression()
        )
    )


# ============================================================
# 19. Reusable Feature Engineering Pipeline
# ============================================================

def build_feature_pipeline(
    lazy_frame: pl.LazyFrame,
    iqr_thresholds: pl.DataFrame | None = None
) -> pl.LazyFrame:
    """
    Transform a cleaned dataset into a featured LazyFrame.

    Parameters
    ----------
    lazy_frame:
        Cleaned Polars LazyFrame with 22 attributes.

    iqr_thresholds:
        Optional reference threshold table.

        If omitted, reference thresholds are calculated
        from the supplied input dataset.

        For consistent downstream processing, provide
        thresholds calculated from the reference dataset.

    Returns
    -------
    pl.LazyFrame
        Featured dataset with 50 attributes.
    """

    validate_input_schema(
        lazy_frame
    )

    if iqr_thresholds is None:

        iqr_thresholds = (
            calculate_iqr_thresholds(
                lazy_frame
            )
        )

    threshold_lookup = (
        build_iqr_threshold_lookup(
            iqr_thresholds
        )
    )

    featured_df = (
        build_temporal_features(
            lazy_frame
        )
    )

    featured_df = (
        build_magnitude_depth_features(
            featured_df
        )
    )

    featured_df = (
        build_regional_features(
            featured_df
        )
    )

    featured_df = (
        build_spatial_features(
            featured_df
        )
    )

    featured_df = (
        build_quality_features(
            featured_df
        )
    )

    featured_df = (
        build_statistical_outlier_features(

            featured_df,

            threshold_lookup,

            pooled=False
        )
    )

    validate_feature_schema(
        featured_df
    )

    return featured_df


# ============================================================
# 20. CSV to Featured LazyFrame Integration
# ============================================================

def feature_csv_directory(
    directory,
    iqr_thresholds: pl.DataFrame | None = None
) -> pl.LazyFrame:
    """
    Read and clean raw CSV files before feature engineering.

    No processed files are written to disk.
    """

    cleaned_df = (
        cleaning_module.clean_csv_directory(
            directory
        )
    )

    return build_feature_pipeline(

        cleaned_df,

        iqr_thresholds=iqr_thresholds
    )