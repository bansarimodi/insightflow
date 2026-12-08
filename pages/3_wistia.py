
import streamlit as st
import pandas as pd
import plotly.express as px

from utils.delta_reader import read_delta

from utils.styles import (
    apply_styles,
    render_sidebar,
    page_header,
    style_chart,
    COLORS
)


# ==========================================
# PAGE CONFIGURATION
# ==========================================

st.set_page_config(
    page_title="Wistia Analytics",
    page_icon="🎬",
    layout="wide"
)

apply_styles()

render_sidebar()

page_header(
    "Wistia Analytics",
    "Video performance, audience engagement "
    "and visitor intelligence"
)


# ==========================================
# LOAD GOLD TABLES
# ==========================================

try:

    with st.spinner("Loading Wistia analytics..."):

        kpi = read_delta(
            "gold_wistia_kpi_summary"
        )

        videos = read_delta(
            "gold_wistia_video_summary"
        )

        daily = read_delta(
            "gold_wistia_daily_performance"
        )

        events = read_delta(
            "gold_wistia_event_summary"
        )

        countries = read_delta(
            "gold_wistia_country_summary"
        )

        devices = read_delta(
            "gold_wistia_device_summary"
        )

        audience = read_delta(
            "gold_wistia_audience_insights"
        )

except Exception:

    st.error("Unable to load Wistia data from S3.")

    st.stop()


# ==========================================
# HELPER FUNCTIONS
# ==========================================

def number(value):

    if pd.isna(value):
        return "N/A"

    return f"{value:,.0f}"


def decimal(value):

    if pd.isna(value):
        return "N/A"

    return f"{value:,.2f}"


def percentage(value):

    if pd.isna(value):
        return "N/A"

    return f"{value:.2%}"


def get_kpi(column):

    if kpi.empty:
        return float("nan")

    return kpi.iloc[0][column]


def show_chart(fig, height=350):

    st.plotly_chart(
        style_chart(fig, height),
        width="stretch"
    )


# ==========================================
# PREPARE DATA
# ==========================================

daily["snapshot_date"] = pd.to_datetime(
    daily["snapshot_date"],
    errors="coerce"
)

events["event_date"] = pd.to_datetime(
    events["event_date"],
    errors="coerce"
)

videos["snapshot_date"] = pd.to_datetime(
    videos["snapshot_date"],
    errors="coerce"
)

daily = daily.sort_values(
    "snapshot_date"
)

events = events.sort_values(
    "event_date"
)


# ==========================================
# LIFETIME KPI CALCULATIONS
# ==========================================

total_plays = get_kpi("total_plays")

total_loads = get_kpi("total_loads")

hours_watched = get_kpi("hours_watched")

engagement = get_kpi("engagement_score")

avg_watch_seconds = get_kpi(
    "avg_watch_seconds_per_play"
)

overall_play_rate = (
    total_plays / total_loads
    if pd.notna(total_loads)
    and total_loads > 0
    else float("nan")
)


# ==========================================
# LIFETIME VIDEO PERFORMANCE
# ==========================================

st.subheader("Lifetime Video Performance")

col1, col2, col3 = st.columns(3)

col1.metric(
    "Total Video Plays",
    number(total_plays)
)

col2.metric(
    "Total Video Loads",
    number(total_loads)
)

col3.metric(
    "Hours Watched",
    decimal(hours_watched)
)

col4, col5, col6 = st.columns(3)

col4.metric(
    "Average Engagement",
    percentage(engagement)
)

col5.metric(
    "Overall Play Rate",
    percentage(overall_play_rate)
)

col6.metric(
    "Average Watch Time",
    f"{decimal(avg_watch_seconds)} sec"
    if pd.notna(avg_watch_seconds)
    else "N/A"
)

if videos["snapshot_date"].notna().any():

    st.caption(
        "Latest available video snapshot: "
        f"{videos['snapshot_date'].max():%b %d, %Y}"
    )

st.caption(
    "Lifetime statistics are cumulative "
    "and are separate from captured visitor events."
)


# ==========================================
# VIDEO PERFORMANCE BY CHANNEL
# ==========================================

st.subheader("Video Performance by Channel")

