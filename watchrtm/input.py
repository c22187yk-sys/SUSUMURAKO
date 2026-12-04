"""Run WatchDataInputRTC with its WebSocket receiver and local dashboard."""

from argparse import ArgumentParser
from contextlib import ExitStack
import logging
import os
import time

from .network import dashboard_server, ingest_server
from .rtc import WatchDataInputRTC, register, running_manager
from .settings import Settings
from .store import Store


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--config", help="WatchRTM JSON config for WebSocket, dashboard and SQLite")
    parser.add_argument("--rtm-config", required=True, help="OpenRTM rtc.conf for the naming service and ORB")
    parser.add_argument("--verbose", action="store_true", help="Log WebSocket batches and watchData writes")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if args.verbose:
        logging.getLogger(f"{__package__}.network").setLevel(logging.DEBUG)
        logging.getLogger(f"{__package__}.rtc").setLevel(logging.DEBUG)
    try:
        settings = Settings.load(args.config)
        with ExitStack() as resources:
            store = Store(settings.database)
            resources.callback(store.close)
            resources.enter_context(ingest_server(settings, store, os.environ.get("WATCHRTM_TOKEN", "")))
            manager = resources.enter_context(running_manager(args.rtm_config))
            rtc = register(manager, WatchDataInputRTC, store)
            resources.enter_context(dashboard_server(settings, store))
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
