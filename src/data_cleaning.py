"""
Reusable data cleaning pipeline for the USGS Global
Earthquake Catalog.

This module implements conservative cleaning using
Polars Lazy API.

The main dataset preserves missing values, extreme
measurements, sentinel candidates, statistical outliers,
and records with invalid geographic coordinates.

Only completely empty rows and redundant identical
records with nonempty IDs are removed automatically.

Conflicting duplicate IDs raise an exception.
"""

from pathlib import Path
from collections.abc import Iterable

import csv
import polars as pl


# ============================================================
# 1. SCHEMA CONTRACT
# ============================================================

EXPECTED_COLUMNS = [
    "time",
    "latitude",
    "longitude",
    "depth",
    "mag",
    "magType",
    "nst",
    "gap",
    "dmin",
    "rms",
    "net",
    "id",
    "updated",
    "place",
    "type",
    "horizontalError",
    "depthError",
    "magError",
    "magNst",
    "status",
    "locationSource",
    "magSource"
]


NUMERIC_COLUMNS = [
    "latitude",
    "longitude",
    "depth",
    "mag",
    "nst",
    "gap",
    "dmin",
    "rms",
    "horizontalError",
    "depthError",
    "magError",
    "magNst"
]


DATETIME_COLUMNS = [
    "time",
    "updated"
]


STRING_COLUMNS = [
    column

    for column in EXPECTED_COLUMNS

    if column not in
    NUMERIC_COLUMNS + DATETIME_COLUMNS
]


CATEGORICAL_COLUMNS = [
    "type",
    "magType",
    "status"
]


TARGET_SCHEMA = {

    column: (

        pl.Float64

        if column in NUMERIC_COLUMNS

        else pl.Datetime(
            time_unit="us",
            time_zone="UTC"
        )

        if column in DATETIME_COLUMNS

        else pl.String

    )

    for column in EXPECTED_COLUMNS

}


# ============================================================
# 2. CUSTOM EXCEPTION
# ============================================================

class ConflictingIDError(ValueError):
    """
    Raised when the same nonempty ID contains
    different cleaned attribute values.
    """

    pass


# ============================================================
# 3. CSV HEADER VALIDATION
# ============================================================

def validate_csv_headers(
    csv_files: Iterable[str | Path]
) -> list[Path]:
    """
    Validate all CSV headers and return sorted paths.

    Every CSV must contain the expected 22 columns
    in the correct order.
    """

    paths = sorted(
        Path(file).resolve()

        for file in csv_files
    )

    if not paths:

        raise FileNotFoundError(
            "No CSV files were provided."
        )

    if len(paths) != len(set(paths)):

        raise ValueError(
            "Duplicate CSV file paths detected."
        )

    invalid_files = []


    for path in paths:

        if not path.is_file():

            raise FileNotFoundError(
                f"CSV file not found: {path}"
            )

        with path.open(

            mode="r",

            encoding="utf-8-sig",

            newline=""

        ) as stream:

            reader = csv.reader(stream)

            header = next(reader, [])


        if header != EXPECTED_COLUMNS:

            invalid_files.append(path.name)


    if invalid_files:

        raise ValueError(

            "Invalid CSV headers: "

            + ", ".join(invalid_files)

        )


    return paths


# ============================================================
# 4. RAW CSV LOADING
# ============================================================

def scan_raw_csv(
    csv_files: Iterable[str | Path]
) -> pl.LazyFrame:
    """
    Read CSV files using Polars Lazy API.

    All raw columns are initially read as String.
    """

    paths = validate_csv_headers(
        csv_files
    )

    return pl.scan_csv(

        [str(path) for path in paths],

        infer_schema=False

    )


# ============================================================
# 5. RAW SCHEMA VALIDATION
# ============================================================

def validate_raw_schema(
    lazy_frame: pl.LazyFrame
) -> None:
    """
    Validate the raw input schema.

    This cleaning entry point expects raw String columns,
    not an already-cleaned dataset.
    """

    if not isinstance(
        lazy_frame,
        pl.LazyFrame
    ):

        raise TypeError(
            "Input must be a Polars LazyFrame."
        )


    schema = lazy_frame.collect_schema()


    if schema.names() != EXPECTED_COLUMNS:

        raise ValueError(
            "Raw dataset column structure is invalid."
        )


    invalid_types = [

        column

        for column in EXPECTED_COLUMNS

        if schema[column] != pl.String

    ]


    if invalid_types:

        raise ValueError(

            "Raw columns must be String: "

            + ", ".join(invalid_types)

        )


# ============================================================
# 6. STRING NORMALIZATION
# ============================================================

def normalize_string(
    column: str
) -> pl.Expr:
    """
    Remove leading/trailing whitespace and
    replace empty strings with null.
    """

    value = pl.col(column).str.strip_chars()

    return (

        pl.when(
            value.eq("").fill_null(False)
        )

        .then(
            pl.lit(None, dtype=pl.String)
        )

        .otherwise(value)

        .alias(column)

    )