left, right = st.columns(2)

with left:

    with st.container(border=True):

        st.subheader("Video Plays")

        video_plays = (
            videos.groupby(
                "channel",
                as_index=False
            )["play_count"].sum()
        )

        if not video_plays.empty:

            fig = px.bar(
                video_plays,
                x="channel",
                y="play_count",
                color="channel",
                text="play_count",
                color_discrete_sequence=COLORS,
                labels={
                    "channel": "Channel",
                    "play_count": "Lifetime Plays"
                }
            )

            fig.update_layout(
                showlegend=False
            )

            fig.update_traces(
                texttemplate="%{text:,.0f}",
                textposition="auto"
            )

            show_chart(fig)

        else:

            st.info("No video performance data available.")


with right:

    with st.container(border=True):

        st.subheader("Video Engagement")

        engagement_summary = videos.copy()

        engagement_summary["engagement_pct"] = (
            engagement_summary["engagement_score"] * 100
        )

        if not engagement_summary.empty:

            fig = px.bar(
                engagement_summary,
                x="channel",
                y="engagement_pct",
                color="channel",
                text="engagement_pct",
                hover_name="title",
                barmode="group",
                color_discrete_sequence=COLORS,
                labels={
                    "channel": "Channel",
                    "engagement_pct": "Engagement (%)"
                }
            )

            fig.update_traces(
                texttemplate="%{text:.2f}%",
                textposition="auto"
            )

            fig.update_layout(
                showlegend=False
            )

            fig.update_yaxes(
                range=[0, 100],
                ticksuffix="%"
            )

            show_chart(fig)

        else:

            st.info("No engagement data available.")


# ==========================================
# VIDEO LOADS AND WATCH HOURS
# ==========================================

left, right = st.columns(2)

with left:

    with st.container(border=True):

        st.subheader("Video Loads vs Plays")

        comparison = (
            videos.groupby(
                "channel",
                as_index=False
            )[["load_count", "play_count"]].sum()
        )

        if not comparison.empty:

            fig = px.bar(
                comparison,
                x="channel",
                y=["load_count", "play_count"],
                barmode="group",
                color_discrete_sequence=COLORS,
                labels={
                    "channel": "Channel",
                    "value": "Count",
                    "variable": "Metric"
                }
            )

            for trace in fig.data:

                trace.name = {
                    "load_count": "Video Loads",
                    "play_count": "Video Plays"
                }.get(trace.name, trace.name)

            show_chart(fig)

        else:

            st.info("No video data available.")


with right:

    with st.container(border=True):

        st.subheader("Watch Hours by Channel")

        watch_hours = (
            videos.groupby(
                "channel",
                as_index=False
            )["hours_watched"].sum()
        )

        if not watch_hours.empty:

            fig = px.pie(
                watch_hours,
                names="channel",
                values="hours_watched",
                hole=0.65,
                color_discrete_sequence=COLORS
            )

            fig.update_traces(
                textinfo="percent",
                textposition="inside"
            )

            fig.update_layout(
                legend=dict(
                    orientation="h",
                    y=-0.1
                )
            )

            show_chart(fig)

        else:

            st.info("No watch-hour data available.")


# ==========================================
# DAILY PERFORMANCE FILTER
# ==========================================

st.subheader("Daily Video Performance")

valid_daily = daily.dropna(
    subset=["snapshot_date"]
).copy()

