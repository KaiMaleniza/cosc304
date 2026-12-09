"""Administrator view and editor for warehouse stock."""

import hmac
import secrets
from decimal import Decimal, InvalidOperation

from flask import Blueprint, current_app, redirect, request, session, url_for

from db import get_connection
from html_utils import escape_html, format_currency, html_page
from routes.auth import require_admin

bp = Blueprint("inventory", __name__)

MAX_INVENTORY_QUANTITY = 2147483647
MAX_INVENTORY_PRICE = Decimal("99999999.99")


def _inventory_csrf_token():
    token = session.get("inventory_csrf_token")
    if token is None:
        token = secrets.token_urlsafe(32)
        session["inventory_csrf_token"] = token
    return token


def _inventory_message():
    message = session.pop("inventory_message", None)
    if message:
        return f'<p class="cart-message" role="status">{escape_html(message)}</p>'
    return ""


@bp.get("/inventory")
def view_inventory():
    redirect_response = require_admin()
    if redirect_response is not None:
        return redirect_response

    connection = None
    try:
        connection = get_connection()
        cursor = connection.cursor()
        cursor.execute(
            """
            SELECT p.productId, p.productName, w.warehouseId, w.warehouseName,
                   pi.quantity, pi.price, p.productPrice
            FROM productinventory AS pi
            JOIN product AS p ON p.productId = pi.productId
            JOIN warehouse AS w ON w.warehouseId = pi.warehouseId
            ORDER BY w.warehouseName, p.productName, p.productId
            """
        )
        rows = cursor.fetchall()
        csrf_token = _inventory_csrf_token()
        table_rows = []
        for product_id, product_name, warehouse_id, warehouse_name, quantity, price, product_price in rows:
            form_id = f"inventory-form-{int(product_id)}-{int(warehouse_id)}"
            table_rows.append(
                f"<tr><td>{escape_html(product_name)}</td>"
                f"<td>{escape_html(warehouse_name)}</td>"
                f"<td>{format_currency(product_price or 0)}</td>"
                "<td>"
                f'<label class="visually-hidden" for="quantity-{int(product_id)}-{int(warehouse_id)}">'
                f'Quantity of {escape_html(product_name)} at {escape_html(warehouse_name)}</label>'
                f'<input id="quantity-{int(product_id)}-{int(warehouse_id)}" '
                f'type="number" form="{form_id}" name="quantity" min="0" '
                f'max="{MAX_INVENTORY_QUANTITY}" value="{int(quantity or 0)}" required>'
                "</td><td>"
                f'<label class="visually-hidden" for="price-{int(product_id)}-{int(warehouse_id)}">'
                f'Inventory price of {escape_html(product_name)} at {escape_html(warehouse_name)}</label>'
                f'<input id="price-{int(product_id)}-{int(warehouse_id)}" '
                f'type="number" form="{form_id}" name="price" min="0" '
                f'max="{MAX_INVENTORY_PRICE}" step="0.01" '
                f'value="{Decimal(str(price or 0)):.2f}" required>'
                f'</td><td><form id="{form_id}" class="inventory-update-form" '
                f'method="post" action="{url_for("inventory.update_inventory")}">'
                f'<input type="hidden" name="csrf_token" value="{escape_html(csrf_token)}">'
                f'<input type="hidden" name="productId" value="{int(product_id)}">'
                f'<input type="hidden" name="warehouseId" value="{int(warehouse_id)}">'
                '</form><button type="submit" form="'
                f'{form_id}">Save</button></td></tr>'
            )

        if table_rows:
            inventory_table = (
                '<table class="inventory-table"><thead><tr>'
                '<th scope="col">Product</th><th scope="col">Warehouse</th>'
                '<th scope="col">Catalog Price</th><th scope="col">Quantity</th>'
                '<th scope="col">Inventory Price</th><th scope="col">Action</th>'
                '</tr></thead><tbody>'
                + "".join(table_rows)
                + "</tbody></table>"
            )
        else:
            inventory_table = "<p>No warehouse inventory records were found.</p>"

        return html_page(
            "Warehouse Inventory",
            _inventory_message()
            + "<h1>Warehouse Inventory</h1>"
            + "<p>Update the quantity on hand and inventory price for each warehouse item.</p>"
            + inventory_table,
        )
    except Exception:
        current_app.logger.exception("Unable to retrieve warehouse inventory")
        return html_page(
            "Inventory Error",
            "<h1>Inventory Error</h1><p>Unable to retrieve warehouse inventory.</p>",
        ), 500
    finally:
        if connection is not None:
            connection.close()


@bp.post("/inventory/update")
def update_inventory():
    redirect_response = require_admin()
    if redirect_response is not None:
        return redirect_response

    expected_token = session.get("inventory_csrf_token")
    submitted_token = request.form.get("csrf_token", "")
    if (
        not isinstance(expected_token, str)
        or not submitted_token
        or not hmac.compare_digest(
            expected_token.encode("utf-8"), submitted_token.encode("utf-8")
        )
    ):
        return html_page(
            "Inventory Update Error",
            '<h1>Inventory Update Error</h1><p role="alert">Your form expired. '
            'Reload inventory and try again.</p><p><a href="/inventory">Return to inventory</a></p>',
        ), 400

    try:
        product_id = int(request.form.get("productId", ""))
        warehouse_id = int(request.form.get("warehouseId", ""))
        quantity = int(request.form.get("quantity", ""))
        price = Decimal(request.form.get("price", "").strip())
        if not (1 <= product_id <= 2147483647):
            raise ValueError()
        if not (1 <= warehouse_id <= 2147483647):
            raise ValueError()
        if not (0 <= quantity <= MAX_INVENTORY_QUANTITY):
            raise ValueError()
        if (
            not price.is_finite()
            or price < 0
            or price > MAX_INVENTORY_PRICE
            or price != price.quantize(Decimal("0.01"))
        ):
            raise ValueError()
    except (InvalidOperation, TypeError, ValueError):
        return html_page(
            "Inventory Update Error",
            '<h1>Inventory Update Error</h1><p role="alert">Enter a quantity from 0 '
            f'to {MAX_INVENTORY_QUANTITY} and a price from $0.00 to '
            f'${MAX_INVENTORY_PRICE:.2f}.</p><p><a href="/inventory">Return to inventory</a></p>',
        ), 400

    connection = None
    try:
        connection = get_connection()
        cursor = connection.cursor()
        cursor.execute(
            """SELECT 1 FROM productinventory WITH (UPDLOCK, HOLDLOCK)
               WHERE productId = ? AND warehouseId = ?""",
            (product_id, warehouse_id),
        )
        if cursor.fetchone() is None:
            connection.rollback()
            return html_page(
                "Inventory Update Error",
                '<h1>Inventory Update Error</h1><p role="alert">That product is not '
                'stocked at the selected warehouse.</p>'
                '<p><a href="/inventory">Return to inventory</a></p>',
            ), 404

        cursor.execute(
            """UPDATE productinventory
               SET quantity = ?, price = ?
               WHERE productId = ? AND warehouseId = ?""",
            (quantity, price, product_id, warehouse_id),
        )
        connection.commit()
        session["inventory_message"] = "Warehouse inventory updated."
        return redirect(url_for("inventory.view_inventory"))
    except Exception:
        if connection is not None:
            connection.rollback()
        current_app.logger.exception("Unable to update warehouse inventory")
        return html_page(
            "Inventory Update Error",
            '<h1>Inventory Update Error</h1><p>Unable to save the inventory changes.</p>'
            '<p><a href="/inventory">Return to inventory</a></p>',
        ), 500
    finally:
        if connection is not None:
            connection.close()
