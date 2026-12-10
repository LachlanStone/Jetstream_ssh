"""Parsers for TP-Link JetStream static route running-config output."""

import ipaddress
import re

from ansible_collections.lachlanstone.jetstream.plugins.module_utils.send_command import (
    send_command,
)

_IP_ROUTE_RE = re.compile(
    r"^\s*ip\s+route\s+"
    r"(\d{1,3}(?:\.\d{1,3}){3})\s+"
    r"(\d{1,3}(?:\.\d{1,3}){3})\s+"
    r"(\d{1,3}(?:\.\d{1,3}){3})"
    r"(?:\s+(\d+))?\s*$"
)


def _is_ipv4(value):
    try:
        ipaddress.IPv4Address(value)
        return True
    except ValueError:
        return False


def parse_running_config_static_routes(output):
    """Parse ``ip route`` entries from ``show running-config`` output.

    Args:
        output (str): Raw text from ``show running-config``.

    Returns:
        list[dict]: Parsed static route dicts with keys ``destination``,
            ``mask``, ``gateway``, and ``distance`` (int or None).
    """
    routes = []
    for line in output.splitlines():
        match = _IP_ROUTE_RE.match(line)
        if not match:
            continue
        destination, mask, gateway, distance = match.groups()
        if not all(_is_ipv4(part) for part in (destination, mask, gateway)):
            continue
        routes.append(
            {
                "destination": destination,
                "mask": mask,
                "gateway": gateway,
                "distance": int(distance) if distance is not None else None,
            }
        )
    return routes


def get_current_static_routes(net_connect):
    """Query the switch and return parsed static routes from running-config.

    Raises:
        RuntimeError: The read produced no output, so the current state is
            unknown; applying changes from an unknown state is not safe (every
            route would be re-sent as if it were missing).
    """
    output = send_command(
        net_connect,
        "show running-config",
        retries=3,
        read_timeout=60,
        retry_on_empty=True,
    )
    if not (output or "").strip():
        raise RuntimeError(
            "Could not read static routes from 'show running-config'; "
            "refusing to apply changes."
        )
    # A populated config with no ``ip route`` line is a switch with no static
    # routes, which is a valid state; only an empty read is an error.
    return parse_running_config_static_routes(output)
