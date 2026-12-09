# JetStream collection documentation

Documentation for the `lachlanstone.jetstream` Ansible collection, which configures
TP-Link JetStream (Omada) switches over SSH with Netmiko.

The quickest entry point is the collection [README](../README.md); the reference
pages below describe each module and each shared helper in detail.

## Usage

How to call each module: options, examples, check mode, return values and limits.

- [jetstream_acls](usage/jetstream_acls.md) — access lists and rules
- [jetstream_command](usage/jetstream_command.md) — arbitrary CLI commands
- [jetstream_interfaces](usage/jetstream_interfaces.md) — speed, state, description, PVID, VLAN membership
- [jetstream_save](usage/jetstream_save.md) — copy running config to startup config
- [jetstream_static_routes](usage/jetstream_static_routes.md) — static IPv4 routes
- [jetstream_system](usage/jetstream_system.md) — hostname, location, contact, LLDP, DNS, NTP
- [jetstream_user](usage/jetstream_user.md) — local user accounts
- [jetstream_vlans](usage/jetstream_vlans.md) — VLANs and SVIs

The `host`, `port`, `username`, `password`, `enable_password` and `read_timeout`
options are identical in every module; see [connection options](usage/jetstream_save.md#connection-options).

## Development

- [Module specification](development/module_spec.md) — the shape every module in this collection follows
- [Adding ACL components](development/adding_acls_components.md)
- [Adding interface components](development/adding_interface_components.md)
- [Adding system components](development/adding_system_components.md)
- [Adding VLAN components](development/adding_vlan_components.md)
- [VLAN module implementation plan](development/jetstream_vlans_plan.md)

### module_utils reference

Shared helpers imported by the modules. Each page lists the modules that use it.

- [send_command](development/module_utils/send_command.md) — send one CLI command over an open session
- [collector](development/module_utils/collector.md) — `ResultCollector`, the shared result accumulator
- [device](development/module_utils/device.md) — Netmiko device dict and the timeout options
- [config_mode](development/module_utils/config_mode.md) — CLI mode detection and config-mode guards
- [cli_errors](development/module_utils/cli_errors.md) — shared detection of commands the switch rejected
- [acls](development/module_utils/acls.md) — `ACL`, `ACLRule`, ACL parsers and protocol names
- [interfaces](development/module_utils/interfaces.md) — interface models, parsers, builder and diff
- [static_routes](development/module_utils/static_routes.md) — static route command builder and running-config parser
- [vlans](development/module_utils/vlans.md) — VLAN command builder and running-config parser

## Diagrams

- [jetstream_interfaces_logic.drawio](diagrams/jetstream_interfaces_logic.drawio) — interface module flow (draw.io)
