"""Customer registration and profile editing."""

import hmac
import re
import secrets

import pyodbc
from flask import Blueprint, current_app, redirect, request, session, url_for

from db import get_connection
from html_utils import escape_html, html_page
from routes.auth import require_customer

bp = Blueprint("account", __name__)

PROFILE_FIELDS = (
    ("firstName", "First name", 40, True, "text"),
    ("lastName", "Last name", 40, True, "text"),
    ("email", "Email", 50, True, "email"),
    ("phonenum", "Phone", 20, False, "tel"),
    ("address", "Address", 50, True, "text"),
    ("city", "City", 40, True, "text"),
    ("state", "State / Province", 20, True, "text"),
    ("postalCode", "Postal code", 20, True, "text"),
    ("country", "Country", 40, True, "text"),
)


def _csrf_token(key):
    token = session.get(key)
    if token is None:
        token = secrets.token_urlsafe(32)
        session[key] = token
    return token


def _csrf_valid(key):
    expected = session.get(key)
    submitted = request.form.get("csrf_token", "")
    return (
        isinstance(expected, str)
        and bool(submitted)
        and hmac.compare_digest(expected.encode("utf-8"), submitted.encode("utf-8"))
    )


def _profile_from_form(form):
    profile = {}
    for field, label, max_length, required, _input_type in PROFILE_FIELDS:
        value = form.get(field, "").strip()
        if required and not value:
            return None, f"{label} is required."
        if len(value) > max_length:
            return None, f"{label} must be {max_length} characters or fewer."
        profile[field] = value or None

    email = profile["email"]
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email or ""):
        return None, "Enter a valid email address."
    return profile, None


def _render_profile_fields(profile):
    fields = []
    for field, label, max_length, required, input_type in PROFILE_FIELDS:
        required_attr = " required" if required else ""
        fields.append(
            f'<label for="{field}">{escape_html(label)}'
            f'<input id="{field}" name="{field}" type="{input_type}" '
            f'maxlength="{max_length}" value="{escape_html(profile.get(field) or "")}"'
            f'{required_attr}></label>'
        )
    return "\n".join(fields)


def _render_registration(message="", values=None):
    values = values or {}
    error = f'<p class="report-error" role="alert">{escape_html(message)}</p>' if message else ""
    return html_page(
        "Create Customer Account",
        f"""
        <h1>Create Customer Account</h1>
        {error}
        <form method="post" action="{url_for('account.register')}">
          <input type="hidden" name="csrf_token"
                 value="{escape_html(_csrf_token('register_csrf_token'))}">
          {_render_profile_fields(values)}
          <label for="userid">User ID
            <input id="userid" name="userid" type="text" maxlength="20"
                   value="{escape_html(values.get('userid', ''))}" required>
          </label>
          <label for="password">Password
            <input id="password" name="password" type="password" minlength="8"
                   maxlength="30" autocomplete="new-password" required>
          </label>
          <label for="confirmPassword">Confirm password
            <input id="confirmPassword" name="confirmPassword" type="password"
                   minlength="8" maxlength="30" autocomplete="new-password" required>
          </label>
          <button type="submit">Create account</button>
        </form>
        <p><a href="{url_for('login.login_page')}">Already have an account? Log in</a></p>
        """,
    )


def _render_account_editor(profile, message=""):
    notice = f'<p role="status">{escape_html(message)}</p>' if message else ""
    return html_page(
        "Edit Customer Account",
        f"""
        <h1>Edit Account</h1>
        {notice}
        <p>User ID: <strong>{escape_html(session.get('authenticatedUser'))}</strong>
           (login credentials cannot be changed here)</p>
        <form method="post" action="{url_for('account.edit_account')}">
          <input type="hidden" name="csrf_token"
                 value="{escape_html(_csrf_token('account_csrf_token'))}">
          {_render_profile_fields(profile)}
          <button type="submit">Save changes</button>
        </form>
        <p><a href="{url_for('customer.customer_information')}">Back to customer information</a></p>
        """,
    )


@bp.get("/register")
def registration_form():
    if session.get("authenticatedUser") is not None:
        return html_page(
            "Customer Registration",
            '<h1>Customer Registration</h1><p>You are already signed in. '
            '<a href="/logout">Log out</a> before creating another account.</p>',
        ), 403
    return _render_registration()


