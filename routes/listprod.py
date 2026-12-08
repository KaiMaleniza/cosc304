"""Product listing with search, category/price filters, and sorting."""

from decimal import Decimal, InvalidOperation

from flask import Blueprint, current_app, request, url_for
from db import get_connection
from html_utils import escape_html, format_currency, html_page

bp = Blueprint("listprod", __name__)

MAX_FILTER_PRICE = Decimal("99999999.99")
SORT_OPTIONS = {
    "name_asc": ("Name (A to Z)", "p.productName ASC, p.productId ASC"),
    "name_desc": ("Name (Z to A)", "p.productName DESC, p.productId ASC"),
    "price_asc": ("Price (low to high)", "p.productPrice ASC, p.productId ASC"),
    "price_desc": ("Price (high to low)", "p.productPrice DESC, p.productId ASC"),
}


def parse_price_filter(value, label):
    if not value:
        return None, None
    try:
        price = Decimal(value)
    except InvalidOperation:
        return None, f"{label} must be a valid number."
    if not price.is_finite() or price < 0 or price > MAX_FILTER_PRICE:
        return None, f"{label} must be between 0 and {MAX_FILTER_PRICE}."
    return price, None


def render_search_form(name, category_value, min_price, max_price, sort_by, categories):
    category_options = '<option value="">All categories</option>'
    for category_id, category_name in categories:
        selected = " selected" if str(category_id) == category_value else ""
        category_options += (
            f'<option value="{escape_html(category_id)}"{selected}>'
            f"{escape_html(category_name)}</option>"
        )

    sort_options = ""
    for option_value, (label, _) in SORT_OPTIONS.items():
        selected = " selected" if option_value == sort_by else ""
        sort_options += (
            f'<option value="{option_value}"{selected}>'
            f"{escape_html(label)}</option>"
        )

    return f"""
        <section class="product-search-panel" aria-labelledby="product-search-heading">
        <h1 id="product-search-heading">Find products</h1>
        <p class="product-search-intro">
          Search the catalog, narrow by price or category, and choose how results are sorted.
        </p>
        <form class="product-search-form" method="get" action="/listprod"
              aria-label="Product search filters">
          <label>Product name:
            <input type="search" name="productName" placeholder="Search by name"
                   value="{escape_html(name)}">
          </label>
          <label>Category:
            <select name="category">{category_options}</select>
          </label>
          <label>Minimum price:
            <input type="number" name="minPrice" min="0" step="0.01"
                   value="{escape_html(min_price)}">
          </label>
          <label>Maximum price:
            <input type="number" name="maxPrice" min="0" step="0.01"
                   value="{escape_html(max_price)}">
          </label>
          <label>Sort by:
            <select name="sort">{sort_options}</select>
          </label>
          <div class="search-actions">
            <button type="submit">Apply filters</button>
            <a class="clear-filters" href="/listprod">Clear</a>
          </div>
        </form>
        </section>
    """


