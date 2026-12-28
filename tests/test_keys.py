"""Concurrent keyring lookups coalesce; nothing is retained between calls.

Freshness matches the uncached behavior: every lookup that is not concurrent
with an in-flight lookup of the same slot spawns its own secret-tool, so a
key replaced or removed in another process is picked up immediately. A lookup
that starts during a store/clear of its slot never delivers a result that may
predate that write after the write returns; its callers retry instead.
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
            keys._writing.clear()

    def tearDown(self):
        with keys._lock:
            keys._inflight.clear()
            keys._writing.clear()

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

    def test_lookup_during_store_retries_after_store_returns(self):
        """A lookup started during a store must not deliver the pre-store value
        after the store returns; it retries with a fresh subprocess."""
        store_started = threading.Event()
        allow_store_return = threading.Event()
        lookup_started = threading.Event()
        allow_lookup_return = threading.Event()
        lookups = []

        def fake_run(args, **kwargs):
            if args[1] == "store":
                store_started.set()
                allow_store_return.wait(5)
                return completed()
            lookups.append(args)
            if len(lookups) == 1:
                lookup_started.set()
                allow_lookup_return.wait(5)
                return completed("old\n")
            return completed("new\n")

        with patch("belleprose.keys.subprocess.run", side_effect=fake_run):
            stored = []
            store = threading.Thread(target=run_keyring, args=(stored, prefs(), "store", "new"))
            store.start()
            self.assertTrue(store_started.wait(5))
            found = []
            lookup = threading.Thread(target=run_keyring, args=(found,))
            lookup.start()
            self.assertTrue(lookup_started.wait(5))
            # The store returns while the lookup's subprocess is still in flight.
            allow_store_return.set()
            store.join(5)
            self.assertFalse(store.is_alive())
            self.assertEqual(stored, [""])
            # The lookup's first subprocess now finishes with the pre-store value.
            allow_lookup_return.set()
            lookup.join(5)
            self.assertFalse(lookup.is_alive())
            self.assertEqual(found, ["new"])  # retried; "old" was never delivered
            self.assertEqual(len(lookups), 2)
            self.assertEqual(keys._inflight, {})
            self.assertEqual(keys._writing, {})

    def test_waiter_during_store_also_retries(self):
        """A caller that coalesced onto a lookup started during a store must not
        receive the pre-store value after the store returns either."""
        store_started = threading.Event()
        allow_store_return = threading.Event()
        lookup_started = threading.Event()
        allow_lookup_return = threading.Event()
        lookups = []

        def fake_run(args, **kwargs):
            if args[1] == "store":
                store_started.set()
                allow_store_return.wait(5)
                return completed()
            lookups.append(args)
            if len(lookups) == 1:
                lookup_started.set()
                allow_lookup_return.wait(5)
                return completed("old\n")
            return completed("new\n")

        with patch("belleprose.keys.subprocess.run", side_effect=fake_run):
            store = threading.Thread(target=run_keyring, args=([], prefs(), "store", "new"))
            store.start()
            self.assertTrue(store_started.wait(5))
            results = []
            owner = threading.Thread(target=run_keyring, args=(results,))
            owner.start()
            self.assertTrue(lookup_started.wait(5))
            waiter = threading.Thread(target=run_keyring, args=(results,))
            waiter.start()
            self.assertTrue(wait_until_attached(waiter), "waiter never coalesced")
            allow_store_return.set()
            store.join(5)
            self.assertFalse(store.is_alive())
            allow_lookup_return.set()
            owner.join(5)
            waiter.join(5)
            self.assertFalse(owner.is_alive())
            self.assertFalse(waiter.is_alive())
            self.assertEqual(sorted(results), ["new", "new"])
            self.assertEqual(keys._inflight, {})
            self.assertEqual(keys._writing, {})

    def test_lookup_during_overlapping_writes_retries(self):
        """With two overlapping stores, a lookup started during the first must
        not deliver a value that predates a store which returned earlier."""
        state = ["v0"]
        store_calls = []
        lookup_calls = []
        store_started = [threading.Event(), threading.Event()]
        allow_store = [threading.Event(), threading.Event()]
        lookup_started = [threading.Event() for _ in range(4)]
        allow_lookup = [threading.Event() for _ in range(4)]

        def fake_run(args, **kwargs):
            if args[1] == "store":
                index = len(store_calls)
                store_calls.append(args)
                store_started[index].set()
                allow_store[index].wait(5)
                state[0] = "v%d" % (index + 1)
                return completed()
            index = len(lookup_calls)
            lookup_calls.append(args)
            captured = state[0]  # the subprocess read the keyring when it started
            lookup_started[index].set()
            allow_lookup[index].wait(5)
            return completed(captured + "\n")

        with patch("belleprose.keys.subprocess.run", side_effect=fake_run):
            first = threading.Thread(target=run_keyring, args=([], prefs(), "store", "one"))
            first.start()
            self.assertTrue(store_started[0].wait(5))
            found = []
            lookup = threading.Thread(target=run_keyring, args=(found,))
            lookup.start()
            self.assertTrue(lookup_started[0].wait(5))
            # A second store starts while the first store and the lookup are in
            # flight; its write-start detach must mark the during-write lookup
            # for retry, not delivery.
            second = threading.Thread(target=run_keyring, args=([], prefs(), "store", "two"))
            second.start()
            self.assertTrue(store_started[1].wait(5))
            allow_store[0].set()
            first.join(5)
            self.assertFalse(first.is_alive())
            # The lookup's first subprocess finishes with the value it read
            # before either store committed.
            allow_lookup[0].set()
            allow_store[1].set()
            second.join(5)
            self.assertFalse(second.is_alive())
            for event in allow_lookup[1:]:
                event.set()
            lookup.join(5)
            self.assertFalse(lookup.is_alive())
            self.assertEqual(found, ["v2"])  # never the pre-store "v0" or "v1"
            self.assertEqual(keys._inflight, {})
            self.assertEqual(keys._writing, {})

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
