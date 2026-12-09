"""Lab 8 administrator sales report."""

from datetime import date, timedelta
from decimal import Decimal

from flask import Blueprint, current_app, request
from db import get_connection
from html_utils import escape_html, format_currency, html_page
from routes.auth import require_admin

bp = Blueprint("admin", __name__)


def parse_report_dates(start_value, end_value):
    """Validate optional ISO date values and reject an inverted range."""
    start_date = None
    end_date = None
    try:
        if start_value:
            start_date = date.fromisoformat(start_value)
        if end_value:
            end_date = date.fromisoformat(end_value)
    except ValueError:
        return None, None, "Enter valid dates."

    if start_date is not None and end_date is not None and start_date > end_date:
        return None, None, "Start date must be on or before the end date."

    return start_date, end_date, None


def render_bar_chart(rows, aria_label, chart_type, empty_message):
    if not rows:
        return f'<p class="chart-empty">{escape_html(empty_message)}</p>'

    values = [
        max(Decimal(0), Decimal(str(value or 0)))
        for _, value, _ in rows
    ]
    maximum = max(values, default=Decimal(0))
    bars = []
    for (label, _, display_value), value in zip(rows, values):
        width = value * 100 / maximum if maximum else Decimal(0)
        bars.append(f"""
            <div class="report-chart-row" role="listitem">
              <span class="report-chart-label">{escape_html(label)}</span>
              <span class="report-chart-track" aria-hidden="true">
                <span class="report-chart-bar report-chart-bar--{chart_type}"
                      style="width: {width:.2f}%"></span>
              </span>
              <strong class="report-chart-value">{escape_html(display_value)}</strong>
            </div>
        """)

    return (
        f'<div class="report-chart" role="list" aria-label="{escape_html(aria_label)}">'
        + "".join(bars)
        + "</div>"
    )


