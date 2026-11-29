"""Offline tests for date filters and grouped date queries."""
import json
import unittest
from unittest.mock import patch

import pandas as pd

from src.agent.agent import answer
from src.agent.llm import FakeProvider

TABLE = "APP_DB.PUBLIC.PRODUCTION_ORDERS"
USER = {"username": "leadership1", "role": "LEADERSHIP", "row_scope": "ALL"}
SCHEMA = {
    TABLE: {
        "title": "Production Orders",
        "owner_column": "OWNER",
        "columns": {
            "TARGET_DATE": {"kind": "date", "description": "Target completion date"},
            "PLANT": {"kind": "text", "description": "Manufacturing location"},
            "ENGINE_MODEL": {"kind": "text", "description": "Engine model"},
            "QTY_PLANNED": {"kind": "number", "description": "Planned units"},
            "QTY_BUILT": {"kind": "number", "description": "Units built"},
        },
    }
}


class DateQueryTests(unittest.TestCase):
    def run_answer(self, question, spec, data):
        with patch("src.agent.agent.check_rate"), \
             patch("src.agent.agent._log"), \
             patch("src.agent.agent.distinct_years", return_value=[2026]), \
             patch("src.agent.agent.run_query", return_value=data) as query:
            result = answer(USER, question, FakeProvider([json.dumps(spec)]), SCHEMA)
        return result, query.call_args

    def test_month_without_year_uses_the_only_data_year(self):
        spec = {
            "table": TABLE, "chart": "Table", "x": None, "group_by": [],
            "measures": [{"column": "QTY_PLANNED", "agg": "Sum"}],
            "filters": [], "date_filters": [{"column": "TARGET_DATE", "year": None,
                "month": 10, "from": None, "to": None}],
        }
        data = pd.DataFrame({"SUM_QTY_PLANNED": [5000]})

        result, query = self.run_answer("quantity planned for October", spec, data)

        self.assertEqual(result["status"], "ok")
        self.assertIn(TABLE, query.args[0])
        self.assertEqual(query.args[1], {"d0_lo": "2026-10-01", "d0_hi": "2026-11-01"})

    def test_grouped_date_table_supports_multiple_measures(self):
        spec = {
            "table": TABLE, "chart": "Table", "x": None,
            "group_by": ["TARGET_DATE", "PLANT", "ENGINE_MODEL"],
            "measures": [{"column": "QTY_PLANNED", "agg": "Sum"},
                         {"column": "QTY_BUILT", "agg": "Sum"}],
            "bucket": "Month", "filters": [], "date_filters": [],
        }
        data = pd.DataFrame({
            "TARGET_DATE": [pd.Timestamp("2026-10-01")], "PLANT": ["Pune"], "ENGINE_MODEL": ["L9"],
            "SUM_QTY_PLANNED": [5000], "SUM_QTY_BUILT": [4200],
        })

        result, query = self.run_answer("planned and built by month, plant, engine", spec, data)

        self.assertEqual(result["status"], "ok")
        self.assertIn("DATE_TRUNC('MONTH'", query.args[0])
        self.assertIn('SUM("QTY_PLANNED")', query.args[0])
        self.assertIn('SUM("QTY_BUILT")', query.args[0])


if __name__ == "__main__":
    unittest.main()
