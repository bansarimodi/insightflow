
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

st.set_page_config(
    page_title="Executive Overview",
    page_icon="📊",
    layout="wide"
)

apply_styles()
render_sidebar()

page_header(
    "Executive Overview",
    "Consolidated marketing and customer acquisition performance"
)


# ==========================================
# LOAD DATA
# ==========================================

try:

    summary = read_delta("gold_executive_summary")

    daily = read_delta(
        "gold_daily_marketing_performance"
    )

    channels = read_delta(
        "gold_channel_performance"
    )

except Exception:

    st.error(
        "Consolidated Gold tables are unavailable. "
        "Please run the consolidated Glue job first."
    )

    st.stop()

if summary.empty:

    st.info("No executive summary available.")
    st.stop()

daily["date"] = pd.to_datetime(daily["date"])

for df in [summary, daily, channels]:

    for column in [
        "total_spend",
        "cost_per_booking",
        "cost_per_lead"
    ]:

        if column in df.columns:

            df[column] = pd.to_numeric(
                df[column],
                errors="coerce"
            )

row = summary.iloc[0]


def number(value):

    return (
        f"{value:,.0f}"
        if pd.notna(value)
        else "N/A"
    )


def currency(value):

    return (
        f"${value:,.2f}"
        if pd.notna(value)
        else "N/A"
    )


def show_chart(fig):

    st.plotly_chart(
        style_chart(fig),
        width="stretch"
    )


# ==========================================
# EXECUTIVE KPIs
# ==========================================

st.subheader("Business Performance")

a, b, c = st.columns(3)

a.metric(
    "Total CRM Leads",
    number(row["total_leads"])
)

b.metric(
    "Lifetime Video Plays",
    number(row["lifetime_video_plays"])
)

c.metric(
    "Captured Bookings",
    number(row["total_bookings"])
)

a, b, c = st.columns(3)

a.metric(
    "Marketing Spend",
    currency(row["total_spend"])
)

b.metric(
    "Lifetime Watch Hours",
    f"{row['lifetime_watch_hours']:,.2f}"
    if pd.notna(row["lifetime_watch_hours"])
    else "N/A"
)

c.metric(
    "Video Engagement",
    f"{row['engagement_score']:.2%}"
    if pd.notna(row["engagement_score"])
    else "N/A"
)

st.caption(
    "Lifetime video metrics and captured CRM, "
    "Calendly and spend metrics have different "
    "source coverage periods."
)


# ==========================================
# DAILY PERFORMANCE
# ==========================================

st.subheader("Daily Marketing Performance")

trend = (
    daily.groupby("date", as_index=False)[
        [
            "total_leads",
            "total_bookings",
            "video_plays",
            "total_spend"
        ]
    ]
    .sum(min_count=1)
    .sort_values("date")
)

left, right = st.columns(2)

with left:

    with st.container(border=True):

        st.subheader("Daily Lead Generation")

        fig = px.line(
            trend,
            x="date",
            y="total_leads",
            markers=True,
            color_discrete_sequence=[COLORS[0]]
        )

        show_chart(fig)

with right:

    with st.container(border=True):

        st.subheader("Daily Captured Bookings")

        fig = px.bar(
            trend,
            x="date",
            y="total_bookings",
            color_discrete_sequence=[COLORS[2]]
        )

        show_chart(fig)

left, right = st.columns(2)

with left:

    with st.container(border=True):

        st.subheader("Daily Video Plays")

        fig = px.line(
            trend,
            x="date",
            y="video_plays",
            markers=True,
            color_discrete_sequence=[COLORS[1]]
        )

        show_chart(fig)

with right:

    with st.container(border=True):

        st.subheader("Daily Marketing Spend")

        fig = px.area(
            trend,
            x="date",
            y="total_spend",
            color_discrete_sequence=[COLORS[0]]
        )

        fig.update_yaxes(tickprefix="$")

        show_chart(fig)


# ==========================================
# CHANNEL PERFORMANCE
# ==========================================

st.subheader("Channel Performance")

left, right = st.columns(2)

with left:

    with st.container(border=True):

        st.subheader("Marketing Spend by Channel")

        valid = channels.dropna(
            subset=["total_spend"]
        )

        if not valid.empty:

            fig = px.pie(
                valid,
                names="channel",
                values="total_spend",
                hole=0.65,
                color_discrete_sequence=COLORS
            )

            show_chart(fig)

        else:

            st.info("No spend data available.")

with right:

    with st.container(border=True):

        st.subheader("CRM Leads by Channel")

        fig = px.bar(
            channels.dropna(subset=["total_leads"]),
            x="channel",
            y="total_leads",
            color="channel",
            color_discrete_sequence=COLORS
        )

        fig.update_layout(showlegend=False)

        show_chart(fig)


# ==========================================
# DATA COVERAGE
# ==========================================

with st.expander("Source Data Coverage"):

    coverage = []

    for source, flag in [
        ("CRM", "crm_data_available"),
        ("Wistia Daily", "wistia_data_available"),
        ("Calendly", "booking_data_available"),
        ("Marketing Spend", "spend_data_available")
    ]:

        dates = daily.loc[
            daily[flag].eq(True),
            "date"
        ]

        coverage.append({
            "Source": source,
            "Start Date": dates.min(),
            "End Date": dates.max(),
            "Observed Dates": dates.nunique()
        })

    st.dataframe(
        pd.DataFrame(coverage),
        hide_index=True,
        width="stretch"
    )


# ==========================================
# EXECUTIVE REPORT
# ==========================================

st.subheader("Consolidated Performance Report")

report = channels[
    [
        "channel",
        "total_spend",
        "video_plays",
        "total_leads",
        "total_bookings",
        "cost_per_lead",
        "cost_per_booking"
    ]
].copy()

st.dataframe(
    report,
    hide_index=True,
    width="stretch"
)

st.download_button(
    "Download Executive Report",
    data=report.to_csv(index=False).encode("utf-8"),
    file_name="executive_report.csv",
    mime="text/csv",
    width="stretch"
)

st.divider()

st.caption(
    "InsightFlow Analytics | Executive Intelligence"
)
