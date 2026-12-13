"""Required integration gates must not turn green because a fixture skipped."""

import importlib.util
import io
import unittest
from pathlib import Path


def runner_module():
    path = Path(__file__).resolve().parents[1] / "scripts" / "run_ci_tests.py"
    spec = importlib.util.spec_from_file_location("ci_runner", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class CIRunnerTests(unittest.TestCase):
    def test_a_skipped_required_test_is_a_failed_gate(self):
        class Skipped(unittest.TestCase):
            @unittest.skip("fixture unavailable")
            def test_required(self):
                pass

        runner = runner_module()
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(Skipped)
        result = runner.RequiredTestRunner(stream=io.StringIO()).run(suite)
        self.assertFalse(result.wasSuccessful())

    def test_missing_test_urls_fail_before_discovery(self):
        with self.assertRaisesRegex(ValueError, "both"):
            runner_module().require_database_urls({})

    def test_database_bootstrap_rejects_remote_targets_and_libpq_overrides(self):
        from scripts.ci_database import admin_config

        for value in (
            "invalid-secret-bearing-input",
            "postgresql://admin:secret@db.example.com/postgres",
            "postgresql://admin:secret@localhost/pms_local",
            "postgresql://admin:secret@localhost/postgres?host=db.example.com",
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                admin_config(value)
        self.assertEqual(
            admin_config("postgresql://admin:secret@127.0.0.1:25432/postgres")["port"], 25432
        )


class ShardTests(unittest.TestCase):
    def cases(self):
        class First(unittest.TestCase):
            def test_one(self):
                pass

            def test_two(self):
                pass

        class Second(unittest.TestCase):
            def test_other(self):
                pass

        loader = unittest.defaultTestLoader
        return list(loader.loadTestsFromTestCase(First)) + list(
            loader.loadTestsFromTestCase(Second)
        )

    def test_shards_are_disjoint_complete_and_keep_each_class_together(self):
        runner = runner_module()
        cases = self.cases()
        shards = [runner.shard_cases(cases, i, 3) for i in range(3)]
        ids = [case.id() for shard in shards for case in shard]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(set(ids), {case.id() for case in cases})
        locations = {}
        for i, shard in enumerate(shards):
            for case in shard:
                locations.setdefault(type(case), set()).add(i)
        self.assertTrue(all(len(values) == 1 for values in locations.values()))
        self.assertEqual(
            [case.id() for case in runner.shard_cases(cases, 0, 1)], [case.id() for case in cases]
        )

    def test_invalid_shard_cannot_silently_omit_tests(self):
        for index, count in ((0, 0), (-1, 2), (2, 2)):
            with self.subTest(index=index, count=count), self.assertRaises(ValueError):
                runner_module().shard_cases(self.cases(), index, count)
