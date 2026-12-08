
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
    page_title="Marketing Funnel",
    page_icon="🎯",
    layout="wide"
)

apply_styles()
render_sidebar()

page_header(
    "Marketing Funnel",
    "Marketing investment, audience activity "
    "and customer acquisition"
)


# ==========================================
# LOAD DATA
# ==========================================

try:

    daily = read_delta(
        "gold_daily_marketing_performance"
    )

except Exception:

    st.error(
        "Please run the consolidated Gold "
        "transformation job first."
    )

    st.stop()

daily["date"] = pd.to_datetime(
    daily["date"],
    errors="coerce"
)

daily = daily.dropna(subset=["date"])

if daily.empty:

    st.info("No marketing performance data available.")
    st.stop()

for column in [
    "total_spend",
    "total_leads",
    "total_bookings",
    "video_plays",
    "video_loads",
    "cost_per_lead",
    "cost_per_booking"
]:

    daily[column] = pd.to_numeric(
        daily[column],
        errors="coerce"
    )


# ==========================================
# FILTERS
# ==========================================

min_date = daily["date"].min().date()
max_date = daily["date"].max().date()

left, right = st.columns(2)

with left:

    selected_dates = st.date_input(
        "Select Date Range",
        value=(min_date, max_date),
        min_value=min_date,
        max_value=max_date
    )

with right:

    available_channels = sorted(
        daily["channel"].dropna().unique().tolist()
    )

    selected_channels = st.multiselect(
        "Select Channels",
        options=available_channels,
        default=available_channels
    )

if len(selected_dates) != 2:

    st.info("Please select a complete date range.")
    st.stop()

start_date, end_date = selected_dates

data = daily[
    (daily["date"].dt.date >= start_date)
    &
    (daily["date"].dt.date <= end_date)
    &
    daily["channel"].isin(selected_channels)
].copy()

if data.empty:

    st.info("No data for the selected filters.")
    st.stop()


# ==========================================
# HELPER FUNCTIONS
# ==========================================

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


def matched_cost(df, metric, availability_flag):

    matched = df[
        df["spend_data_available"].eq(True)
        &
        df[availability_flag].eq(True)
        &
        df["total_spend"].notna()
        &
        df[metric].notna()
    ]

    denominator = matched[metric].sum(min_count=1)

    if pd.notna(denominator) and denominator > 0:

        return (
            matched["total_spend"].sum()
            / denominator
        )

    return float("nan")


# ==========================================
# KPI CALCULATIONS
# ==========================================

total_spend = data["total_spend"].sum(min_count=1)

total_plays = data["video_plays"].sum(min_count=1)

total_leads = data["total_leads"].sum(min_count=1)

total_bookings = data["total_bookings"].sum(min_count=1)

cpl = matched_cost(
    data,
    "total_leads",
    "crm_data_available"
)

cpb = matched_cost(
    data,
    "total_bookings",
    "booking_data_available"
)


# ==========================================
# KPI CARDS
# ==========================================

st.subheader("Marketing Performance")

a, b, c = st.columns(3)

a.metric(
    "Marketing Spend",
    currency(total_spend)
)

b.metric(
    "Captured Daily Video Plays",
    number(total_plays)
)

c.metric(
    "CRM Leads",
    number(total_leads)
)

a, b, c = st.columns(3)

a.metric(
    "Captured Bookings",
    number(total_bookings)
)

b.metric(
    "Cost per Lead",
    currency(cpl)
)

c.metric(
    "Cost per Booking",
    currency(cpb)
)

st.caption(
    "Cost metrics use matching date and channel "
    "records only. They are aggregate efficiency "
    "estimates, not verified customer attribution."
)


# ==========================================
# MARKETING JOURNEY
# ==========================================

st.subheader("Marketing Journey")

a, b, c, d = st.columns(4)

with a:

    st.metric(
        "01 | Investment",
        currency(total_spend)
    )

with b:

    st.metric(
        "02 | Video Activity",
        number(total_plays)
    )

with c:

    st.metric(
        "03 | Lead Generation",
        number(total_leads)
    )

with d:

    st.metric(
        "04 | Bookings",
        number(total_bookings)
    )

st.info(
    "These are aggregate marketing stages, "
    "not a verified customer-level conversion funnel. "
    "Individual users have not been matched "
    "across Wistia, CRM and Calendly."
)


