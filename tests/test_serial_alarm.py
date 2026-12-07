import sys
import types
import unittest
from unittest import mock

from watchrtm.devices import AlarmOutput
from watchrtm.settings import Output


class FakeSerial:
    """Stand-in for pyserial that answers like an alarm board that boots late."""

    instances = []

    def __init__(self, ignored_requests=0, **kwargs):
        self.kwargs, self.port, self.is_open = kwargs, None, False
        self.dtr = self.rts = True  # pyserial asserts both lines unless told otherwise
        self.lines_at_open = None
        self.ignored_requests, self.requests, self.replies = ignored_requests, [], []
        FakeSerial.instances.append(self)

    def open(self):
        self.lines_at_open = (self.dtr, self.rts)
        self.is_open = True

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.is_open = False

    def reset_input_buffer(self):
        self.replies.clear()

    def write(self, data):
        self.requests.append(data)
        if len(self.requests) > self.ignored_requests:
            self.replies.append(b"OK " + data.split()[1] + b"\r\n")

    def read_until(self, _terminator, _size):
        return self.replies.pop(0) if self.replies else b""


def fake_serial_module(ignored_requests):
    return types.SimpleNamespace(Serial=lambda **kwargs: FakeSerial(ignored_requests, **kwargs))


class SerialAlarmTest(unittest.TestCase):
    command = {"id": "123e4567-e89b-12d3-a456-426614174000"}

    def setUp(self):
        FakeSerial.instances.clear()

    def ring(self, ignored_requests=0):
        alarm = AlarmOutput(Output(dry_run=False, serial_port="COM9"))
        with mock.patch.dict(sys.modules, serial=fake_serial_module(ignored_requests)), \
                mock.patch.object(AlarmOutput, "RESEND_S", 0.01):
            return alarm(self.command)

    def test_opens_with_dtr_and_rts_released(self):
        self.assertEqual(self.ring(), ("accepted", "Alarm board acknowledged"))
        link = FakeSerial.instances[0]
        self.assertEqual(link.port, "COM9")
        self.assertEqual(link.lines_at_open, (False, False))
        self.assertEqual(link.requests, [b"ALARM " + self.command["id"].encode() + b"\n"])

    def test_resends_until_the_board_answers(self):
        self.assertEqual(self.ring(ignored_requests=2)[0], "accepted")
        self.assertEqual(len(FakeSerial.instances[0].requests), 3)

    def test_unset_port_is_skipped(self):
        self.assertEqual(AlarmOutput(Output(dry_run=False, alarm_target="serial"))(self.command)[0], "skipped")


if __name__ == "__main__":
    unittest.main()
