import argparse
import json
import logging
import os
import sys

import _bootstrap  # noqa: F401  puts repo root on sys.path

from plugins.modules.jetstream_static_routes import (
    run_module as _ansible_run_module,
)


def build_parser():
    parser = argparse.ArgumentParser(
        description=(
            "Live test for jetstream_static_routes. Configures a default/test "
            "route without distance, a route with distance 155, and removes a route."
        )
    )
    parser.add_argument(
        "--host",
        default=os.environ.get("JETSTREAM_HOST", "192.0.2.10"),
        help="Switch IP or hostname",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("JETSTREAM_PORT", "22")),
        help="SSH port",
    )
    parser.add_argument(
        "--username",
        default=os.environ.get("JETSTREAM_USERNAME", "admin"),
        help="SSH username",
    )
    parser.add_argument(
        "--password",
        default=os.environ.get("JETSTREAM_PASSWORD", "password"),
        help="SSH password",
    )
    parser.add_argument(
        "--enable-password",
        default=os.environ.get("JETSTREAM_ENABLE_PASSWORD", "password"),
        help="Enable password",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable verbose logging to the terminal",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Run in check mode (report only, no changes sent)",
    )
    return parser


# True: report commands only, nothing is sent. False: push config to the real switch.
CHECK_MODE = False

ROUTES = [
    {
        "destination": "192.0.2.0",
        "mask": "255.255.255.0",
        "gateway": "10.10.10.1",
        "distance": None,
        "state": "present",
    },
    {
        "destination": "198.51.100.0",
        "mask": "255.255.255.0",
        "gateway": "10.10.10.2",
        "distance": 155,
        "state": "present",
    },
    {
        "destination": "203.0.113.0",
        "mask": "255.255.255.0",
        "gateway": "10.10.10.3",
        "distance": None,
        "state": "absent",
    },
]


def main(argv=None):
    from fake_module import FakeModule

    args = build_parser().parse_args(argv)
    if args.verbose:
        logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    module = FakeModule(
        params={
            "host": args.host,
            "port": args.port,
            "username": args.username,
            "password": args.password,
            "enable_password": args.enable_password,
            "routes": ROUTES,
        },
        check_mode=args.check or CHECK_MODE,
        verbosity=3 if args.verbose else 0,
    )

    try:
        _ansible_run_module(module)
    except SystemExit as exc:
        print(json.dumps(module.result, indent=2))
        return exc.code or 0

    print(json.dumps(module.result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
