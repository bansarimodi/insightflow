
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
    page_title="Calendly Analytics",
    page_icon="📅",
    layout="wide"
)

apply_styles()

render_sidebar()

page_header(
    "Calendly Analytics",
    "Booking performance, marketing spend "
    "and employee workload"
)


# ==========================================
# LOAD GOLD TABLES
# ==========================================

try:

    with st.spinner("Loading Calendly analytics..."):

        daily = read_delta(
            "gold_calendly_daily_calls"
        )

        spend = read_delta(
            "gold_calendly_cost_per_booking"
        )

        trends = read_delta(
            "gold_calendly_booking_trends"
        )

        attribution = read_delta(
            "gold_calendly_channel_attribution"
        )

        volume = read_delta(
            "gold_calendly_booking_volume"
        )

        workload = read_delta(
            "gold_calendly_employee_workload"
        )

except Exception as e:

    st.error(
        "Unable to load Calendly data from S3."
    )

    st.caption(str(e))

    st.stop()


# ==========================================
# HELPER FUNCTIONS
# ==========================================

def number(value):

    if pd.isna(value):
        return "N/A"

    return f"{value:,.0f}"


def currency(value):

    if pd.isna(value):
        return "N/A"

    return f"${value:,.2f}"


def percentage(value):

    if pd.isna(value):
        return "N/A"

    return f"{value:.2%}"


def show_chart(fig, height=350):

    st.plotly_chart(
        style_chart(fig, height),
        width="stretch"
    )


# ==========================================
# PREPARE DATA
# ==========================================

for df, column in [
    (daily, "date"),
    (spend, "date"),
    (trends, "date"),
    (trends, "week_start"),
    (attribution, "booking_date"),
    (volume, "booking_date"),
    (workload, "week_start")
]:

    df[column] = pd.to_datetime(
        df[column],
        errors="coerce"
    )


for df in [
    daily,
    spend,
    trends,
    attribution,
    volume,
    workload
]:

    for column in [
        "total_bookings",
        "active_bookings",
        "canceled_bookings",
        "total_spend",
        "cost_per_booking",
        "total_meetings"
    ]:

        if column in df.columns:

            df[column] = pd.to_numeric(
                df[column],
                errors="coerce"
            )


# ==========================================
# DATA COVERAGE
# ==========================================

all_dates = pd.concat([
    daily["date"],
    spend["date"],
    trends["date"]
]).dropna()

if all_dates.empty:

    st.info("No Calendly data available.")

    st.stop()


# ==========================================
# FILTERS
# ==========================================

min_date = all_dates.min().date()

max_date = all_dates.max().date()

available_channels = sorted(
    pd.concat([
        daily["channel"],
        spend["channel"],
        attribution["channel"]
    ])
    .dropna()
    .unique()
    .tolist()
)

left, right = st.columns(2)

with left:

    selected_dates = st.date_input(
        "Select Date Range",
        value=(min_date, max_date),
        min_value=min_date,
        max_value=max_date
    )

with right:

    selected_channels = st.multiselect(
        "Select Channels",
        options=available_channels,
        default=available_channels
    )

if len(selected_dates) != 2:

    st.info("Please select a complete date range.")

    st.stop()

start_date, end_date = selected_dates


def filter_data(df, date_column):

    return df[
        (
            df[date_column].dt.date
            >= start_date
        )
        &
        (
            df[date_column].dt.date
            <= end_date
        )
        &
        (
            df["channel"].isin(
                selected_channels
            )
        )
    ].copy()


daily = filter_data(daily, "date")

spend = filter_data(spend, "date")

trends = filter_data(trends, "date")

attribution = filter_data(
    attribution,
    "booking_date"
)

volume = filter_data(
    volume,
    "booking_date"
)


# ==========================================
# KPI CALCULATIONS
# ==========================================

total_bookings = daily[
    "total_bookings"
].sum(min_count=1)

active_bookings = daily[
    "active_bookings"
].sum(min_count=1)

canceled_bookings = daily[
    "canceled_bookings"
].sum(min_count=1)

total_spend = spend[
    "total_spend"
].sum(min_count=1)

cancellation_rate = (
    canceled_bookings / total_bookings
    if pd.notna(total_bookings)
    and total_bookings > 0
    else float("nan")
)


