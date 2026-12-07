from contextlib import contextmanager
import logging
import time
from uuid import uuid4

import OpenRTM_aist
import RTC

from .ports import MOTION_PORTS, MotionJoiner, from_time, split, to_time
from .rules import Analyzer
from .settings import ALARM_TARGETS, AlarmRoute


LOG = logging.getLogger(__name__)
PERIOD_HZ = 50.0
SAMPLES_PER_CYCLE = 64  # Watch batches hold up to 64 motion samples
READ_LIMIT = 256
BUFFER_LENGTH = 256  # one write per sample per port, so allow several cycles of backlog


def double():
    return RTC.TimedDouble(RTC.Time(0, 0), 0.0)


def direction():
    return RTC.TimedShort(RTC.Time(0, 0), 0)


def boolean():
    return RTC.TimedBoolean(RTC.Time(0, 0), False)


class Component(OpenRTM_aist.DataFlowComponentBase):
    def out_port(self, name, data):
        port = OpenRTM_aist.OutPort(name, data)
        self.addOutPort(name, port)
        return data, port

    def in_port(self, name, data):
        port = OpenRTM_aist.InPort(name, data)
        self.addInPort(name, port)
        return port

    @staticmethod
    def write(output, value, t=None):
        data, port = output
        data.data = value
        if t is None:
            OpenRTM_aist.setTimestamp(data)
        else:
            data.tm = RTC.Time(*to_time(t))
        port.write()

    @staticmethod
    def read_all(port, limit=READ_LIMIT):
        """Return (sec, nsec, value) for each unread item; copied at once in case read() reuses its object."""
        values = []
        for _ in range(limit):
            if not port.isNew():
                break
            data = port.read()
            values.append((data.tm.sec, data.tm.nsec, data.data))
        return values


class WatchDataInputRTC(Component):
    """Publish each Watch measurement on its own standard-type port, stamped with the measurement time."""

    def __init__(self, manager, store):
        super().__init__(manager)
        self.store = store

    def onInitialize(self):
        self.outputs = {
            "acceleration": self.out_port("acceleration", RTC.TimedAcceleration3D(
                RTC.Time(0, 0), RTC.Acceleration3D(0.0, 0.0, 0.0))),
            "lateralAcceleration": self.out_port("lateralAcceleration", double()),
            "verticalAcceleration": self.out_port("verticalAcceleration", double()),
            "heading": self.out_port("heading", double()),
            "heartRate": self.out_port("heartRate", double()),
            "sleep": self.out_port("sleep", RTC.TimedDoubleSeq(RTC.Time(0, 0), [])),
        }
        return RTC.RTC_OK

    def onExecute(self, _ec_id):
        samples = sorted(self.store.take(SAMPLES_PER_CYCLE)["samples"], key=lambda value: value["t"])
        for sample in samples:
            for name, value in split(sample):
                if name == "acceleration":
                    value = RTC.Acceleration3D(*value)
                self.write(self.outputs[name], value, sample["t"])
        if samples:
            LOG.debug("WatchDataInputRTC wrote %d samples", len(samples))
        return RTC.RTC_OK


class WatchDataAnalyzerRTC(Component):
    """Publish detected gestures and heart-rate drops on standard-type ports."""

    def __init__(self, manager, rules):
        super().__init__(manager)
        self.rules = rules

    def onInitialize(self):
        self.motion_inputs = {name: self.in_port(name, double()) for name in MOTION_PORTS}
        self.heart_rate = self.in_port("heartRate", double())
        self.detections = {
            "lateralGesture": self.out_port("lateralGesture", direction()),
            "verticalGesture": self.out_port("verticalGesture", direction()),
            "heartRateDropDetected": self.out_port("heartRateDropDetected", boolean()),
        }
        return RTC.RTC_OK

    def onActivated(self, _ec_id):
        self.analyzer = Analyzer(self.rules)
        self.joiner = MotionJoiner()
        return RTC.RTC_OK

    def onExecute(self, _ec_id):
        now = time.time()
        samples = []
        for name, port in self.motion_inputs.items():
            for sec, nsec, value in self.read_all(port):
                sample = self.joiner.add(name, (sec, nsec), value)
                if sample:
                    samples.append(sample)
        samples += [{"kind": "heart", "t": from_time(sec, nsec), "bpm": value}
                    for sec, nsec, value in self.read_all(self.heart_rate)]
        if samples:
            LOG.debug("WatchDataAnalyzerRTC received %d samples", len(samples))
        for sample in sorted(samples, key=lambda value: value["t"]):
            for kind, value in self.analyzer.process(sample, now):
                self.write(self.detections[kind], value)
                LOG.debug("WatchDataAnalyzerRTC detection: %s=%s", kind, value)
        return RTC.RTC_OK


