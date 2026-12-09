import unittest
from decimal import Decimal
from unittest.mock import patch

from app import app


class InventoryCursor:
    def __init__(self, existing=True):
        self.existing = existing
        self.executions = []

    def execute(self, query, parameters=None):
        self.executions.append((query, parameters))

    def fetchall(self):
        return [
            (
                1,
                "CATAN Base Game",
                1,
                "Main warehouse",
                8,
                Decimal("44.99"),
                Decimal("44.99"),
            )
        ]

    def fetchone(self):
        return (1,) if self.existing else None


class InventoryConnection:
    def __init__(self, cursor):
        self.cursor_instance = cursor
        self.committed = False
        self.rolled_back = False
        self.closed = False

    def cursor(self):
        return self.cursor_instance

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True

    def close(self):
        self.closed = True


class InventoryTests(unittest.TestCase):
    def setUp(self):
        app.config.update(TESTING=True)
        self.cursor = InventoryCursor()
        self.connection = InventoryConnection(self.cursor)
        self.get_connection = patch(
            "routes.inventory.get_connection", return_value=self.connection
        )
        self.get_connection_mock = self.get_connection.start()
        self.addCleanup(self.get_connection.stop)

    def admin_client(self):
        client = app.test_client()
        with client.session_transaction() as session:
            session["authenticatedUser"] = "admin"
            session["userRole"] = "admin"
        return client

    def test_admin_can_view_inventory_and_edit_each_warehouse_row(self):
        response = self.admin_client().get("/inventory")

        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn("Warehouse Inventory", html)
        self.assertIn("CATAN Base Game", html)
        self.assertIn("Main warehouse", html)
        self.assertIn('name="quantity"', html)
        self.assertIn('name="price"', html)
        self.assertIn('href="/inventory"', html)

    def test_admin_can_update_stock_quantity_and_inventory_price(self):
        client = self.admin_client()
        with client.session_transaction() as session:
            session["inventory_csrf_token"] = "test-token"

        response = client.post(
            "/inventory/update",
            data={
                "csrf_token": "test-token",
                "productId": "1",
                "warehouseId": "1",
                "quantity": "12",
                "price": "39.95",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, "/inventory")
        update_sql, update_parameters = self.cursor.executions[-1]
        self.assertIn("UPDATE productinventory", update_sql)
        self.assertEqual(
            update_parameters,
            (12, Decimal("39.95"), 1, 1),
        )
        self.assertTrue(self.connection.committed)
        self.assertFalse(self.connection.rolled_back)

    def test_rejects_invalid_inventory_values_without_database_access(self):
        client = self.admin_client()
        with client.session_transaction() as session:
            session["inventory_csrf_token"] = "test-token"

        for quantity, price in (
            ("-1", "5.00"),
            ("1.5", "5.00"),
            ("2147483648", "5.00"),
            ("1", "-0.01"),
            ("1", "1.234"),
            ("1", "100000000.00"),
        ):
            with self.subTest(quantity=quantity, price=price):
                response = client.post(
                    "/inventory/update",
                    data={
                        "csrf_token": "test-token",
                        "productId": "1",
                        "warehouseId": "1",
                        "quantity": quantity,
                        "price": price,
                    },
                )
                self.assertEqual(response.status_code, 400)

        self.get_connection_mock.assert_not_called()

    def test_rejects_expired_form_token(self):
        response = self.admin_client().post(
            "/inventory/update",
            data={
                "csrf_token": "wrong-token",
                "productId": "1",
                "warehouseId": "1",
                "quantity": "12",
                "price": "39.95",
            },
        )

        self.assertEqual(response.status_code, 400)
        self.get_connection_mock.assert_not_called()

    def test_cannot_create_inventory_for_an_unstocked_product_warehouse_pair(self):
        self.cursor.existing = False
        client = self.admin_client()
        with client.session_transaction() as session:
            session["inventory_csrf_token"] = "test-token"

        response = client.post(
            "/inventory/update",
            data={
                "csrf_token": "test-token",
                "productId": "2",
                "warehouseId": "1",
                "quantity": "12",
                "price": "39.95",
            },
        )

        self.assertEqual(response.status_code, 404)
        self.assertTrue(self.connection.rolled_back)
        self.assertFalse(any("UPDATE productinventory" in sql for sql, _ in self.cursor.executions))

    def test_customer_cannot_view_or_change_inventory(self):
        client = app.test_client()
        with client.session_transaction() as session:
            session["authenticatedUser"] = "player"
            session["userRole"] = "customer"

        self.assertEqual(client.get("/inventory").status_code, 403)
        self.assertEqual(
            client.post("/inventory/update").status_code,
            403,
        )
        self.get_connection_mock.assert_not_called()


if __name__ == "__main__":
    unittest.main()
