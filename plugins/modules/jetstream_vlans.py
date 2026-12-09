#!/usr/bin/python
# -*- coding: utf-8 -*-
# MIT License (see LICENSE)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r"""
---
module: jetstream_vlans
short_description: Configure VLANs and SVIs on TP-Link JetStream switches
description:
  - Connects to a TP-Link JetStream (Omada) switch over SSH with Netmiko and creates VLANs with an
    optional name and optional VLAN interface (SVI) address.
  - Reads VLAN and SVI state from C(show running-config) first and only sends the commands for settings
    that differ, so it reports C(changed=false) when the VLANs already match the desired state.
version_added: "0.1.0"
author:
  - Lachlan Stone (@lachlanstone)
requirements:
  - netmiko
options:
  host:
    description: Hostname or IP address of the switch.
    type: str
    required: true
  port:
    description: SSH port of the switch.
    type: int
    default: 22
  username:
    description: SSH username.
    type: str
    required: true
  password:
    description: SSH password.
    type: str
    default: ""
  enable_password:
    description: Password for privileged (enable) mode.
    type: str
    default: ""
  read_timeout:
    description:
      - Seconds Netmiko waits for the command prompt before raising a read timeout.
      - Defaults to C(JETSTREAM_READ_TIMEOUT) when set, otherwise 30.
    type: float
  vlans:
    description: VLANs to configure.
    type: list
    elements: dict
    required: true
    suboptions:
      vlan_id:
        description: VLAN ID, from 1 to 4094.
        type: int
        required: true
      name:
        description: VLAN name.
        type: str
      ip_address:
        description:
          - Static IP address for the VLAN interface.
          - Requires O(vlans.subnet_mask).
          - Mutually exclusive with O(vlans.ip_dhcp).
        type: str
      subnet_mask:
        description:
          - Dotted-decimal subnet mask for O(vlans.ip_address).
          - Required when O(vlans.ip_address) is set.
        type: str
      ip_dhcp:
        description:
          - Allocate the VLAN interface address over DHCP.
          - Mutually exclusive with O(vlans.ip_address).
        type: bool
        default: false
notes:
  - Supports check mode.
  - Reads C(show running-config) before writing. If no VLAN can be parsed, the module fails instead of applying changes from an unknown state.
  - A name printed on a C(vlan 10-11) range is applied to every VLAN in that range.
  - O(vlans.ip_address) requires O(vlans.subnet_mask) and is mutually exclusive with O(vlans.ip_dhcp); invalid combinations fail before the switch is contacted.
  - O(vlans.ip_dhcp) set to V(false) leaves an existing SVI address mode untouched; V(true) enables DHCP.
"""

EXAMPLES = r"""
- name: Configure a servers VLAN with a static SVI address
  lachlanstone.jetstream.jetstream_vlans:
    host: 192.0.2.10
    username: admin
    password: "{{ vault_switch_password }}"
    enable_password: "{{ vault_switch_enable_password }}"
    vlans:
      - vlan_id: 10
        name: Servers
        ip_address: 192.168.10.1
        subnet_mask: 255.255.255.0
      - vlan_id: 20
        name: Clients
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
  description: Whether a real run would change (or did change) the switch; false in check mode when the state already matches.
  returned: always
  type: bool
check_mode:
  description: Whether the module ran in check mode.
  returned: always
  type: bool
cmd:
  description: Last command recorded by the collector; usually the final exit, empty in check mode.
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
  description: Per-VLAN step results; more detail is returned at higher Ansible verbosity.
  returned: always
  type: list
  elements: dict
