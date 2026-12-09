"""Role-specific access guards for customer and administrator pages."""

from flask import abort, redirect, session, url_for


def _require_role(role):
    if session.get("authenticatedUser") is None:
        session["loginMessage"] = "Please log in to access that page."
        return redirect(url_for("login.login_page"))
    current_role = session.get("userRole")
    if current_role not in {"customer", "admin"}:
        session.pop("authenticatedUser", None)
        session.pop("authenticatedCustomerId", None)
        session.pop("userRole", None)
        session["loginMessage"] = "Please log in again to access that page."
        return redirect(url_for("login.login_page"))
    if current_role != role:
        abort(403)
    return None


def require_customer():
    """Require a signed-in customer account."""
    return _require_role("customer")


def require_admin():
    """Require a signed-in administrator account."""
    return _require_role("admin")
