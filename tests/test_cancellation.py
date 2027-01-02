import json
import unittest
from threading import Event
from unittest.mock import patch

from belleprose import model
from belleprose.config import Settings


SETTINGS = Settings(
    provider="llama",
    url="http://127.0.0.1:8080/v1/chat/completions",
    model="example",
)
RESPONSE = json.dumps({
    "choices": [{"message": {"content": '{"corrections":[]}'}}]
}).encode()


class LateResponseTests(unittest.TestCase):
    def setUp(self):
        patcher = patch("http.client.HTTPConnection")
        self.transport = patcher.start()
        self.addCleanup(patcher.stop)
        self.connection = self.transport.return_value
        self.response = self.connection.getresponse.return_value
        self.response.status = 200
        self.response.read.return_value = RESPONSE
        self.stop = Event()

    def check(self):
        return model.check(SETTINGS, "Hello", cancelled=self.stop.is_set)

    def test_cancellation_while_sending_skips_the_response(self):
        def late_request(*args):
            self.stop.set()

        self.connection.request.side_effect = late_request
        self.assertEqual(self.check(), [])
        self.connection.getresponse.assert_not_called()
        self.connection.close.assert_called_once()

    def test_cancellation_while_waiting_for_headers_skips_the_body(self):
        def late_response():
            self.stop.set()
            return self.response

        self.connection.getresponse.side_effect = late_response
        self.assertEqual(self.check(), [])
        self.response.read.assert_not_called()
        self.connection.close.assert_called_once()

    def test_cancellation_while_reading_skips_json_and_correction_parsing(self):
        def late_read(limit):
            self.stop.set()
            return RESPONSE

        self.response.read.side_effect = late_read
        with (
            patch("belleprose.model.json.loads", wraps=json.loads) as loads,
            patch("belleprose.model.parse") as parse,
        ):
            self.assertEqual(self.check(), [])
        loads.assert_not_called()
        parse.assert_not_called()
        self.connection.close.assert_called_once()

    def test_cancellation_after_json_still_drops_the_response(self):
        original_loads = json.loads

        def late_loads(raw):
            data = original_loads(raw)
            self.stop.set()
            return data

        with (
            patch("belleprose.model.json.loads", side_effect=late_loads),
            patch("belleprose.model.parse") as parse,
        ):
            self.assertEqual(self.check(), [])
        parse.assert_not_called()
        self.connection.close.assert_called_once()

    def test_network_error_after_cancellation_is_not_a_stale_user_error(self):
        for error in (TimeoutError("late"), ConnectionRefusedError("late")):
            with self.subTest(error=type(error).__name__):
                self.stop.clear()
                self.connection.reset_mock()
                self.response.reset_mock()

                def late_error():
                    self.stop.set()
                    raise error

                self.connection.getresponse.side_effect = late_error
                self.assertEqual(self.check(), [])
                self.connection.close.assert_called()


if __name__ == "__main__":
    unittest.main()
