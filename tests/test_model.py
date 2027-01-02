import json
import tempfile
import unittest
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread
from unittest.mock import patch

from belleprose import config, keys, model
from belleprose.config import Settings
from belleprose.types import Edit

CORRECTION = {"original": "I has", "replacement": "I have", "explanation": "Agreement."}
VALID = json.dumps({"corrections": [CORRECTION]})


def provider(name, **options):
    s = Settings(
        enabled=True,
        provider=name,
        model="example",
        url=config.PROVIDERS[name][1],
        use_key=name not in config.LOCAL,
    )
    s = replace(s, **options)
    return replace(s, consent=s.destination)


class ConfigTests(unittest.TestCase):
    def test_opt_in_and_app_id(self):
        s = Settings()
        self.assertFalse(s.allows("example"))
        self.assertEqual(s.provider, "off")
        s = replace(s, enabled=True, excluded=("org.gnome.TextEditor.desktop", "editor"))
        self.assertFalse(s.allows("ORG.GNOME.TextEditor"))
        self.assertFalse(s.allows("different", "Editor"))
        self.assertFalse(s.allows(config.APP_ID))
        self.assertFalse(s.allows("ch.adartes.Belleprose.desktop"))
        self.assertFalse(s.allows("ch.adartes.Proofmark.desktop"))
        self.assertTrue(s.allows("noneditor"))

    def test_previous_settings_require_save_before_checking(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(config, "PATH", Path(tmp) / "belleprose/settings.json"),
            patch.object(config, "LEGACY_PATH", Path(tmp) / "old.json"),
        ):
            old = provider("openai", automatic=True, excluded=("notes",))
            data = vars(old).copy()
            del data["legacy_key"]
            original = json.dumps(data)
            config.LEGACY_PATH.write_text(original)
            prefs = config.load(legacy=True)
            self.assertEqual(prefs, replace(old, legacy_key=True))
            self.assertEqual(config.load(), Settings())
            self.assertFalse(config.PATH.exists())
            config.save(prefs)
            self.assertEqual(config.load(), prefs)
            self.assertEqual(config.LEGACY_PATH.read_text(), original)
            data["model"] = "changed"
            config.LEGACY_PATH.write_text(json.dumps(data))
            with self.assertRaises(ValueError):
                config.load(legacy=True)
            self.assertEqual(config.load(), prefs)

    def test_imported_key_remains_bound_to_one_keyring_entry(self):
        with patch("belleprose.keys.subprocess.run") as run:
            run.return_value.returncode = 0
            for legacy, app in [(False, "belleprose"), (True, "proofmark")]:
                prefs = provider("custom", url="https://example.org/chat", legacy_key=legacy)
                for op in ("lookup", "store", "clear"):
                    keys.keyring(prefs, op)
                    self.assertEqual(
                        run.call_args.args[0][-6:],
                        ["application", app, "provider", "custom", "endpoint", prefs.url],
                    )

    def test_stored_key_travels_only_through_standard_input(self):
        # Command lines are visible to other processes, so the key must never be part of one.
        prefs = provider("custom", url="https://example.org/chat")
        with patch("belleprose.keys.subprocess.run") as run:
            run.return_value.returncode = 0
            keys.keyring(prefs, "store", "the-api-key")
        command = run.call_args.args[0]
        self.assertEqual(command[:3], ["/usr/bin/secret-tool", "store", "--label=Belleprose · custom"])
        self.assertNotIn("the-api-key", " ".join(command))
        self.assertEqual(run.call_args.kwargs["input"], "the-api-key")

    def test_clearing_an_already_absent_key_succeeds(self):
        prefs = provider("custom", url="https://example.org/chat")
        with patch("belleprose.keys.subprocess.run") as run:
            run.return_value.returncode = 1
            run.return_value.stdout = ""
            run.return_value.stderr = ""
            self.assertEqual(keys.keyring(prefs, "clear"), "")
            with self.assertRaises(ValueError):
                keys.keyring(prefs, "lookup")
            run.return_value.stderr = "The keyring is locked"
            with self.assertRaises(ValueError):
                keys.keyring(prefs, "clear")

    def test_atomic_roundtrip_and_invalid_config(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(config, "PATH", Path(tmp) / "settings"):
            self.assertEqual(config.load(), Settings())
            s = provider("openai")
            config.save(s)
            self.assertEqual(config.load(), s)
            self.assertEqual(config.PATH.stat().st_mode & 0o777, 0o600)
            for malformed in ('{"enabled":"true"}', '{"enabled":1}', '{"url":42}', '{"key":"no"}', "[]"):
                config.PATH.write_text(malformed)
                with self.assertRaises(ValueError):
                    config.load()

    def test_consent_bound_to_mode_provider_and_model(self):
        s = provider("openai")
        for mod in (
            dict(consent=""),
            dict(automatic=True),
            dict(model="other"),
            dict(provider="custom"),
        ):
            with self.assertRaises(ValueError):
                replace(s, **mod).validate()

    def test_block_remote_and_invalid_endpoints(self):
        for url in [
            "http://localhost/v1",
            "http://127.0.0.1.example.org/v1",
            "http://example.org/v1",
            "https://name:pass@example.org/v1",
            "http://127.0.0.1:0/v1",
            "https://[::1",
            "https://host/v1?token=foo",
            "https://host/no\nheader",
            "https://host/abc#foo",
        ]:
            with self.assertRaises(ValueError, msg=url):
                provider("custom", url=url).validate()
        for url in ["https://example.org/chat", "http://127.0.0.1.evil.com/api/chat"]:
            with self.assertRaises(ValueError):
                provider("ollama", url=url).validate()
        with self.assertRaises(ValueError):
            provider("ollama", model="test:cloud").validate()


class ProviderTests(unittest.TestCase):
    def test_structured_corrections_unique(self):
        self.assertEqual(
            model.parse("🕊 I has", "```json\n" + VALID + "\n```", False),
            [Edit(2, 7, "I have", "Agreement.", "model")],
        )
        for bad in ["I has I has", "Different"]:
            with self.assertRaises(ValueError):
                model.parse(bad, VALID, False)

    def test_reject_malformed_or_unsafe_output(self):
        for raw in (
            "",
            "null",
            "[]",
            "{}",
            '{"corrections":"ok"}',
            VALID.replace("have", "ha\\u0000ve"),
        ):
            with self.assertRaises(ValueError):
                model.parse("I has", raw, False)
        self.assertEqual(model.parse("A", '{"rewrite":"B"}', True)[0].replacement, "B")
        with self.assertRaises(ValueError):
            model.parse("A", '{"rewrite":""}', True)

    def test_protocols_and_keys(self):
        for name in config.PROVIDERS:
            if name == "off":
                continue
            settings = provider(name, url=config.PROVIDERS[name][1] or "https://example.org/api")
            with patch(
                "http.client.HTTPSConnection" if settings.remote else "http.client.HTTPConnection"
            ) as cls:
                response = cls.return_value.getresponse.return_value
                response.status = 200
                body, headers = model.request(settings, "I has", False, "test-key")
                self.assertNotIn("test-key", json.dumps(body))
                self.assertFalse(body["stream"])
                if name == "anthropic":
                    self.assertEqual(headers["x-api-key"], "test-key")
                    data = {"content": [{"type": "text", "text": VALID}]}
                elif name == "ollama":
                    self.assertEqual(body["format"], "json")
                    data = {"message": {"content": VALID}}
                else:
                    self.assertEqual(headers["Authorization"], "Bearer test-key")
                    data = {"choices": [{"message": {"content": VALID}}]}
                response.read.return_value = json.dumps(data).encode()
                self.assertEqual(model.check(settings, "I has", key="test-key")[0].replacement, "I have")
                cls.return_value.request.assert_called_once()
                cls.return_value.close.assert_called_once()

    def test_sensitive_content_and_cancel(self):
        with patch("http.client.HTTPConnection") as cls:
            s = provider("llama")
            for value in ("password=abc", "sk-1234567890", "Bearer token", "••••", "x" * 1500):
                with self.assertRaises(ValueError):
                    model.check(s, value)
            self.assertEqual(model.check(s, "Hello", cancelled=lambda: True), [])
            cls.return_value.request.assert_not_called()

    def test_timeout_and_refused_connection_are_told_apart(self):
        with patch("http.client.HTTPConnection") as cls:
            connection = cls.return_value
            settings = provider("llama")
            catalog = replace(config.Settings(provider="llama", url=config.PROVIDERS["llama"][1]))
            connection.getresponse.side_effect = TimeoutError("timed out")
            with self.assertRaisesRegex(ValueError, "did not answer for 25 seconds"):
                model.check(settings, "I has")
            with self.assertRaisesRegex(ValueError, "did not answer for 10 seconds"):
                model.list_models(catalog)
            connection.getresponse.side_effect = None
            connection.request.side_effect = ConnectionRefusedError("refused")
            with self.assertRaisesRegex(ValueError, "local model server"):
                model.check(settings, "I has")
        with patch("http.client.HTTPSConnection") as cls:
            connection = cls.return_value
            settings = provider("openai")
            connection.getresponse.side_effect = TimeoutError("timed out")
            with self.assertRaisesRegex(ValueError, "provider did not answer for 25 seconds"):
                model.check(settings, "I has", key="test-key")
            connection.getresponse.side_effect = None
            connection.request.side_effect = ConnectionRefusedError("refused")
            with self.assertRaisesRegex(ValueError, "network connection"):
                model.check(settings, "I has", key="test-key")

    def test_http_status_errors_give_actionable_recovery(self):
        cases = {
            400: "rejected this request (HTTP 400)",
            401: "Authentication failed",
            402: "needs payment or more credit",
            403: "refused this request",
            404: "could not find that model or endpoint",
            413: "too long for the selected model",
            422: "could not accept this request",
            429: "rate-limited this request",
            500: "unavailable right now (HTTP 500)",
            503: "unavailable right now (HTTP 503)",
            307: "Provider returned HTTP 307",
        }
        for status, expected in cases.items():
            with self.subTest(status=status), patch("http.client.HTTPSConnection") as cls:
                response = cls.return_value.getresponse.return_value
                response.status = status
                with self.assertRaises(ValueError) as caught:
                    model.check(provider("openai"), "I has", key="test-key")
                self.assertIn(expected, str(caught.exception))

    def test_model_discovery_errors_offer_specific_recovery(self):
        cases = {
            401: "authentication failed",
            403: "authentication failed",
            404: "Enter a model ID manually",
            429: "rate-limited model discovery",
            503: "unavailable while loading models",
        }
        catalog = replace(
            config.Settings(
                provider="openrouter",
                url=config.PROVIDERS["openrouter"][1],
            )
        )
        for status, expected in cases.items():
            with self.subTest(status=status), patch("http.client.HTTPSConnection") as cls:
                response = cls.return_value.getresponse.return_value
                response.status = status
                with self.assertRaises(ValueError) as caught:
                    model.list_models(catalog)
                self.assertIn(expected, str(caught.exception))

    def test_real_http_post_no_redirect(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                seen.append(
                    (self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                )
                self.send_response(307 if self.path == "/redirect" else 200)
                self.send_header("Location", "/other")
                self.end_headers()
                self.wfile.write(json.dumps({"message": {"content": VALID}}).encode())

            def log_message(self, *_):
                pass

        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = Thread(target=server.serve_forever, args=(0.02,), daemon=True)
            thread.start()
            try:
                base = "http://127.0.0.1:" + str(server.server_port)
                s = provider("ollama", url=base + "/api/chat")
                self.assertEqual(model.check(s, "I has")[0].replacement, "I have")
                with self.assertRaisesRegex(ValueError, "307"):
                    model.check(replace(s, url=base + "/redirect"), "I has")
            finally:
                server.shutdown()
                thread.join()
            self.assertEqual([x[0] for x in seen], ["/api/chat", "/redirect"])
            self.assertEqual(json.loads(seen[0][1]["messages"][-1]["content"]), {"text": "I has"})


if __name__ == "__main__":
    unittest.main()
