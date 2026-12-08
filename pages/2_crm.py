
import streamlit as st
import pandas as pd
import plotly.express as px

from utils.delta_reader import read_delta

from utils.styles import (
    apply_styles,
    render_sidebar,
    page_header,
    style_chart,
    format_number,
    COLORS
)


# ==========================================
# PAGE CONFIGURATION
# ==========================================

st.set_page_config(
    page_title="CRM Analytics",
    page_icon="👥",
    layout="wide"
)

apply_styles()

render_sidebar()

page_header(
    "CRM Analytics",
    "Lead generation, customer acquisition "
    "and lead ownership performance"
)


# ==========================================
# LOAD GOLD TABLES
# ==========================================

try:

    with st.spinner("Loading CRM analytics..."):

        daily = read_delta(
            "gold_crm_daily_leads"
        )

        status = read_delta(
            "gold_crm_status_summary"
        )

        owners = read_delta(
            "gold_crm_owner_summary"
        )

        funnels = read_delta(
            "gold_crm_funnel_summary"
        )

except Exception:

    st.error("Unable to load CRM data from S3.")

    st.stop()


# ==========================================
# PREPARE DATA
# ==========================================

for df in [daily, status, owners, funnels]:

    df["date"] = pd.to_datetime(
        df["date"],
        errors="coerce"
    ).dt.date

daily = daily.dropna(subset=["date"])

if daily.empty:

    st.info("No CRM lead data available.")

    st.stop()


# ==========================================
# DATE RANGE FILTER
# ==========================================

min_date = daily["date"].min()

max_date = daily["date"].max()

left, right = st.columns([1, 2])

with left:

    selected_dates = st.date_input(
        "Select Date Range",
        value=(min_date, max_date),
        min_value=min_date,
        max_value=max_date
    )

if len(selected_dates) != 2:

    st.info("Please select a complete date range.")

    st.stop()

start_date, end_date = selected_dates


def filter_dates(df):

    return df[
        (df["date"] >= start_date)
        &
        (df["date"] <= end_date)
    ].copy()


daily = filter_dates(daily)

status = filter_dates(status)

owners = filter_dates(owners)

funnels = filter_dates(funnels)


# ==========================================
# KPI CALCULATIONS
# ==========================================

total_leads = daily["total_leads"].sum()

potential_leads = status.loc[
    status["status_label"]
    .fillna("")
    .str.strip()
    .str.lower()
    .eq("potential"),
    "total_leads"
].sum()

interested_leads = status.loc[
    status["status_label"]
    .fillna("")
    .str.strip()
    .str.lower()
    .eq("interested"),
    "total_leads"
].sum()

selected_days = (
    end_date - start_date
).days + 1

average_daily_leads = (
    total_leads / selected_days
    if selected_days > 0
    else 0
)

active_owners = owners.loc[
    owners["lead_owner"]
    .fillna("Unknown")
    .str.strip()
    .str.lower()
    .ne("unknown"),
    "lead_owner"
].nunique()

total_funnels = funnels.loc[
    funnels["funnel"]
    .fillna("Unknown")
    .str.strip()
    .str.lower()
    .ne("unknown"),
    "funnel"
].nunique()


# ==========================================
# KPI CARDS
# ==========================================

st.subheader("Lead Performance Overview")

col1, col2, col3 = st.columns(3)

col1.metric(
    "Total Leads",
    format_number(total_leads)
)

col2.metric(
    "Potential Leads",
    format_number(potential_leads)
)

col3.metric(
    "Interested Leads",
    format_number(interested_leads)
)

col4, col5, col6 = st.columns(3)

col4.metric(
    "Average Daily Leads",
    f"{average_daily_leads:,.1f}"
)

col5.metric(
    "Lead Owners",
    format_number(active_owners)
)

col6.metric(
    "Acquisition Funnels",
    format_number(total_funnels)
)

st.caption(
    "Lead status and ownership reflect the "
    "values captured by the CRM pipeline."
)


# ==========================================
# DAILY LEAD GENERATION
# ==========================================

st.subheader("Lead Generation Analytics")

left, right = st.columns([2, 1])

with left:

    with st.container(border=True):

        st.subheader("Daily Lead Generation")

        daily_trend = (
            daily.groupby(
                "date",
                as_index=False
            )["total_leads"]
            .sum()
            .sort_values("date")
        )

        if not daily_trend.empty:

            fig = px.area(
                daily_trend,
                x="date",
                y="total_leads",
                markers=True,
                labels={
                    "date": "Date",
                    "total_leads": "Leads"
                },
                color_discrete_sequence=[
                    COLORS[0]
                ]
            )

            fig.update_traces(
                line=dict(width=3),
                fillcolor="rgba(37,99,235,0.12)",
                marker=dict(size=7)
            )

            fig.update_xaxes(
                tickformat="%b %d"
            )

            st.plotly_chart(
                style_chart(fig),
                width="stretch"
            )

        else:

            st.info("No leads in selected period.")


# ==========================================
# LEAD STATUS DISTRIBUTION
# ==========================================

