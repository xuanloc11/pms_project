"""One deterministic HTML renderer for preview and publication snapshots."""

import copy
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from .documents import checksum, validate_document

RENDERER_VERSION = "marketing-4"
ROOT = Path(__file__).resolve().parent
ENV = Environment(
    loader=FileSystemLoader(ROOT / "templates"), autoescape=select_autoescape(("html",))
)


def accent_text_color(color):
    components = [int(color[index : index + 2], 16) / 255 for index in (1, 3, 5)]
    linear = [
        value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
        for value in components
    ]
    luminance = sum(weight * value for weight, value in zip((0.2126, 0.7152, 0.0722), linear))
    return "#000000" if (luminance + 0.05) / 0.05 >= 1.05 / (luminance + 0.05) else "#ffffff"


def render_page(document, public_url, *, image_resolver=None):
    document = validate_document(document)
    css = (ROOT / "static" / "page.css").read_text(encoding="utf-8")
    rendered = copy.deepcopy(document)
    if rendered["brand"].get("accentColor"):
        rendered["brand"]["contrastColor"] = accent_text_color(rendered["brand"]["accentColor"])
    if image_resolver:
        if rendered["brand"].get("logoUrl"):
            rendered["brand"]["logoUrl"] = image_resolver(rendered["brand"]["logoUrl"])
        for section in rendered["sections"]:
            if section["visible"]:
                for content in (section, *section.get("items", [])):
                    if content["imageUrl"]:
                        content["imageUrl"] = image_resolver(content["imageUrl"])
    html = ENV.get_template("page.html").render(page=rendered, canonical=public_url, css=css)
    manifest_hash = checksum(
        {
            "document": document,
            "url": public_url,
            "renderer": RENDERER_VERSION,
            "html": checksum(html),
        }
    )
    return html, manifest_hash


def html_response(html, *, preview=False):
    from flask import Response

    response = Response(html, content_type="text/html; charset=utf-8")
    response.headers["Content-Security-Policy"] = (
        "default-src 'none'; style-src 'unsafe-inline'; img-src data: https: 'self'; "
        "base-uri 'none'; form-action 'none'; frame-ancestors 'self'"
    )
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store" if preview else "no-cache"
    if preview:
        response.headers["X-Robots-Tag"] = "noindex, nofollow, noarchive"
    return response
