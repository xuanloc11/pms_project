"""Closed-loop HTTP workload for M06. Never follows redirects or uses proxies."""

import argparse
import ipaddress
import json
import math
import os
import platform
import subprocess
import threading
import time
import uuid
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from http.client import HTTPException
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import (
    HTTPCookieProcessor,
    HTTPRedirectHandler,
    ProxyHandler,
    Request,
    build_opener,
)

ROOT = Path(__file__).resolve().parents[1]


def target(url, confirm=None):
    parts = urlsplit(url)
    host = parts.hostname
    if (
        not host
        or parts.scheme not in ("http", "https")
        or parts.username is not None
        or parts.path not in ("", "/")
        or parts.query
        or parts.fragment
        or "\\" in url
        or any(c.isspace() for c in url)
    ):
        raise ValueError("Expected HTTP(S) origin")
    try:
        local = ipaddress.ip_address(host).is_loopback
    except ValueError:
        local = host == "localhost"
    if not local and (confirm != host or parts.scheme != "https"):
        raise ValueError("Remote targets require HTTPS and --confirm-remote-target HOST")
    return url.rstrip("/")


def classify(status):
    if status == 0 or 500 <= status < 600:
        return "technical"
    if status == 409:
        return "business"
    return "success" if 200 <= status < 300 else "unexpected"


def stats(rows):
    values = sorted(r["ms"] for r in rows)
    n = len(values)
    counts = Counter(classify(r["status"]) for r in rows)
    return dict(
        requests=n,
        counts=dict(counts),
        technicalRate=counts["technical"] / n if n else None,
        **{f"p{q}": values[math.ceil(n * q / 100) - 1] if n else None for q in (50, 95, 99)},
    )


