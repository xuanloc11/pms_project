import unittest

from scripts.load_test import checks, classify, stats, target


class LoadTest(unittest.TestCase):
    def test_nearest_rank(self):
        rows = [{"ms": n, "status": 200} for n in range(100, 0, -1)]
        result = stats(rows)
        self.assertEqual([result[key] for key in ("p50", "p95", "p99")], [50, 95, 99])
        self.assertIsNone(stats([])["p95"])

    def test_classification(self):
        for status in (0, 500, 503, 599):
            self.assertEqual(classify(status), "technical")
        self.assertEqual(classify(409), "business")
        for status in (302, 401, 403, 422, 429):
            self.assertEqual(classify(status), "unexpected")

    def test_limits(self):
        groups = {
            name: stats([{"ms": ms, "status": 200}])
            for name, ms in (("ordinary", 2000), ("report", 5000))
        }
        total = stats([{"ms": 1, "status": 200}] * 99 + [{"ms": 1, "status": 0}])
        self.assertFalse(checks(groups, total)["technical"])
        total["technicalRate"] = 0.0099
        self.assertTrue(all(checks(groups, total).values()))
        for name in groups:
            groups[name]["p95"] += 1
            self.assertFalse(checks(groups, total)[name])
        groups["report"] = stats([])
        self.assertFalse(checks(groups, total)["report"])

    def test_origin(self):
        for host in ("127.0.0.1", "localhost", "[::1]"):
            url = f"http://{host}:8000"
            self.assertEqual(target(url), url)
        for url in (
            "https://stage.example",
            "http://localhost@evil.example",
            "http://localhost.evil.example",
            "file:///tmp",
        ):
            with self.assertRaises(ValueError):
                target(url)
        url = "https://stage.example"
        with self.assertRaises(ValueError):
            target(url, "other.example")
        self.assertEqual(target(url, "stage.example"), url)

    def test_retry_keeps_the_same_intent(self):
        from unittest.mock import patch

        from scripts.load_test import Session

        session = Session("http://127.0.0.1", {})
        statuses = iter([500, 201])

        def send(*args):
            session.rows.append({"status": next(statuses)})
            return {}

        with patch.object(session, "request", side_effect=send) as request, patch("time.sleep"):
            session.write(float("inf"), "/reservations", {}, "POST")
        self.assertEqual(request.call_count, 2)
        self.assertEqual(request.call_args_list[0], request.call_args_list[1])

    def test_managed_database(self):
        from scripts.load_seed import database_url

        for port in (15432, 15433):
            stored = {"pms_app": "unused", "port": port}
            url = database_url(stored, "pms_test_load", "pms_app")
            self.assertEqual((url.host, url.port), ("127.0.0.1", port))
            for name in ("pms_local", "pms_test_", "pms_test_a?host=outside"):
                with self.assertRaises(ValueError):
                    database_url(stored, name, "pms_app")

    def test_sticky_distribution(self):
        from collections import Counter

        from scripts.load_test import PAIR, distribute

        accounts = [dict(tenant=t, room=i) for t in "AB" for i in range(10)]
        sessions = distribute(accounts, PAIR)
        self.assertEqual(len({id(s.client) for s in sessions}), 20)
        self.assertEqual(
            Counter((s.origin, s.account["tenant"]) for s in sessions),
            {(origin, t): 5 for origin in PAIR for t in "AB"},
        )

    def test_worker_timing(self):
        from types import SimpleNamespace

        from flask import Flask
        from sqlalchemy import create_engine

        from scripts.load_worker import instrument

        app = Flask(__name__)
        engine = create_engine("sqlite://")
        app.extensions["sqlalchemy"] = SimpleNamespace(engine=engine)

        @app.get("/")
        def query():
            with engine.connect() as connection:
                connection.exec_driver_sql("SELECT 1")
            return "ok"

        from werkzeug.test import Client

        client = Client(instrument(app))
        for _ in range(2):
            response = client.get("/")
            self.assertEqual(response.status_code, 200)
            pid, count, elapsed, checkout, sql, cpu = response.headers["X-M06-Timing"].split(",")
            self.assertEqual(count, "1")
            self.assertGreater(int(pid), 0)
            self.assertGreaterEqual(float(elapsed) + 0.002, float(checkout) + float(sql))
            self.assertGreaterEqual(float(cpu), 0)
        engine.dispose()
