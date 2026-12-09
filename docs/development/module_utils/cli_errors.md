# module_utils: `cli_errors`

`cli_errors.py` is the single place that decides whether the switch rejected a
command. Used by every config module, so the accepted phrasings cannot drift
apart again.

## The problem it solves

JetStream prints a rejection to the terminal and returns to the prompt. Netmiko
sees a clean prompt and does not raise, so without this check a rejected
`ip route`, `vlan` or `user name` command is reported as `changed: true`.

The switch uses several phrasings for the same thing, and it capitalises them
inconsistently:

```text
Error: invalid gateway
% Error: command not found
Invalid input: 10.10.10.300
Incomplete command.
Operation failed. This group already exists
```

## API

### `find_cli_error(output)`

Returns the first offending line, stripped, or `None` when the command was
accepted.

```python
from ansible_collections.lachlanstone.jetstream.plugins.module_utils.cli_errors import (
    find_cli_error,
)

output = send_command(net_connect, cmd, expect_string=CONFIG_PROMPT)
if find_cli_error(output):
    raise RuntimeError(f"command {cmd!r} failed: {output.strip()}")
```

Matching rules:

| Rule | Reason |
|---|---|
| Case-insensitive | The switch sends both `Invalid input` and `invalid input`. |
| Line-anchored, optional leading `%` | Matches the whole-output regexes it replaced, without a `re.MULTILINE` flag. |
| `error\b`, `invalid input\b`, `incomplete command\b`, `operation failed\b` | The four observed rejection prefixes. |
| Word boundaries | A line such as `errors are not reported here` is not a rejection. |

Each module still owns its own error message, so the wording stays specific to
the object being configured (`VLAN 10: command '...' failed: ...`).

## Adding a new phrasing

Add it to `CLI_ERROR` in `cli_errors.py` with a word boundary, then extend
`tests/unit/test_cli_errors.py`. Do not re-implement the check in a module.

## Used by

- [jetstream_interfaces](../../usage/jetstream_interfaces.md)
- [jetstream_static_routes](../../usage/jetstream_static_routes.md)
- [jetstream_user](../../usage/jetstream_user.md)
- [jetstream_vlans](../../usage/jetstream_vlans.md)

`jetstream_acls`, `jetstream_command`, `jetstream_save` and `jetstream_system`
do not detect CLI rejections.

Back: [docs index](../../README.md)
