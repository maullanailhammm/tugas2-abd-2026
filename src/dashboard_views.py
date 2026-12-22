
"""Plotly figures for bounded backend results; no dataset access or UI state."""

import plotly.graph_objects as go


# ============================================================
# Common Visualization Helpers
# ============================================================

def finish(fig, title, x=None, y=None, height=360):

    fig.update_layout(
        title=title,
        height=height,
        margin=dict(l=12, r=12, t=55, b=12),
        hovermode="closest",
        legend=dict(
            orientation="h",
            y=-0.2,
        ),
    )

    if x:
        fig.update_xaxes(title_text=x)

    if y:
        fig.update_yaxes(title_text=y)

    return fig


def series(rows, key):

    return [row[key] for row in rows]


def monthly_counts(rows):

    """Preserve unavailable months as gaps rather than zeros."""

    return [
        row["record_count"]
        if row["observed_month"]
        else None
        for row in rows
    ]


# ============================================================
# Temporal Analysis
# ============================================================

def temporal_monthly(rows):

    fig = go.Figure(
        go.Scatter(
            x=series(rows, "period"),
            y=monthly_counts(rows),
            text=series(rows, "coverage_label"),
            mode="lines+markers",
            connectgaps=False,
            name="Observed records",
            hovertemplate=(
                "%{x|%Y-%m}<br>"
                "%{y:,} records<br>"
                "%{text}<extra></extra>"
            ),
        )
    )

    partial = [
        row
        for row in rows
        if row["observed_month"]
        and not row["comparison_eligible"]
    ]

    fig.add_scatter(
        x=series(partial, "period"),
        y=series(partial, "record_count"),
        mode="markers",
        marker=dict(
            symbol="diamond",
            size=9,
            color="#EAB308",
        ),
        name="Limited coverage",
    )

    return finish(
        fig,
        "Monthly recorded events",
        "Month (UTC)",
        "Records",
    )


def temporal_yearly(rows):

    fig = go.Figure(
        go.Bar(
            x=series(rows, "year_label"),

            y=[
                row["record_count"]
                if row["observed_months"]
                else None
                for row in rows
            ],

            marker_color=[
                "#38BDF8"
                if row["comparison_eligible"]
                else "#EAB308"
                for row in rows
            ],

            text=series(rows, "observed_months"),

            name="Observed records",

            hovertemplate=(
                "%{x}<br>"
                "%{y:,} records<br>"
                "%{text}/12 months observed"
                "<extra></extra>"
            ),
        )
    )

    return finish(
        fig,
        "Yearly recorded events",
        "Year (UTC)",
        "Records",
    )


def temporal_growth(rows):

    fig = go.Figure()

    for column, status, name in (
        ("mom_change_pct", "mom_status", "MoM"),
        ("yoy_change_pct", "yoy_status", "YoY"),
    ):

        fig.add_scatter(
            x=series(rows, "period"),
            y=series(rows, column),
            text=series(rows, status),
            name=name,
            mode="lines+markers",
            connectgaps=False,
            hovertemplate=(
                "%{x|%Y-%m}<br>"
                "%{y:.2f}%<br>"
                "%{text}<extra></extra>"
            ),
        )

    fig.add_hline(
        y=0,
        line_dash="dot",
    )

    return finish(
        fig,
        "Comparable monthly growth",
        "Month (UTC)",
        "Change (%)",
    )


def temporal_moving(rows, windows=(3, 6, 12)):

    fig = go.Figure()

    for window in windows:

        fig.add_scatter(
            x=series(rows, "period"),
            y=series(rows, f"ma_{window}m"),
            mode="lines",
            name=f"{window}-month MA",
            connectgaps=False,
        )

    return finish(
        fig,
        "Calendar-aware moving averages",
        "Month (UTC)",
        "Records",
    )


# ============================================================
# Distribution Analysis
# ============================================================

def histogram(rows, label):

    fig = go.Figure(
        go.Bar(
            x=series(rows, "bin_center"),
            y=series(rows, "records"),
            width=series(rows, "bin_width"),

            customdata=[
                [
                    row["bin_start"],
                    row["bin_end"],
                ]
                for row in rows
            ],

            hovertemplate=(
                "Bin %{customdata[0]} "
                "to %{customdata[1]}<br>"
                "%{y:,} records<extra></extra>"
            ),
        )
    )

    fig.update_layout(bargap=0)

    return finish(
        fig,
        f"{label} distribution",
        label,
        "Valid measurements",
    )


def categories(rows, label):

    fig = go.Figure(
        go.Bar(
            x=series(rows, "category"),
            y=series(rows, "records"),
            hovertemplate=(
                "%{x}<br>"
                "%{y:,} records<extra></extra>"
            ),
        )
    )

    fig.update_xaxes(type="category")

    return finish(
        fig,
        label,
        "Category",
        "Records",
    )


def boxplot(row, label):

    fig = go.Figure()

    if row["measurement_count"]:

        fig.add_trace(
            go.Box(
                name=label,
                q1=[row["q1"]],
                median=[row["median"]],
                q3=[row["q3"]],
                lowerfence=[row["lower_whisker"]],
                upperfence=[row["upper_whisker"]],
                mean=[row["mean"]],
                boxpoints=False,
            )
        )

    return finish(
        fig,
        f"{label}: filtered-population boxplot",
        None,
        label,
    )


