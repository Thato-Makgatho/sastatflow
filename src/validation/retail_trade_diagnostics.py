"""Statistical screening diagnostics for Stats SA retail trade data."""

import numpy as np
import pandas as pd


RETAIL_METRICS = [
    "value",
    "mom_growth_pct",
    "yoy_growth_pct",
]


def build_retail_trade_iqr_report(
    dataframe: pd.DataFrame,
    minimum_observations: int = 8,
) -> pd.DataFrame:
    """
    Calculate 1.5 x IQR screening thresholds separately
    for each retail-trade series and statistical variable.

    Technical metadata is deliberately excluded.

    An outlier flag is a diagnostic observation, not proof
    of an incorrect value. No observations are modified.
    """

    required = {"series_code", *RETAIL_METRICS}
    missing = required.difference(dataframe.columns)

    if missing:
        raise ValueError(
            "Missing required columns: "
            + ", ".join(sorted(missing))
        )

    if minimum_observations < 1:
        raise ValueError("minimum_observations must be positive.")

    records = []

    for series_code, group in dataframe.groupby(
        "series_code",
        sort=True,
        dropna=False,
    ):

        for metric in RETAIL_METRICS:

            numeric = pd.to_numeric(
                group[metric],
                errors="coerce",
            )

            numeric_array = numeric.to_numpy(
                dtype=np.float64,
                na_value=np.nan,
            )

            valid_mask = np.isfinite(numeric_array)
            values = numeric.iloc[
                np.flatnonzero(valid_mask)
            ]

            count = len(values)

            industry = ""

            if "industry_category" in group.columns:
                categories = (
                    group["industry_category"]
                    .dropna()
                    .astype(str)
                    .unique()
                    .tolist()
                )
                industry = " | ".join(sorted(categories))

            if count < minimum_observations:

                records.append({
                    "Series Code": str(series_code),
                    "Industry": industry,
                    "Variable": metric,
                    "Observations": count,
                    "Q1": np.nan,
                    "Q3": np.nan,
                    "IQR": np.nan,
                    "Lower Fence": np.nan,
                    "Upper Fence": np.nan,
                    "Potential Outliers": 0,
                    "Outlier Percentage": 0.0,
                    "Diagnostic Status": "INSUFFICIENT DATA",
                })

                continue

            q1 = float(values.quantile(0.25))
            q3 = float(values.quantile(0.75))
            iqr = q3 - q1

            lower_fence = q1 - 1.5 * iqr
            upper_fence = q3 + 1.5 * iqr

            outlier_mask = (
                (values < lower_fence)
                | (values > upper_fence)
            )

            outlier_count = int(outlier_mask.sum())

            records.append({
                "Series Code": str(series_code),
                "Industry": industry,
                "Variable": metric,
                "Observations": count,
                "Q1": q1,
                "Q3": q3,
                "IQR": iqr,
                "Lower Fence": lower_fence,
                "Upper Fence": upper_fence,
                "Potential Outliers": outlier_count,
                "Outlier Percentage": round(
                    outlier_count / count * 100,
                    2,
                ),
                "Diagnostic Status": (
                    "REVIEW" if outlier_count else "CLEAR"
                ),
            })

    return pd.DataFrame(records)
