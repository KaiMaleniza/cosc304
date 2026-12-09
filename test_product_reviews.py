import unittest
from decimal import Decimal
from unittest.mock import patch

from app import app


PRODUCT_ROW = (
    1,
    "CATAN Base Game",
    Decimal("44.99"),
    "A strategy game.",
    None,
    None,
)


class FakeCursor:
    def __init__(self, review_rows=None, review_summary=(None, 0)):
        self.executions = []
        self.last_query = ""
        self.review_rows = review_rows or []
        self.review_summary = review_summary

    def execute(self, sql, parameters=None):
        self.last_query = sql
        self.executions.append((sql, parameters))

    def fetchone(self):
        if "SELECT productId, productName, productPrice" in self.last_query:
            return PRODUCT_ROW
        if "SELECT AVG(CAST(reviewRating" in self.last_query:
            return self.review_summary
        if "SELECT productId FROM product WHERE productId" in self.last_query:
            return (1,)
        if "SELECT customerId FROM customer" in self.last_query:
            return (7,)
        return None

    def fetchall(self):
        if "FROM review AS r" in self.last_query:
            return self.review_rows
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


class ProductReviewTests(unittest.TestCase):
    def setUp(self):
        app.config.update(TESTING=True)

    @patch("routes.product.get_connection")
    def test_product_page_shows_reviews_and_requires_login_to_write(self, get_connection):
        cursor = FakeCursor(
            review_rows=[
                (5, "2026-12-01", "<script>bad()</script>", "Taylor", "Tester"),
                (4, "2026-11-30", "Good game.", "Sam", "Player"),
            ],
            review_summary=(Decimal("4.50"), 2),
        )
        get_connection.return_value = FakeConnection(cursor)

        with app.test_client() as client:
            response = client.get("/product?id=1")

        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn("4.5 / 5 from 2 reviews", html)
        self.assertIn("Good game.", html)
        self.assertIn("&lt;script&gt;bad()&lt;/script&gt;", html)
        self.assertIn("Log in</a> to leave a review.", html)
        self.assertNotIn("<script>bad()</script>", html)
        self.assertIn("Photo coming soon", html)

    @patch("routes.product.get_connection")
    def test_signed_in_customer_can_submit_a_validated_review(self, get_connection):
        cursor = FakeCursor()
        connection = FakeConnection(cursor)
        get_connection.return_value = connection

        with app.test_client() as client:
            with client.session_transaction() as session:
                session["authenticatedUser"] = "tester"
                session["userRole"] = "customer"
                session["product_review_csrf_token"] = "test-token"
            response = client.post(
                "/product/review",
                data={
                    "productId": "1",
                    "csrf_token": "test-token",
                    "rating": "5",
                    "comment": "Excellent strategy game!",
                },
            )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, "/product?id=1")
        self.assertTrue(connection.committed)
        insert_sql, insert_parameters = cursor.executions[-1]
        self.assertIn("INSERT INTO review", insert_sql)
        self.assertEqual(insert_parameters, (5, 7, 1, "Excellent strategy game!"))

    @patch("routes.product.get_connection")
    def test_rejects_out_of_range_rating_and_keeps_comment(self, get_connection):
        cursor = FakeCursor()
        connection = FakeConnection(cursor)
        get_connection.return_value = connection

        with app.test_client() as client:
            with client.session_transaction() as session:
                session["authenticatedUser"] = "tester"
                session["userRole"] = "customer"
                session["product_review_csrf_token"] = "test-token"
            response = client.post(
                "/product/review",
                data={
                    "productId": "1",
                    "csrf_token": "test-token",
                    "rating": "6",
                    "comment": "Still should not be saved.",
                },
                follow_redirects=True,
            )

        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn("Choose a rating from 1 to 5.", html)
        self.assertIn("Still should not be saved.", html)
        self.assertFalse(connection.committed)
        self.assertFalse(any("INSERT INTO review" in sql for sql, _ in cursor.executions))

    @patch("routes.product.get_connection")
    def test_rejects_invalid_csrf_token(self, get_connection):
        cursor = FakeCursor()
        connection = FakeConnection(cursor)
        get_connection.return_value = connection

        with app.test_client() as client:
            with client.session_transaction() as session:
                session["authenticatedUser"] = "tester"
                session["userRole"] = "customer"
                session["product_review_csrf_token"] = "test-token"
            response = client.post(
                "/product/review",
                data={
                    "productId": "1",
                    "csrf_token": "不正なトークン",
                    "rating": "5",
                    "comment": "Nice game.",
                },
                follow_redirects=True,
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "Your form expired. Reload the product page and try again.",
            response.get_data(as_text=True),
        )
        self.assertFalse(connection.committed)
        self.assertFalse(any("INSERT INTO review" in sql for sql, _ in cursor.executions))

    @patch("routes.product.get_connection")
    def test_rejects_empty_and_overlong_comments(self, get_connection):
        cursor = FakeCursor()
        connection = FakeConnection(cursor)
        get_connection.return_value = connection

        for comment, message in (
            ("   ", "Write a comment before submitting your review."),
            ("x" * 1001, "Reviews must be 1,000 characters or fewer."),
        ):
            with self.subTest(comment_length=len(comment)):
                with app.test_client() as client:
                    with client.session_transaction() as session:
                        session["authenticatedUser"] = "tester"
                        session["userRole"] = "customer"
                        session["product_review_csrf_token"] = "test-token"
                    response = client.post(
                        "/product/review",
                        data={
                            "productId": "1",
                            "csrf_token": "test-token",
                            "rating": "5",
                            "comment": comment,
                        },
                        follow_redirects=True,
                    )

                self.assertEqual(response.status_code, 200)
                self.assertIn(message, response.get_data(as_text=True))

        self.assertFalse(connection.committed)
        self.assertFalse(any("INSERT INTO review" in sql for sql, _ in cursor.executions))

    def test_review_submission_requires_login(self):
        with app.test_client() as client:
            response = client.post(
                "/product/review",
                data={"productId": "1", "rating": "5", "comment": "Nice"},
            )

        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.location)


if __name__ == "__main__":
    unittest.main()
