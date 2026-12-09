import unittest
from decimal import Decimal
from unittest.mock import patch

from app import app


class FakeCursor:
    def __init__(self, products=None):
        self.executions = []
        self.last_query = ""
        self.products = products

    def execute(self, sql, parameters=None):
        self.last_query = sql
        self.executions.append((sql, parameters))

    def fetchall(self):
        if "FROM category" in self.last_query:
            return [(1, "Produce"), (2, "Instant Foods")]
        if self.products is not None:
            return self.products
        return [(23, "Apple", Decimal("2.50"), "Produce", None)]


class FakeConnection:
    def __init__(self, products=None):
        self.cursor_instance = FakeCursor(products)

    def cursor(self):
        return self.cursor_instance

    def close(self):
        pass


class ProductSearchTests(unittest.TestCase):
    def setUp(self):
        app.config.update(TESTING=True)

    @patch("routes.listprod.get_connection")
    def test_search_combines_name_category_price_and_sort_filters(self, get_connection):
        connection = FakeConnection()
        get_connection.return_value = connection

        with app.test_client() as client:
            response = client.get(
                "/listprod?productName=apple&category=1&minPrice=1.00"
                "&maxPrice=3.00&sort=price_asc"
            )

        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn("Apple", html)
        self.assertIn("Produce", html)
        self.assertIn("$2.50", html)
        self.assertIn('class="product-card"', html)
        self.assertIn('src="/static/img/23.jpg"', html)
        self.assertIn('class="product-grid"', html)

        sql, parameters = connection.cursor_instance.executions[1]
        self.assertIn("p.productName LIKE ?", sql)
        self.assertIn("p.categoryId = ?", sql)
        self.assertIn("p.productPrice >= ?", sql)
        self.assertIn("p.productPrice <= ?", sql)
        self.assertIn("ORDER BY p.productPrice ASC", sql)
        self.assertEqual(
            parameters,
            ("%apple%", 1, Decimal("1.00"), Decimal("3.00")),
        )

    @patch("routes.listprod.get_connection")
    def test_rejects_minimum_price_greater_than_maximum(self, get_connection):
        connection = FakeConnection()
        get_connection.return_value = connection

        with app.test_client() as client:
            response = client.get("/listprod?minPrice=10&maxPrice=2")

        self.assertEqual(response.status_code, 400)
        self.assertIn(
            "Minimum price must not exceed maximum price.",
            response.get_data(as_text=True),
        )
        self.assertEqual(len(connection.cursor_instance.executions), 1)

    @patch("routes.listprod.get_connection")
    def test_rejects_unknown_sort_option(self, get_connection):
        connection = FakeConnection()
        get_connection.return_value = connection

        with app.test_client() as client:
            response = client.get("/listprod?sort=productId")

        self.assertEqual(response.status_code, 400)
        self.assertIn("Choose a valid sort option.", response.get_data(as_text=True))
        self.assertEqual(len(connection.cursor_instance.executions), 1)

    @patch("routes.listprod.get_connection")
    def test_empty_results_show_filter_guidance(self, get_connection):
        connection = FakeConnection(products=[])
        get_connection.return_value = connection

        with app.test_client() as client:
            response = client.get("/listprod?productName=missing")

        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn("No matching products", html)
        self.assertIn("Try changing your search terms", html)

    @patch("routes.listprod.get_connection")
    def test_products_without_uploaded_artwork_use_id_named_static_photo(self, get_connection):
        connection = FakeConnection(
            products=[
                (23, "Azul", Decimal("39.99"), "Strategy Games", None)
            ]
        )
        get_connection.return_value = connection

        with app.test_client() as client:
            response = client.get("/listprod")

        html = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn('src="/static/img/23.jpg"', html)
        self.assertNotIn("product-art.svg", html)

    @patch("routes.listprod.get_connection")
    def test_products_without_matching_photo_show_coming_soon_message(self, get_connection):
        connection = FakeConnection(
            products=[
                (9999, "Unillustrated game", Decimal("9.99"), "Strategy Games", None)
            ]
        )
        get_connection.return_value = connection

        with app.test_client() as client:
            response = client.get("/listprod")

        html = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("Photo coming soon", html)
        self.assertNotIn("product-art.svg", html)


if __name__ == "__main__":
    unittest.main()
