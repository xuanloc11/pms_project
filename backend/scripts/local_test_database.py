"""Apply the generated SQL to a dedicated local test database, preserving any existing data."""

import argparse
import hashlib
import json
import os
import secrets
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

import psycopg  # noqa: E402
from psycopg import sql  # noqa: E402

from scripts import local_postgres as pg  # noqa: E402

DATABASE = "pms_test_local"
MIGRATOR = "pms_test_migrator"
RUNTIME = "pms_test_app"
RECORD = pg.CLUSTER / "test-database.json"
SCHEMA = BACKEND / "database" / "local-test"
MARKER = "pms-local-test-sql-v1"


def hashes():
    return {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(SCHEMA.glob("*.sql"))
    }


def execute_file(binary, credentials, filename, user, password, database):
    with (pg.CLUSTER / "test-schema.log").open("a", encoding="utf-8") as output:
        result = subprocess.run(
            [
                str(binary / "psql.exe"),
                "-X",
                "-h",
                "127.0.0.1",
                "-p",
                str(credentials["port"]),
                "-U",
                user,
                "-d",
                database,
                "-v",
                "ON_ERROR_STOP=1",
                "-f",
                str(filename),
            ],
            env={**os.environ, "PGPASSWORD": password},
            stdout=output,
            stderr=subprocess.STDOUT,
            timeout=120,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    if result.returncode:
        raise pg.SetupError(
            f"SQL setup stopped at {filename.name}; inspect the private test-schema.log."
        )


def check(stored):
    with pg.connect(stored, DATABASE) as connection:
        connection.execute((SCHEMA / "04-smoke-check.sql").read_text(encoding="utf-8"))
        count = connection.execute(
            "SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'"
        ).fetchone()[0]
    print(f"Test SQL verified: {DATABASE}, {count} tables, restricted runtime role.")


def create(stored, binary):
    with pg.connect(stored) as connection:
        exists = bool(
            connection.execute("SELECT 1 FROM pg_database WHERE datname=%s", (DATABASE,)).fetchone()
        )
    if RECORD.exists():
        record = json.loads(RECORD.read_text(encoding="utf-8"))
        if (
            record.get("managed_by") != MARKER
            or record.get("state") != "complete"
            or record.get("sqlHashes") != hashes()
            or not exists
        ):
            raise pg.SetupError(
                "Existing test setup differs or is incomplete; no data was changed."
            )
        check(stored)
        return
    if exists:
        raise pg.SetupError(
            "pms_test_local already exists without this setup receipt; existing data was preserved."
        )
    with pg.connect(stored) as connection:
        if connection.execute(
            "SELECT 1 FROM pg_roles WHERE rolname IN (%s,%s)", (RUNTIME, MIGRATOR)
        ).fetchone():
            raise pg.SetupError(
                "Unidentified test roles exist; setup stopped without changing credentials."
            )
    passwords = {RUNTIME: secrets.token_urlsafe(32), MIGRATOR: secrets.token_urlsafe(32)}
    urls = {
        role: f"postgresql+psycopg://{role}:{quote(password, safe='')}@127.0.0.1:{stored['port']}/{DATABASE}"
        for role, password in passwords.items()
    }
    record = {
        "managed_by": MARKER,
        "state": "initializing",
        "database": DATABASE,
        "port": stored["port"],
        "sqlHashes": hashes(),
        "TEST_DATABASE_URL": urls[RUNTIME],
        "TEST_DATABASE_MIGRATION_URL": urls[MIGRATOR],
    }
    with RECORD.open("x", encoding="utf-8") as output:
        json.dump(record, output, indent=2)
    RECORD.chmod(0o600)
    original = (SCHEMA / "00-create-database.sql").read_text(encoding="utf-8")
    if original.count("\\password pms_test_app") != 1:
        raise pg.SetupError("Unexpected interactive setup script; stopped for review.")
    batch = pg.CLUSTER / "test-create-noninteractive.sql"
    batch.write_text(original.replace("\\password pms_test_app", ""), encoding="utf-8")
    try:
        execute_file(binary, stored, batch, pg.ADMIN, stored[pg.ADMIN], "postgres")
    finally:
        batch.unlink(missing_ok=True)
    with pg.connect(stored) as connection:
        connection.execute(
            sql.SQL("ALTER ROLE {} PASSWORD {}").format(
                sql.Identifier(RUNTIME), sql.Literal(passwords[RUNTIME])
            )
        )
        connection.execute(
            sql.SQL(
                "CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD {}"
            ).format(sql.Identifier(MIGRATOR), sql.Literal(passwords[MIGRATOR]))
        )
        connection.execute(
            sql.SQL("ALTER DATABASE {} OWNER TO {}").format(
                sql.Identifier(DATABASE), sql.Identifier(MIGRATOR)
            )
        )
    with pg.connect(stored, DATABASE) as connection:
        for privilege, objects in (
            ("SELECT, INSERT, UPDATE, DELETE", "TABLES"),
            ("USAGE, SELECT", "SEQUENCES"),
        ):
            connection.execute(
                sql.SQL(
                    f"ALTER DEFAULT PRIVILEGES FOR ROLE {{}} IN SCHEMA public GRANT {privilege} ON {objects} TO {{}}"
                ).format(sql.Identifier(MIGRATOR), sql.Identifier(RUNTIME))
            )
    for filename in (
        "01-core.sql",
        "02-ai-extensions.sql",
        "03-runtime-grants.sql",
        "04-smoke-check.sql",
    ):
        execute_file(binary, stored, SCHEMA / filename, MIGRATOR, passwords[MIGRATOR], DATABASE)
    record["state"] = "complete"
    RECORD.write_text(json.dumps(record, indent=2), encoding="utf-8")
    check(stored)
    print("Generated test URLs are stored privately in backend/.local-postgres/test-database.json.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("create", "check"))
    args = parser.parse_args()
    stored = pg.credentials()
    binary = pg.find_bin()
    with pg.connect(stored):
        pass
    if args.command == "create":
        create(stored, binary)
    else:
        check(stored)


if __name__ == "__main__":
    try:
        main()
    except (pg.SetupError, OSError, ValueError, psycopg.Error) as error:
        print(
            str(error)
            if isinstance(error, pg.SetupError)
            else "Local test SQL setup failed; credentials were not printed.",
            file=sys.stderr,
        )
        raise SystemExit(1) from None
