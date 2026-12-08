# Adding Components to `jetstream_interfaces`

This document is written for a future AI agent or developer picking up this module cold.
Read it fully before touching any file.

`jetstream_interfaces` is the only active interface module. The former legacy
module, the dev copy and their dedicated tests are archived under
`archive/legacy_modules/`; they are excluded from the Galaxy build and are not
run by the unit suite. The former `_v2` module was renamed to
`jetstream_interfaces` and the old name was removed — there is no alias.

---

## Current behaviour

The module reads `show interface configuration` (admin state, speed, duplex,
description) and `show running-config` (port type, PVID, VLAN membership,
acceptable frame type, description). `diff_interface()` only emits fields with
an explicit desired value: `None` for scalars and `[]` for VLAN lists mean
"leave untouched".

- **Port type** comes from the running config when present, not from the
  playbook default, so 2.5G/10G ports are not addressed as `gigabitEthernet`.
- **PVID** defaults to VLAN 1 when the running-config block has no
  `switchport pvid` line *or* when the block is absent entirely. Desired
  `pvid: 1` therefore does not resend `switchport pvid 1` on every run.
- **`vlans_tagged` / `vlans_untagged`** are additive: the desired IDs must be a
  subset of the IDs the switch reports in that category. Extra IDs on the port
  are kept. An empty list is left alone.
- **`vlans_disabled`** is subtractive: a command is emitted only for desired
  IDs that are currently allowed (tagged or untagged). With no interface block,
  the only implicitly allowed ID is VLAN 1. This makes disabling idempotent.
- **Implicit VLAN 1**: `parse_running_config()` records VLAN 1 as untagged for
  every physical interface unless a line marks it tagged or disabled, because
  the switch omits the untagged line for the default state.
- **VLAN uniqueness** is validated per interface: `_validate_vlan_membership()`
  in `jetstream_interfaces.py` rejects an ID repeated in one list or present
  in two of the three VLAN lists. It runs at the top of `run_module()`, before
  `build_device()` and `ConnectHandler()`, and raises `ValueError` which
  `main()` turns into `fail_json`. Example: `vlans_untagged: [110]` plus
  `vlans_tagged: [110]` fails with "VLAN 110 is listed in both vlans_untagged
  and vlans_tagged". The builder itself does not de-duplicate or choose between
  contradictory categories.

---

## Module flow — `run_module()`

`main()` only builds the `AnsibleModule`, calls `run_module()`, and turns any
exception into `fail_json(check_mode=module.check_mode)`. Everything else lives
in `run_module()`:

1. **Validate first.** `_validate_vlan_membership()` runs for every entry
   before `build_device()` and `ConnectHandler()`, so a bad playbook fails
   without touching the switch.
2. **Build the device dict** with `build_device(module)` and open
   `with ConnectHandler(**device)`. Call `net_connect.enable()`.
3. **Enter config mode only on a real run** (`if not module.check_mode:`, then
   `net_connect.config_mode()`). Check mode never enters or leaves a config
   context.
4. **Read the current state**: `get_interface_configuration()` and
   `get_running_config()`. In check mode these reads are the only commands
   sent.
5. **Reject unknown ports** by comparing `_port_id(iface["name"])` against the
   ports from `show interface configuration`. This runs for all entries before
   any command is sent.
6. **Apply per interface** with `configure_interface()`, which calls
   `diff_interface()` then `build_commands()` and sends each command. Last is
   `collector.return_info()` → `module.exit_json(**result)`.

A failure in a later interface leaves earlier commands already applied; there
is no rollback.

---

## Repository layout (relevant paths)

```
plugins/
  modules/
    jetstream_interfaces.py            # Ansible module entry point (idempotent)
  module_utils/
    interfaces/
      __init__.py                        # empty, marks package
      interface_builder.py              # pure command builder — no Ansible, no Netmiko
      interface_classes.py              # InterfaceConfig / RunningConfigInterface models + diff
      interface_parsers.py             # parse show interface configuration / running-config
    send_command.py                      # sends one CLI command over Netmiko
    config_mode.py                       # prompt-based CLI mode detection/guards
    collector.py                         # ResultCollector: accumulates per-step results
```

