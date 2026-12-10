#!/usr/bin/python
# -*- coding: utf-8 -*-
# MIT License (see LICENSE)

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r"""
---
module: jetstream_user
short_description: Manage local user accounts on TP-Link JetStream switches
description:
  - Connects to a TP-Link JetStream (Omada) switch over SSH using Netmiko.
  - Manages local user accounts, privilege levels, passwords, and user deletion.
  - Supports both password and MD5 secret configuration with plain or encrypted keys.
  - Optionally persists running configuration to startup configuration.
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
  name:
    description:
      - Username of the account to configure or remove.
      - Maximum 16 characters; alphanumeric and permitted symbols; no spaces.
    type: str
  privilege:
    description:
      - Privilege level granted to the user.
      - Older models primarily support C(admin) and C(guest).
      - Newer Omada/JetStream models support C(admin), C(operator), C(power_user), and C(user).
    type: str
    choices: [admin, guest, operator, power_user, user]
    default: admin
  password_type:
    description:
      - Specifies whether to configure a standard password or an MD5 hashed secret.
      - C(secret) is recommended for improved encryption storage.
    type: str
    choices: [secret, password]
    default: secret
  encryption_type:
    description:
      - Specifies the encryption format of the supplied password string.
      - C(0) indicates plaintext input (encrypted by the switch).
      - C(5) indicates an already-encrypted MD5 secret.
      - C(7) indicates an already-encrypted password.
    type: int
    choices: [0, 5, 7]
    default: 0
  user_password:
    description:
      - Password or secret string for the user account.
      - Required when C(state=present) for a new user account.
    type: str
  state:
    description:
      - Desired state of the user account.
      - C(present) creates or updates the user account.
      - C(absent) removes the user account.
    type: str
    choices: [present, absent]
    default: present
  update_password:
    description:
      - C(always) updates the user and password on every run. A password is
        required when the user already exists.
      - C(on_create) configures the user only when they do not already exist.
    type: str
    choices: [always, on_create]
    default: always
  save_config:
    description:
      - Automatically saves running configuration to startup configuration when changes are made.
    type: bool
    default: false
  users:
    description:
      - A list of user account definitions to configure in batch.
      - Can be used instead of or alongside the single-user parameters.
    type: list
    elements: dict
    suboptions:
      name:
        description: Username of the account.
        type: str
        required: true
      privilege:
        description: Privilege level for this user.
        type: str
        choices: [admin, guest, operator, power_user, user]
        default: admin
      password_type:
        description: Storage type (C(secret) or C(password)).
        type: str
        choices: [secret, password]
        default: secret
      encryption_type:
        description: Encryption level of the supplied password (0=plain, 5=MD5, 7=reversible).
        type: int
        choices: [0, 5, 7]
        default: 0
      password:
        description: Password or secret string.
        type: str
      state:
        description: Desired state of this user account.
        type: str
        choices: [present, absent]
        default: present
      update_password:
        description:
          - C(always) will update the user and password even if the user already exists.
          - C(on_create) will only configure the user if they do not already exist.
        type: str
        choices: [always, on_create]
        default: always
notes:
  - Supports check mode.
  - Accounts with lower privilege levels (operator, power_user, user) may require switch enable password configuration to execute privileged commands.
"""

EXAMPLES = r"""
- name: Create an administrative user with encrypted secret
  lachlanstone.jetstream.jetstream_user:
    host: 192.0.2.10
    username: admin
    password: "{{ vault_switch_password }}"
    enable_password: "{{ vault_switch_enable_password }}"
    name: netops
    privilege: admin
    password_type: secret
    encryption_type: 0
    user_password: "{{ vault_netops_password }}"
    state: present

- name: Create a read-only guest user
  lachlanstone.jetstream.jetstream_user:
    host: 192.0.2.10
    username: admin
    password: "{{ vault_switch_password }}"
    enable_password: "{{ vault_switch_enable_password }}"
    name: guest_audit
    privilege: guest
    password_type: password
    encryption_type: 0
    user_password: "{{ vault_guest_password }}"
    state: present

- name: Remove a user account
  lachlanstone.jetstream.jetstream_user:
    host: 192.0.2.10
    username: admin
    password: "{{ vault_switch_password }}"
    enable_password: "{{ vault_switch_enable_password }}"
    name: temp_user
    state: absent

- name: Batch configure user accounts
  lachlanstone.jetstream.jetstream_user:
    host: 192.0.2.10
    username: admin
    password: "{{ vault_switch_password }}"
    enable_password: "{{ vault_switch_enable_password }}"
    users:
      - name: netops
        privilege: admin
        password_type: secret
        password: "{{ vault_netops_password }}"
        state: present
      - name: monitor
        privilege: guest
        password_type: password
        password: "{{ vault_monitor_password }}"
        state: present
      - name: old_admin
        state: absent
"""

