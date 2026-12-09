"""Log out while keeping the signed-in customer's cart in the database."""

from flask import Blueprint, redirect, session, url_for

bp = Blueprint("logout", __name__)


@bp.get("/logout")
def log_out():
    session.pop("authenticatedUser", None)
    session.pop("authenticatedCustomerId", None)
    session.pop("userRole", None)
    session.pop("productList", None)
    session.pop("loginMessage", None)
    return redirect(url_for("index"))
