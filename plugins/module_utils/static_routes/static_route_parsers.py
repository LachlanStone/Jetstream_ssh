"""Parsers for TP-Link JetStream static route running-config output."""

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
    """Query the switch and return parsed static routes from running-config."""
    output = send_command(
        net_connect,
        "show running-config",
        retries=1,
        mode_aware=True,
    )
    return parse_running_config_static_routes(output)
