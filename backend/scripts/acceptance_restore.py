"""M07 local restore drill: only reads a pms_test_ source and restores a new sandbox."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import psycopg
from psycopg import sql

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
from scripts import local_postgres as pg  # noqa: E402
from scripts.ci_database import disposable_database  # noqa: E402


def controls(connection):
    connection.execute("SET LOCAL TIME ZONE 'UTC'")
    result = {}
    names = connection.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename"
    ).fetchall()
    for (name,) in names:
        digest, count = hashlib.sha256(), 0
        for (row,) in connection.execute(
            sql.SQL(
                "SELECT row_to_json(t)::text FROM public.{} t ORDER BY row_to_json(t)::text"
            ).format(sql.Identifier(name))
        ):
            digest.update(row.encode("utf-8") + b"\n")
            count += 1
        result[name] = {"rows": count, "sha256": digest.hexdigest()}
    result["moneyControls"] = dict(
        connection.execute(
            "SELECT 'payments',coalesce(sum(amount),0)::text FROM payments UNION ALL SELECT 'refunds',coalesce(sum(amount),0)::text FROM refunds UNION ALL SELECT 'ledger',coalesce(sum(amount),0)::text FROM ledger_entries"
        ).fetchall()
    )
    return result


def drill(source, report_path):
    if not source.startswith("pms_test_") or not source.replace("_", "").isalnum():
        raise ValueError("Use a dedicated pms_test_ source; live/demo databases are refused.")
    binary, stored = pg.find_bin(), pg.credentials()
    directory = pg.CLUSTER / "acceptance-backups"
    directory.mkdir(exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    archive, log = directory / (stamp + ".dump"), directory / (stamp + ".log")
    env = {**os.environ, "PGPASSWORD": stored[pg.ADMIN]}
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    report = {
        "metric": "M07",
        "source": source,
        "status": "running",
        "backupTimestamp": stamp,
        "scope": "local PostgreSQL restore drill, synthetic test data; daily scheduling and target staging RPO not certified",
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)

    def run(program, args):
        with log.open("a", encoding="utf-8") as output:
            result = subprocess.run(
                [str(binary / (program + (".exe" if os.name == "nt" else ""))), *args],
                env=env,
                stdout=output,
                stderr=subprocess.STDOUT,
                timeout=300,
                creationflags=flags,
            )
        if result.returncode:
            raise ValueError("PostgreSQL operation failed; inspect private restore drill log.")

    common = ["-h", "127.0.0.1", "-p", str(stored["port"]), "-U", pg.ADMIN]
    try:
        with pg.connect(stored, source) as original:
            original.execute("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY")
            snapshot = original.execute("SELECT pg_export_snapshot()").fetchone()[0]
            expected = controls(original)
            run("pg_dump", [*common, "-Fc", "--snapshot", snapshot, "--file", str(archive), source])
        report["backupSha256"] = hashlib.sha256(archive.read_bytes()).hexdigest()
        config = {
            "host": "127.0.0.1",
            "port": stored["port"],
            "user": pg.ADMIN,
            "password": stored[pg.ADMIN],
            "dbname": "postgres",
            "connect_timeout": 5,
        }
        started = time.perf_counter()
        with disposable_database(config, prefix="pms_restore_test_") as sandbox:
            run(
                "pg_restore",
                [
                    *common,
                    "--no-owner",
                    "--no-acl",
                    "--exit-on-error",
                    "--single-transaction",
                    "--role",
                    sandbox["migrator"],
                    "--dbname",
                    sandbox["database"],
                    str(archive),
                ],
            )
            with psycopg.connect(**{**config, "dbname": sandbox["database"]}) as restored:
                actual = controls(restored)
                if expected != actual:
                    raise ValueError("Restore control counts/fingerprints or money sums differ.")
                restored.execute(
                    sql.SQL("REVOKE INSERT,UPDATE,DELETE ON alembic_version FROM {}").format(
                        sql.Identifier(sandbox["runtime"])
                    )
                )
                restored.execute(
                    sql.SQL("REVOKE ALL ON marketing_schema_versions FROM {}").format(
                        sql.Identifier(sandbox["runtime"])
                    )
                )
            from scripts.verify_restore import verify

            integrity = verify(sandbox["environment"])
            from pms_api import create_app
            from pms_api.extensions import db
            from tests.domain_fixture import TEST_PASSWORD

            app = create_app(
                {
                    "APP_ENV": "testing",
                    "DATABASE_URL": sandbox["environment"]["TEST_DATABASE_URL"],
                    "DATABASE_MIGRATION_URL": sandbox["environment"]["TEST_DATABASE_MIGRATION_URL"],
                },
                env_file=None,
            )
            client = app.test_client()
            login = client.post(
                "/api/auth/login", json={"email": "owner-a@test.local", "password": TEST_PASSWORD}
            )
            if login.status_code != 200:
                raise ValueError("Restored fixture owner login failed.")
            headers = {
                "X-CSRF-Token": login.json["csrfToken"],
                "Idempotency-Key": "restore-smoke-unique-booking",
            }
            prefix = "/api/tenants/test-hotel-a"
            before = client.get(prefix + "/workspace")
            if before.status_code != 200 or "ledger" not in before.json:
                raise ValueError("Restored booking/ledger read failed.")
            day = date.today() + timedelta(days=240)
            write = client.post(
                prefix + "/reservations",
                json={
                    "guest": "Synthetic restore smoke",
                    "room": "101",
                    "sourceId": "direct-a",
                    "checkIn": day.isoformat(),
                    "checkOut": (day + timedelta(days=1)).isoformat(),
                },
                headers=headers,
            )
            if write.status_code != 201:
                raise ValueError("Restored booking write failed.")
            read = client.get(prefix + "/reservations/" + write.json["id"])
            other = app.test_client()
            identity = other.post(
                "/api/auth/login", json={"email": "owner-b@test.local", "password": TEST_PASSWORD}
            )
            foreign = other.get(prefix + "/reservations/" + write.json["id"])
            if read.status_code != 200 or identity.status_code != 200 or foreign.status_code != 403:
                raise ValueError("Restored booking or tenant isolation smoke failed.")
            with app.app_context():
                db.session.remove()
                db.engine.dispose()
            report.update(
                status="passed",
                controlsComparedBeforeSmoke=expected,
                integrity=integrity,
                loginStatus=login.status_code,
                bookingWriteStatus=write.status_code,
                bookingReadStatus=read.status_code,
                foreignTenantStatus=foreign.status_code,
                recoverySeconds=round(time.perf_counter() - started, 3),
                recoveryTargetSeconds=7200,
            )
    except Exception:
        report["status"] = "failed"
        raise
    finally:
        report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(
        "Restore drill passed: counts, full-table hashes, money, RLS, login and booking read/write verified."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default="pms_test_local")
    parser.add_argument(
        "--report",
        type=Path,
        default=BACKEND / ".test-results" / "acceptance-2026-12-13" / "M07-restore.json",
    )
    args = parser.parse_args()
    try:
        drill(args.source, args.report)
    except ValueError, OSError, psycopg.Error, subprocess.TimeoutExpired:
        raise SystemExit(
            "Restore drill failed; no existing database was overwritten. Inspect the private log and report."
        ) from None
