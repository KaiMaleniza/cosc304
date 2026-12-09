import unittest
from unittest.mock import patch

from app import app
from routes.admin import parse_report_dates


class FakeCursor:
    def __init__(self, daily_rows=None, category_rows=None, top_product_rows=None, summary=None):
        self.executions = []
        self.last_query = ""
        self.daily_rows = daily_rows or []
        self.category_rows = category_rows or []
        self.top_product_rows = top_product_rows or []
        self.summary = summary or (205.75, 5)

    def execute(self, sql, parameters=None):
        self.last_query = sql
        self.executions.append((sql, parameters))

    def fetchall(self):
        if "YEAR(os.orderDate)" in self.last_query:
            return self.daily_rows
        if "GROUP BY c.categoryName" in self.last_query:
            return self.category_rows
        if "GROUP BY p.productId, p.productName" in self.last_query:
            return self.top_product_rows
        return []

    def fetchone(self):
        return self.summary


class FakeConnection:
    def __init__(self, cursor=None):
        self.cursor_instance = cursor or FakeCursor(
            daily_rows=[
                (2026, 11, 20, 125.50, 3),
                (2026, 11, 21, 80.25, 2),
            ],
            category_rows=[
                ("Strategy Games", 150.25, 4),
                ("Card Games", 55.50, 3),
            ],
            top_product_rows=[
                ("CATAN Base Game", 4, 150.25),
                ("Dutch Blitz", 3, 55.50),
            ],
        )

    def cursor(self):
        return self.cursor_instance

    def close(self):
        pass


class AdminReportTests(unittest.TestCase):
    def setUp(self):
        app.config.update(TESTING=True)

    def test_parse_report_dates_accepts_valid_range(self):
        start, end, error = parse_report_dates("2026-11-01", "2026-11-21")
        self.assertEqual(start.isoformat(), "2026-11-01")
        self.assertEqual(end.isoformat(), "2026-11-21")
        self.assertIsNone(error)

    def test_parse_report_dates_rejects_inverted_range(self):
        start, end, error = parse_report_dates("2026-11-21", "2026-11-01")
        self.assertIsNone(start)
        self.assertIsNone(end)
        self.assertIn("on or before", error)

    @patch("routes.admin.require_admin", return_value=None)
    @patch("routes.admin.get_connection")
    def test_admin_report_returns_summary_and_charts_for_filtered_rows(
        self, get_connection, _require_admin
    ):
        connection = FakeConnection()
        get_connection.return_value = connection
        with app.test_client() as client:
            with client.session_transaction() as session:
                session["authenticatedUser"] = "tester"
            response = client.get("/admin?start=2026-11-01&end=2026-11-21")

        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn("Sales summary", html)
        self.assertIn("$205.75", html)
        self.assertIn("2026-11-20", html)
        self.assertIn("Average order", html)
        self.assertIn("Sales over time", html)
        self.assertIn("Sales by category", html)
        self.assertIn("Top-selling products", html)
        self.assertIn("Strategy Games", html)
        self.assertIn("CATAN Base Game", html)
        self.assertIn("report-chart-bar--daily", html)

        self.assertEqual(len(connection.cursor_instance.executions), 4)
        for sql, parameters in connection.cursor_instance.executions:
            self.assertIn("os.orderDate >= ?", sql)
            self.assertIn("os.orderDate < ?", sql)
            self.assertEqual(parameters, ("2026-11-01", "2026-11-22"))

    @patch("routes.admin.require_admin", return_value=None)
    @patch("routes.admin.get_connection")
    def test_admin_report_shows_empty_charts_when_no_orders(
        self, get_connection, _require_admin
    ):
        cursor = FakeCursor(summary=(0, 0))
        get_connection.return_value = FakeConnection(cursor)

        with app.test_client() as client:
            with client.session_transaction() as session:
                session["authenticatedUser"] = "tester"
            response = client.get("/admin")

        html = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("No daily sales data", html)
        self.assertIn("No category sales data", html)
        self.assertIn("No product sales data", html)

    @patch("routes.admin.require_admin", return_value=None)
    def test_admin_report_rejects_inverted_range(self, _require_admin):
        with app.test_client() as client:
            response = client.get("/admin?start=2026-11-21&end=2026-11-01")

        self.assertEqual(response.status_code, 400)
        self.assertIn("Start date must be on or before", response.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
