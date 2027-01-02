import unittest
from dataclasses import replace
from unittest.mock import Mock

from belleprose.config import Settings

try:
    from belleprose.service import EVENTS, Service
except (ImportError, ValueError):
    Service = None


@unittest.skipIf(Service is None, "requires AT-SPI introspection")
class WindowListeningTests(unittest.TestCase):
    def daemon(self, **changes):
        daemon = Service.__new__(Service)
        daemon.settings = Settings(enabled=True)
        daemon.paused = False
        daemon.shell = ":1.42"
        daemon.window = "window-token"
        daemon.pid = 134
        daemon.app = "notes"
        daemon.listening = False
        daemon.listener = Mock()
        for name, value in changes.items():
            setattr(daemon, name, value)
        return daemon

    def test_eligible_window_registers_and_waits_for_focus(self):
        daemon = self.daemon()
        Service.listen(daemon)
        self.assertTrue(daemon.listening)
        self.assertEqual(daemon.listener.register.call_count, len(EVENTS))
        daemon.listener.deregister.assert_not_called()

    def test_no_window_excluded_app_and_pause_deregister(self):
        for changes in (
            {"pid": 0},
            {"window": ""},
            {"settings": Settings(enabled=True, excluded=("notes",))},
            {"paused": True},
            {"settings": Settings(enabled=False)},
            {"shell": None},
        ):
            with self.subTest(changes=changes):
                daemon = self.daemon(listening=True, **changes)
                Service.listen(daemon)
                self.assertFalse(daemon.listening)
                self.assertEqual(daemon.listener.deregister.call_count, len(EVENTS))
                daemon.listener.register.assert_not_called()

    def test_eligible_window_can_resume_listening(self):
        daemon = self.daemon(paused=True)
        Service.listen(daemon)
        self.assertFalse(daemon.listening)
        daemon.paused = False
        Service.listen(daemon)
        self.assertTrue(daemon.listening)
        self.assertEqual(daemon.listener.register.call_count, len(EVENTS))

    def test_app_exclusion_uses_the_same_identity_rules_as_field_access(self):
        settings = Settings(enabled=True, excluded=("Notes.desktop",))
        daemon = self.daemon(settings=settings, app="notes")
        Service.listen(daemon)
        self.assertFalse(daemon.listening)
        daemon.settings = replace(settings, excluded=("other",))
        Service.listen(daemon)
        self.assertTrue(daemon.listening)


if __name__ == "__main__":
    unittest.main()