with right:

    with st.container(border=True):

        st.subheader("Lead Status Distribution")

        status_summary = (
            status.groupby(
                "status_label",
                as_index=False
            )["total_leads"]
            .sum()
            .sort_values(
                "total_leads",
                ascending=False
            )
        )

        if not status_summary.empty:

            fig = px.pie(
                status_summary,
                names="status_label",
                values="total_leads",
                hole=0.65,
                color_discrete_sequence=COLORS
            )

            fig.update_traces(
                textposition="inside",
                textinfo="percent"
            )

            fig.update_layout(
                legend=dict(
                    orientation="h",
                    y=-0.15
                )
            )

            st.plotly_chart(
                style_chart(fig),
                width="stretch"
            )

        else:

            st.info("No lead status data available.")


# ==========================================
# LEAD OWNER PERFORMANCE
# ==========================================

st.subheader("Ownership and Acquisition")

left, right = st.columns(2)

with left:

    with st.container(border=True):

        st.subheader("Top 10 Lead Owners")

        owner_summary = (
            owners.groupby(
                "lead_owner",
                as_index=False
            )["total_leads"]
            .sum()
            .nlargest(10, "total_leads")
            .sort_values("total_leads")
        )

        if not owner_summary.empty:

            fig = px.bar(
                owner_summary,
                x="total_leads",
                y="lead_owner",
                orientation="h",
                text="total_leads",
                labels={
                    "total_leads": "Assigned Leads",
                    "lead_owner": "Lead Owner"
                },
                color_discrete_sequence=[
                    COLORS[0]
                ]
            )

            fig.update_traces(
                textposition="auto"
            )

            st.plotly_chart(
                style_chart(fig, height=400),
                width="stretch"
            )

        else:

            st.info("No owner data available.")


# ==========================================
# TOP ACQUISITION FUNNELS
# ==========================================

with right:

    with st.container(border=True):

        st.subheader("Top 10 Acquisition Funnels")

        funnel_summary = (
            funnels.groupby(
                "funnel",
                as_index=False
            )["total_leads"]
            .sum()
            .nlargest(10, "total_leads")
            .sort_values("total_leads")
        )

        if not funnel_summary.empty:

            fig = px.bar(
                funnel_summary,
                x="total_leads",
                y="funnel",
                orientation="h",
                text="total_leads",
                labels={
                    "total_leads": "Leads",
                    "funnel": "Acquisition Funnel"
                },
                color_discrete_sequence=[
                    COLORS[2]
                ]
            )

            fig.update_traces(
                textposition="auto"
            )

            fig.update_yaxes(
                automargin=True
            )

            st.plotly_chart(
                style_chart(fig, height=400),
                width="stretch"
            )

        else:

            st.info("No funnel data available.")


# ==========================================
# LEADS BY CHANNEL
# ==========================================

with st.container(border=True):

    st.subheader("Lead Acquisition by Channel")

    channel_summary = (
        funnels.groupby(
            "channel",
            as_index=False
        )["total_leads"]
        .sum()
        .sort_values(
            "total_leads",
            ascending=False
        )
    )

    if not channel_summary.empty:

        fig = px.bar(
            channel_summary,
            x="channel",
            y="total_leads",
            color="channel",
            text="total_leads",
            color_discrete_sequence=COLORS,
            labels={
                "channel": "Acquisition Channel",
                "total_leads": "Leads"
            }
        )

        fig.update_layout(
            showlegend=False
        )

        fig.update_traces(
            textposition="auto"
        )

        st.plotly_chart(
            style_chart(fig),
            width="stretch"
        )

        st.caption(
            "Unknown and paid_unknown represent "
            "leads without confirmed channel attribution."
        )

    else:

        st.info("No channel data available.")


# ==========================================
# DETAILED REPORTS
# ==========================================

st.subheader("Detailed CRM Reports")

tab1, tab2, tab3, tab4 = st.tabs([
    "Daily Leads",
    "Lead Status",
    "Lead Owners",
    "Acquisition Funnels"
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
        status_summary,
        hide_index=True,
        width="stretch"
    )

with tab3:

    st.dataframe(
        owners.groupby(
            "lead_owner",
            as_index=False
        )["total_leads"]
        .sum()
        .sort_values(
            "total_leads",
            ascending=False
        ),
        hide_index=True,
        width="stretch"
    )

with tab4:

    st.dataframe(
        funnels.groupby(
            ["funnel", "channel"],
            as_index=False
        )["total_leads"]
        .sum()
        .sort_values(
            "total_leads",
            ascending=False
        ),
        hide_index=True,
        width="stretch"
    )


# ==========================================
# DOWNLOAD REPORT
# ==========================================

csv_data = daily.sort_values(
    "date"
).to_csv(index=False).encode("utf-8")

st.download_button(
    label="Download Daily Lead Report",
    data=csv_data,
    file_name="crm_daily_leads.csv",
    mime="text/csv"
)

st.divider()

st.caption(
    "InsightFlow Analytics | CRM Intelligence"
)
