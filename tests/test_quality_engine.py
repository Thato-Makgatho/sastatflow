import unittest

import numpy as np
import pandas as pd

from src.validation.quality_engine import (
    build_missing_value_mask,
    build_column_profile,
    build_numeric_outlier_report,
    build_quality_report,
)


class TestSAStatFlowQualityEngine(unittest.TestCase):

    def test_missing_values_include_whitespace(self):

        dataframe = pd.DataFrame({
            "name": ["Alice", "", "   ", None],
            "value": [1, 2, 3, 4],
        })

        mask = build_missing_value_mask(dataframe)

        self.assertEqual(int(mask["name"].sum()), 3)
        self.assertEqual(int(mask["value"].sum()), 0)

    def test_column_profile_counts_missing_values(self):

        dataframe = pd.DataFrame({
            "value": [10, 20, None, 40],
        })

        profile = build_column_profile(dataframe)

        self.assertEqual(
            int(profile.iloc[0]["Missing Values"]),
            1,
        )

        self.assertAlmostEqual(
            float(profile.iloc[0]["Missing Percentage"]),
            25.0,
        )

    def test_duplicate_count_excludes_first_occurrence(self):

        dataframe = pd.DataFrame({
            "code": ["A", "B", "A", "C"],
            "value": [10, 20, 10, 30],
        })

        report = build_quality_report(dataframe)

        self.assertEqual(report["duplicate_rows"], 1)
        self.assertEqual(len(report["duplicate_preview"]), 2)

    def test_numeric_outlier_is_flagged_not_removed(self):

        dataframe = pd.DataFrame({
            "sales": [10, 11, 12, 13, 14, 15, 16, 1000],
        })

        report = build_numeric_outlier_report(dataframe)

        self.assertEqual(
            int(report.iloc[0]["Potential Outliers"]),
            1,
        )

        self.assertEqual(len(dataframe), 8)

    def test_infinite_values_are_detected(self):

        dataframe = pd.DataFrame({
            "value": [1.0, 2.0, np.inf, 4.0],
        })

        report = build_quality_report(dataframe)

        self.assertEqual(report["infinite_values"], 1)

    def test_constant_variables_are_information(self):

        dataframe = pd.DataFrame({
            "constant": [5, 5, 5, 5],
            "variable": [1, 2, 3, 4],
        })

        report = build_quality_report(dataframe)

        constant_check = report["checks"].loc[
            report["checks"]["Check"].eq("Constant variables")
        ].iloc[0]

        self.assertEqual(constant_check["Status"], "INFO")
        self.assertEqual(int(constant_check["Count"]), 1)

    def test_validation_does_not_modify_source(self):

        dataframe = pd.DataFrame({
            "value": [1, None, 3],
            "name": ["A", " ", "C"],
        })

        original = dataframe.copy(deep=True)

        build_quality_report(dataframe)

        pd.testing.assert_frame_equal(dataframe, original)


if __name__ == "__main__":
    unittest.main(verbosity=2)
