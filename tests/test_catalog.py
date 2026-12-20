"""Provider model discovery must not transmit writing or require text consent."""

import json
import unittest
from dataclasses import replace
from unittest.mock import patch

from belleprose import config, model


def connection(name, **changes):
    return replace(config.Settings(provider=name, url=config.PROVIDERS[name][1]), **changes)


def respond(transport, payload, status=200):
    response = transport.return_value.getresponse.return_value
    response.status = status
    response.read.return_value = json.dumps(payload).encode()
    return response


class CatalogTests(unittest.TestCase):
    def test_provider_paths_and_authentication(self):
        for name, path in {
            "ollama": "/api/tags",
            "llama": "/v1/models",
            "openai": "/v1/models",
            "anthropic": "/v1/models",
            "venice": "/api/v1/models",
            "openrouter": "/api/v1/models",
            "custom": "/nested/v1/models",
        }.items():
            settings = connection(name, use_key=True)
            if name == "custom":
                settings = replace(settings, url="https://example.org/nested/v1/chat/completions/")
            transport = "HTTPSConnection" if settings.remote else "HTTPConnection"
            with self.subTest(name=name), patch("http.client." + transport) as client:
                payload = (
                    {"models": [{"name": "writer"}]}
                    if name == "ollama"
                    else {"data": [{"id": "writer"}]}
                )
                respond(client, payload)
                self.assertEqual(model.list_models(settings, "dummy"), ["writer"])
                conn = client.return_value
                headers = {"Accept": "application/json"}
                if name == "anthropic":
                    headers.update({"anthropic-version": "2023-06-01", "x-api-key": "dummy"})
                else:
                    headers["Authorization"] = "Bearer dummy"
                conn.request.assert_called_once_with("GET", path, headers=headers)
                conn.close.assert_called_once()
                # A successful GET cannot authorize a subsequent proofreading request.
                if settings.remote:
                    with self.assertRaisesRegex(ValueError, "Allow sending"):
                        model.check(replace(settings, model="writer"), "hello", key="dummy")

    @patch("http.client.HTTPSConnection")
    def test_public_catalogs_and_untrusted_metadata(self, client):
        data = [
            {"id": "zeta"},
            {"id": "Alpha"},
            {"id": "zeta"},
            {"id": "b:2"},
            {},
            None,
            {"id": 2},
            {"id": ""},
            {"id": " "},
            {"id": "a" * 181},
            {"id": "control\n"},
            {"id": "control\u202e"},
            {"id": "image", "architecture": {"output_modalities": ["image"]}},
        ]
        for name in ("openrouter", "venice"):
            respond(client, {"data": data})
            self.assertEqual(model.list_models(connection(name)), ["Alpha", "b:2", "zeta"])
            self.assertNotIn("Authorization", client.return_value.request.call_args.kwargs["headers"])

    @patch("http.client.HTTPConnection")
    def test_ollama_local_models_only(self, client):
        respond(
            client,
            {
                "models": [
                    {"name": "local:latest"},
                    {"model": "other:7b"},
                    {"name": "test:cloud"},
                    {"name": "big-cloud:latest"},
                    {"name": "proxy", "remote_host": "https://example.org"},
                ]
            },
        )
        self.assertEqual(model.list_models(connection("ollama")), ["local:latest", "other:7b"])

    @patch("http.client.HTTPSConnection")
    def test_anthropic_pagination_stays_on_provider(self, client):
        page = {"data": [{"id": "one"}], "has_more": True, "last_id": "one&two"}
        response = respond(client, page)
        response.read.side_effect = [
            json.dumps(page).encode(),
            b'{"data":[{"id":"two"}],"has_more":false}',
        ]
        self.assertEqual(model.list_models(connection("anthropic"), "key"), ["one", "two"])
        self.assertEqual(client.return_value.request.call_args.args[1], "/v1/models?after_id=one%26two")
        self.assertTrue(all(c.args[0] == "api.anthropic.com" for c in client.call_args_list))
        response.read.side_effect = None
        with self.assertRaises(ValueError):
            model.list_models(connection("anthropic"), "key")

    @patch("http.client.HTTPSConnection")
    @patch("http.client.HTTPConnection")
    def test_endpoint_and_key_checks_before_io(self, http, https):
        for settings, key in (
            (config.Settings(), ""),
            (connection("custom", url="http://example.org/chat/completions"), ""),
            (connection("custom", url="https://example.org/alternate"), "x"),
            (connection("ollama", url="https://example.org/api/chat"), "x"),
            (connection("openai", url="https://example.org/v1/chat/completions"), "x"),
            (connection("openai"), ""),
            (connection("openrouter", use_key=True), ""),
            (connection("llama"), "broken\nheader"),
        ):
            with self.assertRaises(ValueError):
                model.list_models(settings, key)
        http.assert_not_called()
        https.assert_not_called()

    @patch("http.client.HTTPConnection")
    def test_empty_malformed_oversize_redirect_and_cancelled(self, client):
        prefs = connection("llama")
        response = respond(client, {"data": []})
        self.assertEqual(model.list_models(prefs), [])
        for raw in (b"[]", b"invalid", b'{"data":{}}', b"x" * (model.MAX_CATALOG + 1)):
            response.read.return_value = raw
            with self.assertRaisesRegex(ValueError, "model list"):
                model.list_models(prefs)
        conn = client.return_value
        conn.request.reset_mock()
        response.status = 307
        with self.assertRaisesRegex(ValueError, "307"):
            model.list_models(prefs)
        self.assertEqual(model.list_models(prefs, cancelled=lambda: True), [])
        conn.request.assert_called_once()
