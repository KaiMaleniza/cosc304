import unittest

from app import app


class CartUpdateTests(unittest.TestCase):
    def setUp(self):
        app.config.update(TESTING=True)
        self.client = app.test_client()
        with self.client.session_transaction() as session:
            session["productList"] = {
                "1": {
                    "id": "1",
                    "name": "CATAN Base Game",
                    "price": 44.99,
                    "quantity": 2,
                },
                "2": {
                    "id": "2",
                    "name": "Dutch Blitz",
                    "price": 14.99,
                    "quantity": 1,
                },
            }
            session["cart_csrf_token"] = "test-cart-token"

    def cart(self):
        with self.client.session_transaction() as session:
            return dict(session.get("productList", {}))

    def submit(self, **data):
        return self.client.post(
            "/showcart/update",
            data={"csrf_token": "test-cart-token", **data},
        )

    def test_cart_displays_quantity_controls_and_remove_action(self):
        response = self.client.get("/showcart")

        html = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn('name="quantity" min="1"', html)
        self.assertIn('value="2"', html)
        self.assertIn('value="update">Update', html)
        self.assertIn('value="remove">Remove', html)
        self.assertIn("$104.97", html)

    def test_update_changes_quantity_and_total(self):
        response = self.submit(
            productId="1",
            quantity="3",
            action="update",
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.cart()["1"]["quantity"], 3)
        response = self.client.get("/showcart")
        html = response.get_data(as_text=True)
        self.assertIn("Cart quantity updated.", html)
        self.assertIn("$149.96", html)

    def test_remove_deletes_only_selected_item(self):
        response = self.submit(productId="1", action="remove")

        self.assertEqual(response.status_code, 302)
        cart = self.cart()
        self.assertNotIn("1", cart)
        self.assertIn("2", cart)
        html = self.client.get("/showcart").get_data(as_text=True)
        self.assertIn("Item removed from your cart.", html)
        self.assertNotIn("CATAN Base Game", html)

    def test_rejects_nonpositive_or_noninteger_quantities(self):
        for quantity in ("0", "-1", "1.5", "not-a-number", "2147483648"):
            with self.subTest(quantity=quantity):
                response = self.submit(
                    productId="1",
                    quantity=quantity,
                    action="update",
                )
                self.assertEqual(response.status_code, 302)
                self.assertEqual(self.cart()["1"]["quantity"], 2)
                html = self.client.get("/showcart").get_data(as_text=True)
                self.assertIn("Enter a quantity from 1 to", html)

    def test_rejects_invalid_csrf_token_without_changing_cart(self):
        response = self.client.post(
            "/showcart/update",
            data={
                "csrf_token": "wrong-token",
                "productId": "1",
                "quantity": "9",
                "action": "update",
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn(
            "Your cart form expired",
            response.get_data(as_text=True),
        )
        self.assertEqual(self.cart()["1"]["quantity"], 2)

    def test_empty_cart_after_last_item_is_removed(self):
        self.submit(productId="1", action="remove")
        response = self.submit(productId="2", action="remove")

        self.assertEqual(response.status_code, 302)
        html = self.client.get("/showcart").get_data(as_text=True)
        self.assertIn("Your shopping cart is empty!", html)
        self.assertIn("Continue Shopping", html)


if __name__ == "__main__":
    unittest.main()
