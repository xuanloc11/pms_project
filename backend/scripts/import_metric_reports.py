"""Import local evidence into the admin metric history; never runs paid AI calls."""

import argparse
import hashlib
import http.cookiejar
import json
import sys
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
from pms_api.admin.metrics_domain import CATALOG  # noqa: E402


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()


def records(directory):
    catalog_hash = digest(CATALOG)
    for code, (_, unit, _) in CATALOG.items():
        yield {
            "runId": "requirements-v1",
            "metricCode": code,
            "environment": "requirements",
            "status": "not_verified",
            "measuredAt": "2026-12-12T00:00:00+00:00",
            "value": None,
            "unit": unit,
            "total": 0,
            "passed": 0,
            "failed": 0,
            "skipped": 0,
            "evidence": {
                "kind": "requirements",
                "sha256": catalog_hash,
                "note": "Giữ nguyên 22 metric và ngưỡng trong cam kết. Chưa có đủ bằng chứng không được coi là đạt.",
                "limitations": ["Cần số đo và điều kiện nghiệm thu của từng metric."],
            },
        }
    race_file, retry_file = directory / "M04-room-races.json", directory / "M04-retries.json"
    if race_file.is_file() and retry_file.is_file():
        race, retry = (json.loads(p.read_text(encoding="utf-8")) for p in [race_file, retry_file])
        sha = digest([race, retry])
        trials, operations = race.get("trials", []), retry.get("operations", [])
        success = sum(sorted(row.get("statuses", [])) == [201, 409] for row in trials) + sum(
            row.get("statuses") == [201, 201, 201] for row in operations
        )
        executed = len(trials) + len(operations)
        if executed > 100 or success > 100:
            raise ValueError("Unexpected M04 sample sizes; review evidence.")
        passed = (
            race.get("status") == retry.get("status") == "passed"
            and len(trials) == 50
            and len(operations) == 50
            and race.get("activeRoomNightOverlaps") == 0
            and retry.get("finalCounts")
            == {"reservations": 20, "payments": 15, "refunds": 15, "ledger_entries": 30}
            and retry.get("ledgerNet") == "225.0000"
        )
        yield {
            "runId": "consistency-"
            + sha[:16]
            + "-"
            + str(max(race_file.stat().st_mtime_ns, retry_file.stat().st_mtime_ns)),
            "metricCode": "M04",
            "environment": "local_windows_postgres18",
            "status": "passed" if passed else "failed",
            "measuredAt": datetime.fromtimestamp(
                max(race_file.stat().st_mtime, retry_file.stat().st_mtime), UTC
            ).isoformat(),
            "value": success,
            "unit": "percent",
            "total": 100,
            "passed": success,
            "failed": executed - success,
            "skipped": 100 - executed,
            "evidence": {
                "kind": "integration",
                "sha256": sha,
                "note": "50 tranh chấp ×2 request; retry 20 booking +15 thu +15 hoàn, mỗi thao tác gửi 3 lần. Đối chiếu số bản ghi và tổng ledger.",
                "limitations": [],
            },
        }
    restore_file = directory / "M07-restore.json"
    if restore_file.is_file():
        restore = json.loads(restore_file.read_text(encoding="utf-8"))
        sha = digest(restore)
        success = restore.get("status") == "passed"
        controls = restore.get("controlsComparedBeforeSmoke", {})
        total = len([name for name in controls if name != "moneyControls"])
        yield {
            "runId": "restore-" + sha[:24],
            "metricCode": "M07",
            "environment": "local_windows_postgres18",
            "status": "partial" if success else "failed",
            "measuredAt": datetime.fromtimestamp(restore_file.stat().st_mtime, UTC).isoformat(),
            "value": restore.get("recoverySeconds"),
            "unit": "seconds",
            "total": total,
            "passed": total if success else 0,
            "failed": 0 if success else total,
            "skipped": 0,
            "evidence": {
                "kind": "restore",
                "sha256": sha,
                "note": "Phục hồi sang database riêng; đối chiếu số lượng/hash toàn bảng và tổng tiền trước ghi smoke; login, đọc/ghi booking, ledger và cách ly tenant.",
                "limitations": [
                    "Đã đo local; lịch backup hằng ngày và điều kiện RPO/staging chưa được nghiệm thu."
                ],
            },
        }
    coverage_file = BACKEND / ".test-results" / "full-acceptance-20261213" / "coverage-summary.json"
    if coverage_file.is_file():
        coverage = json.loads(coverage_file.read_text(encoding="utf-8"))
        sha = digest(coverage)
        values = [row["linePercent"] for row in coverage.values()]
        passed = sum(row["passed"] for row in coverage.values())
        yield {
            "runId": "coverage-" + sha[:16] + "-" + str(coverage_file.stat().st_mtime_ns),
            "metricCode": "M03",
            "environment": "local_python_coverage",
            "status": "partial" if passed == 5 else "failed",
            "measuredAt": datetime.fromtimestamp(coverage_file.stat().st_mtime, UTC).isoformat(),
            "value": min(values),
            "unit": "percent",
            "total": 5,
            "passed": passed,
            "failed": 5 - passed,
            "skipped": 0,
            "evidence": {
                "kind": "integration",
                "sha256": sha,
                "note": "Line coverage từng nhóm core: "
                + ", ".join(
                    name + "=" + str(row["linePercent"]) + "%" for name, row in coverage.items()
                ),
                "limitations": [
                    "Đã đạt ngưỡng coverage trong các đường dẫn công khai; mẫu số ca core để nghiệm thu tỷ lệ tự động hóa còn cần chốt."
                ],
            },
        }
    security_file = BACKEND / ".test-results" / "security-summary.json"
    if security_file.is_file():
        security = json.loads(security_file.read_text(encoding="utf-8"))
        sha = digest(security)
        total = security["sourceFilesScanned"]
        findings = security["sourceFindings"] + security["dependencyVulnerabilities"]
        yield {
            "runId": "security-" + sha[:16],
            "metricCode": "M05",
            "environment": "local_security_checks",
            "status": "partial" if not findings else "failed",
            "measuredAt": datetime.fromtimestamp(security_file.stat().st_mtime, UTC).isoformat(),
            "value": None,
            "unit": "percent",
            "total": total,
            "passed": total - security["sourceFindings"],
            "failed": security["sourceFindings"],
            "skipped": 0,
            "evidence": {
                "kind": "integration",
                "sha256": sha,
                "note": "Quét source theo phạm vi công khai: "
                + str(total)
                + " tệp, "
                + str(security["sourceFindings"])
                + " phát hiện; dependency audit: "
                + str(security["dependencyVulnerabilities"])
                + " lỗ hổng đã biết. RBAC/CSRF/RLS nằm trong bộ PostgreSQL đã chạy.",
                "limitations": [
                    "Không thay thế kiểm toán độc lập; ma trận role × thao tác × tenant và phạm vi nghiệm thu cần được chốt."
                ],
            },
        }
    unit_file = BACKEND / ".test-results" / "unit-core.json"
    combined_file = (
        BACKEND / ".test-results" / "full-acceptance-20261213" / "combined-automated-summary.json"
    )
    if combined_file.is_file():
        unit_file = combined_file
    if unit_file.is_file():
        unit = json.loads(unit_file.read_text(encoding="utf-8"))
        sha = digest(unit)
        total = unit["testsRun"]
        failed = unit["failures"] + unit["errors"]
        skipped = unit["skipped"]
        yield {
            "runId": "unit-" + sha[:16] + "-" + str(unit_file.stat().st_mtime_ns),
            "metricCode": "M02",
            "environment": "local_automated_suite"
            if combined_file.is_file()
            else "local_backend_unit",
            "status": "partial" if not failed else "failed",
            "measuredAt": datetime.fromtimestamp(unit_file.stat().st_mtime, UTC).isoformat(),
            "value": round(100 * (total - failed - skipped) / total, 6) if total else None,
            "unit": "percent",
            "total": total,
            "passed": total - failed - skipped,
            "failed": failed,
            "skipped": skipped,
            "evidence": {
                "kind": "integration" if combined_file.is_file() else "unit",
                "sha256": sha,
                "note": "Kết quả bộ kiểm thử tự động đã chạy; không suy thành toàn bộ acceptance core hoặc đánh giá AI thật.",
                "limitations": [
                    "Cần bộ core acceptance đã chốt, kiểm tra blocker/critical và các bộ kiểm thử còn lại."
                ],
            },
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--reports", type=Path, default=BACKEND / ".test-results" / "acceptance-2026-12-13"
    )
    parser.add_argument("--base-url", default="http://127.0.0.1:5000")
    args = parser.parse_args()
    origin = urlsplit(args.base_url)
    if (
        origin.scheme not in {"http", "https"}
        or origin.hostname not in {"127.0.0.1", "localhost"}
        or origin.username
        or origin.password
        or origin.path
        or origin.query
        or origin.fragment
    ):
        raise ValueError("Only the exact local admin origin is allowed.")
    accounts = json.loads(
        (BACKEND / ".local-postgres" / "demo-users.json").read_text(encoding="utf-8")
    )["accounts"]
    account = next(row for row in accounts if row["email"] == "admin@bluejay.vn")
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
    )
    csrf = ""

    def call(path, body):
        headers = {"Content-Type": "application/json", "Origin": args.base_url}
        if csrf:
            headers["X-CSRF-Token"] = csrf
        request = urllib.request.Request(
            args.base_url + path, data=json.dumps(body).encode(), headers=headers, method="POST"
        )
        with opener.open(request, timeout=15) as response:
            return json.loads(response.read())

    try:
        identity = call(
            "/api/auth/login", {"email": account["email"], "password": account["password"]}
        )
        csrf = identity["csrfToken"]
        imported = []
        for row in records(args.reports):
            call("/api/admin/metrics", row)
            imported.append(row["metricCode"])
        print(f"Imported/replayed {len(imported)} evidence observations. No AI calls were sent.")
    finally:
        if csrf:
            call("/api/auth/logout", {})


if __name__ == "__main__":
    try:
        main()
    except Exception:
        raise SystemExit(
            "Metric import failed; credentials were not printed. Check local API and report formats."
        ) from None
