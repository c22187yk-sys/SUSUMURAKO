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

from .alarm_ble import BoardAlarmBLE
from .protocol import dumps
from .settings import AlarmRoute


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


class AlarmOutput:
    """Carry out ExternalAlarmRTC's ring commands on the destination its configuration selects.

    `route` starts from the JSON settings; ExternalAlarmRTC replaces it whenever its
    configuration parameters change in RTSystemEditor.

    - board_ble: a board running arduino/BuzzerAlarm (such as the ESP32-S3 main board) over
      Bluetooth LE.
    - serial: the ALARM/OK line protocol on a board's serial port: USB for arduino/BuzzerAlarm,
      Bluetooth SPP for the Arduino Nano's arduino/ExternalAlarm. Both sketches ring once per
      alarm id and acknowledge every copy, so the request is resent until it is acknowledged.
    - watch: a notification that the iPhone relays to the Apple Watch.
    """

    RESEND_S = 0.5
    ACK_TIMEOUT_S = 2

    def __init__(self, settings):
        self.settings = settings
        self.route = AlarmRoute.from_settings(settings)

    def __call__(self, command):
        route = self.route
        if route.target == "watch":
            return "watch_pending", "Apple Watchからの通知受け付けを待っています"
        if route.target == "board_ble":
            if not route.ble_address:
                return "skipped", "alarm_ble_address is unset"
            return BoardAlarmBLE(route.ble_address).ring(command["id"], expires_at=command["t"] + 8)
        if route.target == "serial":
            if not route.serial_port:
                return "skipped", "serial_port is unset"
            return self.ring_serial(route.serial_port, command["id"])
        raise ValueError(f"unknown alarm_target {route.target!r}")

    def ring_serial(self, port, alarm_id):
        import serial

        identifier = alarm_id.encode("ascii")
        link = serial.Serial(baudrate=self.settings.serial_baud, timeout=0.20, write_timeout=1)
        # On the ESP32-S3 native USB port, RTS asserted with DTR released can reset the chip, and
        # DTR held through a reset selects download mode: keep both lines released.
        link.dtr = False
        link.rts = False
        link.port = port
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
