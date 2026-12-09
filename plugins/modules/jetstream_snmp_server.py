#!/usr/bin/python
# -*- coding: utf-8 -*-

from __future__ import absolute_import, division, print_function

__metaclass__ = type


DOCUMENTATION = r"""
---
module: jetstream_snmp_server
short_description: Manage SNMP server, groups and users on TP-Link JetStream switches
description:
  - Configures the SNMP server on TP-Link JetStream (Omada) switches over SSH.
  - Starts or stops the SNMP server with C(snmp-server) and C(no snmp-server).
  - Creates or removes SNMP groups and SNMPv3 users.
  - Compares the requested state with C(show running-config) so repeated runs
    only change what differs.
version_added: "1.3.0"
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
    description: SSH username used to authenticate with the switch.
    type: str
    required: true
  password:
    description: SSH password used to authenticate with the switch.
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
  state:
    description:
      - C(present) starts the SNMP server with C(snmp-server).
      - C(absent) stops the SNMP server with C(no snmp-server).
    type: str
    choices: [present, absent]
    default: present
  groups:
    description:
      - SNMP groups to create or remove.
      - Each entry is identified by its name.
    type: list
    elements: dict
    suboptions:
      name:
        description: Group name (1-16 characters, no spaces).
        type: str
        required: true
      security_model:
        description: SNMP security model (C(smode) on the CLI).
        type: str
        choices: [v1, v2c, v3]
        default: v3
      security_level:
        description: SNMP security level (C(slev) on the CLI).
        type: str
        choices: [noAuthNoPriv, authNoPriv, authPriv]
        default: authPriv
      read_view:
        description: Read view name (C(read)).
        type: str
      write_view:
        description: Write view name (C(write)).
        type: str
      notify_view:
        description: Notify view name (C(notify)).
        type: str
      state:
        description: Whether the group should be present or absent.
        type: str
        choices: [present, absent]
        default: present
  users:
    description:
      - SNMP users to create or remove.
      - Each entry is identified by its name.
    type: list
    elements: dict
    suboptions:
      name:
        description: User name (1-16 characters, no spaces).
        type: str
        required: true
      group:
        description:
          - Group the user belongs to.
          - The group's C(security_model) and C(security_level) are applied to
            the user, so it must be declared in C(groups) or already exist on
            the switch; otherwise the module fails.
        type: str
        required: true
      auth_protocol:
        description:
          - Authentication protocol for SNMPv3.
          - C(none) disables authentication.
        type: str
        choices: [md5, sha, none]
        default: sha
      auth_password:
        description: Authentication password for SNMPv3.
        type: str
      priv_protocol:
        description:
          - Privacy (encryption) protocol for SNMPv3.
          - C(none) disables encryption.
        type: str
        choices: [des, aes, none]
        default: des
      priv_password:
        description: Privacy password for SNMPv3.
        type: str
      update_password:
        description:
          - C(on_create) only creates a user that is missing or structurally
            different (group, security level or protocols).
          - C(always) re-sends the user command on every run. Use this to
            rotate a password, because passwords are not readable from
            C(show running-config).
        type: str
        choices: [on_create, always]
        default: on_create
      state:
        description: Whether the user should be present or absent.
        type: str
        choices: [present, absent]
        default: present
  save_config:
    description: Save running configuration to startup configuration after changes.
    type: bool
    default: false
notes:
  - Supports check mode.
  - SNMPv3 authentication and privacy passwords are never returned or logged.
"""

EXAMPLES = r"""
- name: Start SNMP with an authPriv group and user
  lachlanstone.jetstream.jetstream_snmp_server:
    host: 192.0.2.10
    username: admin
    password: "{{ vault_switch_password }}"
    enable_password: "{{ vault_switch_enable_password }}"
    state: present
    groups:
      - name: snmpgroup
        security_model: v3
        security_level: authPriv
        read_view: readview
        write_view: writeview
        notify_view: notifyview
    users:
      - name: snmpuser
        group: snmpgroup
        auth_protocol: sha
        auth_password: "{{ vault_snmp_auth_password }}"
        priv_protocol: des
        priv_password: "{{ vault_snmp_priv_password }}"
    save_config: true

- name: Stop the SNMP server
  lachlanstone.jetstream.jetstream_snmp_server:
    host: 192.0.2.10
    username: admin
    password: "{{ vault_switch_password }}"
    enable_password: "{{ vault_switch_enable_password }}"
    state: absent
"""

RETURN = r"""
msg:
  description: Summary message of the SNMP operations.
  returned: always
  type: str
switch:
  description: Host IP or hostname the module connected to.
  returned: always
  type: str
changed:
  description: Whether any SNMP configuration command was sent to the switch.
  returned: always
  type: bool
check_mode:
  description: Whether the module executed in check mode.
  returned: always
  type: bool
cmd:
  description: Last command sent to the switch, with passwords redacted.
  returned: always
  type: str
steps:
  description: Per-step operation results recorded by ResultCollector.
  returned: always
  type: list
  elements: dict
"""

