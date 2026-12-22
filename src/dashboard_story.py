
"""
Advanced Analytics Visualization and Analytical Insights.


Global Earthquake Analytics Dashboard
"""

import hashlib
import json
import math

from datetime import date
from pathlib import Path

import plotly.graph_objects as go


# ============================================================
# Model Configuration
# ============================================================

MODELS = (
    ("Naive (lag 1)", "naive_lag_1"),
    ("Seasonal naive (lag 12)", "seasonal_naive_lag_12"),
    ("Ridge Regression", "ridge"),
)


# ============================================================
# Validation Helpers
# ============================================================

def require(condition, message):

    if not condition:

        raise ValueError(message)


def finite_number(value):

    return (
        type(value) in (int, float)
        and math.isfinite(value)
    )


def read_small(path, limit=262_144):

    with Path(path).open("rb") as file:

        data = file.read(limit + 1)

    require(
        len(data) <= limit,
        f"File too large: {path}",
    )

    return data


def sha256(data):

    return hashlib.sha256(data).hexdigest()


# ============================================================
# Independent Evaluation Metrics
# ============================================================

def score(actual, predicted):

    errors = [
        a - p
        for a, p in zip(actual, predicted)
    ]

    n = len(actual)

    mean = math.fsum(actual) / n

    sse = math.fsum(
        error * error
        for error in errors
    )

    sst = math.fsum(
        (value - mean) ** 2
        for value in actual
    )

    require(
        sst > 0,
        "Constant holdout target is unsupported.",
    )

    return {
        "mae": (
            math.fsum(abs(e) for e in errors) / n
        ),

        "rmse": math.sqrt(sse / n),

        "r2": 1 - sse / sst,
    }


# ============================================================
# Model Result Loading and Integrity Validation
# ============================================================

def load_model_results(
    report_path,
    processed_dir=None,
    *,
    data_source=None,
):

    """Validate Notebook 10's fixed historical holdout."""

    report = json.loads(
        read_small(report_path)
    )

    if data_source is None:
        if processed_dir is None:
            raise ValueError(
                "A local processed directory or data source is required."
            )

        processed_dir = Path(processed_dir)
        metadata_bytes = read_small(
            processed_dir / "metadata.json"
        )
        calendar_bytes = read_small(
            processed_dir / "temporal_calendar.parquet"
        )
    else:
        metadata_bytes = data_source.read_small_artifact_bytes(
            "metadata.json"
        )
        calendar_bytes = data_source.read_small_artifact_bytes(
            "temporal_calendar.parquet"
        )

    metadata = json.loads(metadata_bytes)

    reference = metadata["files"][
        "temporal_calendar.parquet"
    ]

    # --------------------------------------------------------
    # Schema and Dataset Identity
    # --------------------------------------------------------

    require(
        report["schema_version"] == "1.0.0",
        "Unknown report schema.",
    )

    require(
        report["scope"] == "Earthquake",
        "Unexpected model scope.",
    )

    require(
        report["source_metadata_sha256"]
        == sha256(metadata_bytes),

        "Model report does not match dataset metadata.",
    )

    source = report["source_calendar"]

    require(
        source["filename"]
        == "temporal_calendar.parquet",

        "Unexpected calendar file.",
    )

    require(

        source["sha256"]
        == reference["sha256"]
        == sha256(calendar_bytes)

        and

        source["size_bytes"]
        == reference["size_bytes"]
        == len(calendar_bytes),

        "Model calendar checksum or size mismatch.",
    )

    # --------------------------------------------------------
    # Model and Chronological Split Validation
    # --------------------------------------------------------

    require(

        report["models"]
        == [name for name, _ in MODELS],

        "Unexpected model names.",
    )

    require(

        report["train"] == {
            "samples": 213,
            "start": "2002-02-01",
            "end": "2022-12-01",
        }

        and

        report["test"] == {
            "samples": 33,
            "start": "2023-01-01",
            "end": "2025-09-01",
        },

        "Unexpected chronological split.",
    )

    require(
        report["modeling_samples"] == 246,
        "Unexpected sample count.",
    )

    # --------------------------------------------------------
    # Holdout Prediction Validation
    # --------------------------------------------------------

    rows = report["predictions"]

    expected = [

        date(year, month, 1).isoformat()

        for year in range(2023, 2026)

        for month in range(1, 13)

        if (year, month) <= (2025, 9)
    ]

    require(

        [row["period"] for row in rows]
        == expected,

        "Invalid holdout periods.",
    )

    for row in rows:

        for key in (
            "actual",
            *(key for _, key in MODELS),
        ):

            require(

                finite_number(row[key])
                and row[key] >= 0,

                "Invalid prediction/count.",
            )

        require(

            float(row["actual"]).is_integer(),

            "Non-integer actual count.",
        )

        require(

            finite_number(row["ridge_residual"])

            and math.isclose(
                row["ridge_residual"],

                row["actual"] - row["ridge"],

                abs_tol=1e-8,
            ),

            "Residual mismatch.",
        )

    # --------------------------------------------------------
    # Independent Metric Reconciliation
    # --------------------------------------------------------

    metrics = report["metrics"]

    require(

        len(metrics) == 3

        and

        {row["model"] for row in metrics}
        == {name for name, _ in MODELS},

        "Unexpected metric rows.",
    )

    actual = [
        row["actual"]
        for row in rows
    ]

    for name, key in MODELS:

        stored = next(

            row
            for row in metrics

            if row["model"] == name
        )

        require(

            stored["samples"] == len(rows),

            "Metric sample mismatch.",
        )

        predicted = [
            row[key]
            for row in rows
        ]

        calculated = score(
            actual,
            predicted,
        )

        for metric, value in calculated.items():

            require(

                finite_number(stored[metric])

                and math.isclose(
                    stored[metric],
                    value,
                    rel_tol=1e-8,
                    abs_tol=1e-8,
                ),

                f"Metric mismatch: {name}/{metric}",
            )

    return report


