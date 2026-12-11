#!/usr/bin/python
# -*- coding: utf-8 -*-
# MIT License (see LICENSE)

from __future__ import absolute_import, division, print_function

__metaclass__ = type


DOCUMENTATION = r"""
---
module: jetstream_static_routes
short_description: Manage static IP routes on TP-Link JetStream switches
description:
  - Configure or remove static IPv4 routes on TP-Link JetStream switches over SSH.
  - Compares desired routes against ``show running-config`` so only missing,
    changed, or unwanted routes are modified.
version_added: "1.5.0"
author:
  - Lachlan Stone (@lachlanstone)
requirements:
  - netmiko
options:
  host:
    description: Switch IP address or hostname.
    required: true
    type: str
  port:
    description: SSH port.
    default: 22
    type: int
  username:
    description: SSH username.
    required: true
    type: str
  password:
    description: SSH password.
    default: ""
    type: str
  enable_password:
    description: Privileged EXEC enable password.
    default: ""
    type: str
  read_timeout:
    description: Optional Netmiko read timeout in seconds.
    required: false
    type: float
  routes:
    description: List of static routes to manage.
    required: true
    type: list
    elements: dict
    suboptions:
      destination:
        description: Destination IPv4 address (e.g. C(0.0.0.0) or C(192.168.1.0)).
        required: true
        type: str
      mask:
        description: Destination subnet mask (e.g. C(0.0.0.0) or C(255.255.255.0)).
        required: true
        type: str
      gateway:
        description: Next-hop gateway IPv4 address.
        required: true
        type: str
      distance:
        description:
          - Administrative distance for the route (1-255).
          - C(1) is the switch default; at distance 1 the switch prints no number in C(show running-config), which reads back as omitted, so C(distance=1) matches a route at the default.
          - Omit to leave an existing route's distance unmanaged.
        required: false
        type: int
      state:
        description: Whether the static route should be present or absent.
        default: present
        choices: [present, absent]
        type: str
notes:
  - Supports check mode.
  - Reads C(show running-config) before writing. If the read returns nothing, the module fails instead of applying changes from an unknown state.
  - Fails when the switch rejects a command, e.g. an unreachable gateway.
  - A route is identified by C(destination), C(mask) and C(gateway); the distance is an attribute of that route, not part of its identity.
"""

EXAMPLES = r"""
- name: Configure default and internal static routes
  lachlanstone.jetstream.jetstream_static_routes:
    host: 192.168.0.1
    username: admin
    password: secret
    routes:
      - destination: 0.0.0.0
        mask: 0.0.0.0
        gateway: 10.10.10.1
      - destination: 192.168.20.0
        mask: 255.255.255.0
        gateway: 10.10.10.2
        distance: 155
      - destination: 172.16.0.0
        mask: 255.255.0.0
        gateway: 10.10.10.3
        state: absent
"""

RETURN = r"""
msg:
  description: Summary message.
  returned: always
  type: str
switch:
  description: Host the module connected to.
  returned: always
  type: str
changed:
  description: Whether a real run would change (or did change) the switch; false in check mode when the routes already match.
  returned: always
  type: bool
check_mode:
  description: Whether the module ran in check mode.
  returned: always
  type: bool
cmd:
  description: Last command recorded by the collector; empty in check mode.
  returned: always
  type: str
current_state:
  description: Name of the last step recorded by the collector, when any.
  returned: always
  type: str
commands_sent:
  description: Commands sent during the run.
  returned: when verbosity is at least 4
  type: list
  elements: str
steps:
  description: Per-route step results; more detail is returned at higher Ansible verbosity.
  returned: always
  type: list
  elements: dict
"""

import logging
import traceback

from ansible.module_utils.basic import AnsibleModule
from netmiko import ConnectHandler

from ansible_collections.lachlanstone.jetstream.plugins.module_utils.cli_errors import (
    find_cli_error,
)
from ansible_collections.lachlanstone.jetstream.plugins.module_utils.collector import (
    ResultCollector,
)
from ansible_collections.lachlanstone.jetstream.plugins.module_utils.config_mode import (
    CONFIG_PROMPT,
    ensure_global_config,
)
from ansible_collections.lachlanstone.jetstream.plugins.module_utils.device import (
    build_device,
)
from ansible_collections.lachlanstone.jetstream.plugins.module_utils.send_command import (
    send_command,
)
from ansible_collections.lachlanstone.jetstream.plugins.module_utils.static_routes.static_route_builder import (
    build_static_route_delta,
    static_route_key,
    static_route_label,
)
from ansible_collections.lachlanstone.jetstream.plugins.module_utils.static_routes.static_route_parsers import (
    get_current_static_routes,
)

logger = logging.getLogger(__name__)


def _record_step(
    collector, name, route, changed, msg, commands, stdout, commands_sent=None
):
    """Record one route step; ``commands_sent`` is only passed when commands were sent."""
    step_result = {
        "changed": changed,
        "msg": msg,
        "commands": commands,
        "settings": route,
        "stdout": stdout,
    }
    if commands_sent is not None:
        step_result["commands_sent"] = commands_sent
    collector.add_step(name=name, step_result=step_result)


