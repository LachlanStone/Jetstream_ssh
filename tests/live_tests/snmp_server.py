import argparse
import json
import logging
import os
import sys

import _bootstrap  # noqa: F401  puts repo root on sys.path

from plugins.modules.jetstream_snmp_server import (
    run_module as _ansible_run_module,
)


def build_parser():
    parser = argparse.ArgumentParser(
        description=(
            "Live test for jetstream_snmp_server. Enables the SNMP server and "
            "configures a v3 authPriv group and user by default; use --stop to "
            "disable the server instead."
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
    parser.add_argument(
        "--stop",
        action="store_true",
        help="Disable the SNMP server instead of configuring group/user",
    )
    return parser


# True: report commands only, nothing is sent. False: push config to the real switch.
CHECK_MODE = False

GROUP = {
    "name": "snmpgroup",
    "security_model": "v3",
    "security_level": "authPriv",
    "read_view": "readview",
    "write_view": "writeview",
    "notify_view": "notifyview",
    "state": "present",
}

USER = {
    "name": "snmpuser",
    "group": "snmpgroup",
    "auth_protocol": "sha",
    "auth_password": "AuthPass123",
    "priv_protocol": "des",
    "priv_password": "PrivPass123",
    "update_password": "on_create",
    "state": "present",
}


# The user command must carry the scope keyword and echo the group's
# security model/level; the module used to send a compact form without them.
EXPECTED_USER_COMMAND = (
    'snmp-server user "snmpuser" local "snmpgroup" smode v3 slev authPriv'
)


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
            "state": "absent" if args.stop else "present",
            "groups": [] if args.stop else [GROUP],
            "users": [] if args.stop else [USER],
            "save_config": False,
        },
        check_mode=args.check or CHECK_MODE,
        verbosity=3 if args.verbose else 0,
    )

    try:
        _ansible_run_module(module)
    except SystemExit as exc:
        print(json.dumps(module._last_exit, indent=2))
        return exc.code or 0

    result = module._last_exit
    print(json.dumps(result, indent=2))

    if args.stop or module.check_mode:
        return 0

    command = result.get("cmd") or ""
    if not command.startswith(EXPECTED_USER_COMMAND):
        print(
            "FAIL: last command was %r; expected it to start with %r"
            % (command, EXPECTED_USER_COMMAND),
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
