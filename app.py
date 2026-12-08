
import streamlit as st
import pandas as pd
import plotly.express as px

from utils.delta_reader import read_delta


# ==========================================
# PAGE CONFIGURATION
# ==========================================

st.set_page_config(
    page_title="InsightFlow Analytics",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded"
)


# ==========================================
# CUSTOM DESIGN
# ==========================================

st.markdown("""
<style>

.block-container {
    padding-top: 2rem;
    padding-bottom: 2rem;
    max-width: 1600px;
}

/* Sidebar */

[data-testid="stSidebar"] {
    background-color: #14243B;
}

[data-testid="stSidebar"] * {
    color: #E2E8F0 !important;
}

[data-testid="stSidebar"] a {
    padding: 10px 12px;
    border-radius: 8px;
    font-size: 15px;
}

[data-testid="stSidebar"] a:hover {
    background-color: #29476E;
    border-radius: 8px;
}

[data-testid="stSidebar"] button {
    background-color: #29476E;
    border: 1px solid #475569;
    border-radius: 8px;
}

[data-testid="stSidebar"] button:hover {
    background-color: #2563EB;
}

/* KPI Cards */

[data-testid="stMetric"] {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 14px;
    padding: 22px;
    box-shadow: 0 3px 12px rgba(15,23,42,0.05);
}

[data-testid="stMetricValue"] {
    color: #14243B;
    font-size: 32px;
    font-weight: 700;
}

[data-testid="stMetricLabel"] {
    color: #64748B;
}

/* Header */

.hero {
    background: linear-gradient(
        120deg, #14243B, #1D4ED8
    );
    padding: 26px 30px;
    border-radius: 16px;
    margin-bottom: 20px;
    color: white;
}

.hero h1 {
    color: white;
    font-size: 34px;
    margin: 0;
}

.hero p {
    color: #DBEAFE;
    font-size: 16px;
    margin-top: 8px;
    margin-bottom: 0;
}

/* Section Titles */

.section-title {
    font-size: 22px;
    font-weight: 700;
    color: #14243B;
    margin-top: 16px;
    margin-bottom: 12px;
}

/* Chart Containers */

[data-testid="stVerticalBlockBorderWrapper"] {
    border-radius: 14px;
}

/* Sidebar Branding */

.sidebar-brand {
    font-size: 28px;
    font-weight: 700;
    padding: 8px 0 12px 0;
}

</style>
""", unsafe_allow_html=True)


# ==========================================
# SIDEBAR
# ==========================================

with st.sidebar:

    st.markdown(
        '<div class="sidebar-brand">InsightFlow</div>',
        unsafe_allow_html=True
    )

    st.divider()

    st.page_link(
        "app.py",
        label="Home",
        icon="🏠"
    )

    st.page_link(
        "pages/1_overview.py",
        label="Executive Overview",
        icon="📊"
    )

    st.page_link(
        "pages/2_crm.py",
        label="CRM Analytics",
        icon="👥"
    )

    st.page_link(
        "pages/3_wistia.py",
        label="Wistia Analytics",
        icon="🎬"
    )

    st.page_link(
        "pages/4_calendly.py",
        label="Calendly Analytics",
        icon="📅"
    )

    st.page_link(
        "pages/5_marketing_funnel.py",
        label="Marketing Funnel",
        icon="🎯"
    )

    st.divider()

    if st.button(
        "🔄 Refresh Data",
        width="stretch"
    ):
        st.cache_data.clear()
        st.rerun()


# ==========================================
# HEADER
# ==========================================

st.markdown("""
<div class="hero">
    <h1>InsightFlow Analytics</h1>
    <p>
        Marketing Intelligence & Customer
        Acquisition Platform
    </p>
</div>
""", unsafe_allow_html=True)


# ==========================================
# LOAD GOLD TABLES
# ==========================================

try:

    with st.spinner("Loading dashboard data..."):

        crm = read_delta(
            "gold_crm_daily_leads"
        )

        wistia = read_delta(
            "gold_wistia_kpi_summary"
        )

        videos = read_delta(
            "gold_wistia_video_summary"
        )

        calendly = read_delta(
            "gold_calendly_daily_calls"
        )

        spend = read_delta(
            "gold_calendly_cost_per_booking"
        )

except Exception:

    st.error(
        "Unable to load dashboard data. "
        "Please check your AWS connection "
        "and try again."
    )

    st.stop()


# ==========================================
# PREPARE DATA
# ==========================================