"""

import logging
import re
import traceback

from ansible.module_utils.basic import AnsibleModule
from netmiko import ConnectHandler

from ansible_collections.lachlanstone.jetstream.plugins.module_utils.send_command import (
    send_command,
)
from ansible_collections.lachlanstone.jetstream.plugins.module_utils.collector import (
    ResultCollector,
)
from ansible_collections.lachlanstone.jetstream.plugins.module_utils.config_mode import (
    CONFIG_PROMPT,
    ensure_global_config,
    require_config_mode,
)
from ansible_collections.lachlanstone.jetstream.plugins.module_utils.vlans.vlan_builder import (
    build_vlan_commands,
    build_vlan_delta,
)
from ansible_collections.lachlanstone.jetstream.plugins.module_utils.vlans.vlan_parsers import (
    get_current_vlans,
)
from ansible_collections.lachlanstone.jetstream.plugins.module_utils.device import (
    build_device,
)


# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logger = logging.getLogger(name="netmiko")


# ---------------------------------------------------------------------------
# Core logic
# ---------------------------------------------------------------------------

# CONFIG_PROMPT matches (config)#, (config-vlan)# and (config-if)# alike.
_CLI_ERROR = re.compile(
    r"^\s*%?\s*(?:error\b|invalid input\b|incomplete command\b)",
    re.IGNORECASE | re.MULTILINE,
)


def configure_vlan(net_connect, vlan, collector, check_mode, current=None):
    """Push only the differing settings for one VLAN to the device.

    Compares the desired entry with the parsed running-config state.  When
    the VLAN already matches, no command is sent and the step is recorded as
    unchanged.

    Args:
        net_connect: Active Netmiko connection (already in config mode when
            ``check_mode`` is False).
        vlan (dict): One VLAN entry from ``module.params['vlans']``.
        collector (ResultCollector): Shared result accumulator.
        check_mode (bool): When True, skip sending; report what would change.
        current (dict|None): Parsed running-config entry for this VLAN.
    """
    vlan_id = vlan["vlan_id"]
    settings = {key: value for key, value in vlan.items() if key != "vlan_id"}
    delta = build_vlan_delta(vlan, current)

    if delta is None:
        collector.add_step(
            name=f"configure_vlan:{vlan_id}",
            step_result={
                "changed": False,
                "msg": f"VLAN {vlan_id}: already in desired state, no changes needed.",
                "commands": [],
                "settings": settings,
                "stdout": "",
            },
        )
        return

    cmds = build_vlan_commands(delta)
    stdout_parts = []

    if check_mode:
        msg = f"VLAN {vlan_id}: would apply {len(cmds)} command(s)."
        logger.info(msg)
        collector.add_step(
            name=f"configure_vlan:{vlan_id}",
            step_result={
                "changed": True,
                "msg": msg,
                "commands": cmds,
                "settings": settings,
                "stdout": "",
            },
        )
        return

    # Recover from a previous block that did not return to global config.
    ensure_global_config(net_connect)

    for cmd in cmds:
        if cmd == "exit":
            # JetStream does not reprint the prompt after `exit`; don't wait for one.
            output = net_connect.send_command_timing(cmd)
        else:
            output = send_command(
                net_connect,
                cmd,
                expect_string=CONFIG_PROMPT,
                retries=1,
                mode_aware=True,
            )
        stdout_parts.append(f"# {cmd}\n{output}".strip())
        logger.info("Sent: %s | Output: %s", cmd, output.strip())
        if _CLI_ERROR.search(output):
            raise RuntimeError(
                f"VLAN {vlan_id}: command {cmd!r} failed: {output.strip()}"
            )

        # Context-entering commands must actually change the CLI mode.
        if cmd.startswith("interface vlan "):
            require_config_mode(
                net_connect, "interface", context=f"VLAN {vlan_id}"
            )
        elif cmd.startswith("vlan "):
            require_config_mode(net_connect, "vlan", context=f"VLAN {vlan_id}")

    collector.add_step(
        name=f"configure_vlan:{vlan_id}",
        step_result={
            "changed": True,
            "msg": f"VLAN {vlan_id} configured.",
            "commands": cmds,
            "commands_sent": cmds,
            "settings": settings,
            "stdout": "\n".join(stdout_parts),
        },
    )


def run_module(module):
    """Open SSH connection and configure every requested VLAN."""
    device = build_device(module)

    collector = ResultCollector()
    collector.set_basic_info(
        switch=module.params["host"],
        check_mode=module.check_mode,
        verbosity=module._verbosity,
    )

    vlans = module.params.get("vlans") or []
    if not vlans:
        result = collector.return_info()
        module.exit_json(**result)
        return

    # The builder is the single source of truth for VLAN constraints. Validate
    # every desired VLAN before connecting so invalid input fails early.
    for vlan in vlans:
        build_vlan_commands(vlan)

    with ConnectHandler(**device) as net_connect:
        net_connect.enable()
        if not module.check_mode:
            net_connect.config_mode(pattern=CONFIG_PROMPT)

        current_vlans = get_current_vlans(net_connect)
        for vlan in vlans:
            configure_vlan(
                net_connect,
                vlan,
                collector,
                module.check_mode,
                current=current_vlans.get(vlan["vlan_id"]),
            )

    result = collector.return_info()
    module.exit_json(**result)


# ---------------------------------------------------------------------------
# Argument specification
# ---------------------------------------------------------------------------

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
            "vlans": {
                "type": "list",
                "elements": "dict",
                "required": True,
                "options": {
                    "vlan_id": {"type": "int", "required": True},
                    "name": {"type": "str", "required": False, "default": None},
                    "ip_address": {"type": "str", "required": False, "default": None},
                    "subnet_mask": {"type": "str", "required": False, "default": None},
                    "ip_dhcp": {"type": "bool", "required": False, "default": False},
                },
                "required_together": [("ip_address", "subnet_mask")],
            },
        },
        supports_check_mode=True,
    )

    try:
        run_module(module)
    except Exception as e:
        module.fail_json(msg=str(e), exception=traceback.format_exc(), check_mode=module.check_mode)


if __name__ == "__main__":
    main()
