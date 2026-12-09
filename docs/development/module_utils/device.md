# module_utils: `device`

`plugins/module_utils/device.py` turns Ansible module params into the Netmiko
device dict every module passes to `ConnectHandler`, and resolves the timeout
values that dict carries.

## API

| Function | Returns |
|---|---|
| `build_device(module)` | Netmiko device dict (see below). |
| `read_timeout_override(params=None)` | Float seconds for the connection-wide read timeout. |
| `conn_timeout(params=None)` | Float seconds for the SSH connection timeout. |
| `_positive_timeout(value, source)` | Float, or `ValueError` when not a positive number. |

Constants: `DEFAULT_READ_TIMEOUT = 30.0`, `READ_TIMEOUT_ENV = "JETSTREAM_READ_TIMEOUT"`,
`DEFAULT_CONN_TIMEOUT = 30.0`, `CONN_TIMEOUT_ENV = "JETSTREAM_CONN_TIMEOUT"`.

## The device dict

```python
{
    "device_type": "tplink_jetstream",
    "host": params["host"],
    "port": params["port"],
    "username": params["username"],
    "password": params["password"],
    "secret": params["enable_password"],
    "conn_timeout": conn_timeout(params),
    "read_timeout_override": read_timeout_override(params),
}
```

`read_timeout_override` is applied by Netmiko to every `send_command` on the
connection, so it overrides both Netmiko's default and a per-call `read_timeout`.

## Precedence

1. The module's `read_timeout` option, when set.
2. The `JETSTREAM_READ_TIMEOUT` environment variable.
3. 30 seconds.

A value that is not a positive number raises `ValueError`, which the module
surfaces as a failed task.

## `conn_timeout`

Resolved in the same order (option, `JETSTREAM_CONN_TIMEOUT`, 30 seconds), but
**no module currently declares a `conn_timeout` option**, so only the environment
variable and the default are reachable. The 30-second default is deliberate:
Netmiko's own 10-second default fails with `No existing session` over
high-latency links.

## Used by

- [jetstream_acls](../../usage/jetstream_acls.md)
- [jetstream_command](../../usage/jetstream_command.md)
- [jetstream_interfaces](../../usage/jetstream_interfaces.md)
- [jetstream_save](../../usage/jetstream_save.md)
- [jetstream_static_routes](../../usage/jetstream_static_routes.md)
- [jetstream_system](../../usage/jetstream_system.md)
- [jetstream_user](../../usage/jetstream_user.md)
- [jetstream_vlans](../../usage/jetstream_vlans.md)

Back: [docs index](../../README.md)