if not valid_daily.empty:

    min_date = (
        valid_daily["snapshot_date"]
        .min().date()
    )

    max_date = (
        valid_daily["snapshot_date"]
        .max().date()
    )

    left, right = st.columns(2)

    with left:

        selected_dates = st.date_input(
            "Snapshot Date Range",
            value=(min_date, max_date),
            min_value=min_date,
            max_value=max_date
        )

    with right:

        available_channels = sorted(
            valid_daily["channel"]
            .dropna().unique().tolist()
        )

        selected_channels = st.multiselect(
            "Select Channels",
            options=available_channels,
            default=available_channels
        )

    if len(selected_dates) == 2:

        start_date, end_date = selected_dates

        filtered_daily = valid_daily[
            (
                valid_daily["snapshot_date"].dt.date
                >= start_date
            )
            &
            (
                valid_daily["snapshot_date"].dt.date
                <= end_date
            )
            &
            (
                valid_daily["channel"]
                .isin(selected_channels)
            )
        ].copy()

        # Only consecutive snapshots with valid
        # counter changes are treated as daily data.

        daily_changes = filtered_daily[
            filtered_daily[
                "days_between_snapshots"
            ].eq(1)
            &
            filtered_daily[
                "counter_decreased"
            ].eq(False)
        ].copy()

        st.caption(
            "Daily changes are calculated only "
            "between consecutive valid snapshots. "
            "Missing snapshot days are not treated "
            "as zero activity."
        )

        metrics = {
            "play_count_change": "New Plays",
            "load_count_change": "New Loads",
            "hours_watched_change": "Additional Watch Hours"
        }

        for column in metrics:
            daily_changes[column] = pd.to_numeric(
                daily_changes[column], errors="coerce"
            )

        daily_changes = daily_changes.groupby(
            ["snapshot_date", "channel"], as_index=False
        )[list(metrics)].sum(min_count=1)

        cols = st.columns(3)
        for col, (field, label) in zip(cols, metrics.items()):
            total = daily_changes[field].sum(min_count=1)
            col.metric(label, decimal(total) if field ==
                       "hours_watched_change" else number(total))

        st.caption(
            "Totals cover observed valid snapshot changes only, "
            "not necessarily every day in the selected period."
        )

        def daily_chart(field, heading):
            with st.container(border=True):
                st.subheader(heading)
                observed = daily_changes.dropna(subset=[field])
                if observed.empty:
                    st.info("No valid observations for this metric in the selected period.")
                    return
                if observed[field].eq(0).all():
                    st.info("All available daily changes are zero for this metric.")

                # Reindex to leave missing dates as gaps, never as zero.
                dates = pd.date_range(start_date, end_date, freq="D")
                index = pd.MultiIndex.from_product(
                    [dates, selected_channels],
                    names=["snapshot_date", "channel"]
                )
                chart_data = daily_changes.set_index(
                    ["snapshot_date", "channel"]
                ).reindex(index).reset_index()
                fig = px.line(
                    chart_data, x="snapshot_date", y=field,
                    color="channel", markers=True,
                    color_discrete_sequence=COLORS,
                    labels={"snapshot_date": "Date", field: metrics[field],
                            "channel": "Channel"}
                )
                fig.update_traces(connectgaps=False, marker=dict(size=9))
                show_chart(fig)

        daily_chart("play_count_change", "Daily Video Plays")
        left, right = st.columns(2)
        with left:
            daily_chart("load_count_change", "Daily Video Loads")
        with right:
            daily_chart("hours_watched_change", "Daily Watch Hours")

        with st.container(border=True):
            st.subheader("Cumulative Video Plays")
            st.caption("Lifetime play counts at each available snapshot, not new daily plays.")
            cumulative = filtered_daily.dropna(subset=["play_count"]).copy()
            if cumulative.empty:
                st.info("No cumulative play counts available for this selection.")
            else:
                fig = px.line(
                    cumulative.sort_values("snapshot_date"),
                    x="snapshot_date", y="play_count", color="channel",
                    line_group="media_id", hover_name="title", markers=True,
                    color_discrete_sequence=COLORS,
                    labels={"snapshot_date": "Date", "play_count": "Lifetime Plays",
                            "channel": "Channel"}
                )
                show_chart(fig)

        with st.expander("View Snapshot History"):

            snapshot_columns = [
                "snapshot_date",
                "channel",
                "title",
                "load_count",
                "play_count",
                "hours_watched",
                "previous_snapshot_date",
                "previous_play_count",
                "days_between_snapshots",
                "counter_decreased",
                "play_count_change",
                "load_count_change",
                "hours_watched_change"
            ]

            st.dataframe(
                filtered_daily[snapshot_columns],
                hide_index=True,
                width="stretch"
            )

    else:

        st.info("Please select a complete date range.")

else:

    st.info("No daily video snapshots available.")


# ==========================================
# CAPTURED AUDIENCE KPIs
# ==========================================

