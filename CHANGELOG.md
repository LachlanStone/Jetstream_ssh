# Changelog

The version below is kept in sync with [`galaxy.yml`](galaxy.yml).

## 1.5.2

- Fix `jetstream_static_routes` removal commands: `no ip route` takes only destination, mask and gateway; omit any parsed distance on removal or on a distance change.
- Correct `no ip route` documentation and adjust regression coverage for removal without a distance.

## 1.5.1

- Fix `jetstream_static_routes` idempotency for `distance: 1`: the switch omits the default distance from its `ip route` line, so the parsed state read back as "no distance" and the route was reconfigured on every run.

## 1.5.0

- Add `jetstream_static_routes` module: idempotently manage static IPv4 routes keyed by `destination`, `mask` and `gateway`, with optional administrative distance, `state: present`/`absent`, check mode and validation before connecting. A distance change removes the existing route before adding the replacement.
- Add `static_route_builder` and `static_route_parsers` module_utils for CLI command building, idempotency deltas and parsing `ip route` lines from `show running-config`, with unit, live and integration test coverage.
- Add shared `cli_errors` module_utils: one case-insensitive, line-anchored rejection detector now used by `jetstream_static_routes`, `jetstream_interfaces`, `jetstream_vlans` and `jetstream_user`, so rejections such as `Operation failed` no longer report `changed: true`.
- Harden `jetstream_static_routes`: fail the task when the switch rejects a command, retry and refuse empty `show running-config` reads, validate all routes before connecting, and keep steps recorded when a run fails midway.
- Add usage and `module_utils` documentation for static routes, a docs index and README entry, and document the actual `commands_sent` contract in the module spec.

## 1.4.1

- Add `docs/diagrams/plugins_dependency_graph.drawio`, a combined draw.io dependency graph covering every plugin. All eight Ansible modules and all 18 `module_utils` files appear as labelled nodes, grouped into a shared-core cluster and per-domain clusters for ACLs, interfaces, SNMP server and VLANs.
- Document the 42 real Python imports between plugins as arrows: modules to shared helpers (`device`, `collector`, `send_command`, `config_mode`) and to their domain-specific parsers/builders, plus helper-to-helper dependencies. External libraries and archive/test code are excluded, so the graph is a source-verified overview of how the collection is wired together.

## 1.4.0

- Add `jetstream_snmp_server` module: start/stop the SNMP server with `snmp-server` / `no snmp-server`, and manage SNMP groups and users (including SNMPv3 auth/priv), with running-config idempotency, check mode, password redaction and optional save.
- Align SNMP users with their group security levels, harden group updates and CLI error handling, and add unit, live and integration test coverage for the SNMP server module.

## 1.3.2

- Add `docs/README.md` as the documentation index and link every usage page to the `module_utils` page it uses.
- Add usage page `docs/usage/jetstream_vlans.md`, covering VLAN options, validation and return values.
- Add `module_utils` reference pages for `send_command`, `collector`, `device`, `config_mode`, `acls`, `interfaces` and `vlans`, each linking back to the modules that import it.
- Add `scripts/check_docs_coverage.py`, which checks documentation coverage of modules and utilities, option coverage, cross-links and relative links.
- Document collector return fields (`current_state`, `commands_sent`, and the corrected `last_command` description) in the module `RETURN` docs.

## 1.3.1

- Increase the `show running-config` read timeout and retry coverage so slow running-config reads no longer fail.
- Add a configurable Netmiko connection timeout in `device.py` for high-latency links.
- Harden `jetstream_interfaces` and `jetstream_vlans`: refuse to apply changes when `show running-config` cannot be read, fail early on invalid VLAN input before connecting, and fail when the switch rejects a VLAN command.

## 1.3.0

