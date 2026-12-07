import sys
import time
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch
from uuid import UUID

from watchrtm.alarm_ble import ALARM_UUID
from watchrtm.devices import SerialAlarm
from watchrtm.settings import Output


ADDRESS = "AA:BB:CC:DD:EE:01"
ALARM_ID = "123e4567-e89b-12d3-a456-426614174000"


class BoardAlarmBluetoothTest(unittest.TestCase):
    def setUp(self):
        self.device = SimpleNamespace(address=ADDRESS)
        self.characteristic = SimpleNamespace(uuid=ALARM_UUID)
        self.client = AsyncMock()
        self.client.__aenter__.return_value = self.client
        self.client.services = SimpleNamespace(get_characteristic=self.get_characteristic)
        self.found = self.device
        bleak = SimpleNamespace(BleakClient=lambda *args, **kwargs: self.client,
                                BleakScanner=SimpleNamespace(find_device_by_address=self.find))
        self.enterContext(patch.dict(sys.modules, {"bleak": bleak}))
        self.alarm = SerialAlarm(Output(dry_run=False, alarm_ble_address=ADDRESS.lower()))

    def get_characteristic(self, uuid):
        return self.characteristic if uuid == ALARM_UUID else None

    async def find(self, address, timeout):
        self.assertEqual(address, ADDRESS)
        return self.found

    def ring(self, t=None):
        return self.alarm({"id": ALARM_ID, "target": "alarm", "action": "ring", "t": t or time.time()})

    def test_writes_the_alarm_id_with_a_write_request(self):
        self.assertEqual(self.ring()[0], "accepted")
        self.client.write_gatt_char.assert_awaited_once_with(self.characteristic, UUID(ALARM_ID).bytes,
                                                             response=True)

    def test_missing_board_is_an_error(self):
        self.found = None
        with self.assertRaisesRegex(RuntimeError, "見つかりません"):
            self.ring()

    def test_board_without_the_sketch_is_an_error(self):
        self.characteristic = None
        with self.assertRaisesRegex(RuntimeError, "アラーム特性"):
            self.ring()
        self.client.write_gatt_char.assert_not_awaited()

    def test_expired_command_is_not_sent(self):
        self.assertEqual(self.ring(t=time.time() - 9)[0], "expired")
        self.client.write_gatt_char.assert_not_awaited()

    def test_watch_alarm_takes_precedence(self):
        alarm = SerialAlarm(Output(dry_run=False, watch_alarm=True, alarm_ble_address=ADDRESS))
        self.assertEqual(alarm({"id": ALARM_ID, "t": time.time()})[0], "watch_pending")

    def test_bluetooth_and_serial_together_are_rejected(self):
        with self.assertRaises(ValueError):
            Output(alarm_ble_address=ADDRESS, serial_port="COM5")


if __name__ == "__main__":
    unittest.main()