# Only use matching date and channel records
# for cost per booking calculations.

matched = spend[
    spend["booking_data_available"].eq(True)
    &
    spend["total_spend"].notna()
    &
    spend["total_bookings"].notna()
].copy()

matched_spend = matched[
    "total_spend"
].sum(min_count=1)

matched_bookings = matched[
    "total_bookings"
].sum(min_count=1)

cost_per_booking = (
    matched_spend / matched_bookings
    if pd.notna(matched_bookings)
    and matched_bookings > 0
    else float("nan")
)


# ==========================================
# KPI CARDS
# ==========================================

st.subheader("Booking Performance Overview")

col1, col2, col3 = st.columns(3)

col1.metric(
    "Total Captured Bookings",
    number(total_bookings)
)

col2.metric(
    "Active Bookings",
    number(active_bookings)
)

col3.metric(
    "Canceled Bookings",
    number(canceled_bookings)
)

col4, col5, col6 = st.columns(3)

col4.metric(
    "Marketing Spend",
    currency(total_spend)
)

col5.metric(
    "Cost per Booking",
    currency(cost_per_booking),
    help=(
        "Calculated using matching spend "
        "and booking records only."
    )
)

col6.metric(
    "Cancellation Rate",
    percentage(cancellation_rate)
)

if pd.isna(cost_per_booking):

    st.info(
        "Cost per booking is currently unavailable "
        "because there are no matching spend and "
        "positive booking records in the selected period."
    )

st.caption(
    "Booking metrics represent captured webhook data, "
    "not complete historical Calendly activity."
)


# ==========================================
# DAILY CALLS BOOKED
# ==========================================

st.subheader("Booking Analytics")

with st.container(border=True):

    st.subheader("Daily Calls Booked by Channel")

    if not daily.empty:

        fig = px.bar(
            daily.sort_values("date"),
            x="date",
            y="total_bookings",
            color="channel",
            barmode="group",
            color_discrete_sequence=COLORS,
            labels={
                "date": "Booking Date",
                "total_bookings": "Calls Booked",
                "channel": "Channel"
            }
        )

        show_chart(fig)

    else:

        st.info(
            "No captured bookings in the selected period."
        )


# ==========================================
# BOOKINGS BY CHANNEL AND STATUS
# ==========================================

left, right = st.columns(2)

with left:

    with st.container(border=True):

        st.subheader("Bookings by Channel")

        channel_summary = (
            daily.groupby(
                "channel",
                as_index=False
            )["total_bookings"].sum()
        )

        if not channel_summary.empty:

            fig = px.pie(
                channel_summary,
                names="channel",
                values="total_bookings",
                hole=0.65,
                color_discrete_sequence=COLORS
            )

            fig.update_traces(
                textinfo="percent+value"
            )

            show_chart(fig)

        else:

            st.info("No channel booking data.")


with right:

    with st.container(border=True):

        st.subheader("Booking Status")

        status_summary = pd.DataFrame({
            "Status": [
                "Active",
                "Canceled"
            ],
            "Bookings": [
                active_bookings,
                canceled_bookings
            ]
        }).dropna()

        if status_summary["Bookings"].sum() > 0:

            fig = px.pie(
                status_summary,
                names="Status",
                values="Bookings",
                hole=0.65,
                color="Status",
                color_discrete_map={
                    "Active": "#14B8A6",
                    "Canceled": "#EF4444"
                }
            )

            show_chart(fig)

        else:

            st.info("No booking status data.")


# ==========================================
# MARKETING SPEND
# ==========================================

st.subheader("Marketing Spend and Efficiency")

valid_spend = spend.dropna(
    subset=["total_spend"]
)

with st.container(border=True):

    st.subheader("Daily Marketing Spend")

    if not valid_spend.empty:

        fig = px.line(
            valid_spend.sort_values("date"),
            x="date",
            y="total_spend",
            color="channel",
            markers=True,
            color_discrete_sequence=COLORS,
            labels={
                "date": "Date",
                "total_spend": "Spend (USD)",
                "channel": "Channel"
            }
        )

        fig.update_yaxes(
            tickprefix="$"
        )

        show_chart(fig)

    else:

        st.info("No marketing spend data.")


# ==========================================
# SPEND AND COST PER BOOKING BY CHANNEL
# ==========================================

