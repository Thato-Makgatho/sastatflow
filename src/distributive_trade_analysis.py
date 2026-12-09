from __future__ import annotations

import re

import pandas as pd


NON_ADDITIVE_TOKENS = {
    "growth", "pct", "percent", "percentage",
    "rate", "index", "ratio", "share",
    "margin", "volatility", "cagr",
    "yoy", "mom", "inflation", "return",
}

IDENTIFIER_TOKENS = {
    "id", "code", "row", "column",
    "sequence", "serial", "timestamp",
    "period", "date",
}


def _tokens(column_name: str) -> set[str]:
    """Split a column name into lowercase alphanumeric tokens."""
    return set(re.findall(r"[a-z0-9]+", str(column_name).lower()))


def classify_measure(column_name: str) -> dict:
    """
    Classify a numeric variable using its name.

    Classification is a screening aid. Metadata and the
    statistical definition must be checked before analysis.
    """
    tokens = _tokens(column_name)

    if tokens.intersection(NON_ADDITIVE_TOKENS):
        return {
            "role": "non_additive_indicator",
            "sum_allowed": False,
            "sum_requires_confirmation": False,
            "reason": (
                "The variable appears to be a rate, growth measure, "
                "percentage, index, ratio or similar indicator. "
                "These measures should not be summed."
            ),
        }

    if tokens.intersection(IDENTIFIER_TOKENS):
        return {
            "role": "identifier",
            "sum_allowed": False,
            "sum_requires_confirmation": False,
            "reason": (
                "The variable appears to be an identifier, date or "
                "technical field rather than an analytical measure."
            ),
        }

    return {
        "role": "unverified_numeric_measure",
        "sum_allowed": False,
        "sum_requires_confirmation": True,
        "reason": (
            "Additivity and unit comparability have not been established. "
            "Check the variable metadata before using a sum."
        ),
    }


def get_measure_candidates(data: pd.DataFrame) -> list[str]:
    """Return numeric variables that may be suitable for analysis."""
    candidates = []

    for column in data.columns:
        if not pd.api.types.is_numeric_dtype(data[column]):
            continue

        if pd.api.types.is_bool_dtype(data[column]):
            continue

        if classify_measure(column)["role"] == "identifier":
            continue

        candidates.append(str(column))

    return candidates


def get_group_candidates(
    data: pd.DataFrame,
    max_categories: int = 80,
) -> list[str]:
    """Return categorical grouping variables with manageable cardinality."""
    if max_categories < 2:
        raise ValueError("max_categories must be at least 2.")

    candidates = []

    for column in data.columns:
        if pd.api.types.is_numeric_dtype(data[column]):
            continue

        distinct_count = int(data[column].nunique(dropna=False))

        if 2 <= distinct_count <= max_categories:
            candidates.append(str(column))

    return candidates


def _numeric_measure(
    data: pd.DataFrame,
    measure: str,
) -> pd.Series:
    """Validate a numeric measure without modifying the source."""
    if measure not in data.columns:
        raise KeyError(f"Measure column not found: {measure}")

    if not pd.api.types.is_numeric_dtype(data[measure]):
        raise TypeError(f"Measure must be numeric: {measure}")

    if pd.api.types.is_bool_dtype(data[measure]):
        raise TypeError(f"Boolean fields cannot be used as measures: {measure}")

    return pd.to_numeric(data[measure], errors="coerce")


def _safe_float(value):
    """Convert a statistical result to float or None."""
    if pd.isna(value):
        return None
    return float(value)


def build_measure_profile(
    data: pd.DataFrame,
    measure: str,
) -> dict:
    """Build descriptive statistics for one numeric variable."""
    values = _numeric_measure(data, measure)
    valid = values.dropna()

    return {
        "Variable": measure,
        "Observations": int(len(values)),
        "Valid_Observations": int(values.notna().sum()),
        "Missing_Observations": int(values.isna().sum()),
        "Unique_Values": int(valid.nunique()),
        "Minimum": _safe_float(valid.min()),
        "First_Quartile": _safe_float(valid.quantile(0.25)),
        "Median": _safe_float(valid.median()),
        "Mean": _safe_float(valid.mean()),
        "Third_Quartile": _safe_float(valid.quantile(0.75)),
        "Maximum": _safe_float(valid.max()),
        "Standard_Deviation": _safe_float(valid.std()),
    }


def build_grouped_summary(
    data: pd.DataFrame,
    measure: str,
    group: str,
    aggregation: str = "mean",
    confirm_additive: bool = False,
) -> pd.DataFrame:
    """
    Calculate a grouped statistical summary.

    Sum is prohibited for obvious non-additive indicators and
    identifiers. Other measures require explicit confirmation
    of additivity and comparable units.
    """
    if group not in data.columns:
        raise KeyError(f"Grouping column not found: {group}")

    if group == measure:
        raise ValueError(
            "The measure cannot also be its grouping column."
        )

    allowed = {
        "sum", "mean", "median",
        "min", "max", "std", "count",
    }

    if aggregation not in allowed:
        raise ValueError(
            f"Unsupported aggregation: {aggregation}. "
            f"Choose from {sorted(allowed)}."
        )

    classification = classify_measure(measure)

    if aggregation == "sum":
        if classification["role"] in {
            "non_additive_indicator",
            "identifier",
        }:
            raise ValueError(
                f"Summation is not permitted for {measure}: "
                f"{classification['reason']}"
            )

        if not confirm_additive:
            raise ValueError(
                "Summation requires explicit confirmation that the "
                "measure is additive and its units, scope and basis "
                "are comparable."
            )

    values = _numeric_measure(data, measure)

    working = pd.DataFrame({
        "_group": data[group].astype("object").to_numpy(),
        "_measure": values.to_numpy(),
    })

    grouped = working.groupby(
        "_group",
        dropna=False,
        sort=False,
    )

    observation_count = grouped.size().rename("Observation_Count")
    valid_count = grouped["_measure"].count().rename("Valid_Count")
    missing_count = (
        observation_count - valid_count
    ).rename("Missing_Count")

    if aggregation == "sum":
        result = grouped["_measure"].sum(min_count=1)
    elif aggregation == "mean":
        result = grouped["_measure"].mean()
    elif aggregation == "median":
        result = grouped["_measure"].median()
    elif aggregation == "min":
        result = grouped["_measure"].min()
    elif aggregation == "max":
        result = grouped["_measure"].max()
    elif aggregation == "std":
        result = grouped["_measure"].std()
    else:
        result = valid_count.copy()

    result = result.rename("Result")

    summary = pd.concat(
        [
            observation_count,
            valid_count,
            missing_count,
            result,
        ],
        axis=1,
    ).reset_index()

    summary = summary.rename(columns={"_group": "Category"})

    summary["Category"] = (
        summary["Category"]
        .astype("string")
        .fillna("[Missing]")
    )

    summary = summary.sort_values(
        "Result",
        ascending=False,
        na_position="last",
        kind="mergesort",
    ).reset_index(drop=True)

    return summary
