"""Lab 8 product details with URL and database images."""

import hmac
import secrets
from textwrap import wrap

from flask import Blueprint, Response, current_app, redirect, request, session, url_for
from db import get_connection
from html_utils import escape_html, format_currency, html_page
from routes.auth import require_customer

bp = Blueprint("product", __name__)


@bp.get("/product-art.svg")
def product_art():
    title = request.args.get("title", "Board Game")[:80]
    category = request.args.get("category", "Board Games")[:50]
    title_lines = wrap(title, width=22)[:2] or ["Board Game"]
    if len(wrap(title, width=22)) > 2:
        title_lines[-1] = title_lines[-1][:19] + "..."
    title_svg = "".join(
        f'<text x="240" y="{184 + index * 34}" text-anchor="middle" '
        f'font-size="27" font-weight="700">{escape_html(line)}</text>'
        for index, line in enumerate(title_lines)
    )
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 480 320">
      <rect width="480" height="320" rx="24" fill="#e8f1e9"/>
      <rect x="18" y="18" width="444" height="284" rx="18"
            fill="#174b3a"/>
      <path d="M42 70h396M42 250h396" stroke="#d7edc4"
            stroke-width="2" opacity=".65"/>
      <g fill="#d7edc4" opacity=".9">
        <circle cx="92" cy="111" r="13"/><circle cx="388" cy="111" r="13"/>
        <circle cx="92" cy="220" r="13"/><circle cx="388" cy="220" r="13"/>
      </g>
      <g fill="#ffffff">
        <rect x="208" y="67" width="64" height="42" rx="9"/>
        <circle cx="225" cy="81" r="4"/><circle cx="255" cy="95" r="4"/>
      </g>
      <g fill="#ffffff" font-family="Arial, sans-serif">
        {title_svg}
      </g>
      <text x="240" y="278" text-anchor="middle" fill="#d7edc4"
            font-family="Arial, sans-serif" font-size="15" letter-spacing="2">
        {escape_html(category.upper())}
      </text>
    </svg>"""
    return Response(svg, mimetype="image/svg+xml")


def _review_csrf_token():
    token = session.get("product_review_csrf_token")
    if token is None:
        token = secrets.token_urlsafe(32)
        session["product_review_csrf_token"] = token
    return token


def _render_review_form(product_id, csrf_token, rating, comment, error, notice):
    message = ""
    if error:
        message = f'<p class="review-error" role="alert">{escape_html(error)}</p>'
    elif notice:
        message = f'<p class="review-notice" role="status">{escape_html(notice)}</p>'

    rating_options = '<option value="">Choose a rating</option>'
    for value in range(1, 6):
        selected = " selected" if str(rating) == str(value) else ""
        rating_options += f'<option value="{value}"{selected}>{value} / 5</option>'

    return f"""
        {message}
        <form class="review-form" method="post" action="{url_for('product.submit_review')}">
          <input type="hidden" name="productId" value="{escape_html(product_id)}">
          <input type="hidden" name="csrf_token" value="{escape_html(csrf_token)}">
          <label for="reviewRating">Your rating
            <select id="reviewRating" name="rating" required>{rating_options}</select>
          </label>
          <label for="reviewComment">Your review
            <textarea id="reviewComment" name="comment" maxlength="1000"
                      rows="4" required>{escape_html(comment)}</textarea>
          </label>
          <button type="submit">Submit review</button>
        </form>
    """


def _render_review_section(product_id, summary, review_rows, authenticated_user):
    average_rating, review_count = summary
    if review_count:
        average_text = f"{average_rating:.1f} / 5 from {review_count} reviews"
    else:
        average_text = "No reviews yet"

    reviews_html = ""
    for rating, review_date, comment, first_name, last_name in review_rows:
        author = f"{first_name or ''} {last_name or ''}".strip() or "Customer"
        reviews_html += f"""
          <article class="product-review">
            <div class="review-meta">
              <strong>{escape_html(author)}</strong>
              <span>{escape_html(rating)} / 5</span>
              <time>{escape_html(review_date)}</time>
            </div>
            <p class="review-comment">{escape_html(comment)}</p>
          </article>
        """

    if not reviews_html:
        reviews_html = '<p class="no-reviews">Be the first to review this game.</p>'

    if authenticated_user:
        form_token = _review_csrf_token()
        rating = session.pop("product_review_rating", "")
        comment = session.pop("product_review_comment", "")
        error = session.pop("product_review_error", None)
        notice = session.pop("product_review_notice", None)
        review_form = _render_review_form(
            product_id, form_token, rating, comment, error, notice
        )
    elif session.get("userRole") == "admin":
        review_form = "<p>Customer accounts can submit reviews.</p>"
    else:
        login_url = url_for("login.login_page")
        review_form = (
            f'<p><a href="{escape_html(login_url)}">Log in</a> to leave a review.</p>'
        )

    return f"""
        <section class="review-section" aria-labelledby="reviews-heading">
          <div class="review-section-heading">
            <div>
              <p class="eyebrow">From our customers</p>
              <h2 id="reviews-heading">Customer reviews</h2>
            </div>
            <p class="review-summary">{escape_html(average_text)}</p>
          </div>
          <div class="review-list">{reviews_html}</div>
          <h3>Write a review</h3>
          {review_form}
        </section>
    """


@bp.get("/product")
def product_details():
    product_id_text = request.args.get("id", "")

    try:
        product_id = int(product_id_text)
        if product_id <= 0 or product_id > 2147483647:
            raise ValueError()
    except (TypeError, ValueError):
        return (
            html_page(
                "Invalid Product",
                """
            <h1>Invalid Product</h1>
            <p>The product ID is invalid.</p>
            <p><a href="/listprod">Continue Shopping</a></p>
        """,
            ),
            400,
        )

    connection = None
    try:
        connection = get_connection()
        cursor = connection.cursor()
        cursor.execute(
            """SELECT productId, productName, productPrice, productDesc,
                      productImageURL, productImage
               FROM product WHERE productId = ?""",
            (product_id,),
        )
        row = cursor.fetchone()
        if row is None:
            return (
                html_page(
                    "Product Not Found",
                    """
                <h1>Product Not Found</h1>
                <p>No product exists for that ID.</p>
                <p><a href="/listprod">Continue Shopping</a></p>
            """,
                ),
                404,
            )

        _, name, price, description, image_url, database_image = row
        has_database_image = database_image is not None
        safe_name = escape_html(name)
        safe_description = escape_html(description)
        formatted_price = format_currency(price)

        images = ""
        if image_url:
            image_url = str(image_url).strip()
            if image_url.startswith("http://") or image_url.startswith("https://"):
                src = image_url
            elif image_url.startswith("/"):
                src = image_url
            elif image_url.startswith("static/"):
                src = "/" + image_url
            elif image_url.startswith("img/"):
                src = "/static/" + image_url
            else:
                src = "/static/" + image_url
            images += f'<img src="{escape_html(src)}" alt="{safe_name}"><br>'
        if has_database_image:
            src = url_for("display_image.display_image", id=product_id)
            images += f'<img src="{escape_html(src)}" alt="{safe_name}"><br>'
        if not images:
            art_url = url_for(
                "product.product_art",
                title=name,
                category="Board Games",
            )
            images = (
                f'<img class="product-detail-image" src="{escape_html(art_url)}" '
                f'alt="Illustration for {safe_name}">'
            )

        cart_url = url_for(
            "addcart.add_to_cart",
            id=product_id,
            name=name,
            price=str(price),
        )

        cursor.execute(
            """SELECT AVG(CAST(reviewRating AS DECIMAL(5,2))), COUNT(*)
               FROM review WHERE productId = ?""",
            (product_id,),
        )
        review_summary = cursor.fetchone()
        cursor.execute(
            """SELECT r.reviewRating, r.reviewDate, r.reviewComment,
                      c.firstName, c.lastName
               FROM review AS r
               JOIN customer AS c ON c.customerId = r.customerId
               WHERE r.productId = ?
               ORDER BY r.reviewDate DESC, r.reviewId DESC""",
            (product_id,),
        )
        review_rows = cursor.fetchall()
        review_section = _render_review_section(
            product_id,
            review_summary,
            review_rows,
            (
                session.get("authenticatedUser")
                if session.get("userRole") == "customer"
                else None
            ),
        )

        content = f"""
            <h1>{safe_name}</h1>
            {images}
            <p><strong>Price:</strong> {formatted_price}</p>
            <p>{safe_description or "No description available."}</p>
            <p><a class="button" href="{escape_html(cart_url)}">Add to Cart</a></p>
            {review_section}
            <p><a href="/listprod">Continue Shopping</a> |
               <a href="/">Main Page</a></p>
        """
        return html_page("Product Details", content)
    except Exception:
        current_app.logger.exception("Unable to retrieve product details")
        return (
            html_page(
                "Product Error",
                """
            <h1>Product Error</h1>
            <p>Unable to retrieve product details.</p>
            <p><a href="/listprod">Continue Shopping</a></p>
        """,
            ),
            500,
        )
    finally:
        if connection is not None:
            connection.close()


@bp.post("/product/review")
def submit_review():
    redirect_response = require_customer()
    if redirect_response is not None:
        return redirect_response

    product_id_text = request.form.get("productId", "")
    try:
        product_id = int(product_id_text)
        if product_id <= 0 or product_id > 2147483647:
            raise ValueError()
    except (TypeError, ValueError):
        return (
            html_page(
                "Invalid Product",
                "<h1>Invalid Product</h1><p>The product ID is invalid.</p>",
            ),
            400,
        )

    rating_text = request.form.get("rating", "").strip()
    comment = request.form.get("comment", "").strip()
    error = None
    expected_token = session.get("product_review_csrf_token")
    submitted_token = request.form.get("csrf_token", "")
    if (
        not isinstance(expected_token, str)
        or not submitted_token
        or not hmac.compare_digest(
            expected_token.encode("utf-8"), submitted_token.encode("utf-8")
        )
    ):
        error = "Your form expired. Reload the product page and try again."
    elif rating_text not in {"1", "2", "3", "4", "5"}:
        error = "Choose a rating from 1 to 5."
    elif not comment:
        error = "Write a comment before submitting your review."
    elif len(comment) > 1000:
        error = "Reviews must be 1,000 characters or fewer."

    if error:
        session["product_review_error"] = error
        session["product_review_rating"] = rating_text
        session["product_review_comment"] = comment[:1000]
        return redirect(url_for("product.product_details", id=product_id))

    connection = None
    try:
        connection = get_connection()
        cursor = connection.cursor()
        cursor.execute(
            "SELECT productId FROM product WHERE productId = ?",
            (product_id,),
        )
        if cursor.fetchone() is None:
            return (
                html_page(
                    "Product Not Found",
                    "<h1>Product Not Found</h1><p>No product exists for that ID.</p>",
                ),
                404,
            )

        cursor.execute(
            "SELECT customerId FROM customer WHERE userid = ?",
            (session["authenticatedUser"],),
        )
        customer_row = cursor.fetchone()
        if customer_row is None:
            return (
                html_page(
                    "Review Error",
                    "<h1>Review Error</h1><p>Your customer account could not be found.</p>",
                ),
                403,
            )

        cursor.execute(
            """INSERT INTO review
               (reviewRating, reviewDate, customerId, productId, reviewComment)
               VALUES (?, GETDATE(), ?, ?, ?)""",
            (int(rating_text), customer_row[0], product_id, comment),
        )
        connection.commit()
        session.pop("product_review_csrf_token", None)
        session.pop("product_review_error", None)
        session.pop("product_review_rating", None)
        session.pop("product_review_comment", None)
        session["product_review_notice"] = "Thanks for sharing your review."
        return redirect(url_for("product.product_details", id=product_id))
    except Exception:
        if connection is not None:
            connection.rollback()
        current_app.logger.exception("Unable to save product review")
        session["product_review_error"] = "Unable to save your review right now."
        session["product_review_rating"] = rating_text
        session["product_review_comment"] = comment
        return redirect(url_for("product.product_details", id=product_id))
    finally:
        if connection is not None:
            connection.close()
