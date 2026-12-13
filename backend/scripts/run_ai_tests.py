"""Run one namespace-isolated AI HTTP host with external sockets blocked."""

import sys
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
from scripts.test_network import loopback_only  # noqa: E402

if __name__ == "__main__":
    module = sys.argv[1] if len(sys.argv) == 2 else ""
    if module not in {"chatbot", "marketing"}:
        raise SystemExit("Choose chatbot or marketing")
    with loopback_only():
        suite = unittest.defaultTestLoader.discover(str(BACKEND / "pms_api" / module / "tests"))
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        raise SystemExit(0 if result.wasSuccessful() and not result.skipped else 1)
