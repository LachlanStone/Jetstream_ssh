# module_utils: `config_mode`

`plugins/module_utils/config_mode.py` recognises the JetStream CLI mode from the
device prompt and guards the transitions between modes. It imports no Netmiko or
Ansible code, so it is unit-testable without a switch.

## Prompt constants

| Constant | Regex | Matches |
|---|---|---|
| `CONFIG_PROMPT` | `\(config[^)]*\)#` | Any config sub-mode: `(config)#`, `(config-if)#`, `(config-vlan)#` |
| `VLAN_CONFIG_PROMPT` | `\(config-vlan\)#` | VLAN database mode |
| `INTERFACE_CONFIG_PROMPT` | `\(config-if[^)]*\)#` | Interface and interface-range mode |

## Mode names

`parse_config_mode(prompt)` returns one of `interface-range`, `interface`,
`vlan`, `global`, `privileged`, `user` or `unknown`. Order matters: the interface
patterns are tested before the generic `(config)#` pattern, so an interface
prompt is never reported as global mode.

## API

| Function | Returns / raises |
|---|---|
| `get_prompt(net_connect)` | Current prompt, stripped. |
| `parse_config_mode(prompt)` | Mode name for a prompt string. |
| `get_config_mode(net_connect)` | Mode name for the live prompt. |
| `is_in_config_interface(net_connect)` | `True` for `interface` or `interface-range`. |
| `ensure_global_config(net_connect, max_exits=4)` | Sends `exit` until the prompt is global config; `RuntimeError` if it cannot get there. |
| `require_config_mode(net_connect, expected, context="", attempts=5, delay=0.2)` | Polls the prompt until it matches `expected`; `RuntimeError` with the mode and prompt otherwise. |

`ensure_global_config` also resynchronises the session after a bare `exit` sent
with `send_command_timing`, which JetStream does not acknowledge with a prompt.
`require_config_mode` exists because the switch can take a moment to finish a
context-entering command, so a single prompt read may still show the old mode.

## Used by

- [jetstream_interfaces](../../usage/jetstream_interfaces.md)
- [jetstream_static_routes](../../usage/jetstream_static_routes.md)
- [jetstream_system](../../usage/jetstream_system.md)
- [jetstream_user](../../usage/jetstream_user.md)
- [jetstream_vlans](../../usage/jetstream_vlans.md)

`jetstream_acls`, `jetstream_command` and `jetstream_save` do not import this
module.

Back: [docs index](../../README.md) · [send_command](send_command.md)
