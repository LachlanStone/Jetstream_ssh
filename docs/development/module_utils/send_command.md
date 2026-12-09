# module_utils: `send_command`

`plugins/module_utils/send_command.py` sends one CLI command on an already-open
Netmiko session and returns the stripped output. Every module except
`jetstream_command` reads or writes the switch through it.

## API

| Function | Returns | Notes |
|---|---|---|
| `send_command(net_connect, cmd, expect_string=None, retries=0, read_timeout=30, mode_aware=False, retry_on_empty=False)` | `str` | Output with prompt and command echo stripped. |

Arguments:

| Argument | Meaning |
|---|---|
| `expect_string` | Regex of the prompt to wait for. Defaults to the current prompt from `config_mode.get_prompt`. Pass it when the command changes the prompt (e.g. entering `interface ...`). |
| `retries` | Extra attempts after a `ReadTimeout`. `0` means one attempt. |
| `read_timeout` | Seconds to wait for the expected prompt, per attempt. |
| `mode_aware` | Only active when `retries > 0`. Compares the prompt before and after a timeout. |
| `retry_on_empty` | Retry when the device returns empty or whitespace-only output. Read-only commands only. |

## Behaviour

- **Empty output is normal.** Netmiko already waits for the prompt, so an empty
  result means the command produced no CLI output — usual for config commands
  such as `vlan 10`. Do not resend on empty unless the command is read-only;
  a duplicate send into a new CLI context makes the switch answer
  `Error: Bad command`.
- **Retries are opt-in.** On `ReadTimeout` the command may or may not have been
  applied, so the default is to raise.
- **`mode_aware`** captures the prompt before sending. After a timeout:
  prompt unchanged means the command probably did not run, so it is retried;
  prompt changed and still ends in `#` means the command changed CLI context,
  so it is treated as applied and `""` is returned instead of resending.
  Use it for idempotent config commands; keep it off for commands that must
  never repeat, such as ACL or user creation.
- Between retries the session buffer is cleared and the code sleeps for one second.

## Used by

[send_command]: acls, interfaces, save, static_routes, system, user, vlans modules.

- [jetstream_acls](../../usage/jetstream_acls.md)
- [jetstream_interfaces](../../usage/jetstream_interfaces.md)
- [jetstream_save](../../usage/jetstream_save.md)
- [jetstream_static_routes](../../usage/jetstream_static_routes.md)
- [jetstream_system](../../usage/jetstream_system.md)
- [jetstream_user](../../usage/jetstream_user.md)
- [jetstream_vlans](../../usage/jetstream_vlans.md)

Back: [docs index](../../README.md) · [config_mode](config_mode.md)
