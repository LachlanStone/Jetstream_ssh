# module_utils: `collector`

`plugins/module_utils/collector.py` defines `ResultCollector`, the single object
every module uses to accumulate step results and build the module's return value.
Helpers never call `exit_json`/`fail_json`; only `main()` does.

## API

| Member | Purpose |
|---|---|
| `set_basic_info(switch=None, check_mode=False, verbosity=0)` | Records the host, check mode and Ansible verbosity. |
| `add_step(name, step_result)` | Normalises one step, appends it, merges `changed`/`msg`/`name`, and records sent commands. |
| `return_info()` | Builds the dict passed to `module.exit_json`. |
| `set_acl_info(acl_id=None, starting_bind=None, finished_bind=None, starting_acls=None, finished_acls=None)` | Seeds ACL tracking for `jetstream_acls`. |
| `verbose(module, message, level=1)` | Logs through `module.log` at or above a verbosity level. |

## What `add_step` normalises

Each step keeps `step` (1-based counter), `name`, `changed`, `msg` and `command`,
plus `commands`, `stdout` and `settings` when the caller supplies them. A step
with `success=False` sets `failed` and `error` on the collector. ACL, system and
DNS payloads (`acl_info`, `system_info`, `dns_info`) are carried into the step
when they are present.

Commands recorded through `command` or `commands_sent` are appended to
`commands_sent` and `last_command` **only outside check mode**, which is why
`cmd` is empty in a `--check` run.

## What `return_info` returns

| Key | Verbosity | Contents |
|---|---|---|
| `msg`, `switch`, `current_state`, `changed`, `check_mode`, `cmd` | always | Summary, host, last step name, change flag, check-mode flag, last command sent. |
| `acl_info` | `-vv` and up, when an ACL id was set | ACL binding and presence state. |
| `system_info` | `-vv` and up, when collected | System facts read from the switch. |
| `steps` | always | `-vvv` and up: full step payloads. Below that: only `step`, `name`, `changed`, `msg`, `settings`. |
| `commands_sent` | `-vvvv` and up | Every command sent in this run. |

## Caveats

- `verbose()` calls `self.set_verbosity(module)`, a method that does not exist on
  the class, so the first call would raise `AttributeError`. No module calls it
  today; use `module.log` directly instead.
- `verbosity` is set from `module._verbosity` by each module's `run_module`.
  Nothing sets `collector.verbosity` before `set_basic_info`.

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
