# module_utils: `acls`

Two files back the [jetstream_acls](../../usage/jetstream_acls.md) module:

- `plugins/module_utils/acls/acl_classes.py` — in-memory models
- `plugins/module_utils/acls/acls_parsers.py` — CLI parsers and protocol names

## Models (`acl_classes`)

| Class | Purpose |
|---|---|
| `ACLRule` | One rule: `seq`, `action`, `logging`, `sip`/`sip_mask`, `dip`/`dip_mask`, `protocol_name`, `protocol`, `dport`/`dport_mask`. |
| `ACL` | One ACL: `id`, `name`, `vid`, `rule_type`, `state`, `is_bound`, `is_present`, `rules`. |
| `ReturnResults` | Result of one CLI action: `changed` and `command`. |

`ACLRule.from_dict(acl, bound_acls)` defaults `logging` to `False` and
`dport_mask` to `"0000"`. `ACL.from_dict(acl, bound_acls, current_acls)` sets
`is_bound` and `is_present` by membership of the ACL id, and converts nested
rules with `ACLRule.from_dict`.

`bound_acls` is only forwarded, not consulted, by `ACLRule.from_dict`; binding
state lives on `ACL`.

## Parsers (`acls_parsers`)

| Function | Reads | Returns |
|---|---|---|
| `get_current_acls(net_connect)` | `show access-list` | `{acl_id: {id, name, type, rules}}`, rules with `seq`, `action` and the optional keys `logging`, `vid`, `sip`/`sip_mask`, `dip`/`dip_mask`, `protocol`, `dport`/`dport_mask`. |
| `get_bound_access_lists(net_connect)` | `show access-list bind` | `{acl_id: row}` keyed by the `ACL ID` column; `{}` when fewer than three usable lines. |
| `get_protocol_number(name)` | — | IANA number for a protocol name; `ValueError` for a non-string or unknown name. |
| `protocol_names()` | — | Known protocol names. |

Parsing notes:

- `get_current_acls` recognises `Combined access list ... name: "..."` and
  `IP access list ... name: "..."` headers. The ACL id is the fourth token.
- Rule lines are key/value pairs in the same shape the CLI accepts
  (`logging enable`, `vid 10`, `sip 10.0.0.0 sip-mask 0.0.0.255`, `protocol 6`,
  `d-port 80 d-port-mask 0000`). Unknown keys are skipped, not treated as errors.
- `get_bound_access_lists` drops blank lines and any line containing `#`, which
  is leftover prompt or command echo, then zips the header row against each data
  row split on double spaces.

`protocol_map` (module-level dict) holds `ICMP: 1`, `IGMP: 2`, `TCP: 6`,
`UDP: 17`, `IPV6: 41`, `ESP: 50`, `AH: 51`, `OSPF: 89`. Matching in
`get_protocol_number` is case-insensitive and strips whitespace.

## Used by

- [jetstream_acls](../../usage/jetstream_acls.md)

Back: [docs index](../../README.md)
