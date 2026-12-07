"""ExternalAlarmRTC's configuration handling, with OpenRTM replaced by a minimal stand-in.

tests/test_integration.py repeats the switch with the installed OpenRTM-aist.
"""

import importlib
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from watchrtm.devices import AlarmOutput, DeviceWorker
from watchrtm.settings import Output


class FakeConfigAdmin:
    """Mirrors OpenRTM's ConfigAdmin: values reach bound variables only on update()."""

    def __init__(self, defaults):
        self.values, self.bound, self.changed = dict(defaults), {}, False

    def bind(self, name, variable, default, trans):
        if not default:  # OpenRTM refuses an empty default
            return False
        self.bound[name] = (variable, trans)
        self.set_variable(name, self.values.get(name, default))
        return True

    def set_variable(self, name, text):
        variable, trans = self.bound[name]
        ok, variable[0] = trans(variable[0], text)
        assert ok

    def edit(self, **values):  # set_configuration_set_values + activate_configuration_set
        self.values.update(values)
        self.changed = True

    def update(self):
        if self.changed:
            for name in self.bound:
                self.set_variable(name, self.values[name])
            self.changed = False


class FakeComponent:
    def __init__(self, _manager):
        self.admin = None

    def bindParameter(self, name, variable, default, trans):
        return self.admin.bind(name, variable, default, trans)

    def getConfigService(self):
        return self.admin

    def addInPort(self, *_args):
        pass


class ConfigurationTest(unittest.TestCase):
    def setUp(self):
        openrtm = SimpleNamespace(DataFlowComponentBase=FakeComponent,
                                  InPort=lambda name, data: SimpleNamespace(isNew=lambda: False))
        rtc_types = SimpleNamespace(RTC_OK=0, Time=lambda *_: None, TimedBoolean=lambda *_: None,
                                    TimedShort=lambda *_: None, TimedDouble=lambda *_: None)
        self.enterContext(patch.dict(sys.modules, {"OpenRTM_aist": openrtm, "RTC": rtc_types}))
        sys.modules.pop("watchrtm.rtc", None)
        self.addCleanup(sys.modules.pop, "watchrtm.rtc", None)
        rtc = importlib.import_module("watchrtm.rtc")
        output = Output(alarm_ble_address="AA:BB:CC:DD:EE:01")  # serial_port left empty
        self.worker = DeviceWorker("ExternalAlarmRTC", AlarmOutput(output), None, False)
        profile = rtc.ExternalAlarmRTC.configuration_profile(self.worker)
        self.component = rtc.ExternalAlarmRTC(None, self.worker)
        self.component.admin = FakeConfigAdmin(
            {key.removeprefix("conf.default."): value for key, value in profile.items()
             if key.startswith("conf.default.")})
        self.profile = profile
        self.assertEqual(self.component.onInitialize(), 0)
        self.component.onActivated(0)

    def test_profile_offers_the_targets_as_radio_buttons(self):
        self.assertEqual(self.profile["conf.default.alarm_target"], "board_ble")
        self.assertEqual(self.profile["conf.__widget__.alarm_target"], "radio")
        self.assertEqual(self.profile["conf.__constraints__.alarm_target"], "(board_ble,serial,watch)")

    def test_all_parameters_bind_even_when_empty(self):
        self.assertEqual(set(self.component.admin.bound), {"alarm_target", "alarm_ble_address", "serial_port"})
        self.assertEqual(self.component.parameters["serial_port"], [""])
        self.component.admin.edit(alarm_ble_address="")
        self.component.onExecute(0)
        self.assertEqual(self.worker.handler.route.ble_address, "")

    def test_edit_applies_on_the_next_cycle(self):
        self.component.admin.edit(alarm_target="serial", serial_port=" COM7 ")
        self.assertEqual(self.worker.handler.route.target, "board_ble")
        self.component.onExecute(0)
        self.assertEqual((self.worker.handler.route.target, self.worker.handler.route.serial_port), ("serial", "COM7"))

    def test_unknown_target_keeps_the_current_route(self):
        with self.assertLogs("watchrtm.rtc", "WARNING"):
            self.component.admin.edit(alarm_target="speaker")
            self.component.onExecute(0)
        self.assertEqual(self.worker.handler.route.target, "board_ble")


if __name__ == "__main__":
    unittest.main()
