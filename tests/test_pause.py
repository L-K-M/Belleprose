import unittest
from dataclasses import replace
from unittest.mock import Mock, patch

from belleprose.config import Settings

try:
    from belleprose.service import Service
except (ImportError, ValueError):
    Service = None


@unittest.skipIf(Service is None, "requires AT-SPI introspection")
class PauseStateTests(unittest.TestCase):
    def daemon(self, settings=None):
        daemon = Service.__new__(Service)
        daemon.settings = settings or Settings(enabled=True)
        daemon.paused = True
        daemon.node = object()
        daemon.edits = []
        daemon.listen = Mock()
        daemon.reset = Mock()
        daemon.publish = Mock()
        return daemon

    def refresh(self, daemon, settings):
        with patch("belleprose.service.current_settings", return_value=settings):
            self.assertTrue(Service.refresh(daemon))

    def test_unrelated_settings_save_preserves_pause(self):
        daemon = self.daemon()
        changed = replace(daemon.settings, grammar=False)
        self.refresh(daemon, changed)
        self.assertTrue(daemon.paused)
        self.assertEqual(daemon.settings, changed)
        self.assertIsNone(daemon.node)
        daemon.listen.assert_called_once_with()
        daemon.reset.assert_called_once_with()
        daemon.publish.assert_called_once_with()

    def test_turning_checking_off_clears_pause(self):
        daemon = self.daemon()
        self.refresh(daemon, replace(daemon.settings, enabled=False, grammar=False))
        self.assertFalse(daemon.paused)

    def test_pause_and_resume_have_accurate_notices(self):
        daemon = self.daemon()
        daemon.paused = False
        Service.action(daemon, "pause", 0, 0)
        self.assertTrue(daemon.paused)
        daemon.publish.assert_called_with("Paused for this session.", True)
        Service.action(daemon, "pause", 0, 0)
        self.assertFalse(daemon.paused)
        daemon.publish.assert_called_with("Checking resumed.", True)


if __name__ == "__main__":
    unittest.main()
