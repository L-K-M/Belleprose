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

    def test_modern_credential_terms_deny_before_reading(self):
        for value in ("passkey", "CVV", "CVC", "security code", "verification code", "2FA", "SSN"):
            field = self.field(attributes={"label": value})
            field.count = Mock()
            with self.assertRaises(ValueError, msg=value):
                field.snapshot()
            field.count.assert_not_called()

        for name in ("Passkey", "Card security code", "Social security number"):
            field = self.field()
            field.node.get_name.return_value = name
            field.count = Mock()
            with self.assertRaises(ValueError, msg=name):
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

    def test_closing_during_a_sample_request_drops_it_and_still_asks(self):
        from belleprose.preferences import Preferences

        window = Mock()
        window.busy, window.saving, window.dirty = True, False, True
        window.job, window.stop = object(), threading.Event()
        with patch("belleprose.preferences.Adw.AlertDialog") as alert:
            self.assertTrue(Preferences.close_request(window))
        # The request is cancelled, the form counts as idle, and unsaved changes get their question.
        self.assertTrue(window.stop.is_set())
        self.assertIsNone(window.job)
        self.assertFalse(window.busy)
        alert.return_value.present.assert_called_once_with(window)
        # After Cancel the form is usable again.
        window.test.set_sensitive.assert_called_once_with(not window.forget.get_active())
        window.warn.assert_called_once_with("")

    def test_late_extension_status_never_replaces_another_message(self):
        from belleprose.preferences import Preferences

        def shown(message, job=None, revealed=False, visible=True):
            window = Mock(job=job)
            window.banner.get_revealed.return_value = revealed
            window.get_visible.return_value = visible
            Preferences.show_notice(window, message)
            return window.warn.called

        self.assertTrue(shown("Enable Belleprose."))
        self.assertFalse(shown(""))
        self.assertFalse(shown("Enable Belleprose.", job=object()))
        self.assertFalse(shown("Enable Belleprose.", revealed=True))
        self.assertFalse(shown("Enable Belleprose.", visible=False))

    def test_closing_during_a_save_waits_for_its_result(self):
        from belleprose.preferences import Preferences

        window = Mock()
        window.busy, window.saving, window.closing, window.leave = True, True, False, False
        self.assertTrue(Preferences.close_request(window))
        self.assertTrue(window.leave)
        self.assertFalse(window.closing)
        window.busy, window.saving, window.dirty = True, False, False
        self.assertFalse(Preferences.close_request(window))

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
        daemon.futures = {"model": future}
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

    def session(self, text="I has teh pen."):
        """A daemon with one checked snapshot and no shell, so publish() only records its message."""
        daemon = Service.__new__(Service)
        daemon.snapshot = Snapshot(text, 0, len(text), len(text))
        daemon.revision, daemon.display_id, daemon.display_key = 1, 7, None
        daemon.field = Mock()
        daemon.field().snapshot.return_value = daemon.snapshot
        daemon.settings = Settings(enabled=True)
        daemon.shell, daemon.node, daemon.listening = "", object(), True
        daemon.edits, daemon.originals, daemon.ignored, daemon.keep, daemon.hint = [], {}, [], [], None
        daemon.futures, daemon.timers, daemon.last_update = {}, {}, None
        daemon.undo = None
        daemon.changed = False
        daemon.message, daemon.opened = "", False
        daemon.cancelled = threading.Event()
        daemon.submit, daemon.publish, daemon.reset = Mock(), Mock(), Mock()
        return daemon

    def test_model_check_keeps_offline_suggestions(self):
        daemon = self.session()
        local = Edit(6, 9, "the", "Fix the misspelling 'teh'.", "grammar")
        daemon.edits, daemon.originals = [local], {local: "teh"}
        future = Future()
        future.set_result([Edit(0, 5, "I have", "Agreement.", "model")])
        daemon.futures["model"] = future
        daemon.complete(1, "model", future, True)
        self.assertEqual([(e.kind, e.start) for e in daemon.edits], [("model", 0), ("grammar", 6)])
        self.assertEqual(daemon.originals[daemon.edits[0]], "I has")
        daemon.publish.assert_called_once_with("", True)

    def test_failed_model_check_keeps_offline_suggestions(self):
        daemon = self.session()
        daemon.edits = [Edit(6, 9, "the", "Fix the misspelling 'teh'.", "grammar")]
        future = Future()
        future.set_exception(ValueError("The model did not answer for 25 seconds."))
        daemon.futures["model"] = future
        daemon.complete(1, "model", future, True)
        self.assertEqual([e.replacement for e in daemon.edits], ["the"])
        daemon.publish.assert_called_once_with("The model did not answer for 25 seconds.", True)

    def test_model_check_leaves_the_edits_and_the_revision_alone(self):
        daemon = self.session()
        daemon.check = Mock()
        daemon.action("check", 0, 0)
        daemon.reset.assert_not_called()
        daemon.check.assert_called_once_with("check")

    def test_a_new_model_check_replaces_the_last_one(self):
        daemon = self.session()
        daemon.check = Mock()
        local, waiting, stop = Future(), Future(), daemon.cancelled
        daemon.futures = {"local": local, "model": waiting}
        daemon.timers = {"automatic": 11, "read": 12}
        with patch("belleprose.service.GLib.source_remove") as remove:
            daemon.action("check", 0, 0)
        self.assertTrue(stop.is_set() and waiting.cancelled())
        self.assertFalse(daemon.cancelled.is_set() or local.cancelled())
        remove.assert_called_once_with(11)
        self.assertEqual(daemon.timers, {"read": 12})
        daemon.check.assert_called_once_with("check")

    def test_an_answer_to_a_replaced_check_is_dropped(self):
        daemon = self.session()
        running = Future()
        running.set_running_or_notify_cancel()  # already under way: cancel() has no effect
        daemon.futures = {"model": running}
        daemon.supersede()
        running.set_result([Edit(0, 5, "I have", "Agreement.", "model")])
        daemon.complete(1, "model", running, True)
        self.assertEqual(daemon.edits, [])
        daemon.publish.assert_not_called()

    def test_a_manual_check_leaves_no_automatic_one_behind(self):
        daemon = self.session()
        daemon.ask, daemon.changed = Mock(), True
        daemon.check("check")
        self.assertFalse(daemon.changed)
        daemon.ask.assert_called_once_with("check")

    def test_local_results_leave_the_progress_message_alone(self):
        daemon = self.session()
        daemon.message, daemon.opened = "Checking…", True
        future = Future()
        future.set_result([Edit(6, 9, "the", "Fix the misspelling 'teh'.", "grammar")])
        daemon.futures["local"] = future
        daemon.complete(1, "local", future, False)
        self.assertEqual([e.replacement for e in daemon.edits], ["the"])
        daemon.publish.assert_called_once_with("Checking…", True)

    def test_check_drops_suggestions_whose_words_changed(self):
        # The suggestions were made for "I has teh pen."; the first two words changed since.
        daemon = self.session("He is teh pen.")
        first, second = Edit(0, 5, "I have", "Agreement.", "model"), Edit(6, 9, "the", "Spelling.", "grammar")
        daemon.edits, daemon.originals = [first, second], {first: "I has", second: "teh"}
        daemon.changed = False
        daemon.check()
        self.assertEqual(daemon.edits, [second])
        daemon.submit.assert_called_once()

    def test_apply_hands_the_other_model_suggestions_to_the_next_check(self):
        daemon = self.session("I has teh pen. And alot more.")
        first = Edit(0, 5, "I have", "Agreement.", "model")
        second = Edit(10, 13, "pin", "Wrong word.", "model")
        daemon.edits, daemon.originals = [first, second], {first: "I has", second: "pen"}
        daemon.ignored = [(6, "teh"), (15, "And"), (2, "has")]
        daemon.reset = lambda **options: Service.reset(daemon, **options)
        with patch("belleprose.service.engine.apply"):
            daemon.action("apply", 7, 0)
        self.assertEqual(daemon.edits, [])
        self.assertEqual([(e.start, e.end, word) for e, word in daemon.keep], [(11, 14, "pen")])
        # An ignored word inside the applied span is gone; the others move past it.
        self.assertEqual(daemon.ignored, [(7, "teh"), (16, "And")])
        # The next check finds the word at its new position and brings the suggestion back.
        daemon.snapshot = Snapshot("I have teh pen. And alot more.", 0, 28, 28)
        daemon.field().snapshot.return_value = daemon.snapshot
        daemon.check()
        self.assertEqual([(e.kind, e.start, e.replacement) for e in daemon.edits], [("model", 11, "pin")])
        self.assertEqual(daemon.keep, [])
        self.assertEqual(daemon.ignored, [(7, "teh"), (16, "And")])

    def test_dismiss_keeps_suggestions_but_drops_pending_work(self):
        daemon = self.session()
        daemon.edits = [Edit(6, 9, "the", "Fix the misspelling 'teh'.", "grammar")]
        stop = daemon.cancelled
        daemon.action("dismiss", 7, 0)
        daemon.reset.assert_not_called()
        daemon.publish.assert_called_once_with()
        self.assertEqual(daemon.revision, 1)  # the popup may already show one of them
        self.assertTrue(stop.is_set())
        self.assertEqual([e.replacement for e in daemon.edits], ["the"])
        # Without suggestions a dismissal is a full reset.
        daemon.edits = []
        daemon.action("dismiss", 7, 0)
        daemon.reset.assert_called_once()

    def test_ignore_continues_at_the_next_suggestion(self):
        daemon = self.session("I has teh pen.")
        edits = [
            Edit(0, 5, "I have", "a", "model"),
            Edit(6, 9, "the", "b", "grammar"),
            Edit(10, 13, "pin", "c", "model"),
        ]
        daemon.edits = list(edits)
        daemon.action("ignore", 7, 1)
        self.assertEqual(daemon.edits, [edits[0], edits[2]])
        self.assertEqual(daemon.ignored, [(6, "teh")])
        self.assertEqual(daemon.hint, 1)
        self.assertEqual(set(daemon.originals.values()), {"I has", "pen"})
        daemon.publish.assert_called_once_with("", True)

    def spelled(self):
        daemon = self.session("I repor x")
        daemon.edits = [Edit(2, 7, "report", "Check the spelling.", "spelling", ("repo", "roper"))]
        daemon.later = Mock()
        return daemon

    def test_apply_takes_the_chosen_alternative_spelling(self):
        daemon = self.spelled()
        with patch("belleprose.service.engine.apply") as apply:
            daemon.action("apply:2", 7, 0)
            self.assertEqual(apply.call_args.args[2].replacement, "roper")
            # Out of range or not a number: the first suggestion.
            for command in ("apply:9", "apply:x", "apply:0", "apply"):
                daemon.action(command, 7, 0)
                self.assertEqual(apply.call_args.args[2].replacement, "report")
            self.assertEqual(apply.call_count, 5)

    def test_apply_offers_undo_for_the_new_span(self):
        daemon = self.session("I has a pen.")
        edit = Edit(0, 5, "I have", "Agreement.", "model")
        daemon.edits, daemon.originals = [edit], {edit: "I has"}
        daemon.later = Mock()
        daemon.reset = lambda **options: Service.reset(daemon, **options)
        with patch("belleprose.service.engine.apply"):
            daemon.action("apply", 7, 0)
        self.assertEqual(
            daemon.undo,
            ((Edit(0, 6, "I has", "", "undo"),), ("I have",)),
        )
        self.assertEqual([call.args for call in daemon.publish.call_args_list], [("Applied.", True)])

    def test_apply_all_undo_ranges_follow_length_changes(self):
        daemon = self.session("I has teh pen.")
        edits = [
            Edit(0, 5, "I have", "Agreement.", "model"),
            Edit(6, 9, "the", "Spelling.", "spelling"),
        ]
        daemon.edits, daemon.originals = edits, {edits[0]: "I has", edits[1]: "teh"}
        daemon.later = Mock()
        daemon.reset = lambda **options: Service.reset(daemon, **options)
        with patch("belleprose.service.engine.apply_all"):
            daemon.action("apply_all", 7, 0)
        self.assertEqual(
            daemon.undo,
            (
                (
                    Edit(0, 6, "I has", "", "undo"),
                    Edit(7, 10, "teh", "", "undo"),
                ),
                ("I have", "the"),
            ),
        )

    def test_undo_reverses_the_change_and_checks_again(self):
        class Field:
            def __init__(self, value):
                self.value = value
                self.caret = len(value)

            def allowed(self):
                return True

            def snapshot(self):
                return Snapshot(self.value, 0, len(self.value), self.caret)

            def count(self):
                return len(self.value)

            def read(self, start, end):
                return self.value[start:end]

            def insert(self, position, text):
                self.value = self.value[:position] + text + self.value[position:]

            def delete(self, start, end):
                self.value = self.value[:start] + self.value[end:]

            def move(self, position):
                self.caret = position

        daemon = self.session("I has a pen.")
        field = Field(daemon.snapshot.text)
        daemon.field = lambda: field
        edit = Edit(0, 5, "I have", "Agreement.", "model")
        daemon.edits, daemon.originals = [edit], {edit: "I has"}
        daemon.later = Mock()
        daemon.reset = lambda **options: Service.reset(daemon, **options)
        daemon.action("apply", 7, 0)
        self.assertEqual(field.value, "I have a pen.")
        daemon.later.reset_mock()
        daemon.display_id = 8
        daemon.action("undo", 8, 0)
        self.assertEqual(field.value, "I has a pen.")
        self.assertIsNone(daemon.undo)
        daemon.later.assert_called_once_with("read", 300, daemon.check)
        self.assertEqual(
            [call.args for call in daemon.publish.call_args_list],
            [("Applied.", True), ("Change undone.", True)],
        )

    def test_undo_refuses_text_that_has_already_changed(self):
        class Field:
            def __init__(self, value):
                self.value = value
                self.caret = len(value)
                self.deletions = []

            def allowed(self):
                return True

            def snapshot(self):
                return Snapshot(self.value, 0, len(self.value), self.caret)

            def count(self):
                return len(self.value)

            def read(self, start, end):
                return self.value[start:end]

            def insert(self, position, text):
                self.value = self.value[:position] + text + self.value[position:]

            def delete(self, start, end):
                self.deletions.append((start, end))
                self.value = self.value[:start] + self.value[end:]

            def move(self, position):
                self.caret = position

        daemon = self.session("I has a pen.")
        field = Field(daemon.snapshot.text)
        daemon.field = lambda: field
        edit = Edit(0, 5, "I have", "Agreement.", "model")
        daemon.edits, daemon.originals = [edit], {edit: "I has"}
        daemon.later = Mock()
        daemon.reset = lambda **options: Service.reset(daemon, **options)
        daemon.action("apply", 7, 0)
        field.value = "I hide a pen."
        field.deletions.clear()
        daemon.display_id = 8
        daemon.action("undo", 8, 0)
        self.assertEqual(field.value, "I hide a pen.")
        self.assertEqual(field.deletions, [])
        self.assertEqual(daemon.publish.call_args.args, ("That change has already been edited.", True))

    def test_apply_all_leaves_distant_guesses_and_moves_ignored_words(self):
        daemon = self.session("I has kubernetes teh pen.")
        guess = Edit(6, 16, "Rubbernecks", "", "spelling", sure=False)
        daemon.edits = [Edit(17, 20, "the", "", "spelling"), guess, Edit(0, 5, "I have", "", "grammar")]
        daemon.ignored, daemon.later = [(21, "pen")], Mock()
        with patch("belleprose.service.engine.apply_all") as apply_all:
            daemon.action("apply_all", 6, 0)
            apply_all.assert_not_called()  # an outdated popup
            daemon.action("apply_all", 7, 0)
        self.assertEqual([e.replacement for e in apply_all.call_args.args[2]], ["the", "I have"])
        self.assertEqual(daemon.ignored, [(22, "pen")])
        daemon.reset.assert_called_once_with()
        daemon.later.assert_called_once_with("read", 300, daemon.check)

    def test_failed_apply_all_says_how_far_it_came(self):
        daemon = self.session()
        daemon.edits = [Edit(6, 9, "the", "", "spelling")]
        with patch("belleprose.service.engine.apply_all", side_effect=ValueError("Changed 1 of 2 places.")):
            daemon.action("apply_all", 7, 0)
        daemon.reset.assert_called_once_with()
        daemon.publish.assert_called_once_with("Changed 1 of 2 places.", True)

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
        daemon.keep = [(1, "old")]
        daemon.revision, daemon.last_update = 3, None
        daemon.event(SimpleNamespace(source=node, type="object:state-changed:focused", detail1=0))
        self.assertTrue(stop.is_set())
        self.assertIsNone(daemon.node)
        self.assertFalse(daemon.ignored)
        self.assertIsNone(daemon.snapshot)
        self.assertEqual(daemon.keep, [])

    def test_own_text_events_keep_the_undo_notice(self):
        daemon = self.session()
        node = daemon.node
        daemon.undo = ((), ())
        daemon.reset, daemon.later = Mock(), Mock()
        daemon.event(
            SimpleNamespace(
                source=node,
                type="object:text-caret-moved",
                detail1=0,
                detail2=0,
            )
        )
        daemon.reset.assert_not_called()
        daemon.later.assert_called_once_with("read", 220, daemon.check)