left, right = st.columns(2)

with left:

    with st.container(border=True):

        st.subheader("Marketing Spend by Channel")

        spend_summary = (
            valid_spend.groupby(
                "channel",
                as_index=False
            )["total_spend"].sum()
        )

        if not spend_summary.empty:

            fig = px.bar(
                spend_summary,
                x="channel",
                y="total_spend",
                color="channel",
                text="total_spend",
                color_discrete_sequence=COLORS,
                labels={
                    "channel": "Channel",
                    "total_spend": "Spend (USD)"
                }
            )

            fig.update_traces(
                texttemplate="$%{text:,.2f}",
                textposition="auto"
            )

            fig.update_layout(
                showlegend=False
            )

            fig.update_yaxes(
                tickprefix="$"
            )

            show_chart(fig)

        else:

            st.info("No spend data available.")


with right:

    with st.container(border=True):

        st.subheader("Cost per Booking by Channel")

        cpb_summary = (
            matched.groupby(
                "channel",
                as_index=False
            )[
                [
                    "total_spend",
                    "total_bookings"
                ]
            ].sum()
        )

        cpb_summary = cpb_summary[
            cpb_summary["total_bookings"] > 0
        ].copy()

        cpb_summary["cost_per_booking"] = (
            cpb_summary["total_spend"]
            /
            cpb_summary["total_bookings"]
        )

        if not cpb_summary.empty:

            fig = px.bar(
                cpb_summary,
                x="channel",
                y="cost_per_booking",
                color="channel",
                text="cost_per_booking",
                color_discrete_sequence=COLORS,
                labels={
                    "channel": "Channel",
                    "cost_per_booking":
                        "Cost per Booking (USD)"
                }
            )

            fig.update_traces(
                texttemplate="$%{text:,.2f}",
                textposition="auto"
            )

            fig.update_layout(
                showlegend=False
            )

            fig.update_yaxes(
                tickprefix="$"
            )

            show_chart(fig)

        else:

            st.info(
                "No matching spend and booking "
                "data available for this calculation."
            )


# ==========================================
# BOOKING TRENDS
# ==========================================

st.subheader("Booking Trends")

trend_period = st.radio(
    "Trend Frequency",
    ["Daily", "Weekly", "Monthly"],
    horizontal=True
)

period_column = {
    "Daily": "date",
    "Weekly": "week_start",
    "Monthly": "month"
}[trend_period]

trend_summary = (
    trends.groupby(
        [period_column, "channel"],
        as_index=False
    )["total_bookings"]
    .sum()
    .sort_values(period_column)
)

with st.container(border=True):

    st.subheader(
        f"{trend_period} Booking Trend"
    )

    if not trend_summary.empty:

        fig = px.line(
            trend_summary,
            x=period_column,
            y="total_bookings",
            color="channel",
            markers=True,
            color_discrete_sequence=COLORS,
            labels={
                period_column: "Period",
                "total_bookings": "Bookings",
                "channel": "Channel"
            }
        )

        show_chart(fig)

    else:

        st.info("No booking trend data available.")


# ==========================================
# CUMULATIVE BOOKINGS
# ==========================================

with st.container(border=True):

    st.subheader("Cumulative Captured Bookings")

    cumulative = (
        daily.groupby(
            "date",
            as_index=False
        )["total_bookings"]
        .sum()
        .sort_values("date")
    )

    cumulative["cumulative_bookings"] = (
        cumulative["total_bookings"].cumsum()
    )

    if not cumulative.empty:

        fig = px.area(
            cumulative,
            x="date",
            y="cumulative_bookings",
            markers=True,
            color_discrete_sequence=[
                COLORS[0]
            ],
            labels={
                "date": "Date",
                "cumulative_bookings":
                    "Cumulative Bookings"
            }
        )

        fig.update_traces(
            fillcolor="rgba(37,99,235,0.12)"
        )

        show_chart(fig)

        st.caption(
            "Cumulative bookings within "
            "the selected date range."
        )

    else:

        st.info("No cumulative booking data.")


# ==========================================
# CAMPAIGN ATTRIBUTION
# ==========================================

st.subheader("Campaign and Source Attribution")

left, right = st.columns(2)

