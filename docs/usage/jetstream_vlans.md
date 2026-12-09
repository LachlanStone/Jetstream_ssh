# Using `jetstream_vlans`

`lachlanstone.jetstream.jetstream_vlans` creates VLANs on a TP-Link JetStream
(Omada) switch, with an optional VLAN name and an optional VLAN interface (SVI)
address. It reads `show running-config` first and only sends the commands for
settings that differ, so a VLAN that already matches is reported as
`changed: false`.

The module creates and updates VLANs; it does not delete them.

## Quick start

```yaml
- name: Configure a servers VLAN with a static SVI address
  lachlanstone.jetstream.jetstream_vlans:
    host: 192.0.2.10
    username: admin
    password: "{{ vault_switch_password }}"
    enable_password: "{{ vault_switch_enable_password }}"
    vlans:
      - vlan_id: 10
        name: Servers
        ip_address: 192.168.10.1
        subnet_mask: 255.255.255.0
      - vlan_id: 20
        name: Clients
```

An SVI that takes its address over DHCP:

```yaml
- name: Management VLAN with DHCP
  lachlanstone.jetstream.jetstream_vlans:
    host: 192.0.2.10
    username: admin
    password: "{{ vault_switch_password }}"
    enable_password: "{{ vault_switch_enable_password }}"
    vlans:
      - vlan_id: 99
        name: Mgmt
        ip_dhcp: true
```

## Connection options

Every module in the collection takes the same connection options.

| Option | Default | Notes |
|---|---|---|
| `host` | required | Switch hostname or IP. |
| `port` | `22` | SSH port. |
| `username` | required | SSH user. |
| `password` | `""` | SSH password. |
| `enable_password` | `""` | Privileged-mode password. |
| `read_timeout` | `30` | Seconds to wait for the prompt. Falls back to `JETSTREAM_READ_TIMEOUT`. |

