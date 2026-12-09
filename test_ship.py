import unittest
from unittest.mock import patch

from app import app


class FakeCursor:
    def __init__(self, items=None, inventory=None, already_shipped=False):
        self.items = items if items is not None else [(1, 2), (2, 1)]
        self.inventory = inventory if inventory is not None else {1: 5, 2: 3}
        self.already_shipped = already_shipped
        self.last_query = ""
        self.executions = []

    def execute(self, sql, parameters=None):
        self.last_query = sql
        self.executions.append((sql, parameters))

    def fetchone(self):
        if "SELECT shipmentId FROM shipment" in self.last_query:
            return (42,) if self.already_shipped else None
        if "SELECT quantity FROM productinventory" in self.last_query:
            product_id = self.executions[-1][1][0]
            quantity = self.inventory.get(product_id)
            return (quantity,) if quantity is not None else None
        return None

    def fetchall(self):
        if "FROM orderproduct WHERE orderId" in self.last_query:
            return self.items
        return []


class FakeConnection:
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


class ShipmentTests(unittest.TestCase):
    def setUp(self):
        app.config.update(TESTING=True)

    def sign_in_as_admin(self, client):
        with client.session_transaction() as session:
            session["authenticatedUser"] = "admin"
            session["userRole"] = "admin"
            session["ship_csrf_token"] = "test-ship-token"

    def ship_order(self, client, order_id="8"):
        return client.post(
            "/ship",
            data={"orderId": order_id, "csrf_token": "test-ship-token"},
        )

    @patch("routes.ship.get_connection")
    def test_post_shipment_updates_all_inventory_and_commits(self, get_connection):
        cursor = FakeCursor()
        connection = FakeConnection(cursor)
        get_connection.return_value = connection

        with app.test_client() as client:
            self.sign_in_as_admin(client)
            response = self.ship_order(client)

        self.assertEqual(response.status_code, 200)
        self.assertIn("Shipment Successful", response.get_data(as_text=True))
        self.assertTrue(connection.committed)
        self.assertFalse(connection.rolled_back)
        self.assertIn(
            "UPDLOCK, HOLDLOCK",
            next(
                sql for sql, _ in cursor.executions
                if "SELECT shipmentId FROM shipment" in sql
            ),
        )
        shipment_sql, shipment_parameters = next(
            (sql, params)
            for sql, params in cursor.executions
            if "INSERT INTO shipment" in sql
        )
        self.assertIn("orderId", shipment_sql)
        self.assertEqual(shipment_parameters, ("Shipment for order 8", 8))
        updates = [
            params
            for sql, params in cursor.executions
            if "UPDATE productinventory" in sql
        ]
        self.assertEqual(updates, [(2, 1), (1, 2)])
        self.assertTrue(
            all(
                "UPDLOCK, HOLDLOCK" in sql
                for sql, _ in cursor.executions
                if "SELECT quantity FROM productinventory" in sql
            )
        )

    @patch("routes.ship.get_connection")
    def test_insufficient_inventory_rolls_back_without_partial_updates(
        self, get_connection
    ):
        cursor = FakeCursor(inventory={1: 5, 2: 0})
        connection = FakeConnection(cursor)
        get_connection.return_value = connection

        with app.test_client() as client:
            self.sign_in_as_admin(client)
            response = self.ship_order(client)

        self.assertEqual(response.status_code, 400)
        self.assertIn("Insufficient inventory", response.get_data(as_text=True))
        self.assertFalse(connection.committed)
        self.assertTrue(connection.rolled_back)
        self.assertFalse(
            any("UPDATE productinventory" in sql for sql, _ in cursor.executions)
        )
        self.assertFalse(
            any("INSERT INTO shipment" in sql for sql, _ in cursor.executions)
        )

    @patch("routes.ship.get_connection")
    def test_previously_shipped_order_cannot_be_shipped_again(self, get_connection):
        cursor = FakeCursor(already_shipped=True)
        connection = FakeConnection(cursor)
        get_connection.return_value = connection

        with app.test_client() as client:
            self.sign_in_as_admin(client)
            response = self.ship_order(client)

        self.assertEqual(response.status_code, 409)
        self.assertIn("already been shipped", response.get_data(as_text=True))
        self.assertFalse(connection.committed)
        self.assertFalse(
            any("UPDATE productinventory" in sql for sql, _ in cursor.executions)
        )

    def test_shipping_is_not_triggered_by_get_requests(self):
        with app.test_client() as client:
            response = client.get("/ship?orderId=8")

        self.assertEqual(response.status_code, 405)

    @patch("routes.ship.get_connection")
    def test_expired_ship_form_is_rejected(self, get_connection):
        with app.test_client() as client:
            self.sign_in_as_admin(client)
            response = client.post("/ship", data={"orderId": "8"})

        self.assertEqual(response.status_code, 400)
        self.assertIn("Your form expired", response.get_data(as_text=True))
        get_connection.assert_not_called()


if __name__ == "__main__":
    unittest.main()
