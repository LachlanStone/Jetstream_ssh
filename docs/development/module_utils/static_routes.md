# module_utils: `static_routes`

Two files back the [jetstream_static_routes](../../usage/jetstream_static_routes.md)
module:

- `static_route_builder.py` — pure command builder and idempotency delta
- `static_route_parsers.py` — parser for `ip route` lines in `show running-config`

The builder imports nothing from Netmiko, so it is unit-testable without a
switch. The parser imports `send_command` for its convenience wrapper only.

## Builder (`static_route_builder`)

### `static_route_key(route)` / `static_route_label(route)`

`static_route_key` returns the identity tuple `(destination, mask, gateway)`;
`static_route_label` returns `"<dest>/<mask>-><gateway>"` for step names and
messages. Both are what the module and the delta compare and report on.

### `build_static_route_delta(route, current_routes)`

Returns the command list needed for one route, or `None` when nothing needs to
change. `current_routes` is the parsed running config (`[]` or `None` on an
unreadable/empty read).

Validation, raising `ValueError` before any state comparison:

- `distance`, when not `None`, must be in 1-255.

Because the builder validates, the module calls it for every requested route
before connecting, so bad input fails before any SSH session is opened.

| Desired | Parsed state | Commands |
|---|---|---|
| `present`, no distance | route absent | `ip route <dest> <mask> <gateway>` |
| `present`, no distance | route present | none |
| `present`, distance 1 | route absent | `ip route <dest> <mask> <gateway>` |
| `present`, distance D (D != 1) | route absent | `ip route <dest> <mask> <gateway> <D>` |
| `present`, distance D | route present, same distance | none |
| `present`, distance D | route present, other distance | `no ip route <dest> <mask> <gateway>`, then `ip route <dest> <mask> <gateway> [<D>]` (omit `<D>` when D is 1) |
| `absent` | route present | `no ip route <dest> <mask> <gateway>` |
| `absent` | route absent | none |

The `no` line is sent before the new `ip route` for a distance change because a
second `ip route` line adds a route to the same destination instead of updating
the existing one's distance. The removal command identifies a route by
destination, mask and gateway only; it does not take a distance argument, even
when the switch printed one in the running config.

The switch omits the default distance (`1`) from its `ip route` lines, so a
parsed route with no distance is at distance 1. `distance: 1` therefore matches
such a route and sends nothing; the comparison uses `DEFAULT_DISTANCE` for it.
When adding or replacing a route at distance 1, the builder also omits the
trailing distance argument, letting the switch apply its default.

There is no way to clear a distance: an omitted `distance` means "do not manage
the distance", and the parsed value is left alone.

## Parser (`static_route_parsers`)

| Function | Reads | Returns |
|---|---|---|
| `get_current_static_routes(net_connect)` | `show running-config` | `[{destination, mask, gateway, distance}]` |
| `parse_running_config_static_routes(output)` | text | Same shape. |

Recognised form:

```text
ip route 0.0.0.0 0.0.0.0 10.10.10.1
ip route 192.168.20.0 255.255.255.0 10.10.10.2 155
```

Blank lines and any line that is not an `ip route` statement are skipped, so
indented `ip route` lines inside another block would also match — the tested
fixtures only contain the top-level form. `distance` is parsed as an `int`, or
`None` when the line has no trailing distance. `None` means the switch default,
distance 1: the switch prints no number at all for it, including when the route
was configured with an explicit `distance: 1`.

## Used by

- [jetstream_static_routes](../../usage/jetstream_static_routes.md)

Back: [docs index](../../README.md)
