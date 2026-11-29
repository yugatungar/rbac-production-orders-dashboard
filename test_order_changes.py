import unittest
from datetime import date
from unittest.mock import MagicMock, patch

from src.db import run_transaction
from src.orders import OrderWriteError, impact_preview, normalize_changes


class OrderChangeTests(unittest.TestCase):
    def test_rejects_negative_and_invalid_status(self):
        current = {"QTY_PLANNED": 100, "STATUS": "PLANNED"}
        with patch("src.orders.editable_columns", return_value=["QTY_PLANNED", "STATUS"]):
            with self.assertRaises(OrderWriteError):
                normalize_changes({"QTY_PLANNED": -1}, current, {"role": "ADMIN"})
            with self.assertRaises(OrderWriteError):
                normalize_changes({"STATUS": "UNKNOWN"}, current, {"role": "ADMIN"})

    def test_normalizes_and_drops_unchanged_values(self):
        current = {"QTY_PLANNED": 100, "STATUS": "PLANNED"}
        with patch("src.orders.editable_columns", return_value=["QTY_PLANNED", "STATUS"]):
            result = normalize_changes(
                {"QTY_PLANNED": "125", "STATUS": "PLANNED"}, current, {"role": "ADMIN"}
            )
        self.assertEqual(result, {"QTY_PLANNED": 125})

    def test_timestamp_and_date_are_compared_without_false_changes(self):
        with patch("src.orders.editable_columns", return_value=["TARGET_DATE"]):
            result = normalize_changes(
                {"TARGET_DATE": date(2026, 10, 28)},
                {"TARGET_DATE": "2026-10-28 00:00:00"},
                {"role": "ADMIN"},
            )
        self.assertEqual(result, {})

    def test_impact_marks_large_planned_change_as_higher_risk(self):
        impact = impact_preview({"QTY_PLANNED": 100}, {"QTY_PLANNED": 125})
        self.assertEqual(impact["risk"], "MEDIUM")
        self.assertGreaterEqual(impact["risk_score"], 2)


class TransactionConcurrencyTests(unittest.TestCase):
    def test_zero_row_update_rolls_back_before_audit_inserts(self):
        connection = MagicMock()
        cursor = connection.cursor.return_value
        cursor.rowcount = 0

        with patch("src.db.get_connection", return_value=connection):
            with self.assertRaisesRegex(RuntimeError, "STALE_ORDER_VERSION"):
                run_transaction([
                    ("UPDATE PRODUCTION_ORDERS SET ORDER_VERSION = 1", {}),
                    ("INSERT INTO ORDER_CHANGE_REQUESTS VALUES (1)", {}),
                ])

        connection.rollback.assert_called_once()
        connection.commit.assert_not_called()
        self.assertEqual(cursor.execute.call_count, 2)

    def test_one_row_update_commits_all_statements(self):
        connection = MagicMock()
        cursor = connection.cursor.return_value
        cursor.rowcount = 1

        with patch("src.db.get_connection", return_value=connection):
            affected = run_transaction([
                ("UPDATE PRODUCTION_ORDERS SET ORDER_VERSION = 1", {}),
                ("INSERT INTO ORDER_CHANGE_REQUESTS VALUES (1)", {}),
            ])

        self.assertEqual(affected, 1)
        connection.commit.assert_called_once()
        connection.rollback.assert_not_called()
        self.assertEqual(cursor.execute.call_count, 3)


if __name__ == "__main__":
    unittest.main()