def magnitude_depth(rows):

    fig = go.Figure()

    labels = sorted({
        row["outlier_label"]
        for row in rows
    })

    for label in labels:

        group = [
            row
            for row in rows
            if row["outlier_label"] == label
        ]

        fig.add_scattergl(
            x=series(group, "mag"),
            y=series(group, "depth"),
            mode="markers",
            name=label,

            marker=dict(
                size=5,
                opacity=0.55,
            ),

            text=series(group, "id"),

            hovertemplate=(
                "%{text}<br>"
                "Magnitude %{x:.2f}<br>"
                "Depth %{y:.2f} km"
                "<extra></extra>"
            ),
        )

    return finish(
        fig,
        "Magnitude versus depth (bounded sample)",
        "Magnitude",
        "Depth (km)",
    )


# ============================================================
# Data Quality Analysis
# ============================================================

def quality(rows):

    fig = go.Figure(
        go.Bar(
            x=series(rows, "records"),
            y=series(rows, "quality_label"),
            orientation="h",

            customdata=series(
                rows,
                "percentage_of_events",
            ),

            hovertemplate=(
                "%{y}<br>"
                "%{x:,} records<br>"
                "%{customdata:.2f}%"
                "<extra></extra>"
            ),
        )
    )

    fig.update_yaxes(autorange="reversed")

    return finish(
        fig,
        "Data quality indicators",
        "Records",
        None,
        480,
    )


def reference_outliers(rows):

    fig = go.Figure()

    for label in ("Magnitude", "Depth"):

        group = [
            row
            for row in rows
            if row["attribute"] == label
        ]

        fig.add_bar(
            x=series(group, "category"),
            y=series(group, "records"),
            name=label,
        )

    fig.update_layout(barmode="group")

    return finish(
        fig,
        "Scope-specific reference outlier status",
        "Status",
        "Records",
    )


# ============================================================
# Spatial Analysis
# ============================================================

def spatial_grid(rows, geographic=True):

    marker = dict(
        size=series(rows, "marker_size"),
        color=series(rows, "marker_color"),
        colorscale="Viridis",
        colorbar=dict(title="log10 records"),
        opacity=0.8,
        showscale=True,
    )

    hover = (
        "%{customdata[0]:,} records<br>"
        "Grid center: "
        "%{customdata[1]:.1f}, "
        "%{customdata[2]:.1f}"
        "<extra></extra>"
    )

    data = [
        [
            row["records"],
            row["latitude_center"],
            row["longitude_center"],
        ]
        for row in rows
    ]

    if geographic:

        fig = go.Figure(
            go.Scattergeo(
                lat=series(rows, "latitude_center"),
                lon=series(rows, "longitude_center"),
                mode="markers",
                marker=marker,
                customdata=data,
                hovertemplate=hover,
            )
        )

        fig.update_geos(
            projection_type="natural earth",
            showland=True,
            showocean=True,
            landcolor="#334155",
            oceancolor="#0B1120",
            showcoastlines=True,
            showcountries=False,
        )

        return finish(
            fig,
            "Occupied 2° × 2° geographic cells",
            height=540,
        )

    fig = go.Figure(
        go.Scattergl(
            x=series(rows, "longitude_center"),
            y=series(rows, "latitude_center"),
            mode="markers",
            marker=marker,
            customdata=data,
            hovertemplate=hover,
        )
    )

    fig.update_xaxes(range=[-180, 180])

    fig.update_yaxes(range=[-90, 90])

    return finish(
        fig,
        "Occupied 2° × 2° coordinate cells",
        "Longitude (°)",
        "Latitude (°)",
        540,
    )


def spatial_points(rows):

    fig = go.Figure()

    statuses = sorted({
        row["magnitude_status"]
        for row in rows
    })

    for name in statuses:

        group = [
            row
            for row in rows
            if row["magnitude_status"] == name
        ]

        fig.add_scattergl(
            x=series(group, "longitude"),
            y=series(group, "latitude"),
            mode="markers",
            name=name,

            marker=dict(
                size=5,
                opacity=0.55,
            ),

            text=series(group, "id"),

            customdata=[
                [
                    row["magnitude_for_plot"],
                    row["depth"],
                ]
                for row in group
            ],

            hovertemplate=(
                "%{text}<br>"
                "Lon %{x:.2f}°, "
                "Lat %{y:.2f}°<br>"
                "Magnitude %{customdata[0]}<br>"
                "Depth %{customdata[1]} km"
                "<extra></extra>"
            ),
        )

    fig.update_xaxes(range=[-180, 180])

    fig.update_yaxes(range=[-90, 90])

    return finish(
        fig,
        "Recorded event coordinates (bounded sample)",
        "Longitude (°)",
        "Latitude (°)",
        430,
    )


def top_regions(rows):

    ordered = list(reversed(rows))

    fig = go.Figure(
        go.Bar(
            x=series(ordered, "records"),
            y=series(ordered, "region_display"),
            orientation="h",

            customdata=series(
                ordered,
                "percentage",
            ),

            hovertemplate=(
                "%{y}<br>"
                "%{x:,} records<br>"
                "%{customdata:.2f}%"
                "<extra></extra>"
            ),
        )
    )

    return finish(
        fig,
        "Top catalog region labels",
        "Records",
        "Region label",
        max(360, 25 * len(rows)),
    )