RETURN = r"""
msg:
  description: Summary message of the user management operations.
  returned: always
  type: str
switch:
  description: Host IP or hostname the module connected to.
  returned: always
  type: str
changed:
  description: Whether any user configuration command was sent to the switch.
  returned: always
  type: bool
check_mode:
  description: Whether the module executed in check mode.
  returned: always
  type: bool
cmd:
  description: Last command sent to the switch, with the account password redacted.
  returned: always
  type: str
current_state:
  description: Name of the last step recorded by the collector, when any.
  returned: always
  type: str
commands_sent:
  description: Commands sent during the run, with account passwords redacted.
  returned: when verbosity is at least 4
  type: list
  elements: str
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

from ansible_collections.lachlanstone.jetstream.plugins.module_utils.cli_errors import (
    find_cli_error,
)
from ansible_collections.lachlanstone.jetstream.plugins.module_utils.send_command import (
    send_command,
)
from ansible_collections.lachlanstone.jetstream.plugins.module_utils.collector import (
    ResultCollector,
)
from ansible_collections.lachlanstone.jetstream.plugins.module_utils.device import (
    build_device,
)
from ansible_collections.lachlanstone.jetstream.plugins.module_utils.config_mode import (
    CONFIG_PROMPT,
)

# Configure logging for Netmiko
logger = logging.getLogger(name="netmiko")
logger.setLevel(level=logging.DEBUG)
logger.propagate = False
formatter = logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logging_enabled = True
if logging_enabled and not logger.handlers:
    stream_handler = logging.StreamHandler()
    stream_handler.setLevel(level=logging.INFO)
    stream_handler.setFormatter(fmt=formatter)
    logger.addHandler(hdlr=stream_handler)


_PRIVILEGE_ALIASES = {
    "admin": "admin",
    "guest": "guest",
    "operator": "operator",
    "power user": "power_user",
    "power_user": "power_user",
    "user": "user",
}


def _normalize_privilege(tokens):
    """Return the canonical privilege for leading table tokens, or None.

    The switch displays ``power_user`` as ``Power User``, so a privilege can
    span two whitespace-separated tokens.
    """
    for size in (1, 2):
        if len(tokens) >= size:
            candidate = " ".join(tokens[:size]).lower()
            if candidate in _PRIVILEGE_ALIASES:
                return _PRIVILEGE_ALIASES[candidate]
    return None


def parse_user_output(output):
    """Parse existing user accounts from switch CLI output.

    Supports key-value format (older ``show user configuration`` output) and
    the table format printed by ``show user account-list``:

        Index     User-Name     User-Type
        -----     ---------     ---------
        1         admin         Admin
        5         ts_power      Power User
    """
    users = {}
    if not output:
        return users

    current_user = None
    index_table = False
    for line in output.splitlines():
        line_clean = line.strip()
        if not line_clean or line_clean.startswith("---") or line_clean.startswith("==="):
            continue

        # Format 1: Key-value lines (e.g., 'User Name: admin')
        if ":" in line_clean:
            key, _, val = line_clean.partition(":")
            key = key.strip().lower()
            val = val.strip()
            if key in ("user name", "username", "name"):
                current_user = val
                if current_user not in users:
                    users[current_user] = {}
            elif current_user and key in ("privilege", "privilege level"):
                users[current_user]["privilege"] = (
                    _normalize_privilege(val.split()) or val.lower()
                )
            elif current_user and key in ("status", "state"):
                users[current_user]["status"] = val.lower()
            continue

        # Format 2: Tabular whitespace-separated columns
        parts = line_clean.split()
        if len(parts) >= 2:
            first = parts[0].lower()
            if first == "index":
                index_table = True
                continue  # Header row
            if first in ("user", "user-name", "username", "name"):
                index_table = False
                continue  # Header row
            if index_table and len(parts) >= 3:
                # show user account-list: Index, User-Name, User-Type
                uname = parts[1]
                privilege = _normalize_privilege(parts[2:])
            else:
                # Name, privilege[, status] table
                uname = parts[0]
                privilege = _normalize_privilege(parts[1:])
            if privilege:
                users[uname] = {"privilege": privilege}

    return users


def read_existing_users(net_connect):
    """Query the switch for currently configured user accounts."""
    for cmd in ("show user configuration", "show user account-list"):
        try:
            output = send_command(net_connect, cmd=cmd)
            if output and _cli_error_line(output) is None:
                users = parse_user_output(output)
                if users:
                    return users
        except Exception:
            continue
    return {}


_ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def _cli_error_line(output):
    """Shared detector, with the older substring check for prefixed errors."""
    text = output or ""
    detail = find_cli_error(text)
    if detail is not None:
        return detail
    if any(p in text for p in ("Invalid input", "Incomplete command", "Error:")):
        return next(
            (line.strip() for line in text.splitlines() if "Error:" in line),
            "Switch rejected command",
        )
    return None


def _raise_on_cli_error(output, name):
    """Raise when the switch rejected a user command.

    The CLI returns to the prompt after an invalid command, so Netmiko does
    not raise. Without this check a rejected ``user name`` command would be
    reported as a successful change.
    """
    detail = _cli_error_line(_ANSI_ESCAPE.sub("", output or ""))
    if detail is None:
        return
    raise ValueError(f"Switch rejected command for user '{name}': {detail}")


def manage_users(net_connect, user_entries, collector, check_mode=False):
    """Apply desired user configurations or deletions on the switch."""
    initial_existing = read_existing_users(net_connect) if net_connect else None
    existing_users = dict(initial_existing) if initial_existing is not None else {}
    changed = False

    for entry in user_entries:
        name = entry.get("name")
        if not name:
            continue

        if len(name) > 16 or " " in name:
            raise ValueError(
                f"Invalid username '{name}': maximum 16 characters and no spaces allowed."
            )

        state = entry.get("state", "present")
        privilege = entry.get("privilege", "admin")
        password_type = entry.get("password_type", "secret")
        encryption_type = entry.get("encryption_type", 0)
        password = entry.get("password")
        update_password = entry.get("update_password", "always")

        user_exists = name in existing_users
        current_priv = existing_users.get(name, {}).get("privilege")

        if state == "absent":
            if initial_existing is not None and not user_exists:
                logger.info("User '%s' does not exist, skipping removal.", name)
                continue

            cmd = f"no user name {name}"
            msg = f"Removed user '{name}'"
            if check_mode:
                logger.info("Check mode: would remove user '%s' with command: %s", name, cmd)
            else:
                logger.info("Removing user '%s' with command: %s", name, cmd)
                _raise_on_cli_error(send_command(net_connect, cmd=cmd), name)

            changed = True
            collector.add_step(
                name="remove_user",
            step_result={
                "changed": True,
                "msg": msg,
                "commands": [cmd],
                "commands_sent": [] if check_mode else [cmd],
                "command": cmd,
            },
            )
            if name in existing_users:
                del existing_users[name]

        elif state == "present":
            if user_exists and current_priv == privilege and update_password == "on_create":
                logger.info(
                    "User '%s' already exists with privilege '%s' and update_password=on_create; skipping.",
                    name,
                    privilege,
                )
                continue

            if not password and not user_exists:
                raise ValueError(f"Password is required to create new user '{name}'.")

            if not password and user_exists and update_password == "always":
                raise ValueError(
                    f"Password must be specified when updating user '{name}' on JetStream switch CLI."
                )

            if password:
                cmd = f"user name {name} privilege {privilege} {password_type} {encryption_type} {password}"
                safe_cmd = cmd[:-len(password)] + "<redacted>"
            else:
                cmd = f"user name {name} privilege {privilege}"
                safe_cmd = cmd

            action_desc = "Updated" if user_exists else "Created"
            msg = f"{action_desc} user '{name}' with privilege '{privilege}'"

            if check_mode:
                logger.info("Check mode: would configure user '%s' with command: %s", name, safe_cmd)
            else:
                logger.info("Configuring user '%s' with command: %s", name, safe_cmd)
                _raise_on_cli_error(send_command(net_connect, cmd=cmd), name)

            changed = True
            collector.add_step(
                name="configure_user",
            step_result={
                "changed": True,
                "msg": msg,
                "commands": [safe_cmd],
                "commands_sent": [] if check_mode else [safe_cmd],
                "command": safe_cmd,
            },
            )
            existing_users[name] = {"privilege": privilege, "status": "enable"}

    return changed


def _extract_user_entry(source, from_users_list=False):
    """Extract a normalized user entry dict from module params or a users list item.

    Top-level module params keep the account password in ``user_password``;
    ``password`` there is the SSH login password and must never be reused as
    the account password. Items in ``users`` use ``password``.
    """
    if from_users_list:
        password = source.get("password")
    else:
        password = source.get("user_password")
    return {
        "name": source.get("name"),
        "privilege": source.get("privilege", "admin"),
        "password_type": source.get("password_type", "secret"),
        "encryption_type": source.get("encryption_type", 0),
        "password": password,
        "state": source.get("state", "present"),
        "update_password": source.get("update_password", "always"),
    }


def run_module(module):
    """Connect to the switch and execute user management operations."""
    device = build_device(module)

    collector = ResultCollector()
    collector.set_basic_info(
        switch=module.params["host"],
        check_mode=module.check_mode,
        verbosity=module._verbosity,
    )

    user_entries = []
    if module.params.get("name"):
        user_entries.append(_extract_user_entry(module.params))

    if module.params.get("users"):
        for u in module.params["users"]:
            user_entries.append(_extract_user_entry(u, from_users_list=True))

    if not user_entries:
        collector.add_step(
            name="manage_users",
            step_result={
                "changed": False,
                "msg": "No user accounts specified to configure.",
                "commands_sent": [],
            },
        )
        result = collector.return_info()
        module.exit_json(**result)

    with ConnectHandler(**device) as net_connect:
        net_connect.enable()
        if not module.check_mode:
            net_connect.config_mode(pattern=CONFIG_PROMPT)
        changed = manage_users(
            net_connect=net_connect,
            user_entries=user_entries,
            collector=collector,
            check_mode=module.check_mode,
        )
        if module.params.get("save_config") and changed and not module.check_mode:
            send_command(net_connect, cmd="copy running-config startup-config")
            collector.add_step(
                name="save_config",
                step_result={
                    "changed": True,
                    "msg": "Saved running-config to startup-config",
                    "commands": ["copy running-config startup-config"],
                    "commands_sent": ["copy running-config startup-config"],
                    "command": "copy running-config startup-config",
                },
            )

    result = collector.return_info()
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
            "name": {"type": "str", "required": False, "default": None},
            "privilege": {
                "type": "str",
                "required": False,
                "default": "admin",
                "choices": ["admin", "guest", "operator", "power_user", "user"],
            },
            "password_type": {
                "type": "str",
                "required": False,
                "default": "secret",
                "choices": ["secret", "password"],
            },
            "encryption_type": {
                "type": "int",
                "required": False,
                "default": 0,
                "choices": [0, 5, 7],
            },
            "user_password": {"type": "str", "required": False, "default": None, "no_log": True},
            "state": {
                "type": "str",
                "required": False,
                "default": "present",
                "choices": ["present", "absent"],
            },
            "update_password": {
                "type": "str",
                "required": False,
                "default": "always",
                "choices": ["always", "on_create"],
            },
            "save_config": {"type": "bool", "required": False, "default": False},
            "users": {
                "type": "list",
                "elements": "dict",
                "required": False,
                "default": None,
                "options": {
                    "name": {"type": "str", "required": True},
                    "privilege": {
                        "type": "str",
                        "required": False,
                        "default": "admin",
                        "choices": ["admin", "guest", "operator", "power_user", "user"],
                    },
                    "password_type": {
                        "type": "str",
                        "required": False,
                        "default": "secret",
                        "choices": ["secret", "password"],
                    },
                    "encryption_type": {
                        "type": "int",
                        "required": False,
                        "default": 0,
                        "choices": [0, 5, 7],
                    },
                    "password": {"type": "str", "required": False, "default": None, "no_log": True},
                    "state": {
                        "type": "str",
                        "required": False,
                        "default": "present",
                        "choices": ["present", "absent"],
                    },
                    "update_password": {
                        "type": "str",
                        "required": False,
                        "default": "always",
                        "choices": ["always", "on_create"],
                    },
                },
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