st.subheader("Captured Audience Activity")

col1, col2, col3 = st.columns(3)

col1.metric(
    "Captured Viewing Events",
    number(get_kpi("total_events"))
)

col2.metric(
    "Unique Event Visitors",
    number(get_kpi("unique_visitors"))
)

col3.metric(
    "Average Video Viewed",
    percentage(get_kpi("avg_percent_viewed"))
)

col4, col5, col6 = st.columns(3)

col4.metric(
    "Account Visitors Ingested",
    number(get_kpi("account_visitors_ingested"))
)

col5.metric(
    "Repeat Play Visitors",
    number(get_kpi("repeat_play_visitors"))
)

col6.metric(
    "Repeat Play Rate",
    percentage(get_kpi("repeat_play_visitor_rate"))
)

st.caption(
    "Account-level visitor statistics and "
    "media-level viewing events represent "
    "different populations. These metrics "
    "are not lifetime video visitor totals."
)


# ==========================================
# VIEWING EVENTS AND COMPLETION
# ==========================================

left, right = st.columns(2)

with left:

    with st.container(border=True):

        st.subheader("Captured Events by Date")

        if not events.empty:

            fig = px.bar(
                events,
                x="event_date",
                y="total_events",
                color="channel",
                barmode="group",
                color_discrete_sequence=COLORS,
                labels={
                    "event_date": "Event Date",
                    "total_events": "Viewing Events",
                    "channel": "Channel"
                }
            )

            show_chart(fig)

        else:

            st.info("No captured viewing events.")


with right:

    with st.container(border=True):

        st.subheader("Viewing Behavior")

        viewing_behavior = pd.DataFrame({
            "Category": [
                "Zero View",
                "Low View",
                "Medium View",
                "High View"
            ],
            "Events": [
                get_kpi("zero_view_events"),
                get_kpi("low_view_events"),
                get_kpi("medium_view_events"),
                get_kpi("high_view_events")
            ]
        })

        viewing_behavior = viewing_behavior.dropna(
            subset=["Events"]
        )

        if viewing_behavior["Events"].sum() > 0:

            fig = px.pie(
                viewing_behavior,
                names="Category",
                values="Events",
                hole=0.6,
                color_discrete_sequence=COLORS
            )

            show_chart(fig)

        else:

            st.info("No viewing behavior data available.")

        st.metric(
            "Video Completion Rate",
            percentage(get_kpi("completion_rate"))
        )


# ==========================================
# GEOGRAPHICAL PERFORMANCE
# ==========================================

st.subheader("Geographical Analytics")

left, right = st.columns(2)

with left:

    with st.container(border=True):

        st.subheader("Viewing Events by Country")

        if not countries.empty:

            fig = px.bar(
                countries.sort_values(
                    "total_events"
                ),
                x="total_events",
                y="country",
                orientation="h",
                text="total_events",
                color_discrete_sequence=[
                    COLORS[0]
                ],
                labels={
                    "country": "Country",
                    "total_events": "Viewing Events"
                }
            )

            show_chart(fig)

        else:

            st.info("No country data available.")


with right:

    with st.container(border=True):

        st.subheader("Average Viewing by Country")

        country_view = countries.copy()

        country_view["viewed_pct"] = (
            country_view["avg_percent_viewed"] * 100
        )

        if not country_view.empty:

            fig = px.bar(
                country_view,
                x="country",
                y="viewed_pct",
                text="viewed_pct",
                color_discrete_sequence=[
                    COLORS[2]
                ],
                labels={
                    "country": "Country",
                    "viewed_pct": "Average Viewed (%)"
                }
            )

            fig.update_traces(
                texttemplate="%{text:.2f}%",
                textposition="auto"
            )

            fig.update_yaxes(
                ticksuffix="%"
            )

            show_chart(fig)

        else:

            st.info("No country viewing data available.")


# ==========================================
# DEVICE AND BROWSER ANALYTICS
# ==========================================

st.subheader("Device and Browser Analytics")

left, right = st.columns(2)

