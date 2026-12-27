"""Scan tracked UTF-8 source and explicitly supplied test files; export no secret value."""

import argparse
import hashlib
import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

RULES = {
    "private-key-header": r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----",
    "openai-key": r"\bsk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{32,}\b",
    "github-token": r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})\b",
    "aws-access-id": r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b",
    "credential-in-url": r"(?:postgres(?:ql)?|mysql|redis)://[^\s/:]+:([^\s@]{8,})@",
    "literal-assigned-secret": r"""(?i)\b(?:OPENAI_API_KEY|MARKETING_AI_API_KEY|SECRET_KEY|CHANNEX_API_KEY)\s*=\s*["']([^"'\r\n]{16,})["']""",
}
TEXT_SUFFIXES = {
    ".py",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".mjs",
    ".cjs",
    ".json",
    ".md",
    ".yml",
    ".yaml",
    ".toml",
    ".txt",
    ".html",
    ".css",
    ".sql",
    ".sh",
    ".bat",
    ".ps1",
    "",
}
EXCLUDED_PARTS = {".git", ".tmp", "node_modules", ".venv", "__pycache__"}


def scan_text(text, relative_path):
    results = []
    for name, pattern in RULES.items():
        for match in re.finditer(pattern, text):
            results.append(
                {
                    "path": relative_path,
                    "line": text.count("\n", 0, match.start()) + 1,
                    "rule": name,
                    "fingerprint": hashlib.sha256(match.group().encode()).hexdigest()[
                        :16
                    ],
                    "status": "needs_review",
                }
            )
    return results


def safe_file(root, name):
    root = root.resolve()
    path = (root / name).resolve()
    if not path.is_relative_to(root):
        raise ValueError("Path must stay within repository")
    if any(part in EXCLUDED_PARTS for part in Path(name).parts):
        raise ValueError("Private/runtime paths are outside scan scope")
    if (
        path.name == ".env"
        or path.name.startswith(".env.")
        and path.name != ".env.example"
    ):
        raise ValueError("Personal environment files are outside scan scope")
    return path


def scan_repository(root, extra_files=(), reviewed=()):
    tracked = (
        subprocess.check_output(["git", "ls-files", "-z"], cwd=root)
        .decode()
        .split("\0")
    )
    candidates = sorted(set(filter(None, tracked)) | set(extra_files))
    baseline = {
        (x["path"], x["rule"], x["fingerprint"]): x
        for x in reviewed
        if str(x.get("status", "")).startswith("reviewed_")
    }
    scanned, excluded, findings = [], [], []
    for name in candidates:
        try:
            path = safe_file(root, name)
            if path.suffix.lower() not in TEXT_SUFFIXES or not path.is_file():
                excluded.append(name)
                continue
            raw = path.read_bytes()
            text = raw.decode("utf-8")
        except (OSError, UnicodeError, ValueError):
            excluded.append(name)
            continue
        scanned.append({"path": name, "sha256": hashlib.sha256(raw).hexdigest()})
        for result in scan_text(text, name):
            old = baseline.get((name, result["rule"], result["fingerprint"]))
            if old:
                result.update(
                    status=old["status"],
                    reason=old.get("reason"),
                    reviewSource="existing reviewed fingerprint; not a new student approval",
                )
            findings.append(result)
    return {
        "createdUtc": datetime.now(timezone.utc).isoformat(),
        "tool": "TLCN tracked-source regex scanner v2",
        "head": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root)
        .decode()
        .strip(),
        "scope": "Git-tracked UTF-8 source plus named new QA files; no private local state or history",
        "rules": list(RULES),
        "filesScanned": len(scanned),
        "excludedFiles": len(excluded),
        "newQaFilesIncluded": list(extra_files),
        "findings": findings,
        "unreviewedCandidates": sum(x["status"] == "needs_review" for x in findings),
        "confirmedLiteralSecrets": None,
        "limitations": "Regex detection cannot establish absence. Findings require review. No values exported.",
        "sourceFiles": scanned,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--extra-file", action="append", default=[])
    args = parser.parse_args()
    reviewed = (
        json.loads(args.baseline.read_text(encoding="utf-8"))["findings"]
        if args.baseline
        else []
    )
    report = scan_repository(args.root, args.extra_file, reviewed)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        json.dumps(
            {k: report[k] for k in ["filesScanned", "unreviewedCandidates", "head"]}
        )
    )
    return int(report["unreviewedCandidates"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
