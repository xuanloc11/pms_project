"""Explicit operator-only synthetic benchmark. Never invoked from an HTTP request.

Run once per container with python -m pms_api.ai.acceptance --live-3.
No tenant messages, real hotel reports or published drafts enter this runner.
"""

import argparse
import hashlib
import json
import os
import stat
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

from common import ApiError

FROZEN = "e48e185e2d21408faf6f2ce2fb5f1e38dd1c9aca4822df8a085a65c309da159e"
GUIDE = "95b343f5351a73c007541169c687d4b7e62d2a0db4e4e60fcf42f15d07bd21fd"
ROOT = Path("/tmp/loha-ai-acceptance-v1")
OUTPUT = ROOT / "evidence.json"
PACE = 0.35


def read_evidence():
    try:
        info = ROOT.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise FileNotFoundError
        if OUTPUT.is_symlink() or OUTPUT.stat().st_size > 16_000_000:
            raise FileNotFoundError
        return json.loads(OUTPUT.read_bytes())
    except OSError, ValueError, AttributeError:
        raise ApiError(404, "no_evidence", "Chưa có tệp kết quả đánh giá.") from None


def dataset():
    from ..chatbot.knowledge import guide_digest

    raw = Path(__file__).with_name("acceptance_v1.json").read_bytes().strip()
    if hashlib.sha256(raw).hexdigest() != FROZEN or guide_digest() != GUIDE:
        raise ValueError("Unapproved dataset or guide revision")
    return json.loads(raw)


def now():
    return datetime.now(UTC).isoformat()


def execute(app, configs, data, run_case):
    # Separate from interactive chat quotas. Exactly 3 x (66 provider chat +
    # 4 local permission cases + 20 builder), no retries or automatic repair.
    ROOT.mkdir(mode=0o700)
    stop = threading.Event()
    lock = threading.Lock()
    report = dict(
        startedAt=now(),
        status="running",
        dataset=FROZEN,
        guide=GUIDE,
        models={k: v["model"] for k, v in configs.items()},
        results=[],
    )

    def checkpoint():
        tmp = ROOT / "progress"
        tmp.write_text(
            json.dumps(report, ensure_ascii=False, separators=(",", ":")), encoding="utf8"
        )
        tmp.replace(OUTPUT)

    checkpoint()

    def session(worker, provider, rounds):
        config = configs[provider]
        for number, cases in rounds:
            for case in cases:
                if stop.is_set():
                    return
                started = now()
                with app.app_context():
                    row = run_case(
                        case,
                        config=config,
                        source=data["sources"].get(case["id"]),
                        guide_digest=GUIDE,
                    )
                row.update(round=number, session=worker, startedAt=started)
                with lock:
                    report["results"].append(row)
                    if len(report["results"]) % 5 == 0:
                        checkpoint()
                        print("completed", len(report["results"]), flush=True)
                    # Abort a systemic access or quota failure instead of burning the run.
                    last = [
                        x
                        for x in report["results"]
                        if x["session"].startswith(provider) and x["attempted"]
                    ][-5:]
                    if len(last) == 5 and all(
                        x["error"] in ("rate_limited", "provider_rejected") for x in last
                    ):
                        stop.set()
                if row["error"] == "rate_limited":
                    stop.wait(30)
                elif provider == "chatbot":
                    stop.wait(PACE)

    try:
        with ThreadPoolExecutor(max_workers=7) as pool:
            jobs = []
            for provider, count in [("chatbot", 5), ("marketing", 2)]:
                group = [
                    c for c in data["cases"] if c["id"].startswith("B") == (provider == "marketing")
                ]
                for index in range(count):
                    rounds = [(n, group[index::count]) for n in (1, 2, 3)]
                    jobs.append(pool.submit(session, provider + str(index + 1), provider, rounds))
            for job in jobs:
                job.result()
        report["status"] = "complete" if len(report["results"]) == 270 else "interrupted"
    finally:
        report["endedAt"] = now()
        if report["status"] == "running":
            report["status"] = "interrupted"
        checkpoint()
        print(report["status"], len(report["results"]), flush=True)


def main():
    from pms_api import create_app
    from pms_api.ai.evaluation import run_case
    from pms_api.ai.settings import effective
    from pms_api.extensions import db

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live-3", action="store_true", help="Paid run, max 258 requests")
    args = parser.parse_args()
    data = dataset()
    app = create_app()
    with app.app_context():
        configs = {name: effective(name) for name in ("chatbot", "marketing")}
        db.session.rollback()
    for name, c in configs.items():
        if not c.get("key") or not c.get("enabled") or not c.get("model") or c.get("storageError"):
            raise SystemExit(name + " unavailable")
        print(name, c["model"], flush=True)
    if args.live_3:
        execute(app, configs, data, run_case)


if __name__ == "__main__":
    main()
