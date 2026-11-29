import json
import os
import unittest
from unittest.mock import patch

import pandas as pd

from src.agent.llm import FakeProvider
from src.agent.orchestrator import answer_multi
from src.askai_sql_ui import _question_with_clarification


TABLE = "APP_DB.PUBLIC.PRODUCTION_ORDERS"
SCHEMA = {
    TABLE: {
        "title": "Production Orders",
        "owner_column": "OWNER",
        "columns": {
            "PLANT": {"kind": "text", "description": "Manufacturing location"},
            "QTY_PLANNED": {"kind": "number", "description": "Planned units"},
            "QTY_BUILT": {"kind": "number", "description": "Units built so far"},
        },
    }
}
USER = {"username": "leader", "role": "LEADERSHIP", "row_scope": "ALL"}
INTENT = {
    "summary": "Compare planned and built quantities by plant",
    "measures": ["quantity planned", "quantity built"],
    "dimensions": ["plant"],
    "filters": [],
    "time_grain": None,
    "time_range": None,
    "comparison": True,
    "clarification": None,
}
PLAN = {
    "table": TABLE,
    "chart": "Bar",
    "x": "PLANT",
    "measures": [
        {"column": "QTY_PLANNED", "agg": "Sum"},
        {"column": "QTY_BUILT", "agg": "Sum"},
    ],
}