class DeviceOutputRTC(Component):
    """Turn standard-type commands into device jobs for the worker thread."""

    inputs = {}

    def __init__(self, manager, worker):
        super().__init__(manager)
        self.worker = worker

    def onInitialize(self):
        self.ports = {name: self.in_port(name, make()) for name, (make, _) in self.inputs.items()}
        return RTC.RTC_OK

    def onExecute(self, _ec_id):
        for name, port in self.ports.items():
            convert = self.inputs[name][1]
            for sec, nsec, value in self.read_all(port, 16):
                fields = convert(value)
                if fields is None:
                    LOG.warning("%s ignored %s=%r", type(self).__name__, name, value)
                    continue
                stamp = from_time(sec, nsec) or time.time()  # tm unset by the sender
                self.worker.submit({"v": 1, "id": str(uuid4()), "t": stamp, **fields})
        return RTC.RTC_OK


def curtain_command(value):
    if value not in (-1, 1):
        return None
    return {"target": "curtain", "action": "open" if value > 0 else "close"}


def alarm_command(value):
    return {"target": "alarm", "action": "ring"} if value else None


class Send(DeviceOutputRTC):
    def __init__(self, manager, worker, settings):
        super().__init__(manager, worker)
        self.brightness = {1: settings.bright_percent, -1: settings.dim_percent}
        self.inputs = {"curtainCommand": (direction, curtain_command),
                       "lightCommand": (direction, self.light_command)}

    def light_command(self, value):
        brightness = self.brightness.get(value)
        if brightness is None:
            return None
        return {"target": "light", "action": "brightness", "value": brightness}


def configuration_text(_current, value):
    """Accept any text, empty included (OpenRTM's default conversion rejects empty strings)."""
    return True, value.strip()


class ExternalAlarmRTC(DeviceOutputRTC):
    """Ring the alarm chosen by the configuration parameters, which RTSystemEditor can change.

    alarm_target: board_ble (a board running arduino/BuzzerAlarm, over Bluetooth LE), serial
    (a board on a COM port: BuzzerAlarm over USB or the Arduino Nano over SPP) or watch
    (Apple Watch notification).
    """

    inputs = {"alarmCommand": (boolean, alarm_command)}
    PARAMETERS = {"alarm_target": "target", "alarm_ble_address": "ble_address", "serial_port": "serial_port"}

    @staticmethod
    def configuration_profile(worker):
        """Default configuration set from the JSON settings, with RTSystemEditor widgets."""
        route = worker.handler.route
        properties = {f"conf.default.{name}": getattr(route, field) for name, field in ExternalAlarmRTC.PARAMETERS.items()}
        properties.update({
            "conf.__widget__.alarm_target": "radio",
            "conf.__constraints__.alarm_target": f"({','.join(ALARM_TARGETS)})",
            "conf.__widget__.alarm_ble_address": "text",
            "conf.__widget__.serial_port": "text",
        })
        return properties

    def onInitialize(self):
        route = self.worker.handler.route
        self.parameters = {name: [getattr(route, field)] for name, field in self.PARAMETERS.items()}
        for name, variable in self.parameters.items():
            # bindParameter ignores an empty default, so pass a blank that configuration_text strips.
            self.bindParameter(name, variable, variable[0] or " ", configuration_text)
        self.configured = route
        return super().onInitialize()

    def onActivated(self, _ec_id):
        self.apply_configuration()
        return RTC.RTC_OK

    def onExecute(self, ec_id):
        # RTSystemEditor only marks the active set as changed; apply it while the RTC runs.
        self.getConfigService().update()
        self.apply_configuration()
        return super().onExecute(ec_id)

    def apply_configuration(self):
        route = AlarmRoute(**{field: self.parameters[name][0] for name, field in self.PARAMETERS.items()})
        if route == self.configured:
            return
        self.configured = route
        if route.target not in ALARM_TARGETS:
            LOG.warning("ExternalAlarmRTC ignored alarm_target=%r; choose one of %s",
                        route.target, ", ".join(ALARM_TARGETS))
            return
        self.worker.handler.route = route
        LOG.info("ExternalAlarmRTC alarm_target=%s alarm_ble_address=%s serial_port=%s",
                 route.target, route.ble_address or "-", route.serial_port or "-")