@bp.post("/register")
def register():
    if session.get("authenticatedUser") is not None:
        return html_page(
            "Customer Registration",
            '<h1>Customer Registration</h1><p>You are already signed in. '
            '<a href="/logout">Log out</a> before creating another account.</p>',
        ), 403
    if not _csrf_valid("register_csrf_token"):
        return html_page(
            "Registration Error",
            '<h1>Registration Error</h1><p role="alert">Your form expired. Reload '
            'registration and try again.</p><p><a href="/register">Register</a></p>',
        ), 400

    profile, profile_error = _profile_from_form(request.form)
    username = request.form.get("userid", "").strip()
    password = request.form.get("password", "")
    confirm_password = request.form.get("confirmPassword", "")
    values = {field: request.form.get(field, "") for field, *_ in PROFILE_FIELDS}
    values["userid"] = username

    error = profile_error
    if error is None and (not username or len(username) > 20):
        error = "User ID is required and must be 20 characters or fewer."
    if (
        error is None
        and username.casefold() == current_app.config["ADMIN_USERNAME"].casefold()
    ):
        error = "That user ID is reserved."
    if error is None and len(password) < 8:
        error = "Password must be at least 8 characters."
    if error is None and len(password) > 30:
        error = "Password must be 30 characters or fewer."
    if error is None and password != confirm_password:
        error = "Passwords do not match."
    if error:
        return _render_registration(error, values), 400

    connection = None
    try:
        connection = get_connection()
        cursor = connection.cursor()
        cursor.execute("SELECT customerId FROM customer WHERE userid = ?", (username,))
        if cursor.fetchone() is not None:
            return _render_registration("That user ID is already registered.", values), 409

        cursor.execute(
            """
            INSERT INTO customer
                (firstName, lastName, email, phonenum, address, city, state,
                 postalCode, country, userid, password)
            OUTPUT INSERTED.customerId
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            tuple(profile[field] for field, *_ in PROFILE_FIELDS)
            + (username, password),
        )
        row = cursor.fetchone()
        if row is None:
            raise RuntimeError("Customer creation did not return a customer ID.")
        customer_id = int(row[0])
        guest_cart = session.get("productList", {})
        for product_id, product in guest_cart.items():
            cursor.execute(
                """
                INSERT INTO customerCart (customerId, productId, quantity)
                VALUES (?, ?, ?)
                """,
                (customer_id, int(product_id), int(product["quantity"])),
            )
        connection.commit()

        session["authenticatedUser"] = username
        session["authenticatedCustomerId"] = customer_id
        session["userRole"] = "customer"
        session["productList"] = guest_cart
        session.pop("register_csrf_token", None)
        return redirect(url_for("customer.customer_information"))
    except pyodbc.IntegrityError:
        if connection is not None:
            connection.rollback()
        return _render_registration("That user ID is already registered.", values), 409
    except Exception:
        if connection is not None:
            connection.rollback()
        current_app.logger.exception("Unable to create customer account")
        return html_page(
            "Registration Error",
            '<h1>Registration Error</h1><p>Unable to create your account right now.</p>'
            '<p><a href="/register">Return to registration</a></p>',
        ), 500
    finally:
        if connection is not None:
            connection.close()


@bp.get("/account")
def account_editor():
    redirect_response = require_customer()
    if redirect_response is not None:
        return redirect_response

    connection = None
    try:
        connection = get_connection()
        cursor = connection.cursor()
        cursor.execute(
            """SELECT firstName, lastName, email, phonenum, address,
                      city, state, postalCode, country
               FROM customer WHERE customerId = ?""",
            (session["authenticatedCustomerId"],),
        )
        row = cursor.fetchone()
        if row is None:
            return html_page(
                "Account Not Found",
                '<h1>Account Not Found</h1><p>Your customer account could not be found.</p>',
            ), 404
        profile = {
            field: value
            for (field, *_), value in zip(PROFILE_FIELDS, row)
        }
        message = session.pop("account_message", "")
        return _render_account_editor(profile, message)
    except Exception:
        current_app.logger.exception("Unable to retrieve customer account for editing")
        return html_page(
            "Account Error",
            "<h1>Account Error</h1><p>Unable to retrieve your account information.</p>",
        ), 500
    finally:
        if connection is not None:
            connection.close()


@bp.post("/account")
def edit_account():
    redirect_response = require_customer()
    if redirect_response is not None:
        return redirect_response
    if not _csrf_valid("account_csrf_token"):
        return html_page(
            "Account Update Error",
            '<h1>Account Update Error</h1><p role="alert">Your form expired. Reload '
            'your account page and try again.</p><p><a href="/account">Edit account</a></p>',
        ), 400

    profile, error = _profile_from_form(request.form)
    if error:
        return html_page(
            "Account Update Error",
            f'<h1>Account Update Error</h1><p role="alert">{escape_html(error)}</p>'
            '<p><a href="/account">Return to your account</a></p>',
        ), 400

    connection = None
    try:
        connection = get_connection()
        cursor = connection.cursor()
        cursor.execute(
            """
            UPDATE customer
            SET firstName = ?, lastName = ?, email = ?, phonenum = ?,
                address = ?, city = ?, state = ?, postalCode = ?, country = ?
            WHERE customerId = ?
            """,
            tuple(profile[field] for field, *_ in PROFILE_FIELDS)
            + (session["authenticatedCustomerId"],),
        )
        if cursor.rowcount == 0:
            connection.rollback()
            return html_page(
                "Account Not Found",
                '<h1>Account Not Found</h1><p>Your customer account could not be found.</p>',
            ), 404
        connection.commit()
        session["account_message"] = "Your account details were updated."
        return redirect(url_for("account.account_editor"))
    except Exception:
        if connection is not None:
            connection.rollback()
        current_app.logger.exception("Unable to update customer account")
        return html_page(
            "Account Update Error",
            "<h1>Account Update Error</h1><p>Unable to save your account changes.</p>",
        ), 500
    finally:
        if connection is not None:
            connection.close()
