"""Fail a required DB test gate on missing PostgreSQL configuration or any skip."""

import argparse
import json
import os
import sys
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))


def require_database_urls(environment):
    if not all(
        environment.get(key) for key in ("TEST_DATABASE_URL", "TEST_DATABASE_MIGRATION_URL")
    ):
        raise ValueError(
            "CI requires both dedicated PostgreSQL test URLs; refusing to skip domain tests."
        )


class RequiredTestResult(unittest.TextTestResult):
    def wasSuccessful(self):
        return super().wasSuccessful() and not self.skipped


class RequiredTestRunner(unittest.TextTestRunner):
    resultclass = RequiredTestResult


def flatten(suite):
    for case in suite:
        if isinstance(case, unittest.TestSuite):
            yield from flatten(case)
        else:
            yield case


def shard_cases(cases, index, count):
    if count < 1 or not 0 <= index < count:
        raise ValueError("Shard index must be within a positive shard count")
    cases = list(cases)
    groups = {}
    for case in cases:
        key = type(case).__module__ + "." + type(case).__qualname__
        groups.setdefault(key, []).append(case)
    assigned, sizes = {}, [0] * count
    for key, group in sorted(groups.items(), key=lambda item: (-len(item[1]), item[0])):
        target = min(range(count), key=lambda n: (sizes[n], n))
        assigned[key] = target
        sizes[target] += len(group)
    return [
        case
        for case in cases
        if assigned[type(case).__module__ + "." + type(case).__qualname__] == index
    ]


def main():
    require_database_urls(os.environ)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shard-count", type=int, default=1)
    parser.add_argument("--shard-index", type=int, default=0)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    cases = list(
        flatten(
            unittest.defaultTestLoader.discover(str(BACKEND / "tests"), top_level_dir=str(BACKEND))
        )
    )
    selected = shard_cases(cases, args.shard_index, args.shard_count)
    result = RequiredTestRunner(verbosity=2).run(unittest.TestSuite(selected))
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(
            json.dumps(
                {
                    "shardIndex": args.shard_index,
                    "shardCount": args.shard_count,
                    "discoveredCount": len(cases),
                    "testsRun": result.testsRun,
                    "failures": len(result.failures),
                    "errors": len(result.errors),
                    "skipped": len(result.skipped),
                    "selectedTestIds": [case.id() for case in selected],
                    "failedTestIds": [case.id() for case, _ in result.failures + result.errors],
                },
                indent=2,
            ),
            encoding="utf-8",
        )
    if result.skipped:
        print("Required CI suite skipped tests; gate failed.", file=sys.stderr)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    try:
        from scripts.test_network import loopback_only

        with loopback_only():
            raise SystemExit(main())
    except ValueError as error:
        raise SystemExit(str(error)) from None
