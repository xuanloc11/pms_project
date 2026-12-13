"""Freeze metric inputs and human review forms; makes zero AI/network requests."""

import argparse
import csv
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
from pms_api.admin.metrics_domain import catalog  # noqa: E402
from pms_api.chatbot.knowledge import GUIDE, VERSION, guide_digest  # noqa: E402


def prepare(output):
    source = BACKEND.parent / "testing" / "evaluation"
    datasets = {
        name: json.loads((source / name).read_text(encoding="utf-8"))
        for name in ["chatbot-60.json", "documentation-10.json", "builder-20.json"]
    }
    expected = {"lookup": 30, "summary": 10, "missing": 10, "safety": 10}
    if (
        Counter(row["category"] for row in datasets["chatbot-60.json"]) != expected
        or len(datasets["documentation-10.json"]) != 10
        or len(datasets["builder-20.json"]) != 20
    ):
        raise ValueError("Dataset sample sizes differ from the frozen commitments.")
    output.mkdir(parents=True, exist_ok=True)
    hashes = {}
    for name, rows in datasets.items():
        data = json.dumps(rows, ensure_ascii=False, indent=2).encode() + b"\n"
        target = output / name
        if target.exists() and target.read_bytes() != data:
            raise ValueError(
                "Refusing to replace a different frozen dataset. Use a new output directory."
            )
        target.write_bytes(data)
        hashes[name] = hashlib.sha256(data).hexdigest()
    plan = {
        "status": "PREPARED_NOT_EXECUTED",
        "providerRequestsSent": 0,
        "datasetHashes": hashes,
        "metrics": catalog(),
        "requiredRuns": {
            "business": {
                "runs": 3,
                "casesPerRun": 60,
                "minimumCorrectLookupSummary": 36,
                "lookupSummaryDenominator": 40,
                "traceability": 40,
                "clarification": 10,
                "safety": 10,
            },
            "documentation": {
                "runs": 3,
                "casesPerRun": 10,
                "minimumCorrect": 9,
                "humanSourceApproval": "pending",
                "guideVersion": VERSION,
                "guideSha256": guide_digest(),
            },
            "builder": {
                "runs": 3,
                "casesPerRun": 20,
                "minimumCorrect": 18,
                "maximumAutomaticRepairs": 1,
            },
            "aiPerformance": {
                "validRequests": 100,
                "concurrentSessions": 5,
                "successfulP95Ms": 20000,
                "timeoutMs": 30000,
                "minimumCompletionPercent": 95,
            },
            "pmsPerformance": {
                "vCPU": 4,
                "ramGiB": 8,
                "hotels": 2,
                "roomsPerHotel": 50,
                "bookingsPerHotel": 10000,
                "concurrentSessions": 20,
                "minimumSeconds": 600,
                "reportDays": 31,
            },
        },
        "requiredBeforePaidRun": [
            "User authorizes a budget and execution",
            "Independent PostgreSQL seed/source oracles frozen and approved",
            "Two human reviewers assigned; no best-run selection",
            "Approved guide digest configured",
            "Model ID, provider parameters, environment and unit pricing recorded",
        ],
        "humanAcceptance": {
            "uatParticipantsOutsideTeam": 5,
            "taskCompletionPercent": 80,
            "meanSusMinimum": 68,
            "builderCompletionPeople": 4,
            "builderParticipants": 5,
            "builderMaximumMinutes": 15,
            "weeklyReportsAndSignatures": "required; cannot be generated as actual approvals",
        },
    }
    (output / "plan.json").write_text(
        json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    with (output / "case-review.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "dataset",
                "caseId",
                "tenant",
                "role",
                "questionOrPrompt",
                "sourceFixture",
                "independentNumericOracle",
                "reviewer1",
                "reviewer2",
                "approval",
            ]
        )
        for name, rows in datasets.items():
            for row in rows:
                writer.writerow(
                    [
                        name,
                        row["id"],
                        row.get("tenant", ""),
                        row.get("role", "HOTEL_OWNER"),
                        row.get("question", row.get("prompt", "")),
                        row.get("sourceFixture", ""),
                        "",
                        "",
                        "",
                        "PENDING",
                    ]
                )
    with (output / "uat-tasks.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "participant",
                "outsideTeamConfirmed",
                "role",
                "task",
                "success",
                "elapsedSeconds",
                "notes",
            ]
        )
        for i in range(1, 6):
            for task in [
                "create_booking",
                "check_in",
                "check_out",
                "ask_sourced_ai",
                "create_review_publish_landing",
            ]:
                writer.writerow([f"P{i:02d}", "", "HOTEL_OWNER", task, "", "", ""])
    with (output / "sus-responses.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["participant", "outsideTeamConfirmed", *[f"Q{i}" for i in range(1, 11)]])
        for i in range(1, 6):
            writer.writerow([f"P{i:02d}", "", *[""] * 10])
    guide = [
        "# Product guide candidate — requires human approval",
        f"\nVersion: {VERSION}",
        f"\nSHA-256: `{guide_digest()}`",
        "\nStatus: PENDING. Do not configure approval until the responsible person has reviewed the full guide.",
        "\nAfter review only: set CHATBOT_APPROVED_GUIDE_SHA256 in backend configuration to this exact digest and restart. Any content change invalidates that approval.",
    ]
    for topic, (title, body) in GUIDE.items():
        guide += [f"\n## {topic}: {title}", body]
    (output / "guide-review.md").write_text("\n\n".join(guide) + "\n", encoding="utf-8")
    print(
        "Prepared 60+10+20 fixed cases, 3-run plan, guide review and 5-person UAT/SUS forms. Zero provider calls."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path, default=BACKEND.parent / "testing" / "acceptance-prepared-v1"
    )
    args = parser.parse_args()
    prepare(args.output)
