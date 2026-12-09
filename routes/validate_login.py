"""Check customer credentials against SQL Server."""

from flask import Blueprint, current_app, redirect, request, session, url_for
from db import get_connection
from routes.cart_storage import load_customer_cart, save_customer_cart

bp = Blueprint("validate_login", __name__)


@bp.post("/validateLogin")
def validate_login():
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    customer_id = None
    had_authenticated_user = session.get("authenticatedUser") is not None

    admin_username = current_app.config["ADMIN_USERNAME"]
    if (
        username
        and password
        and username == admin_username
        and password == current_app.config["ADMIN_PASSWORD"]
    ):
        session.pop("authenticatedCustomerId", None)
        session.pop("productList", None)
        session["authenticatedUser"] = username
        session["userRole"] = "admin"
        session.pop("loginMessage", None)
        return redirect(url_for("index"))

    if username and password and username.casefold() != admin_username.casefold():
        connection = None
        try:
            connection = get_connection()
            cursor = connection.cursor()
            cursor.execute(
                "SELECT customerId FROM customer WHERE userid = ? AND password = ?",
                (username, password),
            )
            row = cursor.fetchone()
            customer_id = int(row[0]) if row is not None else None
        except Exception:
            current_app.logger.exception("Unable to validate customer login")
            if had_authenticated_user:
                session.pop("productList", None)
            session.pop("authenticatedUser", None)
            session.pop("authenticatedCustomerId", None)
            session.pop("userRole", None)
            session["loginMessage"] = "Unable to log in at this time."
            return redirect(url_for("login.login_page"))
        finally:
            if connection is not None:
                connection.close()

    if customer_id is not None:
        try:
            cart = load_customer_cart(customer_id)
            guest_cart = session.get("productList", {})
            if session.get("authenticatedCustomerId") is None and guest_cart:
                for product_id, product in guest_cart.items():
                    if product_id in cart:
                        cart[product_id]["quantity"] += int(product["quantity"])
                    else:
                        cart[product_id] = dict(product)
                save_customer_cart(customer_id, cart)
                cart = load_customer_cart(customer_id)
        except Exception:
            current_app.logger.exception("Unable to load the customer's shopping cart")
            if had_authenticated_user:
                session.pop("productList", None)
            session.pop("authenticatedUser", None)
            session.pop("authenticatedCustomerId", None)
            session.pop("userRole", None)
            session["loginMessage"] = "Unable to log in at this time."
            return redirect(url_for("login.login_page"))

        session["authenticatedUser"] = username
        session["authenticatedCustomerId"] = customer_id
        session["userRole"] = "customer"
        session["productList"] = cart
        session.pop("loginMessage", None)
        return redirect(url_for("index"))

    if had_authenticated_user:
        session.pop("productList", None)
    session.pop("authenticatedUser", None)
    session.pop("authenticatedCustomerId", None)
    session.pop("userRole", None)
    session["loginMessage"] = "Invalid user ID or password."
    return redirect(url_for("login.login_page"))
