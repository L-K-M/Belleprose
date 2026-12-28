"""AT-SPI policy and asynchronous result tests. Run with Fedora's python3-gobject."""

import threading
import unittest
from concurrent.futures import Future
from types import SimpleNamespace
from unittest.mock import Mock, patch

from belleprose.config import Settings
from belleprose.engine import Snapshot
from belleprose.types import Edit

try:
    from belleprose.access import A, Field
    from belleprose.service import Service
except (ImportError, ValueError):
    A = None


@unittest.skipIf(A is None, "requires AT-SPI introspection")
class DesktopTests(unittest.TestCase):
    def test_missing_dictionary_does_not_disable_other_languages(self):
        from belleprose import service

        class Missing(Exception):
            pass

        enchant = Mock()
        enchant.errors.DictNotFoundError = Missing
        english, german = object(), object()
        enchant.Dict.side_effect = [Missing(), english, german]
        service.dictionary.cache_clear()
        self.addCleanup(service.dictionary.cache_clear)
        with patch.dict("sys.modules", enchant=enchant):
            self.assertEqual(service.dictionaries(("de_DE", "en_US")), (english,))
            self.assertEqual(service.dictionaries(("de_DE", "en_US")), (german, english))
            self.assertEqual(service.dictionaries(("en_US", "de_DE")), (english, german))
            self.assertEqual(service.dictionaries(()), ())
            self.assertEqual(enchant.Dict.call_count, 3)

    def test_late_catalog_cannot_replace_current_provider_models(self):
        from belleprose.model_picker import ModelPicker

        picker = SimpleNamespace(pending=threading.Event(), names=["current"])
        ModelPicker.loaded(picker, threading.Event(), ["stale"], "")
        self.assertEqual(picker.names, ["current"])

    def test_saved_key_scoped_to_current_provider_and_endpoint(self):
        from belleprose.preferences import Preferences

        window = Mock()
        window.key.get_text.return_value = ""
        window.url.get_text.return_value = "https://example.org/v1/chat/completions"
        window.forget.get_active.return_value = False
        window.saved = Settings(
            provider="custom", url=window.url.get_text(), use_key=True, legacy_key=True
        )
        with patch("belleprose.preferences.selected", return_value="custom") as selected:
            prefs, key = Preferences.credentials(window)
            self.assertTrue(prefs.use_key and prefs.legacy_key)
            self.assertEqual(key, "")
            selected.return_value = "llama"
            self.assertFalse(Preferences.credentials(window)[0].use_key)
            selected.return_value = "custom"
            window.url.get_text.return_value = "https://example.org/v2/chat/completions"
            self.assertFalse(Preferences.credentials(window)[0].use_key)
            window.key.get_text.return_value = "new-key"
            prefs, key = Preferences.credentials(window)
            self.assertTrue(prefs.use_key)
            self.assertFalse(prefs.legacy_key)
            self.assertEqual(key, "new-key")

    def test_missing_excluded_launcher_has_no_display_info(self):
        from belleprose.preferences import desktop_info

        self.assertIsNone(desktop_info("ch.lkmc.Belleprose.Missing.desktop"))

    def field(self, role=None, attributes=None, app="notes", pid=134):
        node = Mock()
        node.get_process_id.return_value = pid
        node.get_role.return_value = role or A.Role.TEXT
        node.get_name.return_value = "Message"
        node.get_application.return_value.get_name.return_value = app
        node.get_attributes.return_value = attributes or {}
        node.get_state_set.return_value.contains.side_effect = lambda state: (
            state in [A.StateType.FOCUSED, A.StateType.EDITABLE]
        )
        return Field(node, 134, app, Settings(enabled=True, excluded=("vault.desktop",)))

    def test_deny_before_reading(self):
        self.assertTrue(self.field().allowed())
        for field in [
            self.field(A.Role.PASSWORD_TEXT),
            self.field(A.Role.TERMINAL),
            self.field(attributes={"text-input-type": "password"}),
            self.field(attributes={"autocomplete": "one-time-code"}),
            self.field(app="VaUlt"),
            self.field(pid=78),
        ]:
            field.count = Mock()
            with self.assertRaises(ValueError):
                field.snapshot()
            field.count.assert_not_called()

    def test_shell_owner_is_required(self):
        daemon = Service.__new__(Service)
        daemon.shell = ":1.42"
        invoke = Mock()
        daemon.action = Mock()
        daemon.invoke(None, ":1.99", None, None, "Action", None, invoke)
        daemon.action.assert_not_called()
        invoke.return_dbus_error.assert_called_once()

    def test_stale_result_and_stale_button_cannot_apply(self):
        daemon = Service.__new__(Service)
        daemon.revision = 7
        daemon.display_id = 88
        daemon.listening = True
        daemon.field = Mock()
        daemon.publish = Mock()
        daemon.complete(6, "model", Future(), True)
        daemon.action("apply", 87, 0)
        daemon.field.assert_not_called()
        daemon.publish.assert_not_called()

    def test_changed_field_invalidates_response(self):
        daemon = Service.__new__(Service)
        daemon.revision = 1
        daemon.snapshot = Snapshot("hello", 0, 5, 5)
        daemon.field = Mock()
        daemon.field().snapshot.return_value = Snapshot("bye", 0, 3, 3)
        daemon.publish, daemon.reset = Mock(), Mock()
        future = Future()
        future.set_result([Edit(0, 5, "wow", "Test.", "model")])
        daemon.complete(1, "model", future, True)
        daemon.reset.assert_called_once()
        daemon.publish.assert_not_called()

    def test_cancelled_queued_request_after_consent_change(self):
        daemon = Service.__new__(Service)
        daemon.snapshot = Snapshot("A private sentence.", 0, 19, 19)
        daemon.field = Mock()
        daemon.field().snapshot.return_value = daemon.snapshot
        daemon.settings = Settings(
            provider="ollama", enabled=True, model="test", url="http://127.0.0.1:11434/api/chat"
        )
        daemon.submit, daemon.publish = Mock(), Mock()
        daemon.cancelled = threading.Event()
        daemon.ask("check")
        job = daemon.submit.call_args.args[1]
        with (
            patch("belleprose.service.current_settings", return_value=Settings()),
            patch("http.client.HTTPConnection") as connection,
        ):
            self.assertEqual(job(), [])
            connection.return_value.request.assert_not_called()

    def spelled(self):
        daemon = Service.__new__(Service)
        daemon.listening, daemon.revision, daemon.display_id, daemon.display_key = True, 1, 7, None
        daemon.snapshot = Snapshot("I repor x", 0, 9, 9)
        daemon.edits = [Edit(2, 7, "report", "Check the spelling.", "spelling", ("repo", "roper"))]
        daemon.field, daemon.publish, daemon.reset, daemon.later = Mock(), Mock(), Mock(), Mock()
        return daemon

    def test_apply_takes_the_chosen_alternative_spelling(self):
        daemon = self.spelled()
        with patch("belleprose.service.engine.apply") as apply:
            daemon.action("apply:2", 7, 0)
            self.assertEqual(apply.call_args.args[2].replacement, "roper")
            # Out of range or not a number: the first suggestion.
            daemon.action("apply:9", 7, 0)
            self.assertEqual(apply.call_args.args[2].replacement, "report")
            daemon.action("apply:x", 7, 0)
            daemon.action("apply", 7, 0)
            self.assertEqual(apply.call_count, 4)

    def test_update_carries_the_alternative_spellings(self):
        import json

        daemon = self.spelled()
        daemon.shell, daemon.window, daemon.bus = ":1.5", "5", Mock()
        daemon.last_update, daemon.paused, daemon.settings = None, False, Settings(enabled=True)
        daemon.node, daemon.pid = object(), 42
        daemon.field().rect.return_value = None
        with patch("belleprose.service.current_settings", return_value=daemon.settings):
            Service.publish(daemon)
        update = json.loads(daemon.bus.emit_signal.call_args.args[-1].unpack()[0])
        self.assertEqual(update["items"][0]["options"], ["repo", "roper"])

    def test_focus_loss_clears_session(self):
        daemon = Service.__new__(Service)
        node = object()
        daemon.listening = True
        daemon.node = node
        daemon.cancelled = stop = threading.Event()
        daemon.futures, daemon.timers, daemon.ignored = {}, {}, [(1, "old")]
        daemon.revision, daemon.last_update = 3, None
        daemon.event(SimpleNamespace(source=node, type="object:state-changed:focused", detail1=0))
        self.assertTrue(stop.is_set())
        self.assertIsNone(daemon.node)
        self.assertFalse(daemon.ignored)
        self.assertIsNone(daemon.snapshot)