crm["date"] = pd.to_datetime(
    crm["date"],
    errors="coerce"
)

crm = crm.sort_values("date")

calendly["date"] = pd.to_datetime(
    calendly["date"],
    errors="coerce"
)

spend["date"] = pd.to_datetime(
    spend["date"],
    errors="coerce"
)

spend["total_spend"] = pd.to_numeric(
    spend["total_spend"],
    errors="coerce"
)


# ==========================================
# HELPER FUNCTIONS
# ==========================================

def format_number(value):

    if pd.isna(value):
        return "N/A"

    return f"{value:,.0f}"


def format_decimal(value):

    if pd.isna(value):
        return "N/A"

    return f"{value:,.2f}"


def format_currency(value):

    if pd.isna(value):
        return "N/A"

    return f"${value:,.2f}"


def format_percentage(value):

    if pd.isna(value):
        return "N/A"

    return f"{value:.2%}"


def style_chart(fig, height=330):

    fig.update_layout(
        height=height,
        margin=dict(
            l=10,
            r=10,
            t=20,
            b=10
        ),
        paper_bgcolor="white",
        plot_bgcolor="white",
        font=dict(
            family="Arial",
            color="#475569"
        ),
        legend_title_text=""
    )

    fig.update_xaxes(
        showgrid=False
    )

    fig.update_yaxes(
        gridcolor="#E2E8F0",
        rangemode="tozero"
    )

    return fig


# ==========================================
# KPI CALCULATIONS
# ==========================================

total_leads = crm["total_leads"].sum(
    min_count=1
)

total_plays = wistia["total_plays"].sum(
    min_count=1
)

hours_watched = wistia["hours_watched"].sum(
    min_count=1
)

total_bookings = calendly["total_bookings"].sum(
    min_count=1
)

total_spend = spend["total_spend"].sum(
    min_count=1
)

engagement = wistia["engagement_score"].mean()


# ==========================================
# BUSINESS PERFORMANCE OVERVIEW
# ==========================================

st.markdown(
    '<div class="section-title">'
    'Business Performance Overview'
    '</div>',
    unsafe_allow_html=True
)

col1, col2, col3 = st.columns(3)

col1.metric(
    "Total CRM Leads",
    format_number(total_leads),
    help="Total leads captured by the CRM pipeline."
)

col2.metric(
    "Lifetime Video Plays",
    format_number(total_plays)
)

col3.metric(
    "Captured Bookings",
    format_number(total_bookings)
)

col4, col5, col6 = st.columns(3)

col4.metric(
    "Lifetime Hours Watched",
    format_decimal(hours_watched)
)

col5.metric(
    "Average Video Engagement",
    format_percentage(engagement)
)

col6.metric(
    "Recorded Marketing Spend",
    format_currency(total_spend)
)

st.caption(
    "Metrics represent their respective source "
    "coverage periods and are not directly "
    "comparable as conversion rates."
)


# ==========================================
# PERFORMANCE ANALYTICS
# ==========================================

st.markdown(
    '<div class="section-title">'
    'Performance Analytics'
    '</div>',
    unsafe_allow_html=True
)

left, right = st.columns([2, 1])


# ==========================================
# CRM LEAD ACQUISITION TREND
# ==========================================

with left:

    with st.container(border=True):

        st.subheader("Lead Acquisition Trend")

        if not crm.empty:

            fig = px.area(
                crm,
                x="date",
                y="total_leads",
                markers=True,
                labels={
                    "date": "Date",
                    "total_leads": "Leads"
                },
                color_discrete_sequence=[
                    "#2563EB"
                ]
            )

            fig.update_traces(
                line=dict(
                    width=3,
                    color="#2563EB"
                ),
                fillcolor="rgba(37,99,235,0.12)",
                marker=dict(size=7)
            )

            fig.update_layout(
                showlegend=False
            )

            fig.update_xaxes(
                tickformat="%b %d"
            )

            fig = style_chart(fig)

            st.plotly_chart(
                fig,
                width="stretch"
            )

        else:

            st.info("No CRM lead data available.")


# ==========================================
# WISTIA VIDEO PLAYS BY CHANNEL
# ==========================================

