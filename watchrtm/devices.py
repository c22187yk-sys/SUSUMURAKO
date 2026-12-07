import base64
import hashlib
import hmac
import json
import logging
import os
from queue import Empty, Full, Queue
from threading import Event, Thread
import time
from urllib.parse import quote
from urllib.request import Request, urlopen
from uuid import uuid4

from .protocol import dumps


LOG = logging.getLogger(__name__)


class SwitchBot:
    def __init__(self, settings):
        self.settings = settings
        self.token = os.environ.get("SWITCHBOT_TOKEN", "")
        self.secret = os.environ.get("SWITCHBOT_SECRET", "")
        self.curtain_ble = None
        if settings.curtain_ble_address:
            from .curtain_ble import Curtain3BLE

            self.curtain_ble = Curtain3BLE(settings.curtain_ble_address)

    def __call__(self, command):
        target, action = command["target"], command["action"]
        if target == "curtain":
            if self.curtain_ble:
                return self.curtain_ble.move(action, expires_at=command["t"] + 8)
            device = self.settings.curtain_id
            api_command, parameter = {"open": "turnOn", "close": "turnOff"}[action], "default"
        else:
            device = self.settings.light_id
            api_command, parameter = "setBrightness", str(command["value"])
        if not device:
            return "skipped", "SwitchBot device ID is unset"
        if not self.token or not self.secret:
            raise ValueError("Set SWITCHBOT_TOKEN and SWITCHBOT_SECRET")
        t, nonce = str(time.time_ns() // 1_000_000), str(uuid4())
        content = (self.token + t + nonce).encode()
        signature = base64.b64encode(hmac.new(self.secret.encode(), content, hashlib.sha256).digest()).decode()
        headers = {"Authorization": self.token, "sign": signature, "nonce": nonce,
                   "t": t, "Content-Type": "application/json"}
        body = dumps({"commandType": "command", "command": api_command, "parameter": parameter})
        url = f"https://api.switch-bot.com/v1.1/devices/{quote(device, safe='')}/commands"
        with urlopen(Request(url, body.encode(), headers, method="POST"), timeout=4) as response:
            result = json.loads(response.read(65_536))
        if result.get("statusCode") != 100:
            raise RuntimeError(f"SwitchBot statusCode={result.get('statusCode')!r}")
        return "accepted", "SwitchBot API acknowledged"


class SerialAlarm:
    """Ring a buzzer board, or hand the alarm to the Apple Watch.

    `alarm_ble_address` rings the ESP32-S3 main board (arduino/MainBoardAlarm) over
    Bluetooth LE. `serial_port` uses the ALARM/OK line protocol on the Arduino Nano's
    Bluetooth SPP port or on the main board's USB port. Both boards ring once per alarm id
    and acknowledge every copy, so the serial request is resent until it is acknowledged.
    """

    RESEND_S = 0.5
    ACK_TIMEOUT_S = 2

    def __init__(self, settings):
        self.settings = settings
        self.board_ble = None
        if settings.alarm_ble_address:
            from .alarm_ble import BoardAlarmBLE

            self.board_ble = BoardAlarmBLE(settings.alarm_ble_address)

    def __call__(self, command):
        if self.settings.watch_alarm:
            return "watch_pending", "Apple Watchからの通知受け付けを待っています"
        if self.board_ble:
            return self.board_ble.ring(command["id"], expires_at=command["t"] + 8)
        if not self.settings.serial_port:
            return "skipped", "Alarm serial port is unset"
        import serial

        identifier = command["id"].encode("ascii")
        link = serial.Serial(baudrate=self.settings.serial_baud, timeout=0.20, write_timeout=1)
        # On the ESP32-S3 native USB port, RTS asserted with DTR released can reset the chip, and
        # DTR held through a reset selects download mode: keep both lines released.
        link.dtr = False
        link.rts = False
        link.port = self.settings.serial_port
        link.open()
        with link:
            link.reset_input_buffer()
            deadline = time.monotonic() + self.ACK_TIMEOUT_S
            while time.monotonic() < deadline:
                link.write(b"ALARM " + identifier + b"\n")
                resend = min(deadline, time.monotonic() + self.RESEND_S)
                while time.monotonic() < resend:
                    if link.read_until(b"\n", 128).strip() == b"OK " + identifier:
                        return "accepted", "Alarm board acknowledged"
        raise TimeoutError("Alarm board did not acknowledge")


class DeviceWorker:
    def __init__(self, name, handler, store, dry_run):
        self.name, self.handler, self.store, self.dry_run = name, handler, store, dry_run
        self.commands = Queue(maxsize=16)
        self.stopping = Event()
        self.thread = Thread(target=self.run, name=name, daemon=True)

    def submit(self, command):
        try:
            self.commands.put_nowait(command)
            return True
        except Full:
            LOG.warning("%s queue full, dropped %s", self.name, command["id"])
            return False

    def start(self):
        self.thread.start()
        return self

    def close(self):
        self.stopping.set()
        self.thread.join()

    def run(self):
        while not self.stopping.is_set():
            try:
                command = self.commands.get(timeout=0.2)
            except Empty:
                continue
            try:
                if time.time() - command["t"] > 8:
                    status, detail = "expired", "Command was queued for more than 8 seconds"
                elif self.dry_run:
                    status, detail = "simulated", "Dry run"
                else:
                    status, detail = self.handler(command)
            except Exception as error:
                status, detail = "error", str(error)
            try:
                self.store.record_action(command, status, detail)
            except Exception:
                LOG.exception("Could not record the %s command result", self.name)
            LOG.info("%s %s %s: %s", self.name, command["action"], status, detail)
