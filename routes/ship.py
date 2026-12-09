"""Process an order as an all-or-nothing, one-time shipment."""

import hmac
import secrets

from flask import Blueprint, current_app, request, session
from db import get_connection
from html_utils import escape_html, html_page
from routes.auth import require_admin

bp = Blueprint("ship", __name__)


def ship_csrf_token():
    token = session.get("ship_csrf_token")
    if token is None:
        token = secrets.token_urlsafe(32)
        session["ship_csrf_token"] = token
    return token


def valid_ship_csrf_token():
    expected = session.get("ship_csrf_token")
    submitted = request.form.get("csrf_token", "")
    return (
        isinstance(expected, str)
        and bool(submitted)
        and hmac.compare_digest(expected.encode("utf-8"), submitted.encode("utf-8"))
    )


@bp.post("/ship")
def ship_order():
    redirect_response = require_admin()
    if redirect_response is not None:
        return redirect_response
    if not valid_ship_csrf_token():
        return html_page(
            "Shipment Processing",
            '<h1>Process Shipment</h1><p role="alert">Your form expired. '
            'Return to the order list and try again.</p>'
            '<p><a href="/listorder">Back to all orders</a></p>',
        ), 400

    raw_order_id = request.form.get("orderId", "")

    try:
        order_id = int(raw_order_id)
        if order_id <= 0 or order_id > 2147483647:
            raise ValueError()
    except (TypeError, ValueError):
        return html_page("Shipment Processing", """
            <h1>Process Shipment</h1>
            <p>Invalid order ID.</p>
            <p><a href="/listorder">Back to all orders</a></p>
        """), 400

    connection = None
    try:
        connection = get_connection()
        cursor = connection.cursor()
        cursor.execute(
            """SELECT shipmentId FROM shipment WITH (UPDLOCK, HOLDLOCK)
               WHERE orderId = ?""",
            (order_id,),
        )
        if cursor.fetchone() is not None:
            connection.rollback()
            return html_page("Shipment Processing", f"""
                <h1>Order Already Shipped</h1>
                <p>Order {escape_html(order_id)} has already been shipped.</p>
                <p><a href="/listorder">Back to all orders</a></p>
            """), 409

        cursor.execute(
            "SELECT productId, quantity FROM orderproduct WHERE orderId = ?",
            (order_id,),
        )
        items = cursor.fetchall()
        if not items:
            connection.rollback()
            return html_page("Shipment Processing", f"""
                <h1>Process Shipment</h1>
                <p>No order was found for order ID {escape_html(order_id)}.</p>
                <p><a href="/listorder">Back to all orders</a></p>
            """), 404

        inventory_updates = []
        for product_id, ordered_quantity in items:
            if ordered_quantity is None or ordered_quantity <= 0:
                connection.rollback()
                return html_page("Shipment Processing", f"""
                    <h1>Process Shipment</h1>
                    <p>Invalid quantity for product {escape_html(product_id)}.</p>
                    <p><a href="/listorder">Back to all orders</a></p>
                """), 400

            cursor.execute(
                """SELECT quantity FROM productinventory WITH (UPDLOCK, HOLDLOCK)
                   WHERE productId = ? AND warehouseId = 1""",
                (product_id,),
            )
            inventory = cursor.fetchone()
            if inventory is None:
                connection.rollback()
                return html_page("Shipment Processing", f"""
                    <h1>Process Shipment</h1>
                    <p>Insufficient inventory for product {escape_html(product_id)}.</p>
                    <p><a href="/listorder">Back to all orders</a></p>
                """), 400

            available = inventory[0]
            if available is None or available < ordered_quantity:
                connection.rollback()
                return html_page("Shipment Processing", f"""
                    <h1>Process Shipment</h1>
                    <p>Insufficient inventory for product {escape_html(product_id)}:
                       ordered {escape_html(ordered_quantity)}, but only
                       {escape_html(available or 0)} available.</p>
                    <p><a href="/listorder">Back to all orders</a></p>
                """), 400

            inventory_updates.append((product_id, ordered_quantity))

        cursor.execute(
            """INSERT INTO shipment
               (shipmentDate, shipmentDesc, warehouseId, orderId)
               VALUES (GETDATE(), ?, 1, ?)""",
            (f"Shipment for order {order_id}", order_id),
        )

        for product_id, ordered_quantity in inventory_updates:
            cursor.execute(
                """UPDATE productinventory
                   SET quantity = quantity - ?
                   WHERE productId = ? AND warehouseId = 1""",
                (ordered_quantity, product_id),
            )

        connection.commit()
        return html_page("Shipment Processing", f"""
            <h1>Shipment Successful</h1>
            <p>Order {escape_html(order_id)} was shipped from warehouse 1.</p>
            <p><a href="/listorder">Back to all orders</a></p>
        """)
    except Exception:
        if connection is not None:
            connection.rollback()
        current_app.logger.exception("Unable to process shipment")
        return html_page("Shipment Processing", """
            <h1>Process Shipment</h1>
            <p>Unable to process the shipment. No inventory changes were saved.</p>
            <p><a href="/listorder">Back to all orders</a></p>
        """), 500
    finally:
        if connection is not None:
            connection.close()