with left:

    with st.container(border=True):

        st.subheader("Visitor Device Distribution")

        device_summary = (
            devices.groupby(
                "device_type",
                as_index=False
            )["visitor_count"].sum()
        )

        if not device_summary.empty:

            fig = px.pie(
                device_summary,
                names="device_type",
                values="visitor_count",
                hole=0.65,
                color_discrete_sequence=COLORS
            )

            show_chart(fig)

        else:

            st.info("No device data available.")


with right:

    with st.container(border=True):

        st.subheader("Visitors by Browser")

        browser_summary = (
            devices.groupby(
                "browser",
                as_index=False
            )["visitor_count"]
            .sum()
            .sort_values("visitor_count")
        )

        if not browser_summary.empty:

            fig = px.bar(
                browser_summary,
                x="visitor_count",
                y="browser",
                orientation="h",
                text="visitor_count",
                color_discrete_sequence=[
                    COLORS[0]
                ],
                labels={
                    "browser": "Browser",
                    "visitor_count": "Visitors"
                }
            )

            show_chart(fig)

        else:

            st.info("No browser data available.")


# ==========================================
# AUDIENCE SEGMENTATION
# ==========================================

st.subheader("Audience Intelligence")

left, right = st.columns(2)

with left:

    with st.container(border=True):

        st.subheader("Visitor Segmentation")

        segment_summary = (
            audience.groupby(
                "visitor_segment",
                as_index=False
            )["visitor_key"]
            .nunique()
            .rename(columns={
                "visitor_key": "visitors"
            })
        )

        if not segment_summary.empty:

            fig = px.pie(
                segment_summary,
                names="visitor_segment",
                values="visitors",
                hole=0.65,
                color_discrete_sequence=COLORS
            )

            show_chart(fig)

        else:

            st.info("No visitor segmentation data.")


with right:

    with st.container(border=True):

        st.subheader("Visitors by Platform")

        platform_summary = (
            devices.groupby(
                "platform",
                as_index=False
            )["visitor_count"]
            .sum()
            .sort_values("visitor_count")
        )

        if not platform_summary.empty:

            fig = px.bar(
                platform_summary,
                x="visitor_count",
                y="platform",
                orientation="h",
                text="visitor_count",
                color_discrete_sequence=[
                    COLORS[2]
                ],
                labels={
                    "platform": "Platform",
                    "visitor_count": "Visitors"
                }
            )

            show_chart(fig)

        else:

            st.info("No platform data available.")


# ==========================================
# DETAILED REPORTS
# ==========================================

st.subheader("Detailed Wistia Reports")

tab1, tab2, tab3, tab4 = st.tabs([
    "Video Performance",
    "Country Analytics",
    "Device Analytics",
    "Audience Segments"
])

video_report = videos[
    [
        "title",
        "channel",
        "snapshot_date",
        "load_count",
        "play_count",
        "play_rate",
        "hours_watched",
        "engagement_score"
    ]
].copy()

video_report["play_rate"] = (
    video_report["play_rate"] * 100
)

video_report["engagement_score"] = (
    video_report["engagement_score"] * 100
)

video_report = video_report.rename(
    columns={
        "title": "Video Title",
        "channel": "Channel",
        "snapshot_date": "Snapshot Date",
        "load_count": "Loads",
        "play_count": "Plays",
        "play_rate": "Play Rate (%)",
        "hours_watched": "Hours Watched",
        "engagement_score": "Engagement (%)"
    }
)

with tab1:

    st.dataframe(
        video_report,
        hide_index=True,
        width="stretch"
    )

with tab2:

    st.dataframe(
        countries,
        hide_index=True,
        width="stretch"
    )

with tab3:

    st.dataframe(
        devices,
        hide_index=True,
        width="stretch"
    )

with tab4:

    st.dataframe(
        segment_summary,
        hide_index=True,
        width="stretch"
    )


# ==========================================
# DOWNLOAD REPORT
# ==========================================

st.download_button(
    label="Download Video Performance Report",
    data=video_report.to_csv(
        index=False
    ).encode("utf-8"),
    file_name="wistia_video_performance.csv",
    mime="text/csv"
)

st.divider()

st.caption(
    "InsightFlow Analytics | Video Intelligence"
)
