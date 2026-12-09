"""Lab 8 customer information for the logged-in customer."""

from flask import Blueprint, current_app, session
from db import get_connection
from html_utils import escape_html, format_currency, html_page
from routes.auth import require_customer

bp = Blueprint("customer", __name__)


@bp.get("/customer")
def customer_information():
    redirect_response = require_customer()
    if redirect_response is not None:
        return redirect_response

    username = session["authenticatedUser"]
    connection = None
    try:
        connection = get_connection()
        cursor = connection.cursor()
        cursor.execute(
            """
            SELECT firstName, lastName, email, phonenum, address,
                   city, state, postalCode, country
            FROM customer
            WHERE userid = ?
        """,
            (username,),
        )
        row = cursor.fetchone()
        if row is None:
            return (
                html_page(
                    "Customer Information",
                    """
                <h1>Customer Information</h1>
                <p>No customer record was found for the logged-in user.</p>
                <p><a href="/">Main Page</a></p>
            """,
                ),
                404,
            )

        cursor.execute(
            """
            SELECT os.orderId, os.orderDate, os.totalAmount,
                   p.productName, op.quantity, op.price
            FROM ordersummary os
            JOIN customer c ON c.customerId = os.customerId
            LEFT JOIN orderproduct op ON op.orderId = os.orderId
            LEFT JOIN product p ON p.productId = op.productId
            WHERE c.userid = ?
            ORDER BY os.orderDate DESC, os.orderId DESC, op.productId
        """,
            (username,),
        )
        order_rows = cursor.fetchall()
        orders = {}
        for (
            order_id,
            order_date,
            total_amount,
            product_name,
            quantity,
            price,
        ) in order_rows:
            order = orders.setdefault(
                order_id,
                {
                    "date": order_date,
                    "total": total_amount,
                    "items": [],
                },
            )
            if product_name is not None:
                order["items"].append((product_name, quantity, price))

        first_name, last_name, email, phone, address, city, state, postal, country = row
        values = (
            ("Name", f"{first_name or ''} {last_name or ''}".strip()),
            ("Email", email),
            ("Phone", phone),
            ("Address", address),
            ("City", city),
            ("State", state),
            ("Postal Code", postal),
            ("Country", country),
        )
        table = "<table border='1' cellpadding='8'><tbody>"
        for label, value in values:
            table += (
                f"<tr><th>{escape_html(label)}</th><td>{escape_html(value)}</td></tr>"
            )
        table += "</tbody></table>"

        history = "<h2>Order History</h2>"
        if not orders:
            history += "<p>You have no orders yet.</p>"
        else:
            for order_id, order in orders.items():
                total = (
                    format_currency(order["total"])
                    if order["total"] is not None
                    else "Not available"
                )
                history += (
                    "<section>"
                    f"<h3>Order #{escape_html(order_id)}</h3>"
                    f"<p><strong>Date:</strong> {escape_html(order['date'])}<br>"
                    f"<strong>Total:</strong> {total}</p>"
                )
                if order["items"]:
                    history += "<ul>"
                    for product_name, quantity, price in order["items"]:
                        item_price = (
                            f"{format_currency(price)} each"
                            if price is not None
                            else "Price unavailable"
                        )
                        history += (
                            f"<li>{escape_html(product_name)} "
                            f"(Quantity: {escape_html(quantity)}) - {item_price}</li>"
                        )
                    history += "</ul>"
                else:
                    history += "<p>No item details are available for this order.</p>"
                history += "</section>"

        account_message = session.pop("account_message", None)
        account_notice = (
            f'<p role="status">{escape_html(account_message)}</p>'
            if account_message
            else ""
        )
        return html_page(
            "Customer Information",
            f"""
            <h1>Customer Information</h1>
            {account_notice}
            <p><a class="button" href="/account">Edit account details</a></p>
            {table}
            {history}
            <p><a href="/">Main Page</a></p>
        """,
        )
    except Exception:
        current_app.logger.exception("Unable to retrieve customer information")
        return (
            html_page(
                "Customer Information",
                """
            <h1>Customer Information</h1>
            <p>Unable to retrieve customer information.</p>
            <p><a href="/">Main Page</a></p>
        """,
            ),
            500,
        )
    finally:
        if connection is not None:
            connection.close()
