"""Run WatchDataAnalyzerRTC as a standalone component."""

from argparse import ArgumentParser
import logging
import time

from .rtc import WatchDataAnalyzerRTC, register, running_manager
from .settings import Settings


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--config", help="WatchRTM JSON config for the analysis rules")
    parser.add_argument("--rtm-config", required=True, help="OpenRTM rtc.conf for the naming service and ORB")
    parser.add_argument("--verbose", action="store_true", help="Log watchData batches and generated commands")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if args.verbose:
        logging.getLogger(f"{__package__}.rtc").setLevel(logging.DEBUG)
    try:
        rules = Settings.load(args.config).rules
        with running_manager(args.rtm_config) as manager:
            rtc = register(manager, WatchDataAnalyzerRTC, rules)
            logging.info("%s ready for manual connection and activation",
                         rtc.get_component_profile().instance_name)
            while True:
                time.sleep(0.25)
    except KeyboardInterrupt:
        return 0
    except (ValueError, TypeError, OSError, RuntimeError) as error:
        logging.error("%s", error)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
