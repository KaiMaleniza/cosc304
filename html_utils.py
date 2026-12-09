"""Small HTML helpers. Full template engines are not required for this lab."""

from decimal import Decimal
from html import escape

from flask import has_request_context, session


def escape_html(value):
    return escape("" if value is None else str(value), quote=True)


def format_currency(value):
    return f"${Decimal(str(value)):.2f}"


def html_page(title, body):
    user_role = session.get("userRole") if has_request_context() else None
    role_links = ""
    if user_role == "admin":
        role_links = (
            '<a href="/listorder">All Orders</a>'
            '<a href="/admin">Admin Report</a>'
            '<a href="/inventory">Warehouse Inventory</a>'
        )
    elif user_role == "customer":
        role_links = (
            '<a href="/customer">Customer Information</a>'
            '<a href="/account">Edit Account</a>'
        )
    login_link = (
        '<a href="/logout">Log out</a>'
        if has_request_context() and session.get("authenticatedUser")
        else '<a href="/login">Log in</a>'
    )
    return f"""<!DOCTYPE html>
    <html lang="en">
      <head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <title>{escape_html(title)}</title>
        <link rel="stylesheet" href="/static/style.css">
      </head>
      <body>
        <header class="site-header">
          <div class="header-inner">
            <a class="brand" href="/">Manhar and Kai's Games</a>
            <nav class="site-nav" aria-label="Primary navigation">
              <a href="/">Home</a>
              <a href="/listprod">Shop</a>
              <a href="/showcart">Cart</a>
              {role_links}
              {login_link}
            </nav>
          </div>
        </header>
        <main class="page-content">{body}</main>
        <footer class="site-footer">Manhar and Kai's Games</footer>
      </body>
    </html>"""