def checks(groups, total):
    result = {}
    for name, limit in (("ordinary", 2000), ("report", 5000)):
        group = groups[name]
        result[name] = bool(group["counts"].get("success") and group["p95"] <= limit)
    result["technical"] = total["technicalRate"] is not None and total["technicalRate"] < 0.01
    result["validResponses"] = not total["counts"].get("unexpected")
    return result


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class Session:
    def __init__(self, origin, account):
        self.origin = origin
        self.account = account
        self.client = build_opener(ProxyHandler({}), NoRedirect(), HTTPCookieProcessor(CookieJar()))
        self.rows = []
        self.csrf = ""

    def request(self, path, body=None, method="GET", label=None, key=None):
        endpoint = label or path.split("?")[0]
        group = "report" if path.startswith("/reports/") else "ordinary"
        if path == "/auth/login":
            group = "login"
        else:
            path = "/tenants/" + self.account["tenant"] + path
        headers = {
            "Origin": self.origin,
            "Content-Type": "application/json",
            "X-CSRF-Token": self.csrf,
            "Idempotency-Key": key or uuid.uuid4().hex,
        }
        req = Request(
            self.origin + "/api" + path,
            data=json.dumps(body).encode() if body is not None else None,
            headers=headers,
            method=method,
        )
        timestamp = datetime.now(UTC).isoformat()
        start = time.perf_counter()
        status = 0
        payload = b""
        timing = None
        try:
            try:
                response = self.client.open(req, timeout=30)
            except HTTPError as exc:
                response = exc
            with response:
                payload = response.read()
                status = response.status
                timing = response.headers.get("X-M06-Timing")
        except OSError, HTTPException:
            pass
        row = dict(
            at=timestamp,
            origin=self.origin,
            session=self.account["tenant"] + self.account["room"],
            group=group,
            endpoint=method + " " + endpoint,
            status=status,
            ms=round(1000 * (time.perf_counter() - start), 3),
        )
        if timing and self.origin in PAIR:
            pid, count, app, pool, sql, cpu = timing.split(",")
            row.update(
                pid=int(pid),
                queries=int(count),
                appMs=float(app),
                checkoutMs=float(pool),
                sqlMs=float(sql),
                cpuMs=float(cpu),
            )
            row["outsideMs"] = round(row["ms"] - row["appMs"], 3)
            row["otherAppMs"] = round(row["appMs"] - row["checkoutMs"] - row["sqlMs"], 3)
        self.rows.append(row)
        if status and status >= 400:
            try:
                row["code"] = json.loads(payload).get("code")
            except ValueError, AttributeError:
                pass
        if 200 <= status < 300 and body is not None:
            return json.loads(payload)
        return {}

    def login(self):
        result = self.request(
            "/auth/login", {k: self.account[k] for k in ("email", "password")}, "POST"
        )
        self.csrf = result.get("csrfToken", "")
        return bool(self.csrf)

    def write(self, deadline, path, body, method, label=None):
        # Resume the same stay after a lost response, retaining the original intent.
        key = uuid.uuid4().hex
        while True:
            result = self.request(path, body, method, label, key)
            if classify(self.rows[-1]["status"]) != "technical" or time.monotonic() >= deadline:
                return result
            time.sleep(0.5)

    def cycle(self, day, iteration, deadline):
        a = self.account
        t = a["tenant"]
        room = a["room"]
        if a["role"] == "ACCOUNTANT" or (a["role"] == "HOTEL_OWNER" and iteration % 2 == 0):
            report = ("financial", "operations")[iteration % 2]
            self.request(f"/reports/{report}?start_date={day - timedelta(days=31)}&end_date={day}")
            return
        if a["role"] == "HOTEL_OWNER" and iteration == 1:
            self.request("/workspace")
            return
        tomorrow = day + timedelta(days=1)
        self.request(f"/availability?start_date={day}&end_date={tomorrow}")
        if time.monotonic() >= deadline:
            return
        data = dict(
            guest="M06 Guest",
            phone="0900000000",
            room=room,
            sourceId=t + "direct",
            checkIn=str(day),
            checkOut=str(tomorrow),
        )
        booking = self.write(deadline, "/reservations", data, "POST")
        if not booking:
            return
        path = "/reservations/" + booking["id"]
        for suffix, body, method, label in [
            ("", dict(data, guest="M06 Updated"), "PATCH", ""),
            ("/status", dict(status="IN_HOUSE"), "POST", "/checkin"),
            (
                "/payments",
                dict(amount=800000, methodId=t + "cash", fundId=t + "fund"),
                "POST",
                "/payments",
            ),
            ("/status", dict(status="CHECKED_OUT"), "POST", "/checkout"),
        ]:
            if suffix != "/payments":
                body["expectedVersion"] = booking["version"]
            booking = self.write(deadline, path + suffix, body, method, "/reservations/:id" + label)
            if not booking:
                return
        self.write(
            deadline,
            f"/rooms/{room}/condition",
            dict(condition="clean"),
            "POST",
            "/rooms/:room/condition",
        )

    def run(self, day, barrier, clock):
        barrier.wait()
        iteration = 0
        while time.monotonic() < clock["deadline"]:
            self.cycle(day, iteration, clock["deadline"])
            iteration += 1
            time.sleep(0.3)


def machine():
    if os.name == "nt":
        import ctypes

        memory = (ctypes.c_ulonglong * 8)()
        memory[0] = ctypes.sizeof(memory)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory)):
            raise OSError("Cannot determine RAM")
        ram = memory[1]
    else:
        ram = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
    return dict(cpu=os.cpu_count(), ramGiB=round(ram / 2**30, 3), os=platform.platform())


PAIR = ("http://127.0.0.1:18006", "http://127.0.0.1:18007")


