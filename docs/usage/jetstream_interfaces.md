# Using `jetstream_interfaces`

`lachlanstone.jetstream.jetstream_interfaces` configures physical ports on TP-Link JetStream (Omada) switches: admin state, speed, description, PVID, VLAN membership and acceptable frame type.

Every interface entry is optional except `name`. Settings you leave out are not managed. The module reads the switch first and only sends commands for settings that differ, so a converged run reports `changed=false`.

## Quick start

```yaml
- name: Configure two access ports (idempotent)
  lachlanstone.jetstream.jetstream_interfaces:
    host: 192.0.2.10
    username: admin
    password: "{{ vault_switch_password }}"
    enable_password: "{{ vault_switch_enable_password }}"
    interfaces:
      - name: "1/0/9"
        description: Printer
        pvid: 10
        vlans_untagged: [10]
      - name: "1/0/10"
        enabled: false
```

Run it twice: the second run changes nothing.

## Connection options

| Option | Default | Notes |
|---|---|---|
| `host` | required | Switch hostname or IP. |
| `port` | `22` | SSH port. |
| `username` | required | SSH user. |
| `password` | `""` | SSH password. |
| `enable_password` | `""` | Privileged-mode password. |
| `read_timeout` | `30` | Seconds to wait for the prompt. Falls back to `JETSTREAM_READ_TIMEOUT`. |

## Interface options

Omit a setting to leave it untouched. `None` (omitted) and `[]` (empty VLAN list) both mean "not managed".

| Option | Type | What it does |
|---|---|---|
| `name` | str | Port identifier, e.g. `1/0/1`. A fully qualified token such as `gigabitEthernet 1/0/1` is accepted too, and `port_type` is then ignored. |
| `port_type` | str | Interface prefix: `gigabitEthernet` (default), `two-gigabitEthernet`, `ten-gigabitEthernet`, `fastEthernet`. The running config wins when it reports a type, so this only matters for ports the switch does not list. |
| `speed` | str | `10`, `100`, `1000`, `2500`, `10000` or `auto`. Sends `speed <value>`. |
| `enabled` | bool | `true` sends `no shutdown`, `false` sends `shutdown`. |
| `description` | str | Sends `description <text>`. An empty string (`""`) clears the description. |
| `pvid` | int | Sends `switchport pvid <N>`. A missing PVID on the switch counts as VLAN 1. |
| `vlans_untagged` | list[int] | Adds `switchport general allowed vlan <ids> untagged`. |
| `vlans_tagged` | list[int] | Adds `switchport general allowed vlan <ids> tagged`. |
| `vlans_disabled` | list[int] | Removes `no switchport general allowed vlan <ids>`, but only for IDs currently allowed on the port. |
| `acceptable_frame_type` | str | `all` or `tagged`, sends `switchport acceptable frame all` / `... tagged`. |

### VLAN membership rules

- **Tagged and untagged are additive.** The requested IDs must already be a subset of what the switch reports for that category. Extra IDs already on the port are kept and never removed by these lists.
- **Disabled is subtractive.** A command is sent only for an ID that is currently tagged or untagged on the port, so repeating the same `vlans_disabled` list is a no-op.
- **VLAN 1 is implicit.** The switch omits the default untagged VLAN 1 line, so the module treats every port as untagged in VLAN 1 unless the config says otherwise.
- **Each VLAN ID may appear only once per interface** — in one list, and in only one of `vlans_untagged`, `vlans_tagged` and `vlans_disabled`. Otherwise the task fails before connecting (see Errors).

### `port_type` vs `speed`

`port_type` is the physical port family, not the negotiated speed. A 10G SFP+ port is `ten-gigabitEthernet` even when forced to run at 1G:

```yaml
interfaces:
  - name: "1/0/25"
    port_type: ten-gigabitEthernet
    speed: "1000"
```

Leave `port_type` out for ordinary gigabit ports.

## What happens on each run

