"""Command and delta builders for TP-Link JetStream static routes."""


def _find_matching_route(route, current_routes):
    """Return the matching entry from ``current_routes`` or None."""
    if not current_routes:
        return None
    key = (route["destination"], route["mask"], route["gateway"])
    for current in current_routes:
        if (current["destination"], current["mask"], current["gateway"]) == key:
            return current
    return None


def build_static_route_delta(route, current_routes=None):
    """Return the command(s) needed for one static route, or None if in sync.

    Args:
        route (dict): Desired static route with ``destination``, ``mask``,
            ``gateway``, optional ``distance`` (1-255), and ``state``
            (``"present"`` or ``"absent"``).
        current_routes (list[dict]|None): Parsed static routes from running-config.

    Returns:
        list[str]|None: CLI command(s) to apply, or None when no change is needed.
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
        return [
            f"no ip route {route['destination']} {route['mask']} {route['gateway']}"
        ]

    # state == "present"
    if current is not None:
        if distance is None or current.get("distance") == distance:
            return None

    cmd = f"ip route {route['destination']} {route['mask']} {route['gateway']}"
    if distance is not None:
        cmd = f"{cmd} {distance}"
    return [cmd]
