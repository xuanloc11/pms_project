"""Export a fresh PostgreSQL test schema without connecting to any database.

Core DDL comes from Alembic; AI extension DDL/policies come from the actual
installers against a recording connection, rather than a second hand-written schema.
"""

import argparse
import json
import sys
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from sqlalchemy import create_mock_engine  # noqa: E402

from pms_api import create_app  # noqa: E402
from pms_api.chatbot import cli as chat_schema  # noqa: E402
from pms_api.marketing import schema as marketing_schema  # noqa: E402

GUARD = """DO $$ BEGIN
IF current_database() !~ '^pms_test_' THEN
    RAISE EXCEPTION 'This script requires a dedicated pms_test_ database';
END IF;
END $$;
"""


def export(output, runtime_role="pms_test_app"):
    if not runtime_role.startswith("pms_test_") or not runtime_role.replace("_", "").isalnum():
        raise ValueError("Use a pms_test_ runtime role containing letters, digits and underscores")
    app = create_app(
        {
            "APP_ENV": "testing",
            "DATABASE_URL": "postgresql://pms_test_app:unused@127.0.0.1:1/pms_test_export",
        },
        env_file=None,
    )
    result = app.test_cli_runner().invoke(args=["db", "upgrade", "--sql"])
    if result.exit_code:
        raise RuntimeError(
            "Offline core migration export failed: " + result.output
        ) from result.exception
    statements = []

    def emit(statement, *args, **kwargs):
        statements.append(
            str(statement.compile(dialect=mock.dialect, compile_kwargs={"literal_binds": True}))
            .strip()
            .rstrip(";")
            + ";"
        )

    mock = create_mock_engine("postgresql+psycopg://", emit)

    class Inspector:
        def get_table_names(self):
            return ["tenants", "users", "tenant_users", "audit_logs"]

        def has_table(self, name):
            return False

    class Recording:
        dialect = mock.dialect

        def execute(self, statement):
            emit(statement)

        def scalar(self, statement):
            emit(statement)
            return None

        def _run_ddl_visitor(self, visitor, element, **kwargs):
            mock._run_ddl_visitor(visitor, element, **kwargs)

        @contextmanager
        def begin(self):
            yield self

    with (
        app.app_context(),
        patch.object(chat_schema, "inspect", return_value=Inspector()),
        patch.object(marketing_schema, "inspect", return_value=Inspector()),
    ):
        engine = Recording()
        chat_schema.install_schema(engine, runtime_role)
        marketing_schema.install_schema(engine, runtime_role)
        table_names = sorted(app.extensions["sqlalchemy"].metadata.tables)
        heads = sorted(app.extensions["migration_heads"])
        app.extensions["sqlalchemy"].engine.dispose()
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    (output / "01-core.sql").write_text(
        "-- Generated from the current Alembic chain. Fresh database only.\n"
        + GUARD
        + "\n".join(line.rstrip() for line in result.stdout.splitlines())
        + "\n",
        encoding="utf-8",
    )
    (output / "02-ai-extensions.sql").write_text(
        "-- Generated from the actual AI schema installers. Fresh database only.\n"
        + GUARD
        + "BEGIN;\n"
        + "\n\n".join(statements)
        + "\nCOMMIT;\n",
        encoding="utf-8",
    )
    (output / "03-runtime-grants.sql").write_text(
        GUARD
        + f"\nGRANT USAGE ON SCHEMA public TO {runtime_role};\nGRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {runtime_role};\nGRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {runtime_role};\nREVOKE INSERT, UPDATE, DELETE ON alembic_version FROM {runtime_role};\nGRANT SELECT ON alembic_version TO {runtime_role};\nREVOKE ALL ON marketing_schema_versions FROM {runtime_role};\n",
        encoding="utf-8",
    )
    (output / "manifest.json").write_text(
        json.dumps(
            {
                "migrationHeads": heads,
                "modelTables": table_names,
                "runtimeRole": runtime_role,
                "databaseIO": False,
                "purpose": "fresh local test database only",
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return {"tables": len(table_names), "heads": heads, "output": str(output)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=BACKEND / "database" / "local-test")
    parser.add_argument("--runtime-role", default="pms_test_app")
    args = parser.parse_args()
    print(json.dumps(export(args.output, args.runtime_role)))
