# Using `jetstream_static_routes`

`lachlanstone.jetstream.jetstream_static_routes` manages static IPv4 routes on a
TP-Link JetStream (Omada) switch over SSH. It reads `show running-config` first
and only sends the commands for routes that are missing, differ, or were asked
to be removed, so a run over unchanged routes reports `changed: false`.

## Quick start

```yaml
- name: Configure a default route and an internal route
  lachlanstone.jetstream.jetstream_static_routes:
    host: 192.0.2.10
    username: admin
    password: "{{ vault_switch_password }}"
    enable_password: "{{ vault_switch_enable_password }}"
    routes:
      - destination: 0.0.0.0
        mask: 0.0.0.0
        gateway: 10.10.10.1
      - destination: 192.168.20.0
        mask: 255.255.255.0
        gateway: 10.10.10.2
        distance: 155
```

Remove a route again:

```yaml
- name: Remove the internal route
  lachlanstone.jetstream.jetstream_static_routes:
    host: 192.0.2.10
    username: admin
    password: "{{ vault_switch_password }}"
    enable_password: "{{ vault_switch_enable_password }}"
    routes:
      - destination: 192.168.20.0
        mask: 255.255.255.0
        gateway: 10.10.10.2
        state: absent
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
| `routes` | list of dict | required | Static routes to manage. May be empty, in which case nothing is sent and no SSH connection is opened. |

### Route suboptions

| Suboption | Type | Default | Effect |
|---|---|---|---|
| `destination` | str | required | Destination IPv4 address, e.g. `0.0.0.0` or `192.168.20.0`. |
| `mask` | str | required | Destination mask, e.g. `0.0.0.0` or `255.255.255.0`. |
| `gateway` | str | required | Next-hop IPv4 address. |
| `distance` | int | `null` | Administrative distance, 1-255. Validated before connecting. `null` means "do not manage the distance". |
| `state` | str | `present` | `present` adds the route, `absent` removes it. |

A route is identified by `destination`, `mask` and `gateway`. Two entries that
share all three are the same route and must not be given different distances in
one task.

## What happens on each run

1. Validate each route's distance (1-255) and reject duplicate route keys
   before any SSH connection is opened. Address strings are checked by the
   switch when the command is sent, so a bad address fails the task there.
2. Connect over SSH, enter privileged mode, and enter config mode unless
   `--check` was used.
3. Read and parse `ip route` lines from `show running-config`.
4. For each desired route, compare it with the parsed state:
   - `state: present`, route missing: send `ip route <dest> <mask> <gateway> [<distance>]`.
   - `state: present`, route present and the distance matches (or the desired
     distance is `null`): send nothing.
   - `state: present`, route present with another distance: send
     `no ip route <dest> <mask> <gateway>`, with the parsed `<current distance>`
     appended when the switch recorded one, and then the new `ip route` line. A
     second `ip route` line alone would add a route instead of updating the
     existing one.
   - `state: absent`, route present: send `no ip route <dest> <mask> <gateway>`,
     with the parsed distance appended when the switch recorded one.
   - `state: absent`, route missing: send nothing.
5. Each route is recorded as its own step, `configure_static_route:<dest>/<mask>-><gateway>`.

Output matching `error`, `invalid input`, `incomplete command` or
`operation failed` fails the task.

## Idempotency

Only differences are sent, so a second run over unchanged routes reports
`changed: false` and sends nothing. Consequences worth knowing:

- **An omitted `distance` never changes an existing one.** Omit it and the
  switch keeps whatever distance it already has.
- **`distance: 1` is the switch default.** The switch prints no number for it,
  so a route at distance 1 reads back as "no distance" and is left alone.
- **A changed distance replaces the route.** The old entry is removed first, so
  the switch briefly has no route for that destination between the two commands.

## Check mode

`--check` connects and reads the running config, but does not enter config mode
and sends no commands. Each route step records the commands that would have been
sent and `changed: true`; `cmd` and `commands_sent` stay empty. Check mode does
report a failure if `show running-config` cannot be read.

## Return values

| Key | When | Contents |
|---|---|---|
| `msg` | always | Message from the last step, e.g. `Static route 0.0.0.0/0.0.0.0->10.10.10.1 configured.` |
| `switch` | always | The `host` value. |
| `changed` | always | Whether any route changed, or would change in check mode. |
| `check_mode` | always | Whether the run was in check mode. |
| `cmd` | always | Last command sent. Empty in check mode. |
| `current_state` | always | Name of the last step, `configure_static_route:<route>`. |
| `steps` | always | One step per route with `step`, `name`, `changed`, `msg` and `settings`. At `-vvv` and up also `commands` and `stdout`. |
| `commands_sent` | `-vvvv` | Every command sent in the run. |

## Errors

Failures keep the steps already recorded, including the commands sent before a
rejection, so the result shows which routes were applied. Typical causes:

| Message | Cause |
|---|---|
| `Static route distance must be between 1 and 255, got <n>.` | `distance` out of range. Raised before connecting. |
| `command '<cmd>' failed: <output>` | The switch rejected a command (unsupported syntax, no route to that gateway, permissions). |

## Limitations

- **IPv4 only.** No IPv6 routes.
- **One route per destination per gateway.** The module never builds ECMP
  groups; a route is always matched on `destination`, `mask` and `gateway`.
- **No verification.** The module records CLI output but does not re-read the
  table after applying, beyond error-pattern matching.
- **Parsing targets observed switch output.** Only the forms documented in the
  [static_routes module_utils](../development/module_utils/static_routes.md)
  page are parsed; unusual firmware output makes the state read miss routes,
  which makes the module re-send them rather than guess.

## Implementation

- [send_command](../development/module_utils/send_command.md) — sends each CLI command
- [collector](../development/module_utils/collector.md) — accumulates step results and builds the return value
- [device](../development/module_utils/device.md) — Netmiko connection and timeout handling
- [config_mode](../development/module_utils/config_mode.md) — config-mode guards
- [cli_errors](../development/module_utils/cli_errors.md) — detects commands the switch rejected
- [static_routes](../development/module_utils/static_routes.md) — command builder and running-config parser

Back: [docs index](../README.md)
