# Using `jetstream_snmp_server`

`lachlanstone.jetstream.jetstream_snmp_server` configures the SNMP server on
TP-Link JetStream (Omada) switches: start or stop the server, and create SNMP
groups and users. It reads `show running-config` first so repeated runs only
send the commands that are still needed.

## Quick start

```yaml
- name: Enable SNMP with an authPriv group and user
  lachlanstone.jetstream.jetstream_snmp_server:
    host: 192.0.2.10
    username: admin
    password: "{{ vault_switch_password }}"
    enable_password: "{{ vault_switch_enable_password }}"
    state: present
    groups:
      - name: snmpgroup
        security_model: v3
        security_level: authPriv
        read_view: readview
        write_view: writeview
        notify_view: notifyview
    users:
      - name: snmpuser
        group: snmpgroup
        auth_protocol: sha
        auth_password: "{{ vault_snmp_auth_password }}"
        priv_protocol: des
        priv_password: "{{ vault_snmp_priv_password }}"
    save_config: true
```

This emits the equivalent of:

```text
configure
snmp-server
snmp-server group "snmpgroup" smode v3 slev authPriv read "readview" write "writeview" notify "notifyview"
snmp-server user "snmpuser" local "snmpgroup" smode v3 slev authPriv cmode SHA cpwd <auth-password> emode DES epwd <priv-password>
exit
```

To stop the SNMP server:

```yaml
- name: Disable SNMP
  lachlanstone.jetstream.jetstream_snmp_server:
    host: 192.0.2.10
    username: admin
    password: "{{ vault_switch_password }}"
    enable_password: "{{ vault_switch_enable_password }}"
    state: absent
```

## Connection options

| Option | Default | Notes |
|---|---|---|
| `host` | required | Switch hostname or IP. |
| `port` | `22` | SSH port. |
| `username` | required | SSH user. |
| `password` | `""` | SSH password. |
| `enable_password` | `""` | Privileged-mode password. |
| `read_timeout` | `30` | Seconds to wait for the prompt. Falls back to `JETSTREAM_READ_TIMEOUT`. |

## Module options

| Option | Default | Effect |
|---|---|---|
| `state` | `present` | `present` sends `snmp-server`; `absent` sends `no snmp-server`. |
| `groups` | none | List of SNMP groups. |
| `users` | none | List of SNMP users. |
| `save_config` | `false` | Run `copy running-config startup-config` after changes. |

### Groups

| Option | Default | Effect |
|---|---|---|
| `name` | required | Group name, 1-16 characters, no spaces. |
| `security_model` | `v3` | `v1`, `v2c` or `v3` (`smode` on the CLI). |
| `security_level` | `authPriv` | `noAuthNoPriv`, `authNoPriv` or `authPriv` (`slev`). |
| `read_view` | none | Read view (`read`). |
| `write_view` | none | Write view (`write`). |
| `notify_view` | none | Notify view (`notify`). |
| `state` | `present` | `present` creates or updates the group; `absent` removes it. |

Groups are identified by name. Changing `security_model` or `security_level`
removes the old group and recreates it, because those two values are part of
the group identifier on the switch. Changing a view re-applies the group
command.

### Users

| Option | Default | Effect |
|---|---|---|
| `name` | required | User name, 1-16 characters, no spaces. |
| `group` | required | Group the user belongs to. Its `security_model` and `security_level` are applied to the user; the group must be declared in `groups` or already exist on the switch, otherwise the module fails before sending anything. |
| `auth_protocol` | `sha` | `md5`, `sha` or `none` (SNMPv3 only). |
| `auth_password` | none | Required when `auth_protocol` is not `none`. |
| `priv_protocol` | `des` | `des`, `aes` or `none` (SNMPv3 only). Availability of `aes` depends on firmware. |
| `priv_password` | none | Required when `priv_protocol` is not `none`. |
| `update_password` | `on_create` | `on_create` or `always`; see below. |
| `state` | `present` | `present` creates or updates the user; `absent` removes it. |

A user inherits `smode`/`slev` from its group, so the credentials must match
the group's `security_level`:

| Group `security_level` | `auth_protocol` | `priv_protocol` |
|---|---|---|
| `authPriv` | required (not `none`) | required (not `none`) |
| `authNoPriv` | required (not `none`) | must be `none` |
| `noAuthNoPriv` | must be `none` | must be `none` |

A mismatch is rejected with an error naming the option; nothing is sent to the
switch.

## Idempotency and passwords

`show running-config` does not expose SNMPv3 authentication or privacy
passwords in readable form, so the module cannot tell whether a password
changed. It compares the parts it can read: name, group, security level and protocol
types.

- `update_password: on_create` (default) leaves an existing user alone when
  those fields match. This makes repeated runs idempotent.
- `update_password: always` re-sends the user command every run. Use it to
  rotate a password.

If an existing user's group, security level or protocols differ, the module
removes the old user and creates the new one.

Passwords are passed with `no_log`, are never written to `cmd`, `steps` or
logs, and are replaced with `<redacted>` in returned commands.

## Check mode

Check mode reads `show running-config`, builds the required commands, and
returns them on `steps` without entering config mode or sending anything. As
usual, `changed` is `true` only when the switch differs from the requested
state.

## Example: manage an SNMPv3 group and rotate a password

```yaml
- name: Rotate the SNMP auth and privacy passwords
  lachlanstone.jetstream.jetstream_snmp_server:
    host: 192.0.2.10
    username: admin
    password: "{{ vault_switch_password }}"
    enable_password: "{{ vault_switch_enable_password }}"
    users:
      - name: snmpuser
        group: snmpgroup
        auth_protocol: sha
        auth_password: "{{ vault_new_auth_password }}"
        priv_protocol: des
        priv_password: "{{ vault_new_priv_password }}"
        update_password: always
    save_config: true
```
