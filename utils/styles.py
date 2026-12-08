
import streamlit as st

COLORS = [
    "#2563EB",
    "#0EA5E9",
    "#14B8A6",
    "#8B5CF6",
    "#F59E0B",
    "#94A3B8"
]


def apply_styles():

    st.markdown("""
    <style>

    .block-container {
        padding-top: 2rem;
        padding-bottom: 2rem;
        max-width: 1600px;
    }

    [data-testid="stSidebar"] {
        background-color: #14243B;
    }

    [data-testid="stSidebar"] * {
        color: #E2E8F0;
    }

    [data-testid="stSidebar"] input {
        color: #14243B !important;
    }

    [data-testid="stSidebar"] a {
        padding: 10px 12px;
        border-radius: 8px;
    }

    [data-testid="stSidebar"] a:hover {
        background-color: #29476E;
    }

    [data-testid="stSidebar"] button {
        background-color: #29476E;
        border: 1px solid #475569;
        border-radius: 8px;
    }

    [data-testid="stSidebar"] button:hover {
        background-color: #2563EB;
    }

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
        font-size: 32px;
        margin: 0;
    }

    .hero p {
        color: #DBEAFE;
        font-size: 16px;
        margin-top: 8px;
        margin-bottom: 0;
    }

    .sidebar-brand {
        font-size: 28px;
        font-weight: 700;
        padding: 8px 0 12px 0;
    }

    </style>
    """, unsafe_allow_html=True)


def render_sidebar():

    with st.sidebar:

        st.markdown(
            '<div class="sidebar-brand">'
            'InsightFlow</div>',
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


def page_header(title, description):

    st.markdown(
        f"""
        <div class="hero">
            <h1>{title}</h1>
            <p>{description}</p>
        </div>
        """,
        unsafe_allow_html=True
    )


def style_chart(fig, height=350):

    fig.update_layout(
        height=height,
        margin=dict(l=15, r=15, t=20, b=15),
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


def format_number(value):

    return f"{value:,.0f}"


def format_currency(value):

    return f"${value:,.2f}"
