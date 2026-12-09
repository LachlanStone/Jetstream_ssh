# module_utils: `interfaces`

Three files back the [jetstream_interfaces](../../usage/jetstream_interfaces.md) module:

- `interface_classes.py` — models and the desired-vs-current diff
- `interface_parsers.py` — parsers for `show interface configuration` and `show running-config`
- `interface_builder.py` — pure command builder

## Models (`interface_classes`)

| Class | Represents | Key attributes |
|---|---|---|
| `InterfaceConfig` | One line of `show interface configuration` | `port`, `state`, `speed`, `duplex`, `flow_ctrl`, `description`, `enabled` |
| `RunningConfigInterface` | One physical interface block of `show running-config` | `name`, `port_type`, `description`, `pvid`, `vlans_untagged`, `vlans_tagged`, `vlans_disabled`, `acceptable_frame_type`, `flowcontrol` |

`InterfaceConfig.from_parsed_line(fields)` needs at least five tokens
(`Tw1/0/1 Enable Auto Auto Disable`); anything after the fifth is the
description. `enabled` is derived from `state == "Enable"`.
`RunningConfigInterface.flowcontrol` is always `None`: the running config
carries no flow-control state. Both classes have `from_dict` and `to_dict`.

### `diff_interface(desired, config=None, running=None)`

Returns the delta to send, or `None` when nothing differs. Only settings with an
explicit desired value are managed: `None` for scalar fields and an empty list
for VLAN fields mean "leave as-is".

| Field | Rule |
|---|---|
| `port_type` | Taken from `running` (hardware truth) before the playbook value, so an omitted or defaulted type never sends the wrong `interface ...` command. |
| `enabled` | Compared against `config.enabled`. |
| `speed` | Canonicalised on both sides through `_SPEED_CANONICAL` (`1000`/`1G`, `auto`/`Auto`, `2.5G`/`2500`). An unrecognised switch token returns `None` and counts as a difference. |
| `description` | `None` means leave unchanged, `""` clears it (`no description`), any other value sets it. Current value prefers `running`, falls back to `config`. |
| `pvid` | A missing PVID means VLAN 1, because the switch never prints `switchport pvid 1`. |
| `vlans_untagged`, `vlans_tagged` | Additive: the desired set must already be a subset of the current set. With no interface block, untagged defaults to `[1]`. |
| `vlans_disabled` | Subtractive: only VLANs currently allowed (tagged or untagged) are sent. |
| `acceptable_frame_type` | `all` is the switch default but still compared. |

The delta always carries `name` and `description` so
`interface_builder.build_commands` can distinguish "leave" from "clear".

## Parsers (`interface_parsers`)

| Function | Reads | Returns |
|---|---|---|
| `get_interface_configuration(net_connect)` | `show interface configuration` | `list[InterfaceConfig]` |
| `get_running_config(net_connect)` | `show running-config` | `list[RunningConfigInterface]`, one per physical interface block |
| `parse_interface_configuration(output)` | text | `list[InterfaceConfig]` |
| `parse_running_config(output)` | text | `list[RunningConfigInterface]` |

Both readers use `send_command`; `get_running_config` retries three times with a
60-second read timeout and `retry_on_empty=True` because an empty read there
would produce a wrong plan. Recognised running-config subcommands:
`switchport pvid`, `switchport general allowed vlan ... untagged|tagged`,
`no switchport general allowed vlan ...`, `switchport acceptable frame`,
`description`/`no description`. Indented lines belong to the current interface
block; `end` terminates it. Ports with only the implicit untagged VLAN 1 get
that recorded explicitly. `spanning-tree` and other unrecognised subcommands are
ignored.

## Builder (`interface_builder`)

`build_commands(iface)` returns the ordered command list for one interface,
without `configure` or `end`, and always ends with `exit`. It emits
`interface <type> <port>` first, then `shutdown`/`no shutdown`, `speed`/`no speed`,
`switchport pvid`/`no switchport pvid`, allowed-VLAN lines, acceptable frame
type and the description (quoted only when it contains a space).
`_port_name(port_id, port_type)` maps `gi`/`gigabitethernet`,
`tw`/`two-gigabitethernet`, `te`/`ten-gigabitethernet` and
`fa`/`fastethernet` to the CLI keyword, defaults to `gigabitEthernet`, passes
an already-qualified token through unchanged, and raises `ValueError` for an
unknown type.

## Used by

- [jetstream_interfaces](../../usage/jetstream_interfaces.md)

Back: [docs index](../../README.md)