@bp.get("/listprod")
def list_products():
    name = request.args.get("productName", "").strip()
    category_value = request.args.get("category", "").strip()
    min_price_value = request.args.get("minPrice", "").strip()
    max_price_value = request.args.get("maxPrice", "").strip()
    sort_by = request.args.get("sort", "name_asc")

    validation_error = None
    category_id = None
    if category_value:
        try:
            category_id = int(category_value)
            if category_id <= 0 or category_id > 2147483647:
                raise ValueError()
        except ValueError:
            validation_error = "Choose a valid product category."

    min_price, min_error = parse_price_filter(min_price_value, "Minimum price")
    max_price, max_error = parse_price_filter(max_price_value, "Maximum price")
    if validation_error is None:
        validation_error = min_error or max_error
    if validation_error is None and sort_by not in SORT_OPTIONS:
        validation_error = "Choose a valid sort option."
    if (validation_error is None and min_price is not None and
            max_price is not None and min_price > max_price):
        validation_error = "Minimum price must not exceed maximum price."

    connection = None
    form = ""
    try:
        connection = get_connection()
        cursor = connection.cursor()
        cursor.execute(
            "SELECT categoryId, categoryName FROM category ORDER BY categoryName"
        )
        categories = cursor.fetchall()
        valid_category_ids = {row[0] for row in categories}
        if validation_error is None and category_id is not None and category_id not in valid_category_ids:
            validation_error = "Choose a valid product category."

        form = render_search_form(
            name, category_value, min_price_value, max_price_value,
            sort_by if sort_by in SORT_OPTIONS else "name_asc", categories,
        )
        if validation_error:
            return html_page(
                "Product Search Error",
                form
                + f'<p class="search-error" role="alert">'
                f"{escape_html(validation_error)}</p>",
            ), 400

        conditions = []
        parameters = []
        if name:
            conditions.append("p.productName LIKE ?")
            parameters.append(f"%{name}%")
        if category_id is not None:
            conditions.append("p.categoryId = ?")
            parameters.append(category_id)
        if min_price is not None:
            conditions.append("p.productPrice >= ?")
            parameters.append(min_price)
        if max_price is not None:
            conditions.append("p.productPrice <= ?")
            parameters.append(max_price)

        where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        sql = f"""
            SELECT p.productId, p.productName, p.productPrice, c.categoryName,
                   p.productImageURL
            FROM product p
            LEFT JOIN category c ON c.categoryId = p.categoryId
            {where_clause}
            ORDER BY {SORT_OPTIONS[sort_by][1]}
        """
        if parameters:
            cursor.execute(sql, tuple(parameters))
        else:
            cursor.execute(sql)
        products = cursor.fetchall()

        item_label = "product" if len(products) == 1 else "products"
        content = form + f"""
            <section class="product-results" aria-labelledby="product-list-heading">
              <div class="results-heading">
                <div>
                  <p class="eyebrow">Fresh finds</p>
                  <h2 id="product-list-heading">Product list</h2>
                </div>
                <p class="results-count">{len(products)} {item_label}</p>
              </div>
        """
        if not products:
            content += """
              <div class="empty-state">
                <h3>No matching products</h3>
                <p>Try changing your search terms or clearing some filters.</p>
              </div>
            """
        else:
            content += '<div class="product-grid">'
            for prod_id, prod_name, prod_price, category_name, image_url in products:
                cart_url = url_for(
                    "addcart.add_to_cart", id=prod_id, name=prod_name, price=prod_price
                )
                product_url = url_for("product.product_details", id=prod_id)
                safe_name = escape_html(prod_name)
                image = ""
                if image_url:
                    image_url = str(image_url).strip()
                    if image_url.startswith(("http://", "https://")) or (
                        image_url.startswith("/") and not image_url.startswith("//")
                    ):
                        image_src = image_url
                    elif image_url.startswith("static/"):
                        image_src = "/" + image_url
                    else:
                        image_src = "/static/" + image_url
                    image = (
                        f'<img src="{escape_html(image_src)}" alt="{safe_name}" '
                        'loading="lazy" decoding="async">'
                    )
                else:
                    image_src = url_for(
                        "product.product_art",
                        title=prod_name,
                        category=category_name or "Board Games",
                    )
                    image = (
                        f'<img src="{escape_html(image_src)}" alt="Illustration for '
                        f'{safe_name}" loading="lazy" decoding="async">'
                    )
                content += (
                    '<article class="product-card">'
                    f'<a class="product-image" href="{escape_html(product_url)}" '
                    f'aria-label="View {safe_name}">{image}</a>'
                    '<div class="product-card-content">'
                    '<div class="product-card-meta">'
                    f'<span class="category-pill">'
                    f"{escape_html(category_name or 'Uncategorized')}</span>"
                    f'<span class="product-id">#{escape_html(prod_id)}</span>'
                    "</div>"
                    f'<h3><a href="{escape_html(product_url)}">{safe_name}</a></h3>'
                    '<div class="product-card-footer">'
                    f'<span class="product-price">{format_currency(prod_price)}</span>'
                    f'<a class="button product-add-button" '
                    f'href="{escape_html(cart_url)}" '
                    f'aria-label="Add {safe_name} to cart">Add to cart</a>'
                    "</div></div></article>"
                )
            content += "</div>"
        content += "</section>"

        return html_page("Manhar and Kai's Games", content)
    except Exception:
        current_app.logger.exception("Unable to list products")
        return html_page(
            "Product Search Error",
            (form or "<h1>Product Search Error</h1>")
            + "<p>Unable to search products.</p>",
        ), 500
    finally:
        if connection is not None:
            connection.close()