Every new interface parameter touches exactly **three files**:
1. `interface_builder.py` — what CLI commands to emit
2. `interface_classes.py` — the model field plus `diff_interface` comparison
3. `jetstream_interfaces.py` — what YAML the user is allowed to write

Nothing else. `configure_interface()` in the module calls `diff_interface()` and
`build_commands()` and iterates the result — you do not touch that function for a new field.
Cross-field validation is the exception: put checks that reject conflicting
values (such as `_validate_vlan_membership()`) in the module, before the device
connection.

---

## The three-file contract

### `interface_builder.py` — `build_commands(iface)`

`iface` is a plain dict (one element from `module.params["interfaces"]`).
The function returns a flat `list[str]` of CLI commands in the order the switch
expects them, bracketed by `interface <port-type> X/Y/Z` at the top and
`exit` at the bottom.

**Rules for adding a command here:**

- Read the value with `.get("your_field")`.
- Skip the command entirely when the value is falsy / equals the switch default.
  This keeps the module idempotent-friendly (no unnecessary config churn).
- Append the command string to `cmds` in the correct CLI order.
  CLI order for this switch: `enabled` (`shutdown` / `no shutdown`) → `speed` → `pvid` → `allowed vlan` → feature flags → `description` → `exit`.
- Raise `ValueError` only for invalid values that cannot be caught by `choices`
  in the argument spec (e.g. a bad combination of fields).
- No Ansible imports. No Netmiko imports. The function must be importable and
  testable with plain Python.

### `jetstream_interfaces.py` — `main()` → `argument_spec`

The `interfaces` list element lives under `argument_spec["interfaces"]["options"]`.
Add your new field there as a sibling of the existing keys.

**Field schema reference:**

| Scenario | Schema snippet |
|---|---|
| Free string, optional | `{"type": "str", "required": False, "default": None}` |
| String with fixed options | `{"type": "str", "required": False, "default": "all", "choices": ["all", "tagged"]}` |
| Integer, optional | `{"type": "int", "required": False, "default": None}` |
| List of integers | `{"type": "list", "elements": "int", "required": False, "default": []}` |
| Boolean | `{"type": "bool", "required": False, "default": False}` |

`required: True` is reserved for `name` only. Every new field must have
a sensible default so existing playbooks keep working without changes.

---

## Step-by-step: adding a new field

The example below adds a fictional `storm_control` field that maps to:
```
switchport general storm-control broadcast 10
```

### Step 1 — add to `build_commands` in `interface_builder.py`

Locate the block where the existing feature flags live (after the VLAN lines,
before `description`). Add:

```python
storm_control = iface.get("storm_control")
if storm_control is not None:
    cmds.append(f"switchport general storm-control broadcast {storm_control}")
```

### Step 2 — add model field and diff logic in `interface_classes.py`

In `RunningConfigInterface`, add the field:

```python
storm_control: Optional[int] = None
```

In `_apply_subcommand`, add a line to parse it from `show running-config`:

```python
if line.startswith("switchport general storm-control broadcast "):
    iface.storm_control = int(line.split()[-1])
    return
```

In `diff_interface`, add the comparison:

```python
storm_control = desired.get("storm_control")
if storm_control is not None:
    current_storm = running.storm_control if running is not None else None
    if current_storm != storm_control:
        delta["storm_control"] = storm_control
        changed = True
```

### Step 3 — add to `argument_spec` in `jetstream_interfaces.py`

Inside `argument_spec["interfaces"]["options"]`, after `acceptable_frame_type`:

```python
"storm_control": {
    "type": "int",
    "required": False,
    "default": None,
},
```

Also add it to the `DOCUMENTATION` block's `suboptions` section.

### Step 4 — smoke-test locally

Run this without a real switch:

```python
import sys
sys.path.insert(0, "/path/to/ansible_collections/lachlanstone/jetstream")
from plugins.module_utils.interfaces.interface_builder import build_commands

cmds = build_commands({
    "name": "1/0/1",
    "port_type": "gigabitEthernet",
    "speed": None,
    "enabled": None,
    "pvid": None,
    "description": None,
    "vlans_untagged": [],
    "vlans_tagged": [],
    "acceptable_frame_type": "all",
    "storm_control": 10,       # ← your new field
})
print("\n".join(cmds))
```

