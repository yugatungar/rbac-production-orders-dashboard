import unittest
from unittest.mock import patch

import pandas as pd

from src.agent.llm import FakeProvider
from src.agent.schema import schema_for_prompt
from src.agent.sql_agents import SYSTEM, _run


TABLE = "APP_DB.PUBLIC.PRODUCTION_ORDERS"
SCHEMA = {
    TABLE: {
        "title": "Production Orders",
        "owner_column": "OWNER",
        "columns": {
            "ORDER_ID": {"kind": "text", "description": "Unique order identifier"},
            "PLANT": {"kind": "text", "description": "Manufacturing location"},
            "STATUS": {"kind": "text", "description": "Current order state"},
            "QTY_PLANNED": {"kind": "number", "description": "Planned units"},
            "QTY_BUILT": {"kind": "number", "description": "Units built so far"},
            "DEFECT_COUNT": {"kind": "number", "description": "Defective units"},
        },
        "metrics": [{
            "label": "Defect rate %", "kind": "RATIO", "col_a": "DEFECT_COUNT",
            "col_b": "QTY_BUILT", "format": "PERCENT",
        }],
    }
}
USER = {"username": "leader", "role": "LEADERSHIP", "row_scope": "ALL"}


class SQLAgentFlowTests(unittest.TestCase):
    def test_role_schema_contains_database_configured_metric_definitions(self):
        definitions = schema_for_prompt(SCHEMA)

        self.assertIn("Defect rate %: SUM(DEFECT_COUNT) * 100.0 / NULLIF(SUM(QTY_BUILT), 0)", definitions)

    def test_prompt_directs_comparisons_and_time_trends(self):
        self.assertIn("include every requested measure", SYSTEM)
        self.assertIn("order periods chronologically", SYSTEM)
        self.assertIn("ask a short clarification", SYSTEM)
        self.assertIn("do not rank flat plant-engine pairs", SYSTEM)

    def test_comparison_query_runs_through_guard_and_returns_both_measures(self):
        sql = (
            "SELECT PLANT, SUM(QTY_PLANNED) AS TOTAL_QTY_PLANNED, "
            "SUM(QTY_BUILT) AS TOTAL_QTY_BUILT "
            f"FROM {TABLE} GROUP BY PLANT ORDER BY PLANT"
        )
        provider = FakeProvider([sql])
        results = pd.DataFrame({
            "PLANT": ["Jamshedpur", "Phaltan"],
            "TOTAL_QTY_PLANNED": [28397, 26608],
            "TOTAL_QTY_BUILT": [16778, 13116],
        })

        with patch("src.agent.sql_agents.run_query", return_value=results), \
             patch("src.agent.sql_agents.distinct_values", return_value=[]):
            result = _run(USER, "planned vs built by plant", provider, SCHEMA)

        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["receipt"]["tables"], [TABLE])
        self.assertEqual(list(result["df"].columns), ["PLANT", "TOTAL_QTY_PLANNED", "TOTAL_QTY_BUILT"])
        self.assertIn("Defect rate %: SUM(DEFECT_COUNT) * 100.0", provider.calls[0]["system"])


if __name__ == "__main__":
    unittest.main()