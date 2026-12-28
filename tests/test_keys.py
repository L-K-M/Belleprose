"""Concurrent keyring lookups coalesce; nothing is retained between calls.

Freshness matches the uncached behavior: every lookup that is not concurrent
with an in-flight lookup of the same slot spawns its own secret-tool, so a
key replaced or removed in another process is picked up immediately.
"""

import sys
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from belleprose import keys


def prefs(provider="custom", url="https://example.org/chat", legacy_key=False):
    return SimpleNamespace(provider=provider, url=url, legacy_key=legacy_key)


def completed(stdout="", returncode=0):
    return SimpleNamespace(stdout=stdout, returncode=returncode)


def run_keyring(results, settings=None, operation="lookup", value=None):
    try:
        results.append(keys.keyring(settings or prefs(), operation, value))
    except ValueError as exc:
        results.append(exc)


def wait_until_attached(thread, timeout=5):
    """Wait until *thread* is blocked inside keyring() as a coalesced caller."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        frame = sys._current_frames().get(thread.ident)
        while frame:
            if (
                frame.f_code.co_name == "keyring"
                and frame.f_code.co_filename.endswith("keys.py")
                and frame.f_locals.get("owner") is False
            ):
                return True
            frame = frame.f_back
        time.sleep(0.01)
    return False


class KeyringCoalescingTests(unittest.TestCase):
    def setUp(self):
        with keys._lock:
            keys._inflight.clear()

    def tearDown(self):
        with keys._lock:
            keys._inflight.clear()

    def test_sequential_lookups_are_always_fresh(self):
        """A key replaced in another process is picked up by the next lookup."""
        with patch("belleprose.keys.subprocess.run") as run:
            run.side_effect = [completed("first\n"), completed("second\n"), completed("")]
            self.assertEqual(keys.keyring(prefs()), "first")
            self.assertEqual(keys.keyring(prefs()), "second")
            self.assertEqual(keys.keyring(prefs()), "")  # empty results are not retained
            self.assertEqual(run.call_count, 3)

    def test_concurrent_lookups_share_one_subprocess(self):
        release = threading.Event()
        started = threading.Event()
        calls = []

        def fake_run(args, **kwargs):
            calls.append(args)
            started.set()
            release.wait(5)
            return completed("secret\n")

        with patch("belleprose.keys.subprocess.run", side_effect=fake_run):
            results = []
            owner = threading.Thread(target=run_keyring, args=(results,))
            owner.start()
            self.assertTrue(started.wait(5))
            waiter = threading.Thread(target=run_keyring, args=(results,))
            waiter.start()
            self.assertTrue(wait_until_attached(waiter), "waiter never coalesced")
            release.set()
            owner.join(5)
            waiter.join(5)
            self.assertEqual(sorted(results), ["secret", "secret"])
            self.assertEqual(len(calls), 1)
            self.assertEqual(keys._inflight, {})

    def test_store_detaches_inflight_lookup(self):
        """A lookup started after a store never receives the pre-store result."""
        release = threading.Event()
        started = threading.Event()
        calls = []

        def fake_run(args, **kwargs):
            calls.append(args)
            if len(calls) == 1:
                started.set()
                release.wait(5)
                return completed("old\n")
            return completed("new\n")

        with patch("belleprose.keys.subprocess.run", side_effect=fake_run):
            stale = []
            owner = threading.Thread(target=run_keyring, args=(stale,))
            owner.start()
            self.assertTrue(started.wait(5))
            keys.keyring(prefs(), "store", "new")  # detaches the in-flight lookup
            fresh = []
            later = threading.Thread(target=run_keyring, args=(fresh,))
            later.start()
            later.join(5)
            self.assertEqual(fresh, ["new"])  # did not attach to the pre-store lookup
            release.set()
            owner.join(5)
            # The pre-store lookup keeps its own result; it started before the store.
            self.assertEqual(stale, ["old"])
            self.assertEqual(keys._inflight, {})  # completion repopulated nothing

    def test_errors_reach_waiters_and_are_not_retained(self):
        release = threading.Event()
        started = threading.Event()
        calls = []

        def fake_run(args, **kwargs):
            calls.append(args)
            if len(calls) == 1:
                started.set()
                release.wait(5)
                return completed(returncode=1)
            return completed("recovered\n")

        with patch("belleprose.keys.subprocess.run", side_effect=fake_run):
            results = []
            owner = threading.Thread(target=run_keyring, args=(results,))
            owner.start()
            self.assertTrue(started.wait(5))
            waiter = threading.Thread(target=run_keyring, args=(results,))
            waiter.start()
            self.assertTrue(wait_until_attached(waiter))
            release.set()
            owner.join(5)
            waiter.join(5)
            self.assertEqual(len(results), 2)
            for result in results:
                self.assertIsInstance(result, ValueError)
            self.assertEqual(keys._inflight, {})
            self.assertEqual(keys.keyring(prefs()), "recovered")  # retried, not cached
            self.assertEqual(len(calls), 2)

    def test_slots_are_independent(self):
        with patch("belleprose.keys.subprocess.run") as run:
            run.return_value = completed("secret\n")
            keys.keyring(prefs())
            keys.keyring(prefs(provider="openai", url="https://api.openai.com/v1/chat/completions"))
            keys.keyring(prefs(legacy_key=True))
            self.assertEqual(run.call_count, 3)

    def test_store_arguments_unchanged(self):
        with patch("belleprose.keys.subprocess.run") as run:
            run.return_value = completed()
            keys.keyring(prefs(legacy_key=True), "store", "value")
            args = run.call_args.args[0]
            self.assertEqual(args[:2], ["/usr/bin/secret-tool", "store"])
            self.assertIn("--label=Belleprose · custom", args)
            self.assertEqual(
                args[-6:],
                [
                    "application",
                    "proofmark",
                    "provider",
                    "custom",
                    "endpoint",
                    "https://example.org/chat",
                ],
            )
            self.assertEqual(run.call_args.kwargs["input"], "value")


if __name__ == "__main__":
    unittest.main()