Expected output includes `switchport general storm-control broadcast 10` before `exit`.
Also run the same with `storm_control=None` and confirm the line is absent.

### Step 5 — verify the module parses cleanly

```bash
python3 -c "import ast, pathlib; ast.parse(pathlib.Path('plugins/modules/jetstream_interfaces.py').read_text()); print('OK')"
```

---

## Current fields reference

| YAML field | Python key | Type | Default | CLI command emitted |
|---|---|---|---|---|
| `name` | `name` | str | — required | port ID portion of `interface <port-type> X/Y/Z` |
| `port_type` | `port_type` | str | `"gigabitEthernet"` (running config wins) | interface prefix: `gigabitEthernet` / `two-gigabitEthernet` / `ten-gigabitEthernet` / `fastEthernet` |
| `speed` | `speed` | str | `None` (omitted) | `speed <value>` — choices: `10`, `100`, `1000`, `2500`, `10000`, `auto` |
| `enabled` | `enabled` | bool | `None` (omitted) | `no shutdown` when `True`, `shutdown` when `False`, nothing when omitted |
| `pvid` | `pvid` | int | `None` (omitted) | `switchport pvid <N>`; missing running-config line or block means VLAN 1 |
| `vlans_untagged` | `vlans_untagged` | list[int] | `[]` | `switchport general allowed vlan <N,...> untagged` (additive subset check) |
| `vlans_tagged` | `vlans_tagged` | list[int] | `[]` | `switchport general allowed vlan <N,...> tagged` (additive subset check) |
| `vlans_disabled` | `vlans_disabled` | list[int] | `[]` | `no switchport general allowed vlan <N,...>` (only for IDs currently allowed) |
| `acceptable_frame_type` | `acceptable_frame_type` | str | `None` (omitted) | `tagged` → `switchport acceptable frame tagged`; `all` → `switchport acceptable frame all` |
| `description` | `description` | str | `None` | `description <text>` (quoted if contains spaces) |

A VLAN ID may appear only once in an interface, and in only one of
`vlans_untagged`, `vlans_tagged` and `vlans_disabled`. The module fails the task
before connecting when this rule is broken.

### `port_type` vs `speed` — important distinction

`port_type` selects **which physical port family** the CLI addresses — it must match the hardware, not the negotiated speed. A 10G SFP+ port is always `ten-gigabitEthernet` even when forced to run at 1G. `speed` then sets what speed that port negotiates on the wire.

```
# SFP+ port 25 running at 1G (from TP-Link official docs):
interface ten-gigabitEthernet 1/0/25
speed 1000
```

Omitting `port_type` defaults to `gigabitEthernet`, correct for the vast majority of ports. Set it explicitly only for 2.5G, 10G, or 100M ports.

> **Alias note:** `_PORT_TYPE_CLI` in the builder also accepts short aliases
> (`gi`, `tw`, `te`, `fa`). These are intentionally **not** listed in the
> `argument_spec` choices — Ansible validates the YAML value and the builder
> resolves it. Do not add aliases to `choices`; add them only to `_PORT_TYPE_CLI`
> if the switch CLI gains new shorthand.

---

## Invariants — never break these

- `build_commands` has no side effects. Same input → same output, always.
- A field set to its default value must not emit a CLI command.
  The switch is already in that state; pushing it again wastes a round-trip and
  makes diffs noisy.
- `exit` is always the last command in the returned list. The switch context
  must be back at global config before the next interface block starts.
- `description` is always the last substantive command, before `exit`.
  Some JetStream firmware versions reject `description` mid-block.
- `configure_interface()` must call `ensure_global_config()` before each block
  and `require_config_mode(net_connect, "interface", ...)` after the
  `interface ...` command. If the switch did not enter interface mode, raise
  instead of sending the remaining commands at global config.
- No field in `argument_spec` may be `required: True` except `name`.
  Adding a required field breaks every existing playbook silently at runtime.
