import unittest

import pandas as pd

from src.agent.presenter import headline, make_chart, shape


class MultiMeasurePresenterTests(unittest.TestCase):
    def setUp(self):
        self.data = pd.DataFrame({
            "PLANT": ["Jamshedpur", "Phaltan", "Pune"],
            "QTY_PLANNED_TOTAL": [28397, 26608, 23975],
            "QTY_BUILT_TOTAL": [16778, 13116, 10408],
        })
        self.dimensions, self.measures = shape(self.data)

    def test_headline_includes_each_measure_for_each_group(self):
        result = headline(self.data, self.dimensions, self.measures)

        self.assertIn("qty planned total: 28,397", result)
        self.assertIn("qty built total: 16,778", result)
        self.assertIn("Pune (qty planned total: 23,975; qty built total: 10,408)", result)

    def test_chart_groups_multiple_measures_by_category(self):
        chart = make_chart(self.data, self.dimensions, self.measures).to_dict()
        bar_encoding = chart["layer"][0]["encoding"]

        self.assertEqual(bar_encoding["color"]["field"], "Measure")
        self.assertEqual(bar_encoding["xOffset"]["field"], "Measure")
        self.assertEqual(len(chart["datasets"][next(iter(chart["datasets"]))]), 6)

    def test_year_month_dimensions_make_a_multi_measure_trend(self):
        monthly = pd.DataFrame({
            "YEAR": [2026, 2026, 2026, 2026, 2026, 2026, 2027],
            "MONTH": [7, 8, 9, 10, 11, 12, 1],
            "TOTAL_QTY_PLANNED": [2102, 13377, 9708, 11761, 9991, 10128, 15422],
            "TOTAL_QTY_BUILT": [624, 8408, 5025, 5920, 5350, 5132, 7147],
        })
        dimensions, measures = shape(monthly)
        summary = headline(monthly, dimensions, measures)
        chart = make_chart(monthly, dimensions, measures).to_dict()

        self.assertIn("Jan 2027", summary)
        self.assertIn("Jul 2026", summary)
        self.assertIn("total qty built: 7,147", summary)
        self.assertEqual(chart["mark"]["type"], "line")
        self.assertEqual(chart["encoding"]["x"]["field"], "__period")
        self.assertEqual(chart["encoding"]["color"]["field"], "Measure")


if __name__ == "__main__":
    unittest.main()