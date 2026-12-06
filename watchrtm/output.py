"""Run a standalone SwitchBot or external alarm output RTC."""

from argparse import ArgumentParser
from contextlib import ExitStack
import logging
import time

from .devices import DeviceWorker, SerialAlarm, SwitchBot
from .rtc import ExternalAlarmRTC, Send, register, running_manager
from .settings import Settings
from .store import Store


def main():
    outputs = {"switchbot": (Send, SwitchBot), "alarm": (ExternalAlarmRTC, SerialAlarm)}
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", choices=outputs, help="Output RTC to start")
    parser.add_argument("--config", help="WatchRTM JSON config for device output and SQLite")
    parser.add_argument("--rtm-config", required=True, help="OpenRTM rtc.conf for the naming service and ORB")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        settings = Settings.load(args.config)
        component, handler = outputs[args.output]
        with ExitStack() as resources:
            store = Store(settings.database)
            resources.callback(store.close)
            worker = DeviceWorker(component.__name__, handler(settings.output), store, settings.output.dry_run).start()
            resources.callback(worker.close)
            manager = resources.enter_context(running_manager(args.rtm_config))
            dependencies = (worker, settings.output) if component is Send else (worker,)
            rtc = register(manager, component, *dependencies)
            logging.info("%s ready for manual connection and activation",
                         rtc.get_component_profile().instance_name)
            while True:
                time.sleep(0.25)
    except KeyboardInterrupt:
        return 0
    except (ValueError, TypeError, OSError, RuntimeError) as error:
        logging.error("%s", error)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
