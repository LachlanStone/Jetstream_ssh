# module_utils: `vlans`

Two files back the [jetstream_vlans](../../usage/jetstream_vlans.md) module:

- `vlan_builder.py` — pure command builder and idempotency delta
- `vlan_parsers.py` — parser for VLAN and SVI state in `show running-config`

Neither imports Netmiko, so both are unit-testable without a switch.

## Builder (`vlan_builder`)

### `build_vlan_commands(vlan)`

Returns the ordered command list for one VLAN entry, without `configure` or
`end`:

```text
vlan <id>
name <name>                    # only when name is not None
exit
interface vlan <id>            # only when ip_address or ip_dhcp is set
ip address <ip> <mask>         # when ip_address is set
ip address-alloc dhcp          # when ip_dhcp is true
exit
```

`exit` closes the VLAN database context before the SVI context is entered, so
the caller never has to. Validation, all raising `ValueError`:

- `vlan_id` must be an `int` in 1-4094.
- `ip_address` and `ip_dhcp` are mutually exclusive.
- `ip_address` requires `subnet_mask`.

Because the builder validates, the module calls it for every requested VLAN
before connecting, so bad input fails before any SSH session is opened.

### `build_vlan_delta(vlan, current)`

Returns the subset of `vlan` that differs from the parsed `current` state, or
`None` when nothing needs to change. `current=None` (VLAN does not exist yet)
returns the whole entry. The full desired entry is validated even when the
answer turns out to be a no-op.

| Setting | Compared |
|---|---|
| `name` | Only when the desired name is not `None`, against the parsed name. |
| `ip_address` + `subnet_mask` | Compared as a pair. |
| `ip_dhcp` | Only when true and the current state is not DHCP. |

There is no way to express removal: an omitted `name`, `ip_address` or
`ip_dhcp` never clears an existing value.

## Parser (`vlan_parsers`)

| Function | Reads | Returns |
|---|---|---|
| `get_current_vlans(net_connect)` | `show running-config` | `{vlan_id: {vlan_id, name, ip_address, subnet_mask, ip_dhcp}}` |
| `parse_running_config_vlans(output)` | text | Same shape. |

`get_current_vlans` sends with `retries=3`, `read_timeout=60` and
`retry_on_empty=True`, then raises `RuntimeError` if nothing parsed: VLAN 1
always exists, so an empty parse means the read failed, and applying changes
from an unknown state is not safe.

Recognised forms (only those observed on an SG3428X-M2):

```text
vlan 1
vlan 10-11          # ranges and comma lists are expanded
 name "System-VLAN" # indented, applies to every VLAN in the last range
interface vlan 10
 ip address 10.10.10.50 255.255.255.0
 ip address-alloc dhcp
```

Blank lines, `!` and `#` are skipped. Any other top-level line resets the
current VLAN range and SVI context, so a name or address outside its block is
never misattributed.

## Used by

- [jetstream_vlans](../../usage/jetstream_vlans.md)

Back: [docs index](../../README.md)
