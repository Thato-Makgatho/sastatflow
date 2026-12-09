"""General-purpose structural data quality engine for SAStatFlow."""

from datetime import datetime

import numpy as np
import pandas as pd


def build_missing_value_mask(
    dataframe: pd.DataFrame,
) -> pd.DataFrame:
    """Identify null, empty and whitespace-only values without mutation."""

    missing_mask = dataframe.isna().copy()

    for column in dataframe.columns:
        series = dataframe[column]

        if (
            pd.api.types.is_object_dtype(series.dtype)
            or pd.api.types.is_string_dtype(series.dtype)
        ):
            blank_mask = series.map(
                lambda value: (
                    isinstance(value, str)
                    and value.strip() == ""
                )
            )

            missing_mask[column] = (
                missing_mask[column] | blank_mask
            )

    return missing_mask


def build_column_profile(
    dataframe: pd.DataFrame,
    missing_mask: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Create a descriptive profile of every dataset variable."""

    if missing_mask is None:
        missing_mask = build_missing_value_mask(dataframe)

    rows = []
    total_rows = len(dataframe)

    for column in dataframe.columns:

        valid_values = dataframe.loc[
            ~missing_mask[column], column
        ]

        missing_count = int(missing_mask[column].sum())

        examples = (
            valid_values.astype(str)
            .drop_duplicates()
            .head(3)
            .tolist()
        )

        numeric_min = None
        numeric_max = None

        if pd.api.types.is_numeric_dtype(dataframe[column]):
            finite_values = pd.to_numeric(
                valid_values,
                errors="coerce",
            )

            finite_values = finite_values[
                np.isfinite(finite_values)
            ]

            if not finite_values.empty:
                numeric_min = finite_values.min()
                numeric_max = finite_values.max()

        rows.append({
            "Variable": str(column),
            "Data Type": str(dataframe[column].dtype),
            "Non-missing Values": int(len(valid_values)),
            "Missing Values": missing_count,
            "Missing Percentage": round(
                missing_count / total_rows * 100, 2
            ) if total_rows else 0.0,
            "Unique Values": int(valid_values.nunique(dropna=True)),
            "Minimum": numeric_min,
            "Maximum": numeric_max,
            "Example Values": " | ".join(examples),
        })

    return pd.DataFrame(rows)


def build_numeric_outlier_report(
    dataframe: pd.DataFrame,
    minimum_observations: int = 8,
) -> pd.DataFrame:
    """
    Identify potential numeric outliers using 1.5 x IQR fences.

    These are diagnostic flags, not automatic data errors.
    No values are removed or modified.
    """

    records = []

    numeric_data = dataframe.select_dtypes(
        include=["number"]
    )

    for column in numeric_data.columns:

        values = pd.to_numeric(
            numeric_data[column],
            errors="coerce",
        )

        values = values[
            np.isfinite(values)
        ]

        observation_count = len(values)

        if observation_count < minimum_observations:

            records.append({
                "Variable": str(column),
                "Observations": observation_count,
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

        lower_fence = q1 - (1.5 * iqr)
        upper_fence = q3 + (1.5 * iqr)

        outlier_mask = (
            (values < lower_fence)
            | (values > upper_fence)
        )

        outlier_count = int(outlier_mask.sum())

        records.append({
            "Variable": str(column),
            "Observations": observation_count,
            "Q1": q1,
            "Q3": q3,
            "IQR": iqr,
            "Lower Fence": lower_fence,
            "Upper Fence": upper_fence,
            "Potential Outliers": outlier_count,
            "Outlier Percentage": round(
                outlier_count / observation_count * 100,
                2,
            ),
            "Diagnostic Status": (
                "REVIEW" if outlier_count else "CLEAR"
            ),
        })

    return pd.DataFrame(
        records,
        columns=[
            "Variable",
            "Observations",
            "Q1",
            "Q3",
            "IQR",
            "Lower Fence",
            "Upper Fence",
            "Potential Outliers",
            "Outlier Percentage",
            "Diagnostic Status",
        ],
    )


def build_quality_report(
    dataframe: pd.DataFrame,
    column_adjustments: list[str] | None = None,
) -> dict:
    """
    Run general-purpose structural and diagnostic checks.

    Missingness and potential outliers are not automatically
    classified as statistical errors.
    """

    column_adjustments = column_adjustments or []

    row_count, column_count = dataframe.shape

    missing_mask = build_missing_value_mask(dataframe)

    total_cells = row_count * column_count
    missing_cells = int(missing_mask.to_numpy().sum())

    missing_percentage = (
        missing_cells / total_cells * 100
        if total_cells else 0.0
    )

    # pandas duplicated() counts repeated rows beyond the first
    # occurrence. The preview includes every member of each
    # duplicate group.
    duplicate_rows = int(dataframe.duplicated().sum())

    empty_rows = int(missing_mask.all(axis=1).sum())
    empty_columns = int(missing_mask.all(axis=0).sum())

    numeric_data = dataframe.select_dtypes(
        include=["number"]
    )

    infinite_values = 0

    if not numeric_data.empty:

        numeric_array = numeric_data.to_numpy(
            dtype=np.float64,
            na_value=np.nan,
        )

        infinite_values = int(
            np.isinf(numeric_array).sum()
        )

    constant_columns = []

    for column in dataframe.columns:

        valid_values = dataframe.loc[
            ~missing_mask[column], column
        ]

        if (
            len(valid_values) > 0
            and valid_values.nunique(dropna=True) == 1
        ):
            constant_columns.append(str(column))

    profile = build_column_profile(
        dataframe,
        missing_mask,
    )

    missing_by_column = profile[
        [
            "Variable",
            "Data Type",
            "Non-missing Values",
            "Missing Values",
            "Missing Percentage",
            "Unique Values",
        ]
    ].sort_values(
        ["Missing Values", "Variable"],
        ascending=[False, True],
    ).reset_index(drop=True)

    duplicate_preview = dataframe.loc[
        dataframe.duplicated(keep=False)
    ].head(100).copy()

    # Statistical outlier diagnostics are handled by
    # dataset-specific diagnostic modules, not pooled here.
    outlier_report = pd.DataFrame()
    outlier_cells = 0

    checks = [
        {
            "Check": "Dataset dimensions",
            "Count": row_count,
            "Status": (
                "ERROR"
                if row_count == 0 or column_count == 0
                else "PASS"
            ),
            "Interpretation": (
                f"{row_count:,} records and "
                f"{column_count:,} variables."
            ),
        },
        {
            "Check": "Missing values",
            "Count": missing_cells,
            "Status": "WARNING" if missing_cells else "PASS",
            "Interpretation": (
                f"{missing_cells:,} missing cells "
                f"({missing_percentage:.2f}% of all cells). "
                "Review their meaning before analysis."
                if missing_cells
                else "No missing or blank cells detected."
            ),
        },
        {
            "Check": "Duplicate records",
            "Count": duplicate_rows,
            "Status": "WARNING" if duplicate_rows else "PASS",
            "Interpretation": (
                f"{duplicate_rows:,} rows repeat an earlier complete "
                "record. The preview includes all members of "
                "identified duplicate groups."
                if duplicate_rows
                else "No exact duplicate rows detected."
            ),
        },
        {
            "Check": "Completely empty rows",
            "Count": empty_rows,
            "Status": "WARNING" if empty_rows else "PASS",
            "Interpretation": (
                f"{empty_rows:,} rows contain no observed values."
                if empty_rows
                else "No completely empty rows detected."
            ),
        },
        {
            "Check": "Completely empty variables",
            "Count": empty_columns,
            "Status": "WARNING" if empty_columns else "PASS",
            "Interpretation": (
                f"{empty_columns:,} variables contain no observed values."
                if empty_columns
                else "No completely empty variables detected."
            ),
        },
        {
            "Check": "Infinite numeric values",
            "Count": infinite_values,
            "Status": "WARNING" if infinite_values else "PASS",
            "Interpretation": (
                f"{infinite_values:,} infinite numeric values detected."
                if infinite_values
                else "No infinite numeric values detected."
            ),
        },
        {
            "Check": "Constant variables",
            "Count": len(constant_columns),
            "Status": "INFO" if constant_columns else "PASS",
            "Interpretation": (
                "Variables with one distinct observed value: "
                + ", ".join(constant_columns)
                if constant_columns
                else "No constant variables detected."
            ),
        },
        {
            "Check": "Adjusted column headings",
            "Count": len(column_adjustments),
            "Status": "INFO" if column_adjustments else "PASS",
            "Interpretation": (
                "Some headings were normalised for safe processing."
                if column_adjustments
                else "No heading adjustments were necessary."
            ),
        },
    ]

    checks_dataframe = pd.DataFrame(checks)

    status = checks_dataframe["Status"]

    error_count = int((status == "ERROR").sum())
    warning_count = int((status == "WARNING").sum())
    info_count = int((status == "INFO").sum())
    pass_count = int((status == "PASS").sum())

    return {
        "report_time": datetime.now().astimezone().strftime(
            "%Y-%m-%d %H:%M:%S %Z"
        ),
        "row_count": row_count,
        "column_count": column_count,
        "total_cells": total_cells,
        "missing_cells": missing_cells,
        "missing_percentage": round(missing_percentage, 2),
        "duplicate_rows": duplicate_rows,
        "empty_rows": empty_rows,
        "empty_columns": empty_columns,
        "infinite_values": infinite_values,
        "outlier_cells": outlier_cells,
        "constant_columns": constant_columns,
        "checks": checks_dataframe,
        "missing_by_column": missing_by_column,
        "column_profile": profile,
        "duplicate_preview": duplicate_preview,
        "outlier_report": outlier_report,
        "error_count": error_count,
        "actual_warning_count": warning_count,
        "warning_count": error_count + warning_count,
        "info_count": info_count,
        "pass_count": pass_count,
        "attention_count": error_count + warning_count,
    }