def distribute(accounts, origins):
    ordered = sorted(accounts, key=lambda a: (a["room"], a["tenant"]))
    # Reverse every second pair to balance hotels and roles across both workers.
    return [Session(origins[(i + i // 2) % len(origins)], a) for i, a in enumerate(ordered)]


def breakdown(rows):
    measured = [r for r in rows if "pid" in r]
    if not measured:
        return {}
    return {
        "samples": len(measured),
        "pids": sorted({r["pid"] for r in measured}),
        "means": {
            key: round(sum(r[key] for r in measured) / len(measured), 3)
            for key in (
                "ms",
                "queries",
                "appMs",
                "checkoutMs",
                "sqlMs",
                "cpuMs",
                "outsideMs",
                "otherAppMs",
            )
        },
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", default="http://127.0.0.1:18006")
    parser.add_argument("--confirm-remote-target")
    parser.add_argument("--sessions", type=int, default=20)
    parser.add_argument("--seconds", type=int, default=600)
    parser.add_argument("--fixture", type=Path, default=ROOT / ".local-postgres/pms_test_load.json")
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--server", choices=["werkzeug", "gunicorn-2x4", "windows-2x4"], default="werkzeug"
    )
    args = parser.parse_args()
    origin = target(args.target, args.confirm_remote_target)
    if args.server == "windows-2x4" and origin != PAIR[0]:
        parser.error("windows-2x4 requires the two built-in loopback ports")
    origins = PAIR if args.server == "windows-2x4" else (origin,)
    fixture = json.loads(args.fixture.read_text(encoding="utf-8"))
    day = date.fromisoformat(fixture["anchor"])
    accounts = fixture["accounts"]
    if not 1 <= args.sessions <= len(accounts) or args.seconds < 1:
        parser.error("Invalid sessions or duration")
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    output = args.output or ROOT / ".test-results" / ("m06-" + sha[:7])
    output.mkdir(parents=True, exist_ok=True)
    sessions = distribute(accounts, origins)[: args.sessions]
    clock = {}

    def start():
        clock.update(start=datetime.now(UTC).isoformat(), deadline=time.monotonic() + args.seconds)

    barrier = threading.Barrier(len(sessions), action=start)
    with ThreadPoolExecutor(max_workers=len(sessions)) as pool:
        if not all(list(pool.map(lambda s: s.login(), sessions))):
            raise SystemExit(f"Login failed: {Counter(s.rows[0]['status'] for s in sessions)}")
        list(pool.map(lambda s: s.run(day, barrier, clock), sessions))
    end = datetime.now(UTC).isoformat()
    rows = [row for s in sessions for row in s.rows]
    grouped = defaultdict(list)
    endpoints = defaultdict(list)
    with (output / "requests.jsonl").open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row) + "\n")
            grouped[row["group"]].append(row)
            endpoints[row["endpoint"]].append(row)
    groups = {key: stats(grouped[key]) for key in ("ordinary", "report", "login")}
    total = stats(rows)
    verdict = checks(groups, total)
    if args.server == "windows-2x4":
        workers = [
            {r.get("pid") for r in rows if r["origin"] == o and r["status"] == 200} for o in origins
        ]
        verdict["workerIdentity"] = (
            all(len(w) == 1 and None not in w for w in workers) and workers[0] != workers[1]
        )
    host = machine()
    compliant = (
        host["cpu"] == 4
        and host["ramGiB"] == 8
        and args.server == "gunicorn-2x4"
        and urlsplit(origin).hostname == "127.0.0.1"
        and platform.system() == "Linux"
    )
    report = dict(
        metricCode="M06",
        sha=sha,
        start=clock["start"],
        end=end,
        machine=host,
        server=args.server,
        postgres=fixture["postgres"],
        environmentCompliant=compliant,
        importerSupported=False,
        config=dict(
            origin=origin,
            origins=origins,
            seconds=args.seconds,
            sessions=args.sessions,
            anchor=str(day),
            seed=fixture["seed"],
            hotels=2,
            roomsPerHotel=50,
            bookingsPerHotel=10000,
            reportDays=31,
            thinkSeconds=0.3,
            roles=dict(Counter(s.account["role"] for s in sessions)),
            mix="Desk stay cycles, accountants reports, owners alternating report and stay with one workspace each",
        ),
        groups=groups,
        endpoints={k: stats(v) for k, v in endpoints.items()},
        serverTiming={k: breakdown(v) for k, v in endpoints.items()}
        if args.server == "windows-2x4"
        else {},
        total=total,
        thresholds=dict(ordinaryP95Ms=2000, reportP95Ms=5000, technicalRateExclusive=0.01),
        checks=verdict,
        thresholdsPassed=all(verdict.values()),
        trialOnly=not compliant or args.seconds < 600 or args.sessions != 20,
    )
    (output / "M06-load.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(groups))


if __name__ == "__main__":
    main()