import logging
import re
import traceback

from ansible.module_utils.basic import AnsibleModule
from netmiko import ConnectHandler

from ansible_collections.lachlanstone.jetstream.plugins.module_utils.collector import (
    ResultCollector,
)
from ansible_collections.lachlanstone.jetstream.plugins.module_utils.config_mode import (
    CONFIG_PROMPT,
)
from ansible_collections.lachlanstone.jetstream.plugins.module_utils.device import (
    build_device,
)
from ansible_collections.lachlanstone.jetstream.plugins.module_utils.send_command import (
    send_command,
)
from ansible_collections.lachlanstone.jetstream.plugins.module_utils.snmp_server.snmp_server_builder import (
    build_group_delta,
    build_user_delta,
)
from ansible_collections.lachlanstone.jetstream.plugins.module_utils.snmp_server.snmp_server_parsers import (
    get_current_snmp,
)

logger = logging.getLogger(__name__)

_ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

# The switch reports a rejected command as ordinary prompt output, not as an
# error status, so every phrasing it uses has to be listed here.
_CLI_ERROR_PATTERNS = (
    "Error:",
    "Invalid input",
    "Operation failed",
    "illegal character",
    "Bad command",
)


def _raise_on_cli_error(output):
    """Raise when the switch rejected an SNMP command.

    The CLI returns to the prompt after an invalid command, so Netmiko does not
    raise. Without this check a rejected command would be reported as changed.
    """
    text = _ANSI_ESCAPE.sub("", output or "")
    detail = next(
        (
            line.strip()
            for line in text.splitlines()
            if any(pattern in line for pattern in _CLI_ERROR_PATTERNS)
        ),
        None,
    )
    if detail is None:
        return
    raise ValueError(f"Switch rejected SNMP command: {detail}")


def _send_config_command(net_connect, command):
    output = send_command(
        net_connect,
        command,
        expect_string=CONFIG_PROMPT,
        retries=1,
        mode_aware=True,
    )
    _raise_on_cli_error(output)


def _add_step(collector, name, changed, msg, commands, sent, settings=None):
    step = {
        "changed": changed,
        "msg": msg,
        "commands": commands,
        "commands_sent": sent,
    }
    if settings is not None:
        step["settings"] = settings
    collector.add_step(name=name, step_result=step)


def configure_server_state(
    net_connect, desired_state, current, collector, check_mode=False
):
    """Start or stop the SNMP server when it differs from the desired state."""
    current_enabled = (current or {}).get("server_enabled")
    desired_enabled = desired_state != "absent"
    command = "snmp-server" if desired_enabled else "no snmp-server"

    if current_enabled is desired_enabled:
        _add_step(
            collector,
            "snmp_server",
            False,
            f"SNMP server already {'enabled' if desired_enabled else 'disabled'}.",
            [],
            [],
        )
        return

    if not check_mode:
        logger.info("Setting SNMP server state with command: %s", command)
        _send_config_command(net_connect, command)

    _add_step(
        collector,
        "snmp_server",
        True,
        f"{'Enabled' if desired_enabled else 'Disabled'} the SNMP server.",
        [command],
        [] if check_mode else [command],
    )


def configure_group(
    net_connect, group, current_groups, collector, check_mode=False
):
    """Create or remove one SNMP group."""
    name = group.get("name")
    step_name = f"configure_snmp_group:{name}"
    commands = build_group_delta(group, current_groups)

    if commands is None:
        _add_step(
            collector,
            step_name,
            False,
            f"SNMP group '{name}' already in desired state.",
            [],
            [],
            settings=group,
        )
        return

    if not check_mode:
        for command in commands:
            logger.info("Sending SNMP group command: %s", command)
            _send_config_command(net_connect, command)

    _add_step(
        collector,
        step_name,
        True,
        f"Applied SNMP group '{name}'.",
        commands,
        [] if check_mode else commands,
        settings=group,
    )


def configure_user(
    net_connect, user, current_users, groups, current_groups, collector, check_mode=False
):
    """Create or remove one SNMP user."""
    name = user.get("name")
    step_name = f"configure_snmp_user:{name}"
    commands = build_user_delta(
        user,
        current_users,
        groups,
        current_groups,
        update_password=user.get("update_password", "on_create"),
    )

    if commands is None:
        _add_step(
            collector,
            step_name,
            False,
            f"SNMP user '{name}' already in desired state.",
            [],
            [],
            settings={"name": name, "group": user.get("group")},
        )
        return

    redacted = [entry["redacted"] for entry in commands]
    if not check_mode:
        for entry in commands:
            logger.info("Sending SNMP user command: %s", entry["redacted"])
            _send_config_command(net_connect, entry["command"])

    _add_step(
        collector,
        step_name,
        True,
        f"Applied SNMP user '{name}'.",
        redacted,
        [] if check_mode else redacted,
        settings={"name": name, "group": user.get("group")},
    )


