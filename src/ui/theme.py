"""Global visual styling for SAStatFlow."""

import streamlit as st


def apply_global_styles() -> None:
    """Apply shared layout and component styling."""

    st.markdown(
        """
        <style>
        .block-container {
            max-width: 1480px;
            padding-top: 1.6rem;
            padding-bottom: 3rem;
        }

        [data-testid="stSidebar"] {
            border-right: 1px solid #DCE3EB;
        }

        [data-testid="stMetric"] {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-radius: 12px;
            padding: 14px 16px;
        }

        [data-testid="stMetricLabel"] {
            color: #526178;
            font-weight: 600;
        }

        [data-testid="stMetricValue"] {
            color: #172B4D;
            font-weight: 700;
        }

        h1 {
            letter-spacing: -0.035em;
        }

        .stTabs [data-baseweb="tab-list"] {
            gap: 0.4rem;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