with left:

    with st.container(border=True):

        st.subheader("Bookings by Campaign")

        campaign_summary = (
            attribution.groupby(
                "campaign",
                as_index=False
            )["total_bookings"]
            .sum()
            .sort_values("total_bookings")
        )

        if not campaign_summary.empty:

            fig = px.bar(
                campaign_summary,
                x="total_bookings",
                y="campaign",
                orientation="h",
                text="total_bookings",
                color_discrete_sequence=[
                    COLORS[0]
                ],
                labels={
                    "campaign": "Campaign",
                    "total_bookings": "Bookings"
                }
            )

            show_chart(fig)

        else:

            st.info("No campaign data available.")


with right:

    with st.container(border=True):

        st.subheader("Bookings by UTM Source")

        source_summary = (
            attribution.groupby(
                "utm_source",
                as_index=False
            )["total_bookings"].sum()
        )

        if not source_summary.empty:

            fig = px.pie(
                source_summary,
                names="utm_source",
                values="total_bookings",
                hole=0.65,
                color_discrete_sequence=COLORS
            )

            show_chart(fig)

        else:

            st.info("No UTM source data available.")


with st.container(border=True):

    st.subheader("Bookings by UTM Medium")

    medium_summary = (
        attribution.groupby(
            "utm_medium",
            as_index=False
        )["total_bookings"].sum()
    )

    if not medium_summary.empty:

        fig = px.bar(
            medium_summary,
            x="utm_medium",
            y="total_bookings",
            color="utm_medium",
            text="total_bookings",
            color_discrete_sequence=COLORS,
            labels={
                "utm_medium": "UTM Medium",
                "total_bookings": "Bookings"
            }
        )

        fig.update_layout(
            showlegend=False
        )

        show_chart(fig)

    else:

        st.info("No UTM medium data available.")

    st.caption(
        "not_available indicates missing "
        "tracking information."
    )


# ==========================================
# BOOKING TIME ANALYTICS
# ==========================================

st.subheader("Booking Time Analytics")

day_order = [
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday"
]

left, right = st.columns(2)

with left:

    with st.container(border=True):

        st.subheader("Bookings by Day of Week")

        day_summary = (
            volume.groupby(
                "day_of_week",
                as_index=False
            )["total_bookings"].sum()
        )

        if not day_summary.empty:

            fig = px.bar(
                day_summary,
                x="day_of_week",
                y="total_bookings",
                text="total_bookings",
                category_orders={
                    "day_of_week": day_order
                },
                color_discrete_sequence=[
                    COLORS[0]
                ],
                labels={
                    "day_of_week": "Day",
                    "total_bookings": "Bookings"
                }
            )

            show_chart(fig)

        else:

            st.info("No booking day data available.")


with right:

    with st.container(border=True):

        st.subheader("Bookings by Hour")

        hour_summary = (
            volume.groupby(
                "booking_hour",
                as_index=False
            )["total_bookings"]
            .sum()
            .sort_values("booking_hour")
        )

        if not hour_summary.empty:

            fig = px.bar(
                hour_summary,
                x="booking_hour",
                y="total_bookings",
                text="total_bookings",
                color_discrete_sequence=[
                    COLORS[2]
                ],
                labels={
                    "booking_hour": "Hour (ET)",
                    "total_bookings": "Bookings"
                }
            )

            fig.update_xaxes(
                dtick=2,
                range=[-0.5, 23.5]
            )

            show_chart(fig)

        else:

            st.info("No booking hour data available.")


# ==========================================
# BOOKING HEATMAP
# ==========================================

with st.container(border=True):

    st.subheader("Booking Activity Heatmap")

    if not volume.empty:

        heatmap = volume.pivot_table(
            index="day_of_week",
            columns="booking_hour",
            values="total_bookings",
            aggfunc="sum",
            fill_value=0
        )

        heatmap = heatmap.reindex(
            index=day_order,
            columns=range(24),
            fill_value=0
        )

        fig = px.imshow(
            heatmap,
            aspect="auto",
            color_continuous_scale="Blues",
            labels={
                "x": "Booking Hour (ET)",
                "y": "Day of Week",
                "color": "Captured Bookings"
            }
        )

        fig.update_xaxes(
            dtick=2
        )

        show_chart(fig, height=400)

        st.caption(
            "Zero indicates no captured bookings "
            "in that day/hour combination, not "
            "confirmed historical inactivity."
        )

    else:

        st.info("No booking activity available.")


