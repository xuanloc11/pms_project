"""Run the explicitly database-free suite and isolated SQLite AI HTTP tests.

PostgreSQL and external HTTP simulation tests are listed as out of this command's
scope. They remain in full unittest discovery / CI and are never counted as passes.
"""

import argparse
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))


def flatten(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from flatten(item)
        else:
            yield item


def core(report):
    from tests.domain_fixture import DomainTestCase

    selected, external = [], []
    for case in flatten(
        unittest.defaultTestLoader.discover(str(BACKEND / "tests"), top_level_dir=str(BACKEND))
    ):
        cls = type(case)
        if isinstance(case, DomainTestCase) or cls.__module__ in {
            "tests.test_postgres_integration",
            "tests.test_channel_http_simulation",
            "tests.test_channel_rate_http",
        }:
            external.append(case.id())
        else:
            selected.append(case)
    result = unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite(selected))
    payload = {
        "scope": "unit: no PostgreSQL or external services",
        "testsRun": result.testsRun,
        "failures": len(result.failures),
        "errors": len(result.errors),
        "skipped": len(result.skipped),
        "externalCasesNotRun": external,
    }
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(
        f"External cases outside this unit command: {len(external)}; see {report.name}.", flush=True
    )
    return 0 if result.wasSuccessful() and not result.skipped else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--core", action="store_true")
    parser.add_argument("--report", type=Path, default=BACKEND / ".test-results" / "unit-core.json")
    args = parser.parse_args()
    if args.core:
        return core(args.report)
    environment = {
        k: v
        for k, v in os.environ.items()
        if not (
            k.startswith("TEST_DATABASE_")
            or k in {"CI_DATABASE_ADMIN_URL", "OPENAI_API_KEY", "MARKETING_AI_API_KEY"}
        )
    }
    commands = [
        [str(Path(__file__).resolve()), "--core", "--report", str(args.report)],
        ["scripts/run_ai_tests.py", "chatbot"],
        ["scripts/run_ai_tests.py", "marketing"],
    ]
    failures = 0
    for command in commands:
        status = subprocess.run([sys.executable, *command], cwd=BACKEND, env=environment).returncode
        failures += status != 0
    return 1 if failures else 0


if __name__ == "__main__":
    from scripts.test_network import loopback_only

    with loopback_only():
        raise SystemExit(main())