with right:

    with st.container(border=True):

        st.subheader("Video Plays by Channel")

        if not videos.empty:

            video_channel = (
                videos.groupby(
                    "channel",
                    as_index=False
                )["play_count"].sum()
            )

            fig = px.pie(
                video_channel,
                names="channel",
                values="play_count",
                hole=0.65,
                color_discrete_sequence=[
                    "#2563EB",
                    "#0EA5E9",
                    "#14B8A6"
                ]
            )

            fig.update_traces(
                textposition="inside",
                textinfo="percent"
            )

            fig.update_layout(
                height=330,
                margin=dict(
                    l=10,
                    r=10,
                    t=15,
                    b=10
                ),
                paper_bgcolor="white",
                legend=dict(
                    orientation="h",
                    y=-0.1
                )
            )

            st.plotly_chart(
                fig,
                width="stretch"
            )

        else:

            st.info("No video data available.")


# ==========================================
# MARKETING SPEND AND BOOKINGS
# ==========================================

left, right = st.columns(2)


# ==========================================
# MARKETING SPEND BY CHANNEL
# ==========================================

with left:

    with st.container(border=True):

        st.subheader("Marketing Spend by Channel")

        channel_spend = (
            spend.dropna(
                subset=["total_spend"]
            )
            .groupby(
                "channel",
                as_index=False
            )["total_spend"].sum()
        )

        if not channel_spend.empty:

            fig = px.bar(
                channel_spend,
                x="channel",
                y="total_spend",
                color="channel",
                color_discrete_sequence=[
                    "#2563EB",
                    "#0EA5E9",
                    "#14B8A6",
                    "#94A3B8"
                ],
                labels={
                    "channel": "Channel",
                    "total_spend": "Spend (USD)"
                }
            )

            fig.update_layout(
                showlegend=False
            )

            fig.update_yaxes(
                tickprefix="$"
            )

            fig = style_chart(fig)

            st.plotly_chart(
                fig,
                width="stretch"
            )

        else:

            st.info("No marketing spend available.")


# ==========================================
# BOOKINGS BY CHANNEL
# ==========================================

with right:

    with st.container(border=True):

        st.subheader("Bookings by Channel")

        booking_channel = (
            calendly.groupby(
                "channel",
                as_index=False
            )["total_bookings"].sum()
        )

        if not booking_channel.empty:

            fig = px.bar(
                booking_channel,
                x="channel",
                y="total_bookings",
                color="channel",
                text="total_bookings",
                color_discrete_sequence=[
                    "#2563EB",
                    "#0EA5E9",
                    "#14B8A6",
                    "#94A3B8"
                ],
                labels={
                    "channel": "Channel",
                    "total_bookings": "Bookings"
                }
            )

            fig.update_traces(
                textposition="outside"
            )

            fig.update_layout(
                showlegend=False
            )

            fig = style_chart(fig)

            st.plotly_chart(
                fig,
                width="stretch"
            )

        else:

            st.info("No booking data available.")


# ==========================================
# DATA COVERAGE
# ==========================================

with st.expander("View Data Coverage"):

    coverage = []

    if crm["date"].notna().any():

        coverage.append({
            "Data Source": "CRM Leads",
            "Start Date": crm["date"].min().strftime(
                "%b %d, %Y"
            ),
            "End Date": crm["date"].max().strftime(
                "%b %d, %Y"
            )
        })

    if not videos.empty:

        snapshot_dates = pd.to_datetime(
            videos["snapshot_date"],
            errors="coerce"
        )

        coverage.append({
            "Data Source": "Wistia Video Statistics",
            "Start Date": "Lifetime",
            "End Date": (
                snapshot_dates.max().strftime(
                    "%b %d, %Y"
                )
                if snapshot_dates.notna().any()
                else "N/A"
            )
        })

    if calendly["date"].notna().any():

        coverage.append({
            "Data Source": "Calendly Bookings",
            "Start Date": calendly["date"].min().strftime(
                "%b %d, %Y"
            ),
            "End Date": calendly["date"].max().strftime(
                "%b %d, %Y"
            )
        })

    spend_dates = spend.loc[
        spend["total_spend"].notna(),
        "date"
    ].dropna()

    if not spend_dates.empty:

        coverage.append({
            "Data Source": "Marketing Spend",
            "Start Date": spend_dates.min().strftime(
                "%b %d, %Y"
            ),
            "End Date": spend_dates.max().strftime(
                "%b %d, %Y"
            )
        })

    st.dataframe(
        pd.DataFrame(coverage),
        hide_index=True,
        width="stretch"
    )


# ==========================================
# FOOTER
# ==========================================

st.divider()

st.caption(
    "InsightFlow Analytics | Marketing Intelligence"
)