# ============================================================
# Phase 3.10 - Dynamic Analytical Insights
# ============================================================

def overview_insights(result):

    kpi = result["kpi"]

    coverage = kpi["coverage"]

    items = [

        (
            "Catalog coverage",

            f"{coverage['observed_months']:,} of "
            f"{coverage['calendar_months']:,} "
            "returned calendar months have observed "
            f"source data; {coverage['missing_months']:,} "
            "are missing. Missing periods "
            "are not zero counts."
        ),
    ]

    # --------------------------------------------------------
    # Missing Coverage Protection
    # --------------------------------------------------------

    if not coverage["has_observed_data"]:

        return items + [

            (
                "Unavailable observations",

                "Event statistics and comparisons "
                "cannot be inferred for this selection."
            ),
        ]

    values = {

        row["Metric"]: row["Value"]

        for row in kpi["presentation"].to_dicts()
    }

    source = result["kpi_source"]

    count = source["kpi"]["total_events"]

    # --------------------------------------------------------
    # Insight 1 - Recorded Event Population
    # --------------------------------------------------------

    items.append(

        (
            "Recorded events",

            f"{count:,} records match the "
            "applied filters. Counts reflect "
            "catalog entries, not all real events."
        )
    )

    if count == 0:

        return items

    # --------------------------------------------------------
    # Insight 2 - Monthly Concentration
    # --------------------------------------------------------

    eligible = [

        row

        for row in result["monthly"].to_dicts()

        if row["observed_month"]

        and row["comparison_eligible"]

        and row["record_count"] > 0
    ]

    if eligible:

        peak = max(
            eligible,
            key=lambda row: row["record_count"],
        )

        items.append(

            (
                "Monthly concentration",

                f"{peak['period']:%Y-%m} has the "
                "highest eligible monthly count "
                f"({peak['record_count']:,} records); "
                "ties are shown by the first month."
            )
        )

    # --------------------------------------------------------
    # Insight 3 - Annual Concentration
    # --------------------------------------------------------

    eligible_years = [

        row

        for row in result["yearly"].to_dicts()

        if row["comparison_eligible"]

        and row["observed_months"] == 12

        and row["record_count"] > 0
    ]

    if eligible_years:

        peak = max(
            eligible_years,
            key=lambda row: row["record_count"],
        )

        items.append(

            (
                "Annual concentration",

                f"{peak['year_label']} has the highest "
                "count among eligible full years "
                f"({peak['record_count']:,} records). "
                "Partial years are excluded; "
                "ties use the first year."
            )
        )

    # --------------------------------------------------------
    # Insight 4 - Magnitude Profile
    # --------------------------------------------------------

    if values["Average Magnitude"] != "N/A":

        items.append(

            (
                "Magnitude profile",

                f"Average magnitude: "
                f"{values['Average Magnitude']}; "
                f"maximum: "
                f"{values['Maximum Magnitude']}. "
                "Statistics follow the active "
                "sentinel policy."
            )
        )

    # --------------------------------------------------------
    # Insight 5 - Comparable Period Change
    # --------------------------------------------------------

    if values["Period Change"] != "N/A":

        items.append(

            (
                "Comparable period change",

                f"Recorded count change: "
                f"{values['Period Change']} for "
                f"{kpi['current_period_label']} versus "
                f"{kpi['previous_period_label']}. "
                "This is a catalog comparison, "
                "not a forecast."
            )
        )

    return items


# ============================================================
# Phase 3.9 - Model Visualizations
# ============================================================

