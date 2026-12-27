"""Build the committed read-only Postman/Newman contract suite."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def event(lines):
    return [{"listen": "test", "script": {"type": "text/javascript", "exec": lines}}]


def request(name, method, url, checks, headers=None):
    return {
        "name": name,
        "request": {"method": method, "header": headers or [], "url": url},
        "event": event(checks),
        "response": [],
    }


def main():
    success = ["pm.test('HTTP 200', () => pm.response.to.have.status(200));"]
    security = [
        "pm.test('JSON response', () => pm.expect(pm.response.headers.get('Content-Type')).to.include('application/json'));",
        "pm.test('No cache', () => pm.expect(pm.response.headers.get('Cache-Control')).to.equal('no-store'));",
        "pm.test('Content sniffing disabled', () => pm.expect(pm.response.headers.get('X-Content-Type-Options')).to.equal('nosniff'));",
        "pm.test('HSTS', () => pm.expect(pm.response.headers.get('Strict-Transport-Security')).to.include('max-age=31536000'));",
    ]
    unauthorized = [
        "pm.test('HTTP 401', () => pm.response.to.have.status(401));",
        "pm.test('Unauthenticated error', () => pm.expect(pm.response.json().error.code).to.equal('unauthenticated'));",
        "pm.test('No authenticated payload', () => { const b = pm.response.json(); pm.expect(b).not.to.have.property('user'); pm.expect(b).not.to.have.property('tenants'); });",
    ]
    items = [
        request(
            "API health and security headers",
            "GET",
            "{{api}}/api/health",
            success
            + security
            + [
                "pm.test('Healthy', () => pm.expect(pm.response.json().status).to.equal('ok'));",
            ],
        ),
        request(
            "API database/schema readiness",
            "GET",
            "{{api}}/api/ready",
            success
            + security
            + [
                "pm.test('Database and schema ready', () => { const b=pm.response.json(); pm.expect(b.database).to.equal('ok'); pm.expect(b.schema).to.equal('ok'); });",
            ],
        ),
        request(
            "Anonymous session is denied",
            "GET",
            "{{api}}/api/auth/session",
            unauthorized + security,
        ),
        request(
            "Anonymous session directory is denied",
            "GET",
            "{{api}}/api/auth/sessions",
            unauthorized,
        ),
        request(
            "Public plan projection",
            "GET",
            "{{api}}/api/public/plans",
            success
            + [
                "pm.test('Plan list exists', () => pm.expect(pm.response.json().plans).to.be.an('array'));",
            ],
        ),
        request(
            "Allowed frontend CORS preflight",
            "OPTIONS",
            "{{api}}/api/auth/login",
            [
                "pm.test('Preflight accepted', () => pm.expect(pm.response.code).to.be.oneOf([200,204]));",
                "pm.test('Exact allowed origin', () => pm.expect(pm.response.headers.get('Access-Control-Allow-Origin')).to.equal(pm.collectionVariables.get('frontend')));",
                "pm.test('Credential mode explicit', () => pm.expect(pm.response.headers.get('Access-Control-Allow-Credentials')).to.equal('true'));",
            ],
            [
                {"key": "Origin", "value": "{{frontend}}"},
                {"key": "Access-Control-Request-Method", "value": "POST"},
                {"key": "Access-Control-Request-Headers", "value": "content-type"},
            ],
        ),
        request(
            "Untrusted origin cannot receive credentialed CORS",
            "OPTIONS",
            "{{api}}/api/auth/login",
            [
                "pm.test('Untrusted origin not authorized', () => pm.expect(pm.response.headers.get('Access-Control-Allow-Origin')).not.to.equal('https://qa-origin.invalid'));",
                "pm.test('No wildcard credentials grant', () => pm.expect(pm.response.headers.get('Access-Control-Allow-Origin')).not.to.equal('*'));",
            ],
            [
                {"key": "Origin", "value": "https://qa-origin.invalid"},
                {"key": "Access-Control-Request-Method", "value": "POST"},
            ],
        ),
        request(
            "Frontend HTML available",
            "GET",
            "{{frontend}}/",
            success
            + [
                "pm.test('HTML', () => pm.expect(pm.response.headers.get('Content-Type')).to.include('text/html'));",
                "pm.test('HTML document', () => pm.expect(pm.response.text().toLowerCase()).to.include('<html'));",
            ],
        ),
    ]
    collection = {
        "info": {
            "name": "TLCN public API quality — read-only",
            "description": "GET/OPTIONS only; no credentials, no writes, no AI calls. API contract/integration checks, not static analysis.",
            "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json",
        },
        "variable": [
            {"key": "api", "value": "https://tlcn-api.xloc.id.vn"},
            {"key": "frontend", "value": "https://tlcn.xloc.id.vn"},
        ],
        "event": [
            {
                "listen": "prerequest",
                "script": {
                    "type": "text/javascript",
                    "exec": [
                        "const url = pm.variables.replaceIn(pm.request.url.toString());",
                        r"if (!/^https:\/\/(tlcn-api|tlcn)\.xloc\.id\.vn\//.test(url) || !['GET','OPTIONS'].includes(pm.request.method)) { throw new Error('Read-only TLCN origins required'); }",
                    ],
                },
            }
        ],
        "item": items,
    }
    target = ROOT / "postman/collections/tlcn-public-quality.postman_collection.json"
    target.write_text(
        json.dumps(collection, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(str(target.relative_to(ROOT)))


if __name__ == "__main__":
    main()