def configure_static_route(net_connect, route, collector, check_mode, current_routes):
    """Apply or remove one static route on the device.

    Args:
        net_connect: Active Netmiko connection (already in global config mode
            when ``check_mode`` is False).
        route (dict): One route entry from ``module.params['routes']``.
        collector (ResultCollector): Shared result accumulator.
        check_mode (bool): When True, skip sending; report what would change.
        current_routes (list[dict]|None): Parsed running-config static routes.
    """
    route_label = static_route_label(route)
    step_name = f"configure_static_route:{route_label}"
    cmds = build_static_route_delta(route, current_routes)

    if cmds is None:
        _record_step(
            collector,
            step_name,
            route,
            changed=False,
            msg=f"Static route {route_label}: already in desired state, no changes needed.",
            commands=[],
            stdout="",
        )
        return

    if check_mode:
        msg = f"Static route {route_label}: would apply {len(cmds)} command(s)."
        logger.info(msg)
        _record_step(
            collector,
            step_name,
            route,
            changed=True,
            msg=msg,
            commands=cmds,
            stdout="",
        )
        return

    ensure_global_config(net_connect)

    stdout_parts = []
    sent = []
    for cmd in cmds:
        output = send_command(
            net_connect,
            cmd,
            expect_string=CONFIG_PROMPT,
            retries=1,
            mode_aware=True,
        )
        stdout_parts.append(f"# {cmd}\n{output}".strip())
        logger.info("Sent: %s | Output: %s", cmd, output.strip())
        if find_cli_error(output):
            # A failed multi-command step may already have changed the switch.
            if sent:
                _record_step(
                    collector,
                    step_name,
                    route,
                    changed=True,
                    msg=f"Static route {route_label}: partially configured.",
                    commands=cmds,
                    stdout="\n".join(stdout_parts),
                    commands_sent=sent,
                )
            raise RuntimeError(
                f"Static route {route_label}: command {cmd!r} failed: {output.strip()}"
            )
        sent.append(cmd)

    _record_step(
        collector,
        step_name,
        route,
        changed=True,
        msg=f"Static route {route_label} configured.",
        commands=cmds,
        stdout="\n".join(stdout_parts),
        commands_sent=sent,
    )


def run_module(module):
    """Open SSH connection and configure every requested static route."""
    device = build_device(module)

    collector = ResultCollector()
    collector.set_basic_info(
        switch=module.params["host"],
        check_mode=module.check_mode,
        verbosity=module._verbosity,
    )

    routes = module.params.get("routes") or []
    if not routes:
        result = collector.return_info()
        module.exit_json(**result)
        return

    # The running config is read once, so conflicting keys cannot be resolved
    # by later entries; validate both distances and keys before connecting.
    seen_keys = set()
    for route in routes:
        build_static_route_delta(route, [])
        key = static_route_key(route)
        if key in seen_keys:
            raise ValueError(
                f"Duplicate static route {static_route_label(route)}; "
                "each destination/mask/gateway may appear only once."
            )
        seen_keys.add(key)

    with ConnectHandler(**device) as net_connect:
        net_connect.enable()
        if not module.check_mode:
            net_connect.config_mode(pattern=CONFIG_PROMPT)

        current_routes = get_current_static_routes(net_connect)
        try:
            for route in routes:
                configure_static_route(
                    net_connect,
                    route,
                    collector,
                    module.check_mode,
                    current_routes=current_routes,
                )
        except Exception as e:
            # Keep the steps already recorded so the failure shows what was applied.
            result = collector.return_info()
            result["msg"] = str(e)
            result["exception"] = traceback.format_exc()
            module.fail_json(**result)

    result = collector.return_info()
    module.exit_json(**result)


def main():
    """Ansible module entry point."""
    module = AnsibleModule(
        argument_spec={
            "host": {"type": "str", "required": True},
            "port": {"type": "int", "default": 22},
            "username": {"type": "str", "required": True},
            "password": {"type": "str", "no_log": True, "default": ""},
            "enable_password": {"type": "str", "no_log": True, "default": ""},
            "read_timeout": {"type": "float", "required": False},
            "routes": {
                "type": "list",
                "elements": "dict",
                "required": True,
                "options": {
                    "destination": {"type": "str", "required": True},
                    "mask": {"type": "str", "required": True},
                    "gateway": {"type": "str", "required": True},
                    "distance": {"type": "int", "required": False, "default": None},
                    "state": {
                        "type": "str",
                        "required": False,
                        "default": "present",
                        "choices": ["present", "absent"],
                    },
                },
            },
        },
        supports_check_mode=True,
    )

    try:
        run_module(module)
    except Exception as e:
        module.fail_json(
            msg=str(e),
            exception=traceback.format_exc(),
            check_mode=module.check_mode,
        )


if __name__ == "__main__":
    main()