@contextmanager
def running_manager(rtm_config):
    options = ["watchrtm", "-o", f"exec_cxt.periodic.rate:{PERIOD_HZ:g}", "-o", "logger.enable:NO",
               "-o", "manager.shutdown_auto:NO", "-o", "manager.corba_servant:NO"]
    if rtm_config:
        options.extend(["-f", rtm_config])
    else:
        options.extend(["-o", "naming.enable:NO", "-o", "corba.endpoints:127.0.0.1:0"])
    manager = OpenRTM_aist.Manager.init(options)
    try:
        if not manager.activateManager():
            raise RuntimeError("Failed to activate the OpenRTM manager")
        manager.runManager(True)
        yield manager
    finally:
        manager.shutdown()


def register(manager, component, *dependencies):
    name = component.__name__
    configuration = component.configuration_profile(*dependencies) if hasattr(component, "configuration_profile") else {}
    profile = OpenRTM_aist.Properties(defaults_str=[
        "implementation_id", name, "type_name", name,
        "description", f"SI2026 {name}", "version", "1.0.0", "vendor", "WatchRTM",
        "category", "Wearable", "activity_type", "PERIODIC", "kind", "DataFlowComponent",
        "max_instance", "1", "language", "Python", "lang_type", "SCRIPT",
        *[item for pair in configuration.items() for item in pair], "",
    ])
    manager.registerFactory(profile, lambda mgr: component(mgr, *dependencies), OpenRTM_aist.Delete)
    rtc = manager.createComponent(name)
    if rtc is None:
        raise RuntimeError(f"OpenRTM could not create {name}")
    return rtc.getObjRef()


def activate(rtc):
    ec = rtc.get_owned_contexts()[0]
    if ec.set_rate(PERIOD_HZ) != RTC.RTC_OK or ec.get_rate() != PERIOD_HZ:
        raise RuntimeError("Failed to set the RTC execution context to 50 Hz")
    if ec.activate_component(rtc) != RTC.RTC_OK:
        raise RuntimeError(f"Failed to activate {rtc.get_component_profile().instance_name}")


def connect(source, output, target, input_name):
    properties = OpenRTM_aist.Properties()
    for key, value in {
        "dataport.interface_type": "corba_cdr",
        "dataport.dataflow_type": "push",
        "dataport.subscription_type": "flush",
        "dataport.buffer.length": str(BUFFER_LENGTH),
    }.items():
        properties.setProperty(key, value)
    src = OpenRTM_aist.CORBA_RTCUtil.get_port_by_name(source, output)
    dst = OpenRTM_aist.CORBA_RTCUtil.get_port_by_name(target, input_name)
    if OpenRTM_aist.CORBA_RTCUtil.connect(output, properties, src, dst) != RTC.RTC_OK:
        raise RuntimeError(f"Failed to connect {output} -> {input_name}")


def build(manager, store, settings, switchbot, alarm, manual):
    source = register(manager, WatchDataInputRTC, store)
    analyzer = register(manager, WatchDataAnalyzerRTC, settings.rules)
    send = register(manager, Send, switchbot, settings.output)
    external_alarm = register(manager, ExternalAlarmRTC, alarm)
    if not manual:
        for name in (*MOTION_PORTS, "heartRate"):
            connect(source, f"WatchDataInputRTC0.{name}", analyzer, f"WatchDataAnalyzerRTC0.{name}")
        for detection, rtc, command_port in (
            ("lateralGesture", send, "Send0.curtainCommand"),
            ("verticalGesture", send, "Send0.lightCommand"),
            ("heartRateDropDetected", external_alarm, "ExternalAlarmRTC0.alarmCommand"),
        ):
            connect(analyzer, f"WatchDataAnalyzerRTC0.{detection}", rtc, command_port)
        for rtc in (send, external_alarm, analyzer, source):
            activate(rtc)
    LOG.info("OpenRTM RTCs ready (50 Hz; %s)", "manual wiring" if manual else "active")
