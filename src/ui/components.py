"""Reusable presentation components for SAStatFlow."""

import streamlit as st


def render_page_header(
    title: str,
    description: str | None = None,
    eyebrow: str | None = None,
) -> None:
    """Render a consistent page heading."""

    if eyebrow:
        st.caption(eyebrow.upper())

    st.title(title)

    if description:
        st.caption(description)


def render_section_heading(
    title: str,
    description: str | None = None,
) -> None:
    """Render a consistent section heading."""

    st.subheader(title)

    if description:
        st.caption(description)


def render_metric_row(metrics: list[dict]) -> None:
    """Render a reusable row of metric indicators."""

    if not metrics:
        return

    columns = st.columns(len(metrics))

    for column, metric in zip(columns, metrics):
        column.metric(
            label=metric["label"],
            value=metric["value"],
            delta=metric.get("delta"),
            help=metric.get("help"),
        )


def render_module_card(
    name: str,
    description: str,
    status: str = "Available",
) -> None:
    """Render a consistent platform module card."""

    with st.container(border=True):

        st.markdown(f"**{name}**")

        st.caption(description)

        st.caption(f"Status: {status}")
