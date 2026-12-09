import unittest
from decimal import Decimal
from unittest.mock import patch

from app import app


class CartDatabase:
    customers = {"player": ("secret", 7)}
    products = {
        1: ("CATAN Base Game", Decimal("44.99")),
        2: ("Dutch Blitz", Decimal("14.99")),
    }

    def __init__(self):
        self.carts = {7: {1: 2}}

    def connect(self):
        return CartConnection(self)


class CartConnection:
    def __init__(self, database):
        self.database = database

    def cursor(self):
        return CartCursor(self.database)

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


class CartCursor:
    def __init__(self, database):
        self.database = database
        self.result = None
        self.rows = []

    def execute(self, query, parameters=None):
        if "SELECT customerId FROM customer WHERE userid = ? AND password = ?" in query:
            username, password = parameters
            customer = self.database.customers.get(username)
            self.result = (customer[1],) if customer and customer[0] == password else None
        elif "SELECT customerId FROM customer WHERE userid = ?" in query:
            (username,) = parameters
            customer = self.database.customers.get(username)
            self.result = (customer[1],) if customer else None
        elif "FROM customerCart AS cc" in query:
            (customer_id,) = parameters
            self.rows = [
                (product_id, *self.database.products[product_id], quantity)
                for product_id, quantity in self.database.carts.get(customer_id, {}).items()
            ]
        elif query.startswith("DELETE FROM customerCart"):
            (customer_id,) = parameters
            self.database.carts[customer_id] = {}
        elif "INSERT INTO customerCart" in query:
            customer_id, product_id, quantity = parameters
            self.database.carts.setdefault(customer_id, {})[product_id] = quantity
        else:
            raise AssertionError(f"Unexpected SQL: {query}")

    def fetchone(self):
        return self.result

    def fetchall(self):
        return self.rows


class CartPersistenceTests(unittest.TestCase):
    def setUp(self):
        app.config.update(TESTING=True)
        self.database = CartDatabase()
        self.storage_connection = patch(
            "routes.cart_storage.get_connection", side_effect=self.database.connect
        )
        self.login_connection = patch(
            "routes.validate_login.get_connection", side_effect=self.database.connect
        )
        self.storage_connection.start()
        self.login_connection.start()
        self.addCleanup(self.storage_connection.stop)
        self.addCleanup(self.login_connection.stop)

    def log_in(self, client):
        return client.post(
            "/validateLogin",
            data={"username": "player", "password": "secret"},
        )

    def test_persisted_cart_restores_after_logout_and_login(self):
        with app.test_client() as client:
            self.log_in(client)
            with client.session_transaction() as session:
                self.assertEqual(session["productList"]["1"]["quantity"], 2)
                self.assertEqual(session["userRole"], "customer")

            response = client.get(
                "/addcart?id=1&name=CATAN%20Base%20Game&price=44.99"
            )
            self.assertEqual(response.status_code, 302)
            self.assertEqual(self.database.carts[7][1], 3)

            client.get("/logout")
            with client.session_transaction() as session:
                self.assertNotIn("productList", session)

            self.log_in(client)
            with client.session_transaction() as session:
                self.assertEqual(session["productList"]["1"]["quantity"], 3)

    def test_guest_cart_merges_into_customer_cart_on_login(self):
        with app.test_client() as client:
            response = client.get(
                "/addcart?id=2&name=Dutch%20Blitz&price=14.99"
            )
            self.assertEqual(response.status_code, 302)
            self.log_in(client)

        self.assertEqual(self.database.carts[7], {1: 2, 2: 1})

    def test_quantity_updates_and_removals_are_persisted(self):
        with app.test_client() as client:
            self.log_in(client)
            with client.session_transaction() as session:
                session["cart_csrf_token"] = "test-token"

            response = client.post(
                "/showcart/update",
                data={
                    "csrf_token": "test-token",
                    "productId": "1",
                    "quantity": "5",
                    "action": "update",
                },
            )
            self.assertEqual(response.status_code, 302)
            self.assertEqual(self.database.carts[7][1], 5)

            response = client.post(
                "/showcart/update",
                data={
                    "csrf_token": "test-token",
                    "productId": "1",
                    "action": "remove",
                },
            )
            self.assertEqual(response.status_code, 302)
            self.assertEqual(self.database.carts[7], {})


if __name__ == "__main__":
    unittest.main()