def run_module(module):
    """Connect to the switch and apply the requested SNMP configuration."""
    device = build_device(module)

    collector = ResultCollector()
    collector.set_basic_info(
        switch=module.params["host"],
        check_mode=module.check_mode,
        verbosity=module._verbosity,
    )

    desired_state = module.params.get("state") or "present"
    groups = module.params.get("groups") or []
    users = module.params.get("users") or []

    with ConnectHandler(**device) as net_connect:
        net_connect.enable()
        current = get_current_snmp(net_connect)

        if not module.check_mode:
            net_connect.config_mode(pattern=CONFIG_PROMPT)

        # Removing users and groups first means state=absent can disable the
        # server after cleaning up the entries that depended on it.
        if desired_state == "absent":
            for user in users:
                configure_user(
                    net_connect,
                    user,
                    (current or {}).get("users", []),
                    groups,
                    (current or {}).get("groups", []),
                    collector,
                    module.check_mode,
                )
            for group in groups:
                configure_group(
                    net_connect,
                    group,
                    (current or {}).get("groups", []),
                    collector,
                    module.check_mode,
                )
            configure_server_state(
                net_connect, desired_state, current, collector, module.check_mode
            )
        else:
            configure_server_state(
                net_connect, desired_state, current, collector, module.check_mode
            )
            for group in groups:
                current_groups = (current or {}).get("groups", [])
                configure_group(
                    net_connect, group, current_groups, collector, module.check_mode
                )
            for user in users:
                current_users = (current or {}).get("users", [])
                configure_user(
                    net_connect,
                    user,
                    current_users,
                    groups,
                    (current or {}).get("groups", []),
                    collector,
                    module.check_mode,
                )

        if module.params.get("save_config") and collector.changed and not module.check_mode:
            save_command = "copy running-config startup-config"
            send_command(net_connect, save_command)
            _add_step(
                collector,
                "save_config",
                True,
                "Saved running-config to startup-config.",
                [save_command],
                [save_command],
            )

    result = collector.return_info()
    if collector.failed:
        result["msg"] = collector.error
        module.fail_json(**result)
    module.exit_json(**result)


def main():
    """Ansible module argument specification and entry point."""
    module = AnsibleModule(
        argument_spec={
            "host": {"type": "str", "required": True},
            "port": {"type": "int", "default": 22},
            "username": {"type": "str", "required": True},
            "password": {"type": "str", "no_log": True, "default": ""},
            "enable_password": {"type": "str", "no_log": True, "default": ""},
            "read_timeout": {"type": "float", "required": False},
            "state": {
                "type": "str",
                "required": False,
                "default": "present",
                "choices": ["present", "absent"],
            },
            "groups": {
                "type": "list",
                "elements": "dict",
                "required": False,
                "default": None,
                "options": {
                    "name": {"type": "str", "required": True},
                    "security_model": {
                        "type": "str",
                        "required": False,
                        "default": "v3",
                        "choices": ["v1", "v2c", "v3"],
                    },
                    "security_level": {
                        "type": "str",
                        "required": False,
                        "default": "authPriv",
                        "choices": ["noAuthNoPriv", "authNoPriv", "authPriv"],
                    },
                    "read_view": {"type": "str", "required": False, "default": None},
                    "write_view": {"type": "str", "required": False, "default": None},
                    "notify_view": {"type": "str", "required": False, "default": None},
                    "state": {
                        "type": "str",
                        "required": False,
                        "default": "present",
                        "choices": ["present", "absent"],
                    },
                },
            },
            "users": {
                "type": "list",
                "elements": "dict",
                "required": False,
                "default": None,
                "options": {
                    "name": {"type": "str", "required": True},
                    "group": {"type": "str", "required": True},
                    "auth_protocol": {
                        "type": "str",
                        "required": False,
                        "default": "sha",
                        "choices": ["md5", "sha", "none"],
                    },
                    "auth_password": {
                        "type": "str",
                        "required": False,
                        "default": None,
                        "no_log": True,
                    },
                    "priv_protocol": {
                        "type": "str",
                        "required": False,
                        "default": "des",
                        "choices": ["des", "aes", "none"],
                    },
                    "priv_password": {
                        "type": "str",
                        "required": False,
                        "default": None,
                        "no_log": True,
                    },
                    "update_password": {
                        "type": "str",
                        "required": False,
                        "default": "on_create",
                        "choices": ["on_create", "always"],
                    },
                    "state": {
                        "type": "str",
                        "required": False,
                        "default": "present",
                        "choices": ["present", "absent"],
                    },
                },
            },
            "save_config": {"type": "bool", "required": False, "default": False},
        },
        supports_check_mode=True,
    )

    try:
        run_module(module)
    except Exception as exc:
        module.fail_json(
            msg=str(exc),
            exception=traceback.format_exc(),
            check_mode=module.check_mode,
        )


if __name__ == "__main__":
    main()
