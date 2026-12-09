"""Display and update the guest or signed-in customer's shopping cart."""

import hmac
import secrets
from decimal import Decimal
from flask import Blueprint, redirect, request, session, url_for
from html_utils import escape_html, format_currency, html_page
from routes.cart_storage import customer_id_for_session, save_customer_cart

bp = Blueprint("showcart", __name__)

MAX_CART_QUANTITY = 2147483647


def _cart_csrf_token():
    token = session.get("cart_csrf_token")
    if token is None:
        token = secrets.token_urlsafe(32)
        session["cart_csrf_token"] = token
    return token


def _cart_message():
    message = session.pop("cart_message", None)
    if message:
        return f'<p class="cart-message" role="status">{escape_html(message)}</p>'
    return ""


@bp.get("/showcart")
def show_cart():
    products = list(session.get("productList", {}).values())
    message = _cart_message()
    if not products:
        return html_page(
            "Your Shopping Cart",
            message + "<h1>Your shopping cart is empty!</h1>"
            '<p><a href="/listprod">Continue Shopping</a></p>',
        )

    total = Decimal("0.00")
    rows = []
    csrf_token = _cart_csrf_token()
    for product in products:
        product_id = escape_html(product["id"])
        subtotal = Decimal(str(product["price"])) * int(product["quantity"])
        total += subtotal
        rows.append(
            f"<tr><td>{product_id}</td>"
            f"<td>{escape_html(product['name'])}</td>"
            f'<td><form class="cart-update-form" method="post" '
            f'action="{url_for("showcart.update_cart")}">'
            f'<input type="hidden" name="csrf_token" value="{escape_html(csrf_token)}">'
            f'<input type="hidden" name="productId" value="{product_id}">'
            f'<input type="number" name="quantity" min="1" '
            f'max="{MAX_CART_QUANTITY}" value="{int(product["quantity"])}" '
            f'aria-label="Quantity for {escape_html(product["name"])}" required>'
            '<button type="submit" name="action" value="update">Update</button>'
            "</form></td>"
            f"<td>{format_currency(product['price'])}</td>"
            f"<td>{format_currency(subtotal)}</td>"
            f'<td><form method="post" action="{url_for("showcart.update_cart")}">'
            f'<input type="hidden" name="csrf_token" value="{escape_html(csrf_token)}">'
            f'<input type="hidden" name="productId" value="{product_id}">'
            '<button class="button-secondary" type="submit" name="action" '
            'value="remove">Remove</button></form></td></tr>'
        )

    return html_page(
        "Your Shopping Cart",
        message + "<h1>Your Shopping Cart</h1>"
        '<table class="cart-table"><thead><tr><th scope="col">Product ID</th>'
        '<th scope="col">Product Name</th><th scope="col">Quantity</th>'
        '<th scope="col">Price</th><th scope="col">Subtotal</th>'
        '<th scope="col">Actions</th></tr></thead><tbody>'
        + "".join(rows)
        + '<tr><td colspan="5"><strong>Order Total</strong></td>'
        + f"<td>{format_currency(total)}</td></tr></tbody></table>"
        + '<h2><a href="/checkout">Check Out</a></h2>'
        + '<p><a href="/listprod">Continue Shopping</a></p>',
    )


@bp.post("/showcart/update")
def update_cart():
    expected_token = session.get("cart_csrf_token")
    submitted_token = request.form.get("csrf_token", "")
    if (
        not isinstance(expected_token, str)
        or not submitted_token
        or not hmac.compare_digest(
            expected_token.encode("utf-8"), submitted_token.encode("utf-8")
        )
    ):
        return (
            html_page(
                "Shopping Cart",
                '<h1>Shopping Cart</h1><p role="alert">Your cart form expired. '
                'Reload the cart and try again.</p><p><a href="/showcart">Return to cart</a></p>',
            ),
            400,
        )

    product_id = request.form.get("productId", "")
    action = request.form.get("action", "")
    cart = dict(session.get("productList", {}))
    if product_id not in cart:
        session["cart_message"] = "That item is no longer in your cart."
        return redirect(url_for("showcart.show_cart"))

    if action == "remove":
        cart.pop(product_id)
        session["cart_message"] = "Item removed from your cart."
    elif action == "update":
        quantity_text = request.form.get("quantity", "")
        try:
            quantity = int(quantity_text)
            if quantity < 1 or quantity > MAX_CART_QUANTITY:
                raise ValueError()
        except (TypeError, ValueError):
            session["cart_message"] = f"Enter a quantity from 1 to {MAX_CART_QUANTITY}."
            return redirect(url_for("showcart.show_cart"))

        product = dict(cart[product_id])
        product["quantity"] = quantity
        cart[product_id] = product
        session["cart_message"] = "Cart quantity updated."
    else:
        session["cart_message"] = "Choose a valid cart action."
        return redirect(url_for("showcart.show_cart"))

    customer_id = customer_id_for_session()
    if customer_id is not None:
        save_customer_cart(customer_id, cart)
    session["productList"] = cart
    return redirect(url_for("showcart.show_cart"))
