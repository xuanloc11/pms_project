"""GET tới origin chỉ định, không theo chuyển hướng."""

import argparse
import json
from datetime import UTC, datetime
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from urllib.parse import urlsplit

HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "same-site",
    "Strict-Transport-Security": "max-age=31536000",
    "Cache-Control": "no-store",
}


def origin(value):
    u = urlsplit(value)
    if (
        not u.hostname
        or u.username is not None
        or u.path not in ("", "/")
        or u.query
        or u.fragment
        or not (u.scheme == "https" or (u.scheme == "http" and u.hostname in {"127.0.0.1", "::1"}))
    ):
        raise ValueError("Cần origin HTTPS, không chứa thông tin đăng nhập")
    if u.port == 0:
        raise ValueError("Sai cổng")
    return u


def probe(u, path):
    secure = u.scheme == "https"
    conn = (HTTPSConnection if secure else HTTPConnection)(u.hostname, u.port, timeout=10)
    row = dict(url=f"{u.scheme}://{u.netloc}{path}", status=None, https=secure, ok=False)
    try:
        conn.request("GET", path)
        response = conn.getresponse()
        row["status"] = response.status
        raw = response.read(262144)
        if path == "/":
            valid = response.headers.get_content_type() == "text/html" and b"<html" in raw.lower()
        else:
            row["invalidHeaders"] = [k for k, v in HEADERS.items() if response.getheader(k) != v]
            body = json.loads(raw)
            if not isinstance(body, dict):
                raise ValueError
            row["sha"] = (
                body.get("sha") or body.get("commitSha") or response.getheader("X-Commit-SHA")
            )
            valid = body.get("status") == "ok" and not row["invalidHeaders"]
            if path == "/api/ready":
                valid = valid and body.get("database") == body.get("schema") == "ok"
        row["ok"] = response.status == 200 and valid
    except (OSError, HTTPException, ValueError) as exc:
        row["error"] = type(exc).__name__
    finally:
        conn.close()
    return row


def run(api, frontend):
    api, frontend = origin(api), origin(frontend)
    timestamp = datetime.now(UTC).isoformat()
    checks = [probe(api, "/api/health"), probe(api, "/api/ready"), probe(frontend, "/")]
    return dict(timestamp=timestamp, checks=checks, ok=all(c["ok"] and c["https"] for c in checks))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("--frontend")
    args = parser.parse_args()
    try:
        result = run(args.url, args.frontend or args.url)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2))
    raise SystemExit(int(not result["ok"]))