# ==========================================
# CHANNEL PERFORMANCE
# ==========================================

channel_summary = (
    data.groupby("channel", as_index=False)[
        [
            "total_spend",
            "video_plays",
            "total_leads",
            "total_bookings"
        ]
    ]
    .sum(min_count=1)
)

channel_summary["cost_per_lead"] = (
    channel_summary["channel"].map(
        lambda channel: matched_cost(
            data[data["channel"] == channel],
            "total_leads",
            "crm_data_available"
        )
    )
)

channel_summary["cost_per_booking"] = (
    channel_summary["channel"].map(
        lambda channel: matched_cost(
            data[data["channel"] == channel],
            "total_bookings",
            "booking_data_available"
        )
    )
)

st.subheader("Channel Performance Comparison")

left, right = st.columns(2)

with left:

    with st.container(border=True):

        st.subheader("Spend by Channel")

        fig = px.bar(
            channel_summary,
            x="channel",
            y="total_spend",
            color="channel",
            color_discrete_sequence=COLORS
        )

        fig.update_layout(showlegend=False)
        fig.update_yaxes(tickprefix="$")

        show_chart(fig)

with right:

    with st.container(border=True):

        st.subheader("Video Plays by Channel")

        fig = px.bar(
            channel_summary,
            x="channel",
            y="video_plays",
            color="channel",
            color_discrete_sequence=COLORS
        )

        fig.update_layout(showlegend=False)

        show_chart(fig)

left, right = st.columns(2)

with left:

    with st.container(border=True):

        st.subheader("Leads by Channel")

        fig = px.bar(
            channel_summary,
            x="channel",
            y="total_leads",
            color="channel",
            color_discrete_sequence=COLORS
        )

        fig.update_layout(showlegend=False)

        show_chart(fig)

with right:

    with st.container(border=True):

        st.subheader("Bookings by Channel")

        fig = px.bar(
            channel_summary,
            x="channel",
            y="total_bookings",
            color="channel",
            color_discrete_sequence=COLORS
        )

        fig.update_layout(showlegend=False)

        show_chart(fig)


# ==========================================
# MARKETING EFFICIENCY
# ==========================================

st.subheader("Marketing Efficiency")

left, right = st.columns(2)

with left:

    with st.container(border=True):

        st.subheader("Cost per Lead")

        valid = channel_summary.dropna(
            subset=["cost_per_lead"]
        )

        if not valid.empty:

            fig = px.bar(
                valid,
                x="channel",
                y="cost_per_lead",
                color="channel",
                color_discrete_sequence=COLORS
            )

            fig.update_layout(showlegend=False)
            fig.update_yaxes(tickprefix="$")

            show_chart(fig)

        else:

            st.info(
                "No matching spend and lead data."
            )

with right:

    with st.container(border=True):

        st.subheader("Cost per Booking")

        valid = channel_summary.dropna(
            subset=["cost_per_booking"]
        )

        if not valid.empty:

            fig = px.bar(
                valid,
                x="channel",
                y="cost_per_booking",
                color="channel",
                color_discrete_sequence=COLORS
            )

            fig.update_layout(showlegend=False)
            fig.update_yaxes(tickprefix="$")

            show_chart(fig)

        else:

            st.info(
                "No matching spend and booking data."
            )


# ==========================================
# DETAILED REPORT
# ==========================================

st.subheader("Marketing Performance Report")

st.dataframe(
    channel_summary,
    hide_index=True,
    width="stretch",
    column_config={
        "total_spend": st.column_config.NumberColumn(
            "Marketing Spend",
            format="$%.2f"
        ),
        "cost_per_lead": st.column_config.NumberColumn(
            "Cost per Lead",
            format="$%.2f"
        ),
        "cost_per_booking": st.column_config.NumberColumn(
            "Cost per Booking",
            format="$%.2f"
        )
    }
)

with st.expander("View Daily Marketing Performance"):

    st.dataframe(
        data.sort_values(
            "date",
            ascending=False
        ),
        hide_index=True,
        width="stretch"
    )

st.download_button(
    "Download Marketing Report",
    data=channel_summary.to_csv(
        index=False
    ).encode("utf-8"),
    file_name="marketing_performance.csv",
    mime="text/csv",
    width="stretch"
)

st.divider()

st.caption(
    "InsightFlow Analytics | Marketing Intelligence"
)