def normalize_strings(
    lazy_frame: pl.LazyFrame
) -> pl.LazyFrame:
    """
    Normalize all raw String columns.
    """

    return lazy_frame.with_columns([

        normalize_string(column)

        for column in EXPECTED_COLUMNS

    ])


# ============================================================
# 7. EMPTY ROW HANDLING
# ============================================================

def remove_empty_rows(
    lazy_frame: pl.LazyFrame
) -> pl.LazyFrame:
    """
    Remove records only when all attributes are null.
    """

    empty_row_condition = pl.all_horizontal([

        pl.col(column).is_null()

        for column in EXPECTED_COLUMNS

    ])


    return lazy_frame.filter(
        ~empty_row_condition
    )


# ============================================================
# 8. DATA TYPE CONVERSION
# ============================================================

def convert_data_types(
    lazy_frame: pl.LazyFrame
) -> pl.LazyFrame:
    """
    Convert numerical columns to Float64 and
    timestamps to Datetime UTC.

    Invalid conversions become null.
    """

    conversion_expressions = []


    for column in EXPECTED_COLUMNS:

        if column in NUMERIC_COLUMNS:

            expression = pl.col(column).cast(

                pl.Float64,

                strict=False

            )


        elif column in DATETIME_COLUMNS:

            expression = (

                pl.col(column)

                .str.to_datetime(

                    format="%+",

                    time_unit="us",

                    time_zone="UTC",

                    strict=False

                )

            )


        else:

            expression = pl.col(column)


        conversion_expressions.append(
            expression.alias(column)
        )


    return lazy_frame.select(
        conversion_expressions
    )


# ============================================================
# 9. NONFINITE HANDLING
# ============================================================

def normalize_nonfinite(
    column: str
) -> pl.Expr:
    """
    Convert NaN and positive/negative Infinity to null.
    Preserve all finite values, including negative values.
    """

    value = pl.col(column)


    return (

        pl.when(
            value.is_finite().fill_null(False)
        )

        .then(value)

        .otherwise(
            pl.lit(None, dtype=pl.Float64)
        )

        .alias(column)

    )


def handle_nonfinite_values(
    lazy_frame: pl.LazyFrame
) -> pl.LazyFrame:
    """
    Normalize nonfinite values in all numerical columns.
    """

    return lazy_frame.with_columns([

        normalize_nonfinite(column)

        for column in NUMERIC_COLUMNS

    ])


# ============================================================
# 10. CATEGORICAL STANDARDIZATION
# ============================================================

def standardize_categories(
    lazy_frame: pl.LazyFrame
) -> pl.LazyFrame:
    """
    Standardize type, magType, and status.

    Null values are preserved.
    ID and network capitalization are not modified.
    """

    return lazy_frame.with_columns([

        pl.col(column)

        .str.strip_chars()

        .str.to_lowercase()

        .alias(column)

        for column in CATEGORICAL_COLUMNS

    ])


# ============================================================
# 11. ID VALIDATION EXPRESSION
# ============================================================

def missing_id_expression() -> pl.Expr:
    """
    Return an expression identifying missing IDs.
    """

    value = pl.col("id")

    return (

        value.is_null()

        |

        value.str.strip_chars()
        .eq("")
        .fill_null(False)

    )


# ============================================================
# 12. SAFE DUPLICATE HANDLING
# ============================================================

def deduplicate_identical_ids(
    lazy_frame: pl.LazyFrame
) -> pl.LazyFrame:
    """
    Remove redundant records only when a nonempty ID
    has identical cleaned attribute values.

    Missing IDs are preserved.

    Raise ConflictingIDError when duplicate IDs
    contain different cleaned values.
    """

    missing_id = missing_id_expression()


    # Collect duplicate ID groups only
    duplicate_ids = (

        lazy_frame

        .filter(~missing_id)

        .group_by("id")

        .agg(
            pl.len().alias("Occurrences")
        )

        .filter(
            pl.col("Occurrences") > 1
        )

        .collect()

    )


    # Avoid unnecessary full-row deduplication
    if duplicate_ids.is_empty():

        return lazy_frame


    duplicate_keys = (

        duplicate_ids

        .select("id")

        .lazy()

    )


    duplicate_records = lazy_frame.join(

        duplicate_keys,

        on="id",

        how="semi"

    )


    comparison_columns = [

        column

        for column in EXPECTED_COLUMNS

        if column != "id"

    ]


    # Inspect all cleaned versions per duplicate ID
    version_summary = (

        duplicate_records

        .group_by("id")

        .agg([

            pl.len().alias("Occurrences"),

            pl.struct(comparison_columns)
            .n_unique()
            .alias("Distinct Versions")

        ])

        .collect()

    )


    conflicting_ids = version_summary.filter(

        pl.col("Distinct Versions") > 1

    )


    if not conflicting_ids.is_empty():

        example_ids = (

            conflicting_ids

            .select("id")

            .head(10)

            ["id"]

            .to_list()

        )


        raise ConflictingIDError(

            f"Found {conflicting_ids.height} "

            "conflicting duplicate ID groups. "

            f"Example IDs: {example_ids}. "

            "Manual review is required."

        )


    # Preserve records that do not belong
    # to duplicate ID groups, including missing IDs
    nonduplicated_records = lazy_frame.join(

        duplicate_keys,

        on="id",

        how="anti"

    )


    # All remaining duplicate groups are identical
    deduplicated_records = (

        duplicate_records

        .unique(

            subset=EXPECTED_COLUMNS,

            keep="any"

        )

    )


    return pl.concat(

        [
            nonduplicated_records,
            deduplicated_records
        ],

        how="vertical"

    )


