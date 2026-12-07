"""Ring the ESP32-S3 main board buzzer (arduino/MainBoardAlarm) over Bluetooth LE."""

from argparse import ArgumentParser
import asyncio
import re
import time
from uuid import UUID

from .settings import MAC_ADDRESS


# Must match arduino/MainBoardAlarm/MainBoardAlarm.ino.
SERVICE_UUID = "f2239bea-6ff4-4056-9f1e-09713e2e782b"
ALARM_UUID = "f2239beb-6ff4-4056-9f1e-09713e2e782b"


class BoardAlarmBLE:
    def __init__(self, address):
        if not re.fullmatch(MAC_ADDRESS, address):
            raise ValueError(f"alarm_ble_address must be a full Bluetooth MAC address, not {address!r}")
        self.address = address.upper()

    def ring(self, identifier, expires_at):
        return asyncio.run(self._ring(UUID(identifier).bytes, expires_at))

    async def _find(self, timeout):
        from bleak import BleakScanner

        device = await BleakScanner.find_device_by_address(self.address, timeout=timeout)
        if device is None:
            raise RuntimeError("メイン基板のアラームがBluetoothで見つかりません")
        return device

    async def _ring(self, packet, expires_at):
        from bleak import BleakClient

        remaining = expires_at - time.time()
        if remaining <= 0:
            return "expired", "操作の有効時間が経過しました"
        device = await self._find(min(4, remaining))
        # The RTC's device worker calls this outside the 20 ms execution context.
        async with asyncio.timeout(9), BleakClient(device, timeout=5) as client:
            alarm = client.services.get_characteristic(ALARM_UUID)
            if alarm is None:
                raise RuntimeError("メイン基板のアラーム特性が見つかりません。MainBoardAlarmを書き込んでください")
            if time.time() >= expires_at:
                return "expired", "Bluetooth接続中に操作の有効時間が経過しました"
            # A write request: the board's write response is the acknowledgement.
            await client.write_gatt_char(alarm, packet, response=True)
        return "accepted", "メイン基板がBluetoothで鳴動命令を受理しました"

    async def check(self):
        from bleak import BleakClient

        device = await self._find(8)
        async with asyncio.timeout(15), BleakClient(device, timeout=5) as client:
            if client.services.get_characteristic(ALARM_UUID) is None:
                raise RuntimeError("メイン基板のアラーム特性が見つかりません")


async def scan():
    from bleak import BleakScanner

    found = {}

    def record(device, advertisement):
        if SERVICE_UUID in advertisement.service_uuids:
            found[device.address] = advertisement.local_name or device.name or ""

    async with BleakScanner(detection_callback=record):
        await asyncio.sleep(8)
    for address, name in sorted(found.items()):
        print(f"Main board alarm {address} | name={name}")
    return bool(found)


def main():
    parser = ArgumentParser(description="Find the main board alarm over Bluetooth LE, or check the configured one")
    parser.add_argument("--check", action="store_true", help="Connect to the configured board without ringing it")
    parser.add_argument("--config", default="config.board-alarm.json", help="Path to WatchRTM config for --check")
    args = parser.parse_args()
    if args.check:
        from .settings import Settings

        try:
            address = Settings.load(args.config).output.alarm_ble_address
            if not address:
                raise ValueError(f"Set output.alarm_ble_address in {args.config} first.")
            asyncio.run(BoardAlarmBLE(address).check())
        except Exception as error:
            print(f"Bluetooth check failed: {error or type(error).__name__}")
            return 1
        print(f"Bluetooth OK: main board alarm {address} is ready.")
        return 0
    if not asyncio.run(scan()):
        print("No main board alarm found. Power the board and move it within Bluetooth range of the PC.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