See the [README](../../README.md#read-timeout) for the three ways to raise the
read timeout.

## Module options

| Option | Type | Default | Effect |
|---|---|---|---|
| `vlans` | list of dict | required | VLANs to configure. May be empty, in which case nothing is sent. |

### VLAN suboptions

| Suboption | Type | Default | Effect |
|---|---|---|---|
| `vlan_id` | int | required | VLAN ID, 1-4094. Validated before connecting. |
| `name` | str | `null` | VLAN name. Omitted means "leave the current name alone". |
| `ip_address` | str | `null` | Static address for the VLAN interface. Mutually exclusive with `ip_dhcp`. |
| `subnet_mask` | str | `null` | Dotted-decimal mask for `ip_address`. Required with `ip_address` (they are `required_together`). |
| `ip_dhcp` | bool | `false` | Allocate the SVI address over DHCP. Mutually exclusive with `ip_address`. |

VLAN 1 already exists on the switch; addressing it still works, but the module
will not create or delete VLANs.

## What happens on each run

1. Validate every entry (range, mutually exclusive address modes, mask present).
   Invalid input fails before any SSH connection is opened.
2. Connect over SSH, enter privileged mode, and enter config mode unless
   `--check` was used.
3. Read and parse VLAN and SVI state from `show running-config`.
4. For each desired VLAN, compare it with the parsed state:
   - VLAN missing: send the full entry.
   - `name` differs: send `name <new>`.
   - `ip_address`/`subnet_mask` differ: send `ip address <ip> <mask>`.
   - `ip_dhcp` is true and the SVI is not on DHCP: send `ip address-alloc dhcp`.
   - The name matches and no address setting changed: send nothing for that VLAN.
5. Each VLAN is recorded as its own step, `configure_vlan:<id>`.

Commands go out inside config mode, one VLAN context at a time. `exit` is sent
with timing-based sending because JetStream does not reprint the prompt after
it, and the module verifies it actually reached the expected CLI context after
entering `vlan <id>` or `interface vlan <id>`. Output matching `error`,
`invalid input` or `incomplete command` fails the task.

A name printed on a range such as `vlan 10-11` is read as the name of every
VLAN in that range, which matches how the switch applies it.

## Idempotency

Only differences are sent, so a second run over unchanged VLANs reports
`changed: false` and sends nothing. Three consequences worth knowing:

- **Values are only ever set, never cleared.** Omitting `name`, `ip_address` or
  `ip_dhcp` leaves the current value in place.
- **`ip_dhcp: false` does not disable DHCP.** It means "do not manage the address
  mode"; only `ip_dhcp: true` sends a command.
- **A changed address is replaced, not removed first.** The module sends the new
  `ip address` line and lets the switch overwrite the old one.

## Check mode

`--check` connects and reads the running config, but does not enter config mode
and sends no commands. Each VLAN step is recorded with the commands that would
have been sent and `changed: true`; `cmd` and `commands_sent` stay empty.
Check mode does report a failure if `show running-config` cannot be read.

## Return values

| Key | When | Contents |
|---|---|---|
| `msg` | always | Message from the last step, e.g. `VLAN 10 configured.` |
| `switch` | always | The `host` value. |
| `changed` | always | Whether any VLAN changed, or would change in check mode. |
| `check_mode` | always | Whether the run was in check mode. |
| `cmd` | always | Last command sent. Empty in check mode. |
| `current_state` | always | Name of the last step, `configure_vlan:<id>`. |
| `steps` | always | One step per VLAN with `step`, `name`, `changed`, `msg` and `settings`. At `-vvv` and up also `commands` and `stdout`. |
| `commands_sent` | `-vvvv` | Every command sent in the run. |

### Using the results

```yaml
- name: Configure VLANs
  lachlanstone.jetstream.jetstream_vlans:
    # ...
  register: result

- name: Show which VLANs changed
  ansible.builtin.debug:
    msg: "{{ result.steps | selectattr('changed') | map(attribute='name') | list }}"
```

## Errors

Failures set `msg` to the exception text and include `check_mode` in the
result. Typical causes:

| Message | Cause |
|---|---|
| `vlan_id <id> is invalid (must be int in range 1-4094).` | Out-of-range or non-integer VLAN ID. |
| `VLAN <id>: ip_address and ip_dhcp are mutually exclusive.` | Both address modes set on one VLAN. |
| `VLAN <id>: subnet_mask is required when ip_address is set.` | `ip_address` without `subnet_mask`. |
| `Could not read VLAN state from 'show running-config'; refusing to apply changes.` | The read failed or returned nothing parseable. Check credentials and `read_timeout`. |
| `VLAN <id>: command '<cmd>' failed: <output>` | The switch rejected a command (permissions, firmware, unsupported SVI). |

## Limitations

- **No deletion.** There is no `state: absent`; VLANs must be removed on the
  switch.
- **No comparison of unmanaged fields.** A VLAN whose name is not given in the
  task is not checked for a name mismatch.
- **No verification.** The module records CLI output but does not assert the
  resulting configuration beyond error-pattern matching.
- **SVI features are limited to the address.** Other SVI settings (DHCP relay,
  IP helper, ACL binding) are out of scope.
- **Parsing targets observed switch output.** Only the forms documented in the
  [vlans module_utils](../development/module_utils/vlans.md) page are parsed;
  unusual firmware output can make the state read fail, which fails the task
  rather than guessing.

## Implementation

- [send_command](../development/module_utils/send_command.md) — sends each CLI command
- [collector](../development/module_utils/collector.md) — accumulates step results and builds the return value
- [device](../development/module_utils/device.md) — Netmiko connection and timeout handling
- [config_mode](../development/module_utils/config_mode.md) — mode guards for `vlan` and `interface vlan` contexts
- [cli_errors](../development/module_utils/cli_errors.md) — detects commands the switch rejected
- [vlans](../development/module_utils/vlans.md) — command builder and running-config parser

Back: [docs index](../README.md)