- A VLAN ID may belong to at most one VLAN category per interface, and may not
  be repeated in a list. `_validate_vlan_membership()` enforces this before any
  device access; do not move the check into `build_commands()`, which is a pure
  function and must not reject input.
- Tagged/untagged membership is additive, disabled membership is subtractive,
  and both comparisons are set-based, so re-sending an already-applied command
  is a bug. A bare interface block also means untagged VLAN 1.

---

## What `send_command` does

```
plugins/module_utils/send_command.py
```

Wraps `net_connect.send_command()` with:

- `delay_factor=2.0`, `read_timeout=30` — safe for slow switches
- **No retry on empty output.** Empty output is normal for silent config
  commands such as `interface gigabitEthernet 1/0/1`; resending repeats the
  command inside the new context and produces `Error: Bad command`.
- Opt-in timeout retries via `retries=` and `read_timeout=`.
- Optional `mode_aware=True`: after a `ReadTimeout`, the prompt is compared with
  the prompt captured before the command. Same prompt → retry; changed prompt →
  assume the command was applied and do not resend.

`configure_interface()` uses `retries=1, mode_aware=True`.

The one exception is `exit`: JetStream does not reprint the prompt after it, so
`configure_interface()` sends that command with `send_command_timing()` instead.
After each `interface ...` command it calls `require_config_mode(net_connect,
"interface", ...)`; if the CLI did not enter interface mode the task fails
rather than sending the rest of the block at global config. Output matching
`_CLI_ERROR` (`error`, `invalid input`, `incomplete command`) raises a runtime
error naming the interface and the failed command.

You do not call this from the builder. `configure_interface()` in the module
calls it once per command returned by `build_commands()`.

---

## What `ResultCollector` does

```
plugins/module_utils/collector.py
```

Accumulates results across every `configure_interface()` call.
`collector.add_step(name, step_result)` records one step. The `steps` result is
available at every verbosity level with each step's name, status, and message.
Interface steps also include configured `settings`. At verbosity 3 or higher,
steps include command previews and device output. The top-level `commands_sent`
field appears only at verbosity 4 or higher and contains commands actually sent.
Check mode records planned commands in `steps` but not in `commands_sent`.

---

## Return values — `return_info()`

`return_info()` always returns `msg`, `switch`, `current_state`, `changed`,
`check_mode`, `cmd` and `steps`. `current_state` is the name of the last step
(`configure_interface:<name>`); `cmd` is the last command actually sent and is
empty in check mode because `add_step()` appends to `commands_sent` only when
`check_mode` is false.

Verbosity gates the payload, so do not promise fields that need `-v` in the
module docs as if they were always present:

| Field | Verbosity |
|---|---|
| `steps` with `step`, `name`, `changed`, `msg`, `settings` | always |
| `steps` with `command`, `commands`, `stdout` | `-vvv` and up |
| `commands_sent` | `-vvvv` and up |

`settings` is the requested state for the interface, not what was read from
the switch. `diff_interface()` returns `None` when nothing differs; that is
recorded as a step with `changed: False`, empty `commands` and
`Interface <name>: already in desired state, no changes needed.`

---

## Check mode

`configure_interface()` in the module receives `check_mode: bool`.
When `True`, it records the delta's command list with `changed: True` when a
real run would change the interface (`False` when it already matches), and
returns without calling `send_command` or entering `config_mode()`. Step
summaries appear at every verbosity level;
the command preview appears only at verbosity 3 or higher. The builder still
runs in check mode so the preview matches the commands that would run.

---

## Things not implemented (known limits)

- **VLAN removal via `vlans_disabled` is list-based, not state-based.** There is no `state: absent` per interface. To remove a VLAN from a port, put its ID in `vlans_disabled`; there is no bulk "reset port to factory defaults" action. If needed, add a `state` param (`present` / `reset`) and a `build_reset_commands` builder. A VLAN ID cannot be in `vlans_disabled` and a membership list at the same time — the module fails validation instead of guessing which command wins.
- **No TextFSM templates.** Parsing is done by hand-rolled regex in `interface_parsers.py`. If the switch firmware changes output format, the parsers break — unit tests pin the expected format.