# ==========================================
# EMPLOYEE WORKLOAD
# ==========================================

st.subheader("Employee Workload")

st.caption(
    "Employee workload is based on scheduled "
    "meeting data. It has an independent week "
    "filter and is not affected by channel filters."
)

valid_workload = workload.dropna(
    subset=["week_start"]
).copy()

if not valid_workload.empty:

    available_weeks = sorted(
        valid_workload["week_start"]
        .dt.date
        .unique()
        .tolist(),
        reverse=True
    )

    selected_week = st.selectbox(
        "Select Meeting Week",
        options=available_weeks,
        format_func=lambda date:
            date.strftime("%b %d, %Y")
    )

    selected_workload = valid_workload[
        valid_workload["week_start"]
        .dt.date.eq(selected_week)
    ].copy()

    employee_summary = (
        selected_workload.groupby(
            ["employee_id", "employee_name"],
            as_index=False
        )["total_meetings"]
        .sum()
        .sort_values("total_meetings")
    )

    total_meetings = employee_summary[
        "total_meetings"
    ].sum()

    total_employees = employee_summary[
        "employee_id"
    ].nunique()

    average_meetings = (
        total_meetings / total_employees
        if total_employees > 0
        else float("nan")
    )

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Scheduled Meetings",
        number(total_meetings)
    )

    col2.metric(
        "Employees with Meetings",
        number(total_employees)
    )

    col3.metric(
        "Avg. Meetings per Employee",
        f"{average_meetings:.2f}"
        if pd.notna(average_meetings)
        else "N/A"
    )

    with st.container(border=True):

        st.subheader("Weekly Meetings per Employee")

        fig = px.bar(
            employee_summary,
            x="total_meetings",
            y="employee_name",
            orientation="h",
            text="total_meetings",
            color_discrete_sequence=[
                COLORS[0]
            ],
            labels={
                "employee_name": "Employee",
                "total_meetings": "Meetings"
            }
        )

        show_chart(
            fig,
            height=max(
                350,
                len(employee_summary) * 35
            )
        )

    with st.expander("View Employee Workload Report"):

        st.dataframe(
            employee_summary[
                [
                    "employee_name",
                    "total_meetings"
                ]
            ].sort_values(
                "total_meetings",
                ascending=False
            ),
            hide_index=True,
            width="stretch"
        )

else:

    st.info("No employee workload data available.")


# ==========================================
# DETAILED REPORTS
# ==========================================

st.subheader("Detailed Calendly Reports")

tab1, tab2, tab3, tab4 = st.tabs([
    "Daily Bookings",
    "Marketing Spend",
    "Campaign Attribution",
    "Booking Volume"
])

with tab1:

    st.dataframe(
        daily.sort_values(
            "date",
            ascending=False
        ),
        hide_index=True,
        width="stretch"
    )

with tab2:

    st.dataframe(
        spend.sort_values(
            "date",
            ascending=False
        ),
        hide_index=True,
        width="stretch",
        column_config={
            "total_spend":
                st.column_config.NumberColumn(
                    "Marketing Spend",
                    format="$%.2f"
                ),
            "cost_per_booking":
                st.column_config.NumberColumn(
                    "Cost per Booking",
                    format="$%.2f"
                )
        }
    )

with tab3:

    st.dataframe(
        attribution,
        hide_index=True,
        width="stretch"
    )

with tab4:

    st.dataframe(
        volume,
        hide_index=True,
        width="stretch"
    )


# ==========================================
# DOWNLOAD REPORTS
# ==========================================

left, right = st.columns(2)

with left:

    st.download_button(
        label="Download Booking Report",
        data=daily.to_csv(
            index=False
        ).encode("utf-8"),
        file_name="calendly_bookings.csv",
        mime="text/csv",
        width="stretch"
    )

with right:

    st.download_button(
        label="Download Marketing Spend Report",
        data=spend.to_csv(
            index=False
        ).encode("utf-8"),
        file_name="calendly_marketing_spend.csv",
        mime="text/csv",
        width="stretch"
    )


# ==========================================
# FOOTER
# ==========================================

st.divider()

st.caption(
    "InsightFlow Analytics | Calendly Intelligence"
)
