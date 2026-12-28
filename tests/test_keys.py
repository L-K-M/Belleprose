"""Keyring lookups are cached per slot; store and clear invalidate the slot."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from belleprose import keys


def prefs(provider="custom", url="https://example.org/chat", legacy_key=False):
    return SimpleNamespace(provider=provider, url=url, legacy_key=legacy_key)


def completed(stdout="", returncode=0):
    return SimpleNamespace(stdout=stdout, returncode=returncode)


class KeyringCacheTests(unittest.TestCase):
    def setUp(self):
        keys._cache.clear()

    def tearDown(self):
        keys._cache.clear()

    def test_lookup_is_cached_per_slot(self):
        with patch("belleprose.keys.subprocess.run") as run:
            run.return_value = completed("secret\n")
            self.assertEqual(keys.keyring(prefs()), "secret")
            self.assertEqual(keys.keyring(prefs()), "secret")
            self.assertEqual(run.call_count, 1)

    def test_slots_are_independent(self):
        with patch("belleprose.keys.subprocess.run") as run:
            run.return_value = completed("secret\n")
            keys.keyring(prefs())
            keys.keyring(prefs(provider="openai", url="https://api.openai.com/v1/chat/completions"))
            keys.keyring(prefs(legacy_key=True))
            self.assertEqual(run.call_count, 3)

    def test_store_and_clear_invalidate(self):
        with patch("belleprose.keys.subprocess.run") as run:
            run.return_value = completed("old\n")
            self.assertEqual(keys.keyring(prefs()), "old")
            run.return_value = completed("new\n")
            keys.keyring(prefs(), "store", "new")
            self.assertEqual(keys.keyring(prefs()), "new")
            self.assertEqual(run.call_count, 3)
            keys.keyring(prefs(), "clear")
            run.return_value = completed("third\n")
            self.assertEqual(keys.keyring(prefs()), "third")
            self.assertEqual(run.call_count, 5)

    def test_errors_are_not_cached(self):
        with patch("belleprose.keys.subprocess.run") as run:
            run.return_value = completed(returncode=1)
            for _ in range(2):
                with self.assertRaises(ValueError):
                    keys.keyring(prefs())
            self.assertEqual(run.call_count, 2)

    def test_empty_secret_is_cached(self):
        with patch("belleprose.keys.subprocess.run") as run:
            run.return_value = completed("")
            self.assertEqual(keys.keyring(prefs()), "")
            self.assertEqual(keys.keyring(prefs()), "")
            self.assertEqual(run.call_count, 1)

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
