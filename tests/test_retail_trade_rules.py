import unittest

import pandas as pd

from src.validation.retail_trade_rules import (
    is_retail_trade_derived_dataset,
    build_retail_trade_expected_missing_mask,
)


def make_test_dataset():

    rows = []

    definitions = [
        ("aggregate", "Total", "Actual values"),
        ("sector_sa", "Type of dealer", "Seasonally adjusted values"),
    ]

    for series, classification, adjustment in definitions:

        for period in pd.date_range(
            "2020-01-01",
            periods=13,
            freq="MS",
        ):

            rows.append({
                "series_code": series,
                "reference_period": period.strftime("%Y-%m"),
                "classification_type": classification,
                "industry_category": (
                    None if classification == "Total"
                    else "General dealers"
                ),
                "adjustment_status": adjustment,
                "mom_growth_pct": None,
                "yoy_growth_pct": None,
                "value": 100,
            })

    return (
        pd.DataFrame(rows)
        .sample(frac=1, random_state=42)
        .reset_index(drop=True)
    )


class TestRetailTradeValidationRules(unittest.TestCase):

    def test_schema_detection(self):
        dataframe = make_test_dataset()

        self.assertTrue(
            is_retail_trade_derived_dataset(dataframe)
        )

        self.assertFalse(
            is_retail_trade_derived_dataset(
                pd.DataFrame({"value": [1, 2, 3]})
            )
        )

    def test_aggregate_industry_missingness(self):
        dataframe = make_test_dataset()
        mask = build_retail_trade_expected_missing_mask(dataframe)

        aggregate = dataframe["series_code"].eq("aggregate")
        sector = dataframe["series_code"].eq("sector_sa")

        self.assertEqual(
            int(mask.loc[aggregate, "industry_category"].sum()),
            13,
        )

        self.assertEqual(
            int(mask.loc[sector, "industry_category"].sum()),
            0,
        )

    def test_actual_series_mom_rule(self):
        dataframe = make_test_dataset()
        mask = build_retail_trade_expected_missing_mask(dataframe)

        aggregate = dataframe["series_code"].eq("aggregate")

        self.assertEqual(
            int(mask.loc[aggregate, "mom_growth_pct"].sum()),
            13,
        )

    def test_first_month_mom_rule_uses_chronological_order(self):
        dataframe = make_test_dataset()
        mask = build_retail_trade_expected_missing_mask(dataframe)

        sector = dataframe["series_code"].eq("sector_sa")

        self.assertEqual(
            int(mask.loc[sector, "mom_growth_pct"].sum()),
            1,
        )

        first_month = (
            sector
            & dataframe["reference_period"].eq("2020-01")
        )

        self.assertTrue(
            mask.loc[first_month, "mom_growth_pct"].all()
        )

    def test_first_twelve_observations_yoy_rule(self):
        dataframe = make_test_dataset()
        mask = build_retail_trade_expected_missing_mask(dataframe)

        self.assertEqual(
            int(mask["yoy_growth_pct"].sum()),
            24,
        )

        for series in ["aggregate", "sector_sa"]:
            group = dataframe[
                dataframe["series_code"].eq(series)
            ].sort_values("reference_period")

            first_twelve = group.head(12).index

            self.assertTrue(
                mask.loc[first_twelve, "yoy_growth_pct"].all()
            )

    def test_invalid_reference_period_is_rejected(self):
        dataframe = make_test_dataset()
        dataframe.loc[0, "reference_period"] = "invalid-date"

        with self.assertRaises(ValueError):
            build_retail_trade_expected_missing_mask(dataframe)

    def test_duplicate_series_period_is_rejected(self):
        dataframe = make_test_dataset()
        dataframe.loc[1, "reference_period"] = (
            dataframe.loc[0, "reference_period"]
        )
        dataframe.loc[1, "series_code"] = (
            dataframe.loc[0, "series_code"]
        )

        with self.assertRaises(ValueError):
            build_retail_trade_expected_missing_mask(dataframe)

    def test_source_dataframe_is_not_modified(self):
        dataframe = make_test_dataset()
        original = dataframe.copy(deep=True)

        build_retail_trade_expected_missing_mask(dataframe)

        pd.testing.assert_frame_equal(dataframe, original)


if __name__ == "__main__":
    unittest.main(verbosity=2)