@bp.get("/admin")
def admin_report():
    redirect_response = require_admin()
    if redirect_response is not None:
        return redirect_response

    start_value = request.args.get("start", "").strip()
    end_value = request.args.get("end", "").strip()
    start_date, end_date, range_error = parse_report_dates(start_value, end_value)

    if range_error:
        return html_page("Administrator Report", f"""
            <h1>Administrator Report</h1>
            <p class="report-error" role="alert">{escape_html(range_error)}</p>
            <p><a href="/admin">Reset date filter</a></p>
        """), 400

    connection = None
    try:
        connection = get_connection()
        cursor = connection.cursor()

        conditions = []
        parameters = []
        if start_date is not None:
            conditions.append("os.orderDate >= ?")
            parameters.append(start_date.isoformat())
        if end_date is not None:
            conditions.append("os.orderDate < ?")
            parameters.append((end_date + timedelta(days=1)).isoformat())

        where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        daily_sales_sql = """
            SELECT YEAR(os.orderDate), MONTH(os.orderDate), DAY(os.orderDate),
                   SUM(os.totalAmount), COUNT(*)
            FROM ordersummary AS os
            %s
            GROUP BY YEAR(os.orderDate), MONTH(os.orderDate), DAY(os.orderDate)
            ORDER BY YEAR(os.orderDate), MONTH(os.orderDate), DAY(os.orderDate)
        """ % where_clause
        if parameters:
            cursor.execute(daily_sales_sql, tuple(parameters))
        else:
            cursor.execute(daily_sales_sql)
        rows = cursor.fetchall()

        summary_sql = f"""
            SELECT SUM(os.totalAmount), COUNT(*)
            FROM ordersummary AS os
            {where_clause}
        """
        if parameters:
            cursor.execute(summary_sql, tuple(parameters))
        else:
            cursor.execute(summary_sql)
        summary_row = cursor.fetchone()
        total_sales = summary_row[0] if summary_row is not None and summary_row[0] is not None else 0
        order_count = summary_row[1] if summary_row is not None else 0

        category_sales_sql = f"""
            SELECT COALESCE(c.categoryName, 'Uncategorized'),
                   SUM(op.quantity * op.price), SUM(op.quantity)
            FROM ordersummary AS os
            JOIN orderproduct AS op ON op.orderId = os.orderId
            JOIN product AS p ON p.productId = op.productId
            LEFT JOIN category AS c ON c.categoryId = p.categoryId
            {where_clause}
            GROUP BY c.categoryName
            ORDER BY SUM(op.quantity * op.price) DESC, c.categoryName
        """
        if parameters:
            cursor.execute(category_sales_sql, tuple(parameters))
        else:
            cursor.execute(category_sales_sql)
        category_rows = cursor.fetchall()

        top_products_sql = f"""
            SELECT TOP (5) p.productName, SUM(op.quantity),
                   SUM(op.quantity * op.price)
            FROM ordersummary AS os
            JOIN orderproduct AS op ON op.orderId = os.orderId
            JOIN product AS p ON p.productId = op.productId
            {where_clause}
            GROUP BY p.productId, p.productName
            ORDER BY SUM(op.quantity) DESC, SUM(op.quantity * op.price) DESC,
                     p.productName
        """
        if parameters:
            cursor.execute(top_products_sql, tuple(parameters))
        else:
            cursor.execute(top_products_sql)
        top_product_rows = cursor.fetchall()

        range_label = "All dates"
        if start_date is not None or end_date is not None:
            range_label = (
                f"{start_date.isoformat() if start_date else 'First available date'}"
                " through "
                f"{end_date.isoformat() if end_date else 'Last available date'}"
            )

        table = """
            <table class="report-table">
                <thead><tr><th scope="col">Order Date</th>
                <th scope="col">Orders</th><th scope="col">Total Sales</th></tr></thead>
                <tbody>
        """
        best_day = None
        best_day_total = None
        daily_chart_rows = []
        for year, month, day, total, count in rows:
            order_date = (
                f"{year:04d}-{month:02d}-{day:02d}"
                if year is not None and month is not None and day is not None
                else "Unknown date"
            )
            day_total = total or 0
            if best_day is None or day_total > best_day_total:
                best_day = order_date
                best_day_total = day_total
            daily_chart_rows.append(
                (order_date, day_total, f"{format_currency(day_total)} · {count} orders")
            )
            table += (
                f"<tr><td>{escape_html(order_date)}</td>"
                f"<td>{escape_html(count)}</td>"
                f"<td>{format_currency(day_total)}</td></tr>"
            )
        table += "</tbody></table>"
        if not rows:
            table = "<p>No orders were found for this date range.</p>"

        category_chart_rows = [
            (
                category,
                revenue or 0,
                f"{format_currency(revenue or 0)} · {units or 0} units",
            )
            for category, revenue, units in category_rows
        ]
        top_product_chart_rows = [
            (
                product_name,
                units or 0,
                f"{units or 0} units · {format_currency(revenue or 0)}",
            )
            for product_name, units, revenue in top_product_rows
        ]
        daily_chart = render_bar_chart(
            daily_chart_rows,
            "Daily sales by date",
            "daily",
            "No daily sales data is available for this date range.",
        )
        category_chart = render_bar_chart(
            category_chart_rows,
            "Sales by product category",
            "category",
            "No category sales data is available for this date range.",
        )
        top_product_chart = render_bar_chart(
            top_product_chart_rows,
            "Top products by units sold",
            "product",
            "No product sales data is available for this date range.",
        )

        average_order_value = total_sales / order_count if order_count else 0
        summary = (
            '<div class="report-summary-grid">'
            f'<article class="report-metric"><h3>Orders</h3>'
            f'<p class="report-metric-value">{escape_html(order_count)}</p></article>'
            f'<article class="report-metric"><h3>Total sales</h3>'
            f'<p class="report-metric-value">{format_currency(total_sales)}</p></article>'
            f'<article class="report-metric"><h3>Average order value</h3>'
            f'<p class="report-metric-value">{format_currency(average_order_value)}</p></article>'
            f'<article class="report-metric"><h3>Best sales day</h3>'
            f'<p class="report-metric-value">{escape_html(best_day or "N/A")}</p>'
            f'<p>{format_currency(best_day_total) if best_day is not None else "No sales"}</p>'
            '</article>'
            "</div>"
        )

        return html_page("Administrator Report", f"""
            <h1>Administrator Report</h1>
            <form class="report-filter-form" method="get" action="/admin">
                <label>Start date:
                    <input type="date" name="start" value="{escape_html(start_value)}">
                </label>
                <label>End date:
                    <input type="date" name="end" value="{escape_html(end_value)}">
                </label>
                <button type="submit">Apply filter</button>
                <a href="/admin">Clear</a>
            </form>
            <section class="report-section">
              <h2>Sales summary ({escape_html(range_label)})</h2>
            {summary}
            </section>
            <div class="report-chart-grid">
              <section class="report-section">
                <h2>Sales over time</h2>
                <p>Daily revenue and order count.</p>
                {daily_chart}
              </section>
              <section class="report-section">
                <h2>Sales by category</h2>
                <p>Revenue from items in each category.</p>
                {category_chart}
              </section>
              <section class="report-section">
                <h2>Top-selling products</h2>
                <p>Ranked by units sold.</p>
                {top_product_chart}
              </section>
            </div>
            <section class="report-section">
              <h2>Daily sales detail</h2>
              {table}
            </section>
            <p><a href="/">Main Page</a></p>
        """)
    except Exception:
        current_app.logger.exception("Unable to generate administrator sales report")
        return html_page("Administrator Report", """
            <h1>Administrator Report</h1>
            <p>Unable to retrieve the daily sales report.</p>
            <p><a href="/">Main Page</a></p>
        """), 500
    finally:
        if connection is not None:
            connection.close()
