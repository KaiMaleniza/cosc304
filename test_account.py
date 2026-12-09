import unittest
from unittest.mock import patch

from app import app


PROFILE = (
    "New",
    "Customer",
    "new.customer@example.com",
    None,
    "123 Main Street",
    "Winnipeg",
    "MB",
    "R3B 1A1",
    "Canada",
)


class AccountCursor:
    def __init__(self):
        self.executions = []
        self.result = None
        self.rowcount = 1
        self.username_exists = False

    def execute(self, query, parameters=None):
        self.executions.append((query, parameters))
        if "SELECT customerId FROM customer WHERE userid = ?" in query:
            self.result = (7,) if self.username_exists else None
        elif "OUTPUT INSERTED.customerId" in query:
            self.result = (8,)
        elif "SELECT firstName, lastName, email" in query:
            self.result = PROFILE
        else:
            self.result = None

    def fetchone(self):
        return self.result


class AccountConnection:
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


class AccountTests(unittest.TestCase):
    def setUp(self):
        app.config.update(
            TESTING=True,
            ADMIN_USERNAME="admin",
            ADMIN_PASSWORD="admin",
        )
        self.cursor = AccountCursor()
        self.connection = AccountConnection(self.cursor)
        self.connection_patch = patch(
            "routes.account.get_connection", return_value=self.connection
        )
        self.get_connection = self.connection_patch.start()
        self.addCleanup(self.connection_patch.stop)

    @staticmethod
    def registration_data(csrf_token, **overrides):
        data = {
            "csrf_token": csrf_token,
            "firstName": PROFILE[0],
            "lastName": PROFILE[1],
            "email": PROFILE[2],
            "phonenum": "",
            "address": PROFILE[4],
            "city": PROFILE[5],
            "state": PROFILE[6],
            "postalCode": PROFILE[7],
            "country": PROFILE[8],
            "userid": "newcustomer",
            "password": "securepass1",
            "confirmPassword": "securepass1",
        }
        data.update(overrides)
        return data

    @staticmethod
    def profile_data(csrf_token, **overrides):
        data = {
            "csrf_token": csrf_token,
            "firstName": PROFILE[0],
            "lastName": PROFILE[1],
            "email": PROFILE[2],
            "phonenum": "",
            "address": PROFILE[4],
            "city": PROFILE[5],
            "state": PROFILE[6],
            "postalCode": PROFILE[7],
            "country": PROFILE[8],
        }
        data.update(overrides)
        return data

    def test_registration_form_is_linked_from_login(self):
        client = app.test_client()
        login_html = client.get("/login").get_data(as_text=True)
        self.assertIn('href="/register"', login_html)

        response = client.get("/register")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Create Customer Account", response.get_data(as_text=True))

    def test_registration_creates_customer_and_logs_them_in(self):
        client = app.test_client()
        client.get("/register")
        with client.session_transaction() as session:
            csrf_token = session["register_csrf_token"]

        response = client.post(
            "/register",
            data=self.registration_data(csrf_token),
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, "/customer")
        self.assertTrue(self.connection.committed)
        insert_sql, insert_parameters = next(
            (sql, params)
            for sql, params in self.cursor.executions
            if "INSERT INTO customer" in sql
        )
        self.assertIn("OUTPUT INSERTED.customerId", insert_sql)
        self.assertEqual(
            insert_parameters,
            PROFILE + ("newcustomer", "securepass1"),
        )
        with client.session_transaction() as session:
            self.assertEqual(session["authenticatedCustomerId"], 8)
            self.assertEqual(session["userRole"], "customer")

    def test_registration_carries_guest_cart_into_new_customer_cart(self):
        client = app.test_client()
        client.get("/register")
        with client.session_transaction() as session:
            csrf_token = session["register_csrf_token"]
            session["productList"] = {
                "1": {
                    "id": "1",
                    "name": "CATAN Base Game",
                    "price": 44.99,
                    "quantity": 2,
                }
            }

        response = client.post(
            "/register",
            data=self.registration_data(csrf_token),
        )

        self.assertEqual(response.status_code, 302)
        cart_sql, cart_parameters = self.cursor.executions[-1]
        self.assertIn("INSERT INTO customerCart", cart_sql)
        self.assertEqual(cart_parameters, (8, 1, 2))
        with client.session_transaction() as session:
            self.assertEqual(session["productList"]["1"]["quantity"], 2)

    def test_duplicate_user_id_is_rejected(self):
        self.cursor.username_exists = True
        client = app.test_client()
        client.get("/register")
        with client.session_transaction() as session:
            csrf_token = session["register_csrf_token"]

        response = client.post(
            "/register",
            data=self.registration_data(csrf_token),
        )

        self.assertEqual(response.status_code, 409)
        self.assertIn(
            "already registered",
            response.get_data(as_text=True),
        )
        self.assertFalse(any("INSERT INTO customer" in sql for sql, _ in self.cursor.executions))

    def test_registration_rejects_reserved_user_id_and_mismatched_password(self):
        client = app.test_client()
        client.get("/register")
        with client.session_transaction() as session:
            csrf_token = session["register_csrf_token"]

        for overrides, message in (
            ({"userid": "admin"}, "reserved"),
            ({"confirmPassword": "different"}, "Passwords do not match"),
        ):
            with self.subTest(message=message):
                response = client.post(
                    "/register",
                    data=self.registration_data(csrf_token, **overrides),
                )
                self.assertEqual(response.status_code, 400)
                self.assertIn(message, response.get_data(as_text=True))

        self.get_connection.assert_not_called()

    def test_registration_rejects_invalid_csrf(self):
        response = app.test_client().post(
            "/register",
            data=self.registration_data("invalid"),
        )

        self.assertEqual(response.status_code, 400)
        self.get_connection.assert_not_called()

    def test_account_edit_is_customer_only_and_scoped_to_session_customer(self):
        client = app.test_client()
        with client.session_transaction() as session:
            session["authenticatedUser"] = "customer"
            session["authenticatedCustomerId"] = 42
            session["userRole"] = "customer"

        response = client.get("/account")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Edit Account", response.get_data(as_text=True))
        with client.session_transaction() as session:
            csrf_token = session["account_csrf_token"]

        response = client.post(
            "/account",
            data=self.profile_data(csrf_token, city="Toronto"),
        )

        self.assertEqual(response.status_code, 302)
        update_sql, update_parameters = self.cursor.executions[-1]
        self.assertIn("UPDATE customer", update_sql)
        self.assertIn("WHERE customerId = ?", update_sql)
        self.assertEqual(update_parameters, PROFILE[:5] + ("Toronto",) + PROFILE[6:] + (42,))
        self.assertTrue(self.connection.committed)

    def test_account_edit_rejects_invalid_csrf_and_invalid_email(self):
        client = app.test_client()
        with client.session_transaction() as session:
            session["authenticatedUser"] = "customer"
            session["authenticatedCustomerId"] = 42
            session["userRole"] = "customer"

        bad_csrf = client.post(
            "/account",
            data=self.profile_data("invalid"),
        )
        self.assertEqual(bad_csrf.status_code, 400)

        client.get("/account")
        with client.session_transaction() as session:
            csrf_token = session["account_csrf_token"]
        bad_email = client.post(
            "/account",
            data=self.profile_data(csrf_token, email="not-an-email"),
        )
        self.assertEqual(bad_email.status_code, 400)
        self.assertFalse(any("UPDATE customer" in sql for sql, _ in self.cursor.executions))

    def test_customer_cannot_register_another_account_while_signed_in(self):
        client = app.test_client()
        with client.session_transaction() as session:
            session["authenticatedUser"] = "customer"
            session["userRole"] = "customer"
        self.assertEqual(client.get("/register").status_code, 403)
        self.get_connection.assert_not_called()


if __name__ == "__main__":
    unittest.main()