1. **Validate.** Duplicate VLAN IDs across the interface entries are rejected before any connection is opened.
2. **Connect.** Log in over SSH and enter privileged mode.
3. **Read.** `show interface configuration` and `show running-config` run first. On a real run config mode is entered before the reads; check mode never enters it. These reads are the only commands sent in check mode.
4. **Check the port exists.** A requested port that is absent from `show interface configuration` fails the task.
5. **Diff and apply, one interface at a time.** Only differing settings are sent, in this order: `interface <port-type> X/Y/Z` → `shutdown`/`no shutdown` → `speed` → `switchport pvid` → `allowed vlan` → `acceptable frame` → `description` → `exit`. If an interface already matches, no command is sent and its step is recorded as unchanged.
6. **Report.** Results come back through `ResultCollector`.

Commands from earlier interfaces have already been sent when a later interface fails; nothing is rolled back.

## Check mode

`--check` connects, runs both reads, and sends no configuration command. `changed` is `true` only for interfaces that would be modified and `false` when everything already matches. The commands that would be sent appear in each step's `commands` at `-vvv` and up.

## Return values

| Key | When | Contents |
|---|---|---|
| `changed` | always | `true` if any interface changed, or would change in check mode. |
| `msg` | always | Message of the last interface step. |
| `switch` | always | Host the module connected to. |
| `current_state` | always | Name of the last step (`configure_interface:<name>`). |
| `check_mode` | always | Whether the run was a check-mode run. |
| `cmd` | always | Last command sent. Empty in check mode. |
| `steps` | always | One entry per interface with `step`, `name`, `changed`, `msg`, `settings`. |
| `commands` / `stdout` in each step | `-vvv` and up | Commands the step sent or would send, and the device output. |
| `commands_sent` | `-vvvv` and up | Every command actually sent, in order. Empty in check mode. |

The step message is `Interface <name>: already in desired state, no changes needed.` when nothing differed, `Interface <name>: would apply N command(s).` in check mode, and `Interface <name> configured.` otherwise. `settings` is the requested state for that interface, not what was read from the switch.

### Using the results

```yaml
- name: Configure ports
  lachlanstone.jetstream.jetstream_interfaces:
    # ...
  register: result

- name: Show what would change
  ansible.builtin.debug:
    var: result.steps
```

## Errors

| Message | Cause |
|---|---|
| `Interface <name>: VLAN <id> is listed twice in <list>.` | The same VLAN appears twice in one list. |
| `Interface <name>: VLAN <id> is listed in both <list> and <list>. A VLAN may belong to only one VLAN category per interface.` | A VLAN is in two of `vlans_untagged`, `vlans_tagged`, `vlans_disabled`. |
| `Interface <name>: not found in switch interface configuration.` | The port name does not match any port the switch reports. |
| `Interface <name>: command '<cmd>' failed: <output>` | The switch replied with an error, invalid input or an incomplete command. |

Connection failures and read timeouts also fail the task with the exception text.

## Limitations

- **No per-port reset.** There is no `state: absent`; `vlans_disabled` removes individual VLANs. A port cannot be reset to defaults with this module.
- **No read-back after applying.** The module trusts `show interface configuration` and `show running-config`. It does not re-read to confirm.
- **VLANs must already exist.** This module only puts ports into VLANs; create the VLANs with `jetstream_vlans`.
- **Duplex, flow control and other port features are not managed.**
- **Unrecognised switch speed tokens count as a difference**, so the speed command is sent again rather than assumed applied.
- **Values are mostly sent as given.** The switch decides whether a description or VLAN combination is valid.

## Implementation

- [send_command](../development/module_utils/send_command.md) — sends each CLI command
- [collector](../development/module_utils/collector.md) — accumulates step results and builds the return value
- [device](../development/module_utils/device.md) — Netmiko connection and timeout handling
- [config_mode](../development/module_utils/config_mode.md) — CLI mode guards while entering interface contexts
- [cli_errors](../development/module_utils/cli_errors.md) — detects commands the switch rejected
- [interfaces](../development/module_utils/interfaces.md) — interface models, parsers, command builder and the idempotency diff

Back: [docs index](../README.md)
