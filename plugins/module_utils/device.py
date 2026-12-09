import os

DEFAULT_READ_TIMEOUT = 30.0
READ_TIMEOUT_ENV = "JETSTREAM_READ_TIMEOUT"
DEFAULT_CONN_TIMEOUT = 30.0
CONN_TIMEOUT_ENV = "JETSTREAM_CONN_TIMEOUT"


def _positive_timeout(value, source):
    try:
        timeout = float(value)
    except (TypeError, ValueError):
        timeout = 0
    if timeout <= 0:
        raise ValueError(
            f"{source} must be a positive number of seconds, got {value!r}"
        )
    return timeout


def read_timeout_override(params=None):
    """Return the connection-wide Netmiko read timeout, in seconds.

    Netmiko applies this to every ``send_command`` call on the connection,
    overriding both its own default and any per-call ``read_timeout``.
    The module's ``read_timeout`` option wins; otherwise
    ``JETSTREAM_READ_TIMEOUT`` is used, then 30 seconds.
    """
    params = params or {}
    if params.get("read_timeout") is not None:
        return _positive_timeout(params["read_timeout"], "read_timeout")
    raw = os.environ.get(READ_TIMEOUT_ENV)
    if raw is None:
        return DEFAULT_READ_TIMEOUT
    return _positive_timeout(raw, READ_TIMEOUT_ENV)


def conn_timeout(params=None):
    """Return the Netmiko SSH connection timeout, in seconds.

    The module's ``conn_timeout`` option wins; otherwise
    ``JETSTREAM_CONN_TIMEOUT`` is used, then 30 seconds (above Netmiko's
    10-second default, which can fail with ``No existing session`` over
    high-latency VPN links).
    """
    params = params or {}
    if params.get("conn_timeout") is not None:
        return _positive_timeout(params["conn_timeout"], "conn_timeout")
    raw = os.environ.get(CONN_TIMEOUT_ENV)
    if raw is None:
        return DEFAULT_CONN_TIMEOUT
    return _positive_timeout(raw, CONN_TIMEOUT_ENV)


def build_device(module):
    """Build a Netmiko device dict from Ansible module params."""
    params = getattr(module, "params", module)
    return {
        "device_type": "tplink_jetstream",
        "host": params["host"],
        "port": params["port"],
        "username": params["username"],
        "password": params["password"],
        "secret": params["enable_password"],
        "conn_timeout": conn_timeout(params),
        "read_timeout_override": read_timeout_override(params),
    }
