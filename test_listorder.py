import unittest
from unittest.mock import patch

from app import app


class OrderListCursor:
    def __init__(self):
        self.last_query = ""
        self.parameters = None
        self.queries = []

    def execute(self, query, parameters=None):
        self.last_query = query
        self.parameters = parameters
        self.queries.append(query)

    def fetchall(self):
        if "FROM ordersummary AS os" in self.last_query:
            return [
                (8, "2026-12-01", 1, 44.99, None),
                (7, "2026-11-30", 2, 29.99, 3),
            ]
        if self.parameters == (8,):
            return [("CATAN Base Game", 1, 44.99)]
        if self.parameters == (7,):
            return [("Dutch Blitz", 2, 14.99)]
        return []


class OrderListConnection:
    def __init__(self):
        self.cursor_instance = OrderListCursor()

    def cursor(self):
        return self.cursor_instance

    def close(self):
        pass


class OrderListTests(unittest.TestCase):
    def setUp(self):
        app.config.update(TESTING=True)

    @patch("routes.listorder.get_connection")
    def test_admin_sees_ship_action_for_unshipped_and_status_for_shipped(
        self, get_connection
    ):
        connection = OrderListConnection()
        get_connection.return_value = connection

        with app.test_client() as client:
            with client.session_transaction() as session:
                session["authenticatedUser"] = "admin"
                session["userRole"] = "admin"
            response = client.get("/listorder")
            with client.session_transaction() as session:
                csrf_token = session["ship_csrf_token"]

        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn("Not shipped", html)
        self.assertIn("Shipped", html)
        self.assertIn('action="/ship"', html)
        self.assertIn('name="orderId" value="8"', html)
        self.assertIn(f'name="csrf_token" value="{csrf_token}"', html)
        self.assertEqual(html.count(">Ship</button>"), 1)
        self.assertIn("CATAN Base Game", html)
        self.assertIn("Dutch Blitz", html)
        order_query = next(
            query
            for query in connection.cursor_instance.queries
            if "FROM ordersummary AS os" in query
        )
        self.assertIn("s.orderId AS shippedOrderId", order_query)
        self.assertNotIn("s.shipmentId", order_query)


if __name__ == "__main__":
    unittest.main()
