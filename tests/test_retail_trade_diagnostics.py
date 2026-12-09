import unittest

import pandas as pd

from src.validation.retail_trade_diagnostics import (
    build_retail_trade_iqr_report,
)


class TestRetailTradeDiagnostics(unittest.TestCase):

    def make_dataset(self):

        return pd.DataFrame({
            "series_code": (
                ["series_a"] * 8
                + ["series_b"] * 8
            ),
            "industry_category": (
                ["General dealers"] * 8
                + ["Hardware retailers"] * 8
            ),
            "value": [
                10, 11, 12, 13, 14, 15, 16, 1000,
                100, 101, 102, 103, 104, 105, 106, 10000,
            ],
            "mom_growth_pct": [
                1, 1.2, 1.1, 1.3, 1.4, 1.2, 1.1, 20,
                2, 2.2, 2.1, 2.3, 2.4, 2.2, 2.1, 25,
            ],
            "yoy_growth_pct": [
                3, 3.2, 3.1, 3.3, 3.4, 3.2, 3.1, 40,
                5, 5.2, 5.1, 5.3, 5.4, 5.2, 5.1, 50,
            ],
            "source_excel_row": list(range(16)),
        })

    def test_results_are_grouped_by_series(self):

        dataframe = self.make_dataset()
        report = build_retail_trade_iqr_report(dataframe)

        self.assertEqual(len(report), 6)
        self.assertEqual(
            report["Series Code"].nunique(),
            2,
        )

    def test_technical_metadata_is_excluded(self):

        dataframe = self.make_dataset()
        report = build_retail_trade_iqr_report(dataframe)

        self.assertNotIn(
            "source_excel_row",
            report["Variable"].tolist(),
        )

    def test_extreme_values_are_flagged_within_series(self):

        dataframe = self.make_dataset()
        report = build_retail_trade_iqr_report(dataframe)

        value_rows = report.loc[
            report["Variable"].eq("value")
        ]

        self.assertEqual(
            int(value_rows["Potential Outliers"].sum()),
            2,
        )

    def test_each_series_has_its_own_thresholds(self):

        dataframe = self.make_dataset()
        report = build_retail_trade_iqr_report(dataframe)

        value_rows = report.loc[
            report["Variable"].eq("value")
        ].set_index("Series Code")

        self.assertNotEqual(
            value_rows.loc["series_a", "Upper Fence"],
            value_rows.loc["series_b", "Upper Fence"],
        )

    def test_missing_values_are_excluded_from_iqr(self):

        dataframe = self.make_dataset()
        dataframe.loc[0, "value"] = None

        report = build_retail_trade_iqr_report(dataframe)

        series_a = report.loc[
            report["Series Code"].eq("series_a")
            & report["Variable"].eq("value")
        ].iloc[0]

        self.assertEqual(
            int(series_a["Observations"]),
            7,
        )

        self.assertEqual(
            series_a["Diagnostic Status"],
            "INSUFFICIENT DATA",
        )

    def test_source_data_is_not_modified(self):

        dataframe = self.make_dataset()
        original = dataframe.copy(deep=True)

        build_retail_trade_iqr_report(dataframe)

        pd.testing.assert_frame_equal(
            dataframe,
            original,
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