# ============================================================
# 13. GEOGRAPHIC VALIDATION
# ============================================================

def valid_coordinate_expression() -> pl.Expr:
    """
    Return an expression identifying finite geographic
    coordinates within the valid latitude/longitude range.
    """

    latitude = pl.col("latitude")

    longitude = pl.col("longitude")


    coordinate_finite = (

        latitude.is_finite()

        &

        longitude.is_finite()

    ).fill_null(False)


    coordinate_in_range = (

        latitude.is_between(
            -90.0,
            90.0,
            closed="both"
        )

        &

        longitude.is_between(
            -180.0,
            180.0,
            closed="both"
        )

    ).fill_null(False)


    return (
        coordinate_finite
        &
        coordinate_in_range
    )


def filter_valid_coordinates(
    lazy_frame: pl.LazyFrame
) -> pl.LazyFrame:
    """
    Create a spatial-analysis view containing valid
    coordinates only.

    Does not modify the main cleaned dataset.
    """

    return lazy_frame.filter(

        valid_coordinate_expression()

    )


# ============================================================
# 14. CLEANED SCHEMA VALIDATION
# ============================================================

def validate_cleaned_schema(
    lazy_frame: pl.LazyFrame
) -> None:
    """
    Validate the final 22-column cleaned schema.
    """

    schema = lazy_frame.collect_schema()


    if schema.names() != EXPECTED_COLUMNS:

        raise ValueError(
            "Cleaned dataset column structure is invalid."
        )


    invalid_types = [

        column

        for column in EXPECTED_COLUMNS

        if schema[column] != TARGET_SCHEMA[column]

    ]


    if invalid_types:

        raise ValueError(

            "Invalid cleaned data types: "

            + ", ".join(invalid_types)

        )


# ============================================================
# 15. MAIN REUSABLE CLEANING PIPELINE
# ============================================================

def clean_lazyframe(
    raw_lazy_frame: pl.LazyFrame
) -> pl.LazyFrame:
    """
    Apply conservative cleaning to raw String data.

    No automatic imputation, clipping, sentinel replacement,
    or statistical outlier removal is performed.

    Full data quality audits are intentionally kept
    separate from this transformation pipeline.
    """

    validate_raw_schema(
        raw_lazy_frame
    )


    # Step 1 — Normalize String values
    clean_df = normalize_strings(
        raw_lazy_frame
    )


    # Step 2 — Remove completely empty rows
    clean_df = remove_empty_rows(
        clean_df
    )


    # Step 3 — Convert target data types
    clean_df = convert_data_types(
        clean_df
    )


    # Step 4 — Handle NaN and Infinity
    clean_df = handle_nonfinite_values(
        clean_df
    )


    # Step 5 — Standardize categories
    clean_df = standardize_categories(
        clean_df
    )


    # Step 6 — Safe duplicate handling
    clean_df = deduplicate_identical_ids(
        clean_df
    )


    # Step 7 — Preserve the original column structure
    clean_df = clean_df.select(
        EXPECTED_COLUMNS
    )


    # Step 8 — Validate the final schema
    validate_cleaned_schema(
        clean_df
    )


    return clean_df


# ============================================================
# 16. CSV CLEANING ENTRY POINTS
# ============================================================

def clean_csv_files(
    csv_files: Iterable[str | Path]
) -> pl.LazyFrame:
    """
    Clean a collection of raw CSV files.
    """

    raw_df = scan_raw_csv(
        csv_files
    )


    return clean_lazyframe(
        raw_df
    )


def clean_csv_directory(
    directory: str | Path
) -> pl.LazyFrame:
    """
    Clean all CSV files directly inside a directory.
    """

    directory = Path(directory)


    if not directory.is_dir():

        raise FileNotFoundError(

            f"Dataset directory not found: "

            f"{directory}"

        )


    csv_files = sorted(
        directory.glob("*.csv")
    )


    return clean_csv_files(
        csv_files
    )