#!/usr/bin/python
# -*- coding: utf-8 -*-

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
        description: Administrative distance for the route (1-255).
        required: false
        type: int
      state:
        description: Whether the static route should be present or absent.
        default: present
        choices: [present, absent]
        type: str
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
changed:
  description: Whether any changes were made (or would be made in check mode).
  returned: always
  type: bool
steps:
  description: Per-route execution details.
  returned: always
  type: dict
"""

import logging
import traceback

from ansible.module_utils.basic import AnsibleModule
from netmiko import ConnectHandler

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
)
from ansible_collections.lachlanstone.jetstream.plugins.module_utils.static_routes.static_route_parsers import (
    get_current_static_routes,
)

logger = logging.getLogger(__name__)


def configure_static_route(
    net_connect, route, collector, check_mode, current_routes=None
):
    """Apply or remove one static route on the device.

    Args:
        net_connect: Active Netmiko connection (already in global config mode
            when ``check_mode`` is False).
        route (dict): One route entry from ``module.params['routes']``.
        collector (ResultCollector): Shared result accumulator.
        check_mode (bool): When True, skip sending; report what would change.
        current_routes (list[dict]|None): Parsed running-config static routes.
    """
    route_label = f"{route['destination']}/{route['mask']}->{route['gateway']}"
    step_name = f"configure_static_route:{route_label}"
    cmds = build_static_route_delta(route, current_routes)

    if cmds is None:
        collector.add_step(
            name=step_name,
            step_result={
                "changed": False,
                "msg": f"Static route {route_label}: already in desired state, no changes needed.",
                "commands": [],
                "settings": route,
                "stdout": "",
            },
        )
        return

    if check_mode:
        msg = f"Static route {route_label}: would apply {len(cmds)} command(s)."
        logger.info(msg)
        collector.add_step(
            name=step_name,
            step_result={
                "changed": True,
                "msg": msg,
                "commands": cmds,
                "settings": route,
                "stdout": "",
            },
        )
        return

    ensure_global_config(net_connect)

    stdout_parts = []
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

    collector.add_step(
        name=step_name,
        step_result={
            "changed": True,
            "msg": f"Static route {route_label} configured.",
            "commands": cmds,
            "commands_sent": cmds,
            "settings": route,
            "stdout": "\n".join(stdout_parts),
        },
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

    with ConnectHandler(**device) as net_connect:
        net_connect.enable()
        if not module.check_mode:
            net_connect.config_mode(pattern=CONFIG_PROMPT)

        current_routes = get_current_static_routes(net_connect)
        for route in routes:
            configure_static_route(
                net_connect,
                route,
                collector,
                module.check_mode,
                current_routes=current_routes,
            )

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
