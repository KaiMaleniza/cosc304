"""Resolve catalog image URLs and ID-named static product photos."""

from pathlib import Path

from flask import current_app, url_for


def product_image_src(product_id, image_url=None):
    """Return a configured image URL or the matching static ID photo."""
    if image_url:
        image_url = str(image_url).strip()
        if image_url.startswith(("http://", "https://")):
            return image_url
        if image_url.startswith("/static/"):
            image_url = image_url[len("/static/"):]
        elif image_url.startswith("/") and not image_url.startswith("//"):
            return image_url
        if image_url.startswith("static/"):
            image_url = image_url[len("static/"):]
        if not image_url.startswith("//"):
            configured_src = _static_image_src(image_url)
            if configured_src:
                return configured_src

    return _static_image_src(f"img/{int(product_id)}.jpg")


def _static_image_src(filename):
    image_path = Path(filename)
    if image_path.is_absolute() or "\\" in filename or ".." in image_path.parts:
        return None
    if (Path(current_app.static_folder) / image_path).is_file():
        return url_for("static", filename=image_path.as_posix())
    return None
