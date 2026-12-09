"""Persistence helpers for carts belonging to signed-in customers."""

from flask import session

from db import get_connection


def customer_id_for_session():
    """Return the signed-in customer's database ID, resolving older sessions."""
    customer_id = session.get("authenticatedCustomerId")
    if customer_id is not None:
        return int(customer_id)

    username = session.get("authenticatedUser")
    if username is None:
        return None

    connection = get_connection()
    try:
        cursor = connection.cursor()
        cursor.execute("SELECT customerId FROM customer WHERE userid = ?", (username,))
        row = cursor.fetchone()
        if row is None:
            return None
        customer_id = int(row[0])
        session["authenticatedCustomerId"] = customer_id
        return customer_id
    finally:
        connection.close()


def load_customer_cart(customer_id):
    """Load a customer's cart using current product names and prices."""
    connection = get_connection()
    try:
        cursor = connection.cursor()
        cursor.execute(
            """
            SELECT p.productId, p.productName, p.productPrice, cc.quantity
            FROM customerCart AS cc
            JOIN product AS p ON p.productId = cc.productId
            WHERE cc.customerId = ?
            """,
            (customer_id,),
        )
        return {
            str(product_id): {
                "id": str(product_id),
                "name": name,
                "price": float(price),
                "quantity": int(quantity),
            }
            for product_id, name, price, quantity in cursor.fetchall()
        }
    finally:
        connection.close()


def save_customer_cart(customer_id, cart):
    """Replace a customer's persisted cart atomically."""
    connection = get_connection()
    try:
        cursor = connection.cursor()
        cursor.execute("DELETE FROM customerCart WHERE customerId = ?", (customer_id,))
        for product_id, product in cart.items():
            cursor.execute(
                """
                INSERT INTO customerCart (customerId, productId, quantity)
                VALUES (?, ?, ?)
                """,
                (customer_id, int(product_id), int(product["quantity"])),
            )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
