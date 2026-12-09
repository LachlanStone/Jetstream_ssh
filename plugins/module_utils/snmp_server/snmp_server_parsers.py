"""Parsers for TP-Link JetStream SNMP server running-config output."""

import re

from ansible_collections.lachlanstone.jetstream.plugins.module_utils.send_command import (
    send_command,
)

# TP-Link accepts names either quoted or bare in the running config. Match
# quoted strings as a single token and fall back to whitespace-separated text.
_TOKEN_RE = re.compile(r'"([^"]*)"|(\S+)')

_GROUP_KEYS = {
    "smode": "security_model",
    "slev": "security_level",
    "read": "read_view",
    "write": "write_view",
    "notify": "notify_view",
}

_USER_KEYS = {
    "smode": "version",
    "slev": "security_level",
    "cmode": "auth_protocol",
    "cpwd": "auth_password",
    "emode": "priv_protocol",
    "epwd": "priv_password",
    "auth": "auth_protocol",
    "priv": "priv_protocol",
}

_USER_KEYWORDS = set(_USER_KEYS) | {"local", "remote"}

# The running config may spell a value the long way round.
_PROTOCOL_ALIASES = {"aes-128": "aes", "aes128": "aes"}


def tokenize(line):
    """Split a CLI line into tokens, keeping quoted strings intact."""
    return [
        match.group(1) if match.group(1) is not None else match.group(2)
        for match in _TOKEN_RE.finditer(line)
    ]


def _parse_group(tokens):
    """Parse ``snmp-server group`` tokens into a dict, or None."""
    # tokens: snmp-server group <name> [smode ...] [...]
    if len(tokens) < 3:
        return None
    group = {"name": tokens[2]}
    index = 3
    while index + 1 < len(tokens):
        key = tokens[index].lower()
        target = _GROUP_KEYS.get(key)
        if target is None:
            index += 1
            continue
        group[target] = tokens[index + 1]
        index += 2
    return group


def _parse_user(tokens):
    """Parse ``snmp-server user`` tokens into a dict, or None.

    The keyword form the switch accepts and reports::

        snmp-server user admin local group2 smode v3 slev authPriv \
            cmode MD5 cpwd 11111 emode DES epwd 22222

    Some firmware also renders a compact form with a positional version and
    ``auth``/``priv`` pairs, which is still parsed here.
    """
    if len(tokens) < 5:
        return None

    name = tokens[2]
    index = 3
    if tokens[index].lower() in ("local", "remote"):
        index += 1
    if index >= len(tokens):
        return None
    group = tokens[index]
    index += 1

    user = {"name": name, "group": group}
    if index < len(tokens) and tokens[index].lower() not in _USER_KEYWORDS:
        user["version"] = tokens[index].lower()
        index += 1

    while index < len(tokens):
        key = tokens[index].lower()
        if key in ("auth", "priv"):
            if index + 1 >= len(tokens):
                break
            protocol = tokens[index + 1].lower()
            user["auth_protocol" if key == "auth" else "priv_protocol"] = protocol
            index += 2
            # The compact form puts the password immediately after the
            # protocol. It is never read back from the switch in plain text,
            # but skip it so it cannot be mistaken for another keyword.
            if protocol != "none" and index < len(tokens):
                if tokens[index].lower() not in _USER_KEYWORDS:
                    index += 1
            continue

        target = _USER_KEYS.get(key)
        if target is not None and index + 1 < len(tokens):
            user[target] = tokens[index + 1]
            index += 2
            continue
        index += 1

    for field in ("auth_protocol", "priv_protocol"):
        if field in user:
            value = str(user[field]).lower()
            user[field] = _PROTOCOL_ALIASES.get(value, value)

    return user


def parse_running_config_snmp(output):
    """Parse SNMP state from ``show running-config`` output.

    Args:
        output (str): Raw running-config text.

    Returns:
        dict: ``{"server_enabled": bool|None, "groups": [...], "users": [...]}``.
        ``server_enabled`` is None when the config neither enables nor disables
        the SNMP server (unknown), so callers can fall back to applying.
    """
    result = {"server_enabled": None, "groups": [], "users": []}
    if not output:
        return result

    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        if line == "snmp-server":
            result["server_enabled"] = True
            continue
        if line in ("no snmp-server", "no snmp-server run"):
            result["server_enabled"] = False
            continue

        tokens = tokenize(line)
        if len(tokens) < 2 or tokens[0].lower() != "snmp-server":
            continue

        kind = tokens[1].lower()
        if kind == "group":
            group = _parse_group(tokens)
            if group:
                result["groups"].append(group)
        elif kind == "user":
            user = _parse_user(tokens)
            if user:
                result["users"].append(user)

    return result


def get_current_snmp(net_connect):
    """Query the switch and return parsed SNMP state.

    Returns None when the command fails, so callers can distinguish an empty
    SNMP configuration from an unreadable one and apply the desired state.
    """
    if net_connect is None:
        return None

    try:
        output = send_command(net_connect, "show running-config", retries=1)
    except Exception:  # pragma: no cover - defensive; switch may reject the command
        return None

    if not isinstance(output, str):
        return None
    return parse_running_config_snmp(output)
