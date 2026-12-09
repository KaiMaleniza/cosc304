import unittest
from unittest.mock import patch

from app import app


class AuthenticationRoleTests(unittest.TestCase):
    def setUp(self):
        app.config.update(
            TESTING=True,
            ADMIN_USERNAME="admin",
            ADMIN_PASSWORD="admin",
        )

    @patch("routes.validate_login.get_connection")
    def test_admin_credentials_create_admin_session_without_customer_lookup(
        self, get_connection
    ):
        with app.test_client() as client:
            response = client.post(
                "/validateLogin",
                data={"username": "admin", "password": "admin"},
            )

            self.assertEqual(response.status_code, 302)
            get_connection.assert_not_called()
            with client.session_transaction() as session:
                self.assertEqual(session["authenticatedUser"], "admin")
                self.assertEqual(session["userRole"], "admin")
                self.assertNotIn("authenticatedCustomerId", session)

    def test_admin_cannot_access_customer_only_pages(self):
        with app.test_client() as client:
            with client.session_transaction() as session:
                session["authenticatedUser"] = "admin"
                session["userRole"] = "admin"

            self.assertEqual(client.get("/customer").status_code, 403)
            response = client.post(
                "/product/review",
                data={
                    "productId": "1",
                    "rating": "5",
                    "comment": "Review",
                },
            )
            self.assertEqual(response.status_code, 403)

    def test_customer_cannot_access_admin_only_pages_or_actions(self):
        with app.test_client() as client:
            with client.session_transaction() as session:
                session["authenticatedUser"] = "player"
                session["userRole"] = "customer"

            self.assertEqual(client.get("/admin").status_code, 403)
            self.assertEqual(client.get("/listorder").status_code, 403)
            self.assertEqual(
                client.post("/ship", data={"orderId": "1"}).status_code,
                403,
            )

    def test_navigation_only_shows_links_for_the_signed_in_role(self):
        with app.test_client() as client:
            with client.session_transaction() as session:
                session["authenticatedUser"] = "admin"
                session["userRole"] = "admin"
            admin_html = client.get("/").get_data(as_text=True)
            self.assertIn('href="/admin"', admin_html)
            self.assertIn('href="/listorder"', admin_html)
            self.assertIn('href="/inventory"', admin_html)
            self.assertNotIn('href="/customer"', admin_html)
            self.assertIn('name="csrf_token"', admin_html)

            with client.session_transaction() as session:
                session["authenticatedUser"] = "player"
                session["userRole"] = "customer"
            customer_html = client.get("/").get_data(as_text=True)
            self.assertIn('href="/customer"', customer_html)
            self.assertNotIn('href="/admin"', customer_html)
            self.assertNotIn('href="/listorder"', customer_html)
            self.assertNotIn('href="/inventory"', customer_html)

    def test_legacy_session_must_log_in_again_to_establish_role(self):
        with app.test_client() as client:
            with client.session_transaction() as session:
                session["authenticatedUser"] = "player"
            response = client.get("/customer")
            self.assertEqual(response.status_code, 302)
            self.assertIn("/login", response.location)


if __name__ == "__main__":
    unittest.main()