def model_figures(report):

    rows = report["predictions"]

    periods = [
        row["period"]
        for row in rows
    ]

    # --------------------------------------------------------
    # Figure 1 - Actual versus Predicted
    # --------------------------------------------------------

    line = go.Figure()

    line.add_scatter(

        x=periods,

        y=[
            row["actual"]
            for row in rows
        ],

        name="Actual",

        mode="lines+markers",
    )

    for name, key in MODELS:

        line.add_scatter(

            x=periods,

            y=[
                row[key]
                for row in rows
            ],

            name=name,

            mode="lines",
        )

    line.update_layout(

        title="Actual vs one-step-ahead predictions",

        xaxis_title="Month",

        yaxis_title="Records",

        height=420,
    )

    # --------------------------------------------------------
    # Figure 2 - MAE and RMSE Comparison
    # --------------------------------------------------------

    metrics = report["metrics"]

    bar = go.Figure()

    for key in ("mae", "rmse"):

        bar.add_bar(

            x=[
                row["model"]
                for row in metrics
            ],

            y=[
                row[key]
                for row in metrics
            ],

            name=key.upper(),
        )

    bar.update_layout(

        title="Holdout error by model",

        barmode="group",

        xaxis_title="Model",

        yaxis_title="Records",

        height=380,
    )

    # --------------------------------------------------------
    # Figure 3 - Ridge Regression Residuals
    # --------------------------------------------------------

    residual = go.Figure(

        go.Bar(

            x=periods,

            y=[
                row["ridge_residual"]
                for row in rows
            ],
        )
    )

    residual.add_hline(
        y=0,
        line_dash="dot",
    )

    residual.update_layout(

        title="Ridge residuals (actual − predicted)",

        xaxis_title="Month",

        yaxis_title="Records",

        height=350,
    )

    return line, bar, residual


# ============================================================
# Advanced Analytics Dashboard Section
# ============================================================

def render_model(root, *, data_source=None):

    import streamlit as st

    st.header(
        "Advanced Analytics & Model Evaluation"
    )

    st.info(

        "Fixed global Earthquake holdout, "
        "Jan 2023–Sep 2025. Global filters do not "
        "change these results. This estimates "
        "catalog counts, not individual earthquakes "
        "or seismic hazards."
    )

    # --------------------------------------------------------
    # Load Previously Evaluated Model Results
    # --------------------------------------------------------

    try:

        report = load_model_results(

            Path(root)
            / "docs"
            / "model_results"
            / "advanced_analytics_results.json",

            Path(root) / "data" / "processed"
            if data_source is None
            else None,
            data_source=data_source,
        )

    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
    ) as exc:

        st.warning(

            f"Model evidence unavailable or invalid: "
            f"{exc}. Verify Notebook 10 export."
        )

        return

    # --------------------------------------------------------
    # Model Evaluation KPIs
    # --------------------------------------------------------

    ridge = next(

        row
        for row in report["metrics"]

        if row["model"] == "Ridge Regression"
    )

    columns = st.columns(3)

    for column, label, value in zip(

        columns,

        (
            "Ridge MAE",
            "Ridge RMSE",
            "Ridge R²",
        ),

        (
            f"{ridge['mae']:,.2f}",
            f"{ridge['rmse']:,.2f}",
            f"{ridge['r2']:.4f}",
        ),
    ):

        column.metric(

            label,

            value,

            border=True,
        )

    st.caption(

        "213 training samples · "
        "33 held-out months · "
        "10 predictors · "
        "fixed Ridge alpha = 1.0"
    )

    st.dataframe(

        report["metrics"],

        hide_index=True,

        width="stretch",
    )

    # --------------------------------------------------------
    # Model Performance Charts
    # --------------------------------------------------------

    for index, figure in enumerate(
        model_figures(report)
    ):

        st.plotly_chart(

            figure,

            key=f"model_fig_{index}",

            width="stretch",

            config={
                "displaylogo": False,
            },
        )

    # --------------------------------------------------------
    # Model Interpretation
    # --------------------------------------------------------

    best_mae = min(

        report["metrics"],

        key=lambda row: row["mae"],
    )

    best_rmse = min(

        report["metrics"],

        key=lambda row: row["rmse"],
    )

    st.markdown(

        f"**Model insight:** "
        f"{best_mae['model']} has the lowest "
        f"observed MAE ({best_mae['mae']:,.2f}); "
        f"{best_rmse['model']} has the lowest "
        f"RMSE ({best_rmse['rmse']:,.2f})."
    )

    if ridge["r2"] < 0:

        st.warning(

            "Ridge R² is negative: squared error "
            "exceeds the mathematical reference "
            "using the holdout mean. Beating naive "
            "baselines does not establish strong "
            "forecasting ability."
        )

    st.caption(

        "One-step-ahead evaluation uses observed "
        "prior months. Missing and boundary months "
        "are excluded; no future generalization "
        "or hazard-prediction claim is made."
    )

    with st.expander(
        "Held-out prediction table"
    ):

        st.dataframe(

            report["predictions"],

            hide_index=True,

            width="stretch",
        )
