"""Capture real exit codes, tool versions and hashes for TLCN quality evidence."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import unittest
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs/TLCN/HoSo_MinhChung/quality-pipeline-20261227"
PYTHON = ROOT / "backend/.venv/Scripts/python.exe"
NODE = os.environ.get("TLCN_NODE") or shutil.which("node")


def run(name, args, cwd=ROOT, env=None):
    start = datetime.now(timezone.utc)
    process = subprocess.run(
        [str(x) for x in args],
        cwd=cwd,
        env=env,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    text = process.stdout + process.stderr
    log = OUT / (name + ".log")
    log.write_text(text, encoding="utf-8")
    result = {
        "name": name,
        "command": [str(x).replace(str(ROOT), "REPO") for x in args],
        "cwd": str(Path(cwd).relative_to(ROOT)),
        "startedUtc": start.isoformat(),
        "finishedUtc": datetime.now(timezone.utc).isoformat(),
        "exitCode": process.returncode,
        "log": log.name,
        "logSha256": hashlib.sha256(log.read_bytes()).hexdigest(),
    }
    (OUT / (name + ".json")).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({"name": name, "exitCode": process.returncode}), flush=True)
    return result


def units():
    sys.path.insert(0, str(ROOT / "testing/tlcn-quality"))
    suite = unittest.defaultTestLoader.discover(
        str(ROOT / "testing/tlcn-quality"), pattern="test_*.py"
    )

    def case_ids(items):
        for item in items:
            if isinstance(item, unittest.TestSuite):
                yield from case_ids(item)
            else:
                yield item.id()

    identifiers = list(case_ids(suite))
    with (OUT / "scanner-unittest.log").open("w", encoding="utf-8") as stream:
        result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    data = {
        "tests": result.testsRun,
        "failures": len(result.failures),
        "errors": len(result.errors),
        "skipped": len(result.skipped),
        "successful": result.wasSuccessful(),
        "caseIds": identifiers,
    }
    (OUT / "scanner-unittest.json").write_text(
        json.dumps(data, indent=2), encoding="utf-8"
    )
    report = ET.Element(
        "testsuite",
        name="TLCN secret scanner",
        tests=str(result.testsRun),
        failures=str(len(result.failures)),
        errors=str(len(result.errors)),
    )
    failed = {test.id(): message for test, message in result.failures + result.errors}
    for identifier in identifiers:
        case = ET.SubElement(report, "testcase", name=identifier)
        if identifier in failed:
            ET.SubElement(case, "failure").text = failed[identifier]
    ET.ElementTree(report).write(
        OUT / "scanner-unittest-junit.xml", encoding="utf-8", xml_declaration=True
    )
    print(json.dumps({"scannerUnitTests": data}), flush=True)
    return data


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    os.environ["PYTHONIOENCODING"] = "utf-8"
    records = [
        run(
            "ruff",
            [PYTHON, "-m", "ruff", "check", ".", "--output-format", "json"],
            ROOT / "backend",
        ),
        run(
            "ruff-format",
            [PYTHON, "-m", "ruff", "format", "--check", "."],
            ROOT / "backend",
        ),
        run("frontend-lint", ["npm.cmd", "run", "lint"], ROOT / "frontend"),
        run("frontend-format", ["npm.cmd", "run", "format:check"], ROOT / "frontend"),
    ]
    records.append(
        run(
            "qa-python-lint",
            [
                PYTHON,
                "-m",
                "ruff",
                "check",
                "testing/tlcn-quality",
                "--output-format",
                "json",
            ],
        )
    )
    unit = units()
    run("collection-build", [PYTHON, "testing/tlcn-quality/build_collection.py"])
    extra = [
        str(p.relative_to(ROOT)).replace("\\", "/")
        for p in (ROOT / "testing/tlcn-quality").glob("*")
        if p.is_file() and p.suffix in {".py", ".md"}
    ]
    extra += [
        "frontend/playwright.tlcn.config.js",
        "frontend/tests/tlcn/public-quality.spec.js",
        "postman/collections/tlcn-public-quality.postman_collection.json",
    ]
    cmd = [
        PYTHON,
        "testing/tlcn-quality/secret_scan.py",
        "--root",
        ROOT,
        "--output",
        OUT / "secret-scan.json",
        "--baseline",
        ROOT / "docs/TLCN/HoSo_MinhChung/secret-scan.json",
    ]
    for path in extra:
        cmd += ["--extra-file", path]
    records.append(run("secret-scan-command", cmd))
    env = dict(
        os.environ, PLAYWRIGHT_BROWSERS_PATH=str(ROOT / "frontend/.cache/ms-playwright")
    )
    records.append(
        run(
            "playwright-command",
            [
                NODE,
                "scripts/browser-tests.mjs",
                "test",
                "--config=playwright.tlcn.config.js",
            ],
            ROOT / "frontend",
            env,
        )
    )
    records.append(
        run(
            "newman-command",
            [
                NODE,
                ROOT / ".tmp/tlcn-quality-runtime/node_modules/newman/bin/newman.js",
                "run",
                ROOT
                / "postman/collections/tlcn-public-quality.postman_collection.json",
                "--reporters",
                "cli,json,junit",
                "--reporter-json-export",
                OUT / "newman-results.json",
                "--reporter-junit-export",
                OUT / "newman-junit.xml",
                "--timeout-request",
                "15000",
                "--delay-request",
                "150",
                "--ignore-redirects",
                "--color",
                "off",
            ],
        )
    )
    head = (
        subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT).decode().strip()
    )
    versions = {}
    for name, args in [
        ("python", [PYTHON, "--version"]),
        ("node", [NODE, "--version"]),
        ("ruff", [PYTHON, "-m", "ruff", "--version"]),
        (
            "playwright",
            [NODE, ROOT / "frontend/node_modules/@playwright/test/cli.js", "--version"],
        ),
        (
            "newman",
            [
                NODE,
                ROOT / ".tmp/tlcn-quality-runtime/node_modules/newman/bin/newman.js",
                "--version",
            ],
        ),
    ]:
        versions[name] = subprocess.check_output(args, text=True).strip()
    summary = {
        "createdUtc": datetime.now(timezone.utc).isoformat(),
        "head": head,
        "versions": versions,
        "checks": records,
        "unit": unit,
        "applicationCodeChanged": False,
        "interpretation": "Scanner unit tests, Playwright UI and Newman HTTP checks complement static analysis; they are separate test levels.",
    }
    (OUT / "quality-summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return int(any(x["exitCode"] for x in records) or not unit["successful"])


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