- Add `docs/usage/jetstream_interfaces.md` covering interface options, VLAN membership rules, `port_type` vs `speed`, check mode, return values and errors.
- Extend `docs/development/adding_interface_components.md` with the `run_module()` flow, `return_info()` return values and verbosity gating, and the `exit`/`require_config_mode`/CLI-error handling in `configure_interface()`.
- **Breaking:** promote `jetstream_interfaces_v2` to the primary `jetstream_interfaces` module and remove the `_v2` name. The former legacy module, `jetstream_interfaces_dev.py` and their dedicated unit/live tests are archived under `archive/legacy_modules/` and excluded from the Galaxy build. Playbooks calling `lachlanstone.jetstream.jetstream_interfaces_v2` must switch to `lachlanstone.jetstream.jetstream_interfaces`.
- Fix `jetstream_interfaces` to reject a VLAN ID listed twice in one interface, either within a single VLAN list or across `vlans_untagged`, `vlans_tagged` and `vlans_disabled`. Validation runs before the device connection and fails the task with a message naming both categories.
- Fix `jetstream_interfaces` idempotency around the switch's implicit VLAN 1 state: a port with no `switchport general allowed vlan 1 untagged` line is parsed as having VLAN 1 untagged, a port with no running-config block is treated as default PVID 1, and `vlans_disabled` only emits a command for IDs currently allowed on the port. This stops `switchport pvid 1`, VLAN 1 membership and redundant `no switchport general allowed vlan` commands being resent on every run.
- Document the current interface diff/VLAN rules in `docs/development/adding_interface_components.md` and refresh the interface flow diagram (`docs/diagrams/jetstream_interfaces_logic.drawio`) to match.
- Fix config-mode timeouts when the prompt changes: `jetstream_system`, `jetstream_interfaces`, `jetstream_vlans` and `jetstream_user` now pass an explicit config prompt to `config_mode()` (e.g. after a hostname rename or when entering interface config mode), and interface commands use the interface config prompt as `expect_string`.
- Fix `jetstream_interfaces` to prefer the running config's `port_type` over the desired value so 2.5G/10G ports are not addressed with the wrong interface type command.
- Fix `jetstream_system` to read current state first (`show system-info`, `show running-config`) and skip commands the switch already matches, so `changed` reflects reality in normal and check mode; UTC/GMT/`+00:00` offsets now compare as the same value.
- Fix check-mode `changed` reporting across all config modules to follow Ansible convention (true only when the switch differs from desired state): skip `config_mode()` in check mode, add VLAN idempotency via `show running-config` parsing with delta commands, add ACL per-rule diffs for `present` and simulated `update` transitions, and share the diff/apply path across the interface modules.
- Fix `jetstream_vlans` to exit early when `vlans` is empty instead of opening a connection.
- Fix `jetstream_user`: parse the real `show user account-list` table (`Index`/`User-Name`/`User-Type`, including `Power User`), fail when the switch rejects a command instead of reporting a false change, and stop reusing the SSH login password as the account password when `user_password` is omitted; also document that the `guest` privilege is model-dependent (newer models reject it with a CLI error).
- Add integration test role `tests/ansible/roles/jetstream_tests` with task files for ACLs, save, system, users and interfaces, plus `docs/development/module_spec.md` describing the collection module contract.
- Expand unit tests for check mode, system, VLANs, ACLs, interfaces and config-mode prompt handling.

## 1.2.0

- Add `jetstream_interfaces_v2` module: idempotent interface configuration supporting speed, state, description, PVID, tagged/untagged/disabled VLANs, and acceptable frame type.
- Add `interface_classes.py`: `InterfaceConfig` dataclass and supporting models for representing interface state.
- Add `interface_parsers.py`: parsers for `show interface configuration` and `show running-config` output to build current interface state.
- Fix `interface_builder.py`: use `switchport acceptable frame <all|tagged>` (the correct JetStream CLI form) to set acceptable frame type, and default omitted PVID to 1.
- Fix `send_command.py`: minor reliability improvements.
- Add unit tests for interface classes, parsers, v2 module, running config, and config mode (140 tests total).
- Add live test scripts for interface config and v2 module.

## 1.1.0 (unreleased — changes shipped as part of 1.2.0)

- Add `jetstream_vlans` module for creating VLANs with optional names and static or DHCP SVIs.
- Add prompt-based CLI mode detection so modules verify they are in global, VLAN, or interface config mode before sending commands.
- Fix `send_command` resending commands that legitimately return no output, which caused duplicate commands and `Error: Bad command` on the switch.
- Add opt-in timeout retries, including mode-aware retries that resend a config command only when the prompt has not changed.
- Fix `jetstream_acls` binding to use `access-list bind <id> interface vlan <vid>` and re-bind after `state: update`.
- Add unit tests for the VLAN module, VLAN command builder, config mode detection, and command helper.
- Add live tests for VLANs and expand the ACL live test to verify real switch state.

## 1.0.1

- Add `jetstream_user`, `jetstream_save` and `jetstream_command` modules.
- Add `meta/runtime.yml` and tighten `build_ignore` so the Galaxy tarball contains `plugins/`.
