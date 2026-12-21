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
