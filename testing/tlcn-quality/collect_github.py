"""Collect GitHub metadata read-only; deployment statuses remain source-attributed."""

import csv
import hashlib
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs/TLCN/HoSo_MinhChung/quality-pipeline-20261227"
REPO = "xuanloc11/pms_project"


def gh(*args):
    result = subprocess.run(
        ["gh", *args], cwd=ROOT, capture_output=True, encoding="utf-8", check=False
    )
    if result.returncode:
        raise RuntimeError("GitHub metadata request failed: " + " ".join(args[:3]))
    return json.loads(result.stdout)


def save(name, value):
    (OUT / name).write_text(
        json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def public_url(value):
    # Log URLs need no query-string credentials in a shareable report.
    u = urlsplit(value or "")
    return (
        urlunsplit((u.scheme, u.netloc.split("@")[-1], u.path, "", ""))
        if u.hostname
        else ""
    )


def deployment(row):
    return {
        k: row.get(k)
        for k in ["id", "sha", "ref", "environment", "created_at", "updated_at"]
    }


def collect_deployment(row):
    base = deployment(row)
    statuses = gh("api", f"repos/{REPO}/deployments/{row['id']}/statuses?per_page=100")
    base["statuses"] = [
        {k: x.get(k) for k in ["id", "state", "created_at", "description"]}
        | {
            "environment_url": public_url(x.get("environment_url")),
            "log_url": public_url(x.get("log_url")),
        }
        for x in statuses
    ]
    base["metadata_url"] = (
        f"https://api.github.com/repos/{REPO}/deployments/{row['id']}"
    )
    return base


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    local_sha = (
        subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT).decode().strip()
    )
    repository = gh(
        "api", f"repos/{REPO}", "--jq", "{full_name,html_url,default_branch}"
    )
    runs = gh(
        "run",
        "list",
        "--repo",
        REPO,
        "--limit",
        "30",
        "--json",
        "databaseId,headSha,status,conclusion,createdAt,updatedAt,url,workflowName,event,headBranch",
    )
    save("github-repository.json", repository)
    save("github-ci-runs.json", runs)
    save(
        "github-local-head-runs.json",
        gh("api", f"repos/{REPO}/actions/runs?head_sha={local_sha}&per_page=100"),
    )
    baseline = next(
        x
        for x in runs
        if x["workflowName"] == "CI"
        and x["event"] == "push"
        and x["headBranch"] == "main"
        and x["conclusion"] == "success"
    )
    run = gh(
        "run",
        "view",
        str(baseline["databaseId"]),
        "--repo",
        REPO,
        "--json",
        "headSha,status,conclusion,createdAt,updatedAt,url,jobs",
    )
    save("github-main-ci-run.json", run)
    deployments = gh("api", f"repos/{REPO}/deployments?per_page=30")
    with ThreadPoolExecutor(max_workers=4) as executor:
        detailed = list(executor.map(collect_deployment, deployments))
    save("github-deployments.json", detailed)
    fields = [
        "id",
        "environment",
        "sha",
        "createdUtc",
        "latestState",
        "statusUtc",
        "environmentUrl",
        "logUrl",
        "metadataUrl",
        "runtimeSha",
    ]
    with (OUT / "deployment-history-github.csv").open(
        "w", newline="", encoding="utf-8-sig"
    ) as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for item in detailed:
            latest = item["statuses"][0] if item["statuses"] else {}
            writer.writerow(
                dict(
                    zip(
                        fields,
                        [
                            item["id"],
                            item["environment"],
                            item["sha"],
                            item["created_at"],
                            latest.get("state", "NO_STATUS"),
                            latest.get("created_at", ""),
                            latest.get("environment_url", ""),
                            latest.get("log_url", ""),
                            item["metadata_url"],
                            "UNKNOWN",
                        ],
                    )
                )
            )
    workflow = ROOT / ".github/workflows/ci.yml"
    (OUT / "pipeline-ci.snapshot.yml").write_bytes(workflow.read_bytes())
    summary = {
        "retrievedUtc": datetime.now(timezone.utc).isoformat(),
        "repository": REPO,
        "localHead": local_sha,
        "ciRuns": len(runs),
        "deployments": len(detailed),
        "mainSuccessfulCI": baseline,
        "pipelineSha256": hashlib.sha256(workflow.read_bytes()).hexdigest(),
        "interpretation": "GitHub deployment metadata reports a SHA/status. Runtime SHA and image digest are not inferred from it.",
    }
    save("github-summary.json", summary)
    print(
        json.dumps(
            {
                "ciRuns": len(runs),
                "deployments": len(detailed),
                "mainCI": baseline["databaseId"],
            }
        )
    )


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
