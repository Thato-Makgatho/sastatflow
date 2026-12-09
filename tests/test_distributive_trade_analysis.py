import unittest

import pandas as pd

from src.distributive_trade_analysis import (
    build_grouped_summary,
    build_measure_profile,
    classify_measure,
    get_group_candidates,
    get_measure_candidates,
)


class TestDistributiveTradeAnalysis(unittest.TestCase):

    def test_growth_measure_is_non_additive(self):
        result = classify_measure("mom_growth_pct")
        self.assertEqual(result["role"], "non_additive_indicator")
        self.assertFalse(result["sum_allowed"])

    def test_identifier_is_not_an_analytical_measure(self):
        result = classify_measure("period_code")
        self.assertEqual(result["role"], "identifier")

    def test_sum_of_growth_measure_is_rejected(self):
        data = pd.DataFrame({
            "sector": ["A", "A", "B"],
            "mom_growth_pct": [1.0, 2.0, 3.0],
        })

        with self.assertRaises(ValueError):
            build_grouped_summary(
                data, "mom_growth_pct", "sector",
                aggregation="sum",
                confirm_additive=True,
            )

    def test_unverified_measure_requires_sum_confirmation(self):
        data = pd.DataFrame({
            "sector": ["A", "A", "B"],
            "metric": [10.0, 20.0, 30.0],
        })

        with self.assertRaises(ValueError):
            build_grouped_summary(
                data, "metric", "sector", aggregation="sum"
            )

    def test_sum_after_explicit_confirmation(self):
        data = pd.DataFrame({
            "sector": ["A", "A", "B"],
            "sales_value": [10.0, 20.0, 30.0],
        })

        result = build_grouped_summary(
            data, "sales_value", "sector",
            aggregation="sum",
            confirm_additive=True,
        )

        totals = dict(zip(result["Category"], result["Result"]))

        self.assertEqual(totals["A"], 30.0)
        self.assertEqual(totals["B"], 30.0)

    def test_grouped_summary_reports_missing_values(self):
        data = pd.DataFrame({
            "sector": ["A", "A", "B", None],
            "sales_value": [10.0, 20.0, None, 40.0],
        })

        result = build_grouped_summary(
            data, "sales_value", "sector", aggregation="mean"
        )

        rows = result.set_index("Category")

        self.assertEqual(rows.loc["A", "Observation_Count"], 2)
        self.assertEqual(rows.loc["A", "Valid_Count"], 2)
        self.assertEqual(rows.loc["A", "Missing_Count"], 0)

        self.assertEqual(rows.loc["B", "Observation_Count"], 1)
        self.assertEqual(rows.loc["B", "Missing_Count"], 1)

        self.assertEqual(rows.loc["[Missing]", "Result"], 40.0)

    def test_measure_profile(self):
        data = pd.DataFrame({
            "sales_value": [10.0, 20.0, 30.0, None],
        })

        profile = build_measure_profile(data, "sales_value")

        self.assertEqual(profile["Observations"], 4)
        self.assertEqual(profile["Valid_Observations"], 3)
        self.assertEqual(profile["Missing_Observations"], 1)
        self.assertEqual(profile["Minimum"], 10.0)
        self.assertEqual(profile["Median"], 20.0)
        self.assertEqual(profile["Maximum"], 30.0)

    def test_measure_candidates_exclude_identifiers(self):
        data = pd.DataFrame({
            "sales_value": [10.0, 20.0],
            "series_code": [101, 102],
            "mom_growth_pct": [1.0, 2.0],
        })

        candidates = get_measure_candidates(data)

        self.assertIn("sales_value", candidates)
        self.assertIn("mom_growth_pct", candidates)
        self.assertNotIn("series_code", candidates)

    def test_group_candidates_exclude_high_cardinality_fields(self):
        data = pd.DataFrame({
            "sector": ["A", "B", "A", "B"],
            "reference_period": [
                "2026-01", "2026-02",
                "2026-03", "2026-04",
            ],
        })

        candidates = get_group_candidates(
            data, max_categories=3
        )

        self.assertIn("sector", candidates)
        self.assertNotIn("reference_period", candidates)

    def test_source_dataframe_is_not_modified(self):
        data = pd.DataFrame({
            "sector": ["A", "A", "B"],
            "sales_value": [10.0, None, 30.0],
        })

        original = data.copy(deep=True)

        build_grouped_summary(
            data, "sales_value", "sector", aggregation="mean"
        )
        build_measure_profile(data, "sales_value")

        pd.testing.assert_frame_equal(data, original)


    def test_grouping_column_named_category_is_supported(self):
        data = pd.DataFrame({
            "Category": ["North", "South", "North"],
            "sales_value": [10.0, 20.0, 30.0],
        })

        result = build_grouped_summary(
            data,
            "sales_value",
            "Category",
            aggregation="sum",
            confirm_additive=True,
        )

        self.assertIn("Category", result.columns)

        totals = dict(zip(result["Category"], result["Result"]))

        self.assertEqual(totals["North"], 40.0)
        self.assertEqual(totals["South"], 20.0)



if __name__ == "__main__":
    unittest.main()
