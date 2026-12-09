"""Dataset-specific validation rules for Stats SA retail trade data."""

import pandas as pd


REQUIRED_COLUMNS = {
    "series_code",
    "reference_period",
    "classification_type",
    "industry_category",
    "adjustment_status",
    "mom_growth_pct",
    "yoy_growth_pct",
}


def is_retail_trade_derived_dataset(dataframe: pd.DataFrame) -> bool:
    """Check whether the required retail-trade schema is present."""
    return REQUIRED_COLUMNS.issubset(dataframe.columns)


def build_retail_trade_expected_missing_mask(
    dataframe: pd.DataFrame,
) -> pd.DataFrame:
    """
    Identify structurally expected missing cells.

    Rules:
    1. Aggregate Total series have no individual industry.
    2. Actual-value series have no calculated MoM growth.
    3. The first observation in each series has no preceding month.
    4. The first 12 observations in each series have no YoY comparison.

    The function does not modify the source DataFrame.
    """

    if not is_retail_trade_derived_dataset(dataframe):
        missing = REQUIRED_COLUMNS.difference(dataframe.columns)
        raise ValueError(
            "Incomplete retail-trade schema. Missing columns: "
            + ", ".join(sorted(missing))
        )

    expected = pd.DataFrame(
        False,
        index=dataframe.index,
        columns=dataframe.columns,
        dtype=bool,
    )

    required_values = [
        "series_code",
        "reference_period",
        "classification_type",
        "adjustment_status",
    ]

    for column in required_values:
        values = dataframe[column].astype("string").str.strip()

        if (values.isna() | values.eq("")).any():
            raise ValueError(
                f"{column} contains missing or blank identifiers."
            )

    periods = pd.to_datetime(
        dataframe["reference_period"].astype("string").str.strip(),
        format="%Y-%m",
        errors="coerce",
    )

    if periods.isna().any():
        raise ValueError(
            "Invalid reference_period. Expected YYYY-MM format."
        )

    series_codes = (
        dataframe["series_code"].astype("string").str.strip()
    )

    classification = (
        dataframe["classification_type"].astype("string").str.strip()
    )

    adjustment = (
        dataframe["adjustment_status"].astype("string").str.strip()
    )

    # Reject duplicate series-period combinations.
    period_keys = pd.DataFrame({
        "series_code": series_codes.to_numpy(),
        "period": periods.to_numpy(),
    })

    if period_keys.duplicated().any():
        raise ValueError(
            "Duplicate series-period combinations detected."
        )

    # Rule 1: Aggregate series have no individual industry.
    industry_position = dataframe.columns.get_loc("industry_category")

    aggregate_positions = (
        classification.eq("Total").to_numpy().nonzero()[0]
    )

    expected.iloc[aggregate_positions, industry_position] = True

    # Establish chronological order using positional row identifiers.
    order = pd.DataFrame({
        "position": range(len(dataframe)),
        "series_code": series_codes.to_numpy(),
        "period": periods.to_numpy(),
    }).sort_values(
        ["series_code", "period", "position"],
        kind="stable",
    )

    # Rule 2: Actual-value series have no calculated MoM growth.
    mom_position = dataframe.columns.get_loc("mom_growth_pct")

    actual_positions = (
        adjustment.eq("Actual values").to_numpy().nonzero()[0]
    )

    expected.iloc[actual_positions, mom_position] = True

    # Rule 3: First observation of every series has no preceding month.
    first_positions = (
        order.groupby("series_code", sort=False)
        .head(1)["position"]
        .to_numpy(dtype=int)
    )

    expected.iloc[first_positions, mom_position] = True

    # Rule 4: First 12 observations have no YoY comparison.
    yoy_position = dataframe.columns.get_loc("yoy_growth_pct")

    first_year_positions = (
        order.groupby("series_code", sort=False)
        .head(12)["position"]
        .to_numpy(dtype=int)
    )

    expected.iloc[first_year_positions, yoy_position] = True

    return expected
