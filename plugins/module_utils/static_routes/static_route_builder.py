"""Command and delta builders for TP-Link JetStream static routes."""

# The switch drops this distance from the running-config line, so a parsed
# ``None`` distance means the default, not "no distance set".
DEFAULT_DISTANCE = 1


def static_route_key(route):
    """Return the ``(destination, mask, gateway)`` identity of one route."""
    return (route["destination"], route["mask"], route["gateway"])


def static_route_label(route):
    """Return a human-readable label for one route, used in step names and messages."""
    destination, mask, gateway = static_route_key(route)
    return f"{destination}/{mask}->{gateway}"


def _no_route_command(route, current=None):
    """Return the ``no ip route`` line that removes *route*.

    The distance is included only when the parsed entry has one, so the
    removal matches the line the switch actually holds.
    """
    command = f"no ip route {route['destination']} {route['mask']} {route['gateway']}"
    if current is not None and current.get("distance") is not None:
        command = f"{command} {current['distance']}"
    return command


def _find_matching_route(route, current_routes):
    """Return the matching entry from ``current_routes`` or None."""
    if not current_routes:
        return None
    key = static_route_key(route)
    for current in current_routes:
        if static_route_key(current) == key:
            return current
    return None


def build_static_route_delta(route, current_routes):
    """Return the command(s) needed for one static route, or None if in sync.

    Args:
        route (dict): Desired static route with ``destination``, ``mask``,
            ``gateway``, optional ``distance`` (1-255), and ``state``
            (``"present"`` or ``"absent"``).
        current_routes (list[dict]|None): Parsed static routes from running-config.

    Returns:
        list[str]|None: CLI command(s) to apply, or None when no change is needed.

    Raises:
        ValueError: ``distance`` outside 1-255.
    """
    distance = route.get("distance")
    if distance is not None and not (1 <= distance <= 255):
        raise ValueError(
            f"Static route distance must be between 1 and 255, got {distance}."
        )

    state = route.get("state", "present")
    current = _find_matching_route(route, current_routes)

    if state == "absent":
        if current is None:
            return None
        return [_no_route_command(route, current)]

    # state == "present"
    # A route at the default distance is in sync with an explicit distance 1.
    if current is not None and (
        distance is None
        or (
            DEFAULT_DISTANCE
            if current.get("distance") is None
            else current.get("distance")
        )
        == distance
    ):
        return None

    command = (
        f"ip route {route['destination']} {route['mask']} {route['gateway']}"
    )
    if distance is None:
        return [command]

    command = f"{command} {distance}"
    if current is None:
        return [command]

    # A second ``ip route`` line would add a route, not update the distance of
    # the existing one, so the old entry is removed first.
    return [_no_route_command(route, current), command]