class MultiAgentFlowTests(unittest.TestCase):
    def test_clarification_keeps_original_question(self):
        original = "which plant has the most defects?"
        clarified = _question_with_clarification(
            original, {"original": original, "answer": "By total defect count"}
        )

        self.assertIn(original, clarified)
        self.assertIn("Clarification chosen by the user: By total defect count", clarified)
        self.assertEqual(original, "which plant has the most defects?")

    def test_intent_and_plan_compile_and_run(self):
        provider = FakeProvider([json.dumps(INTENT), json.dumps(PLAN)])
        data = pd.DataFrame({"PLANT": ["Pune"], "SUM_QTY_PLANNED": [100], "SUM_QTY_BUILT": [80]})

        with patch("src.agent.orchestrator.check_rate"), \
             patch("src.agent.orchestrator._log"), \
             patch("src.agent.orchestrator.run_query", return_value=data):
            result = answer_multi(USER, "planned vs built by plant", provider, SCHEMA)

        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["attempts"], 2)
        self.assertEqual(len(provider.calls), 2)
        self.assertEqual(result["spec"]["request"]["measures"], PLAN["measures"])

    def test_ambiguous_intent_asks_before_query_planning(self):
        intent = {**INTENT, "clarification": {
            "question": "Which measure should define best?",
            "options": ["Most units built", "Fewest defects"],
        }}
        provider = FakeProvider([json.dumps(intent)])

        with patch("src.agent.orchestrator.check_rate"), patch("src.agent.orchestrator._log"):
            result = answer_multi(USER, "which plant is best", provider, SCHEMA)

        self.assertEqual(result["status"], "ask")
        self.assertEqual(len(provider.calls), 1)

    def test_nested_ranking_finds_engine_within_top_plant(self):
        nested_schema = {
            TABLE: {
                "title": "Production Orders",
                "owner_column": "OWNER",
                "columns": {
                    "PLANT": {"kind": "text", "description": "Manufacturing location"},
                    "ENGINE_MODEL": {"kind": "text", "description": "Engine model"},
                    "DEFECT_COUNT": {"kind": "number", "description": "Defective units"},
                },
            }
        }
        nested_intent = {
            **INTENT,
            "summary": "Highest defect plant and its highest-defect engine",
            "measures": ["defect count"],
            "dimensions": ["plant", "engine model"],
            "nested_ranking": {
                "primary_dimension": "plant", "secondary_dimension": "engine model",
                "measure": "defect count", "primary_order": "desc", "secondary_order": "desc",
            },
        }
        nested_plan = {
            "table": TABLE, "chart": "Table", "x": None,
            "group_by": ["PLANT", "ENGINE_MODEL"],
            "measures": [{"column": "DEFECT_COUNT", "agg": "Sum"}],
            "nested_rank": {
                "primary": "PLANT", "secondary": "ENGINE_MODEL",
                "primary_order": "desc", "secondary_order": "desc",
            },
        }
        data = pd.DataFrame({
            "PLANT": ["Plant A"], "PLANT_TOTAL_DEFECT_COUNT": [110],
            "ENGINE_MODEL": ["Engine 1"], "ENGINE_MODEL_TOTAL_DEFECT_COUNT": [70],
        })
        provider = FakeProvider([json.dumps(nested_intent), json.dumps(nested_plan)])

        with patch("src.agent.orchestrator.check_rate"), \
             patch("src.agent.orchestrator._log"), \
             patch("src.agent.orchestrator.run_query", return_value=data):
            result = answer_multi(
                USER,
                "which plant has the highest defect count and which engine has most in that plant",
                provider,
                nested_schema,
            )

        self.assertEqual(result["status"], "ok")
        self.assertIn("__top_primary", result["sql"])
        self.assertIn("__top_secondary", result["sql"])
        self.assertIn('FROM __base b JOIN __top_primary', result["sql"])
        self.assertEqual(result["df"].iloc[0]["ENGINE_MODEL"], "Engine 1")

    def test_failed_nested_plan_does_not_run_flat_sql_fallback(self):
        nested_intent = {
            **INTENT,
            "measures": ["defect count"],
            "dimensions": ["plant", "engine model"],
            "nested_ranking": {
                "primary_dimension": "plant", "secondary_dimension": "engine model",
                "measure": "defect count", "primary_order": "desc", "secondary_order": "desc",
            },
        }
        flat_plan = {
            "table": TABLE, "chart": "Table", "x": None,
            "group_by": ["PLANT", "ENGINE_MODEL"],
            "measures": [{"column": "DEFECT_COUNT", "agg": "Sum"}],
        }
        nested_schema = {
            TABLE: {
                "title": "Production Orders", "owner_column": "OWNER",
                "columns": {
                    "PLANT": {"kind": "text", "description": "Manufacturing location"},
                    "ENGINE_MODEL": {"kind": "text", "description": "Engine model"},
                    "DEFECT_COUNT": {"kind": "number", "description": "Defective units"},
                },
            }
        }
        provider = FakeProvider([json.dumps(nested_intent)] + [json.dumps(flat_plan)] * 3)

        with patch("src.agent.orchestrator.check_rate"), patch("src.agent.orchestrator._log"):
            result = answer_multi(
                USER, "which plant has highest defects and which engine has most in that plant",
                provider, nested_schema,
            )

        self.assertEqual(result["status"], "error")
        self.assertEqual(len(provider.calls), 4)
        self.assertIn("ranking within a winning group", result["message"])

    def test_nested_ranking_applies_operator_owner_scope_before_aggregation(self):
        nested_schema = {
            TABLE: {
                "title": "Production Orders", "owner_column": "OWNER",
                "columns": {
                    "PLANT": {"kind": "text", "description": "Manufacturing location"},
                    "ENGINE_MODEL": {"kind": "text", "description": "Engine model"},
                    "DEFECT_COUNT": {"kind": "number", "description": "Defective units"},
                },
            }
        }
        nested_intent = {
            **INTENT, "measures": ["defect count"], "dimensions": ["plant", "engine model"],
            "nested_ranking": {
                "primary_dimension": "plant", "secondary_dimension": "engine model",
                "measure": "defect count", "primary_order": "desc", "secondary_order": "desc",
            },
        }
        nested_plan = {
            "table": TABLE, "chart": "Table", "x": None,
            "group_by": ["PLANT", "ENGINE_MODEL"],
            "measures": [{"column": "DEFECT_COUNT", "agg": "Sum"}],
            "nested_rank": {
                "primary": "PLANT", "secondary": "ENGINE_MODEL",
                "primary_order": "desc", "secondary_order": "desc",
            },
        }
        data = pd.DataFrame({
            "PLANT": ["Plant A"], "PLANT_TOTAL_DEFECT_COUNT": [30],
            "ENGINE_MODEL": ["Engine 1"], "ENGINE_MODEL_TOTAL_DEFECT_COUNT": [30],
        })
        provider = FakeProvider([json.dumps(nested_intent), json.dumps(nested_plan)])
        operator = {"username": "operator1", "role": "OPERATOR", "row_scope": "OWN"}

        with patch("src.agent.orchestrator.check_rate"), \
             patch("src.agent.orchestrator._log"), \
             patch("src.agent.orchestrator.run_query", return_value=data) as query, \
             patch("src.agent.compiler._actual_columns", return_value=["OWNER"]):
            result = answer_multi(
                operator, "which plant has most defects and which engine has most in that plant",
                provider, nested_schema,
            )

        self.assertEqual(result["status"], "ok")
        self.assertIn('WHERE "OWNER" = %(owner)s', query.call_args.args[0])
        self.assertEqual(query.call_args.args[1], {"owner": "operator1"})

    def test_guarded_sql_agent_is_used_only_after_plan_failure(self):
        sql = f"SELECT PLANT, SUM(QTY_BUILT) AS TOTAL_BUILT FROM {TABLE} GROUP BY PLANT"
        provider = FakeProvider([json.dumps(INTENT), "not json", "not json", "not json", sql])
        data = pd.DataFrame({"PLANT": ["Pune"], "TOTAL_BUILT": [80]})

        with patch("src.agent.orchestrator.check_rate"), \
             patch("src.agent.orchestrator._log"), \
             patch("src.agent.sql_agents.run_query", return_value=data):
            result = answer_multi(USER, "built quantity by plant", provider, SCHEMA)

        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["attempts"], 5)
        self.assertEqual(result["receipt"]["tables"], [TABLE])

    def test_grok_provider_uses_xai_openai_compatible_endpoint(self):
        from src.agent import llm

        env = {
            "LLM_PROVIDER": "grok",
            "GROK_API_KEY": "test-key",
            "GROK_MODEL": "test-model",
            "GROK_BASE_URL": "https://api.x.ai/v1",
        }
        with patch.dict(os.environ, env), patch.object(llm, "GrokProvider") as provider:
            llm.get_provider()

        provider.assert_called_once_with("test-key", "test-model", "https://api.x.ai/v1")

    def test_grok_does_not_reuse_groq_credentials(self):
        from src.agent.llm import LLMError, get_provider

        with patch.dict(os.environ, {
            "LLM_PROVIDER": "grok",
            "OPENAI_API_KEY": "groq-key",
            "OPENAI_MODEL": "groq-model",
            "OPENAI_BASE_URL": "https://api.groq.com/openai/v1",
        }):
            for key in ("GROK_API_KEY", "GROK_MODEL", "GROK_BASE_URL"):
                os.environ.pop(key, None)
            with self.assertRaisesRegex(LLMError, "GROK_API_KEY and GROK_MODEL"):
                get_provider()


if __name__ == "__main__":
    unittest.main()