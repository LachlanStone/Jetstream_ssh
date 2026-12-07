"""Unit tests for jetstream_snmp_server and its module_utils."""

from unittest.mock import MagicMock, patch

import pytest

from plugins.module_utils.snmp_server.snmp_server_builder import (
    build_group_command,
    build_group_delta,
    build_user_command,
    build_user_delta,
    build_user_delete_command,
    redact_user_command,
)
from plugins.module_utils.snmp_server.snmp_server_parsers import (
    parse_running_config_snmp,
)
from plugins.modules import jetstream_snmp_server as mod


RUNNING_CONFIG_SAMPLE = """
!
hostname "switch-01"
!
snmp-server
snmp-server group "snmpgroup" smode v3 slev authPriv read readview write writeview notify notifyview
snmp-server user "snmpuser" "snmpgroup" 3 auth sha AuthPass123 priv des PrivPass123
!
interface vlan 1
 ip address 10.10.10.10 255.255.255.0
!
"""

DISABLED_SAMPLE = """
!
hostname "switch-01"
!
no snmp-server
!
"""


GROUP = {
    "name": "snmpgroup",
    "security_model": "v3",
    "security_level": "authPriv",
    "read_view": "readview",
    "write_view": "writeview",
    "notify_view": "notifyview",
    "state": "present",
}

USER = {
    "name": "snmpuser",
    "group": "snmpgroup",
    "version": "3",
    "auth_protocol": "sha",
    "auth_password": "AuthPass123",
    "priv_protocol": "des",
    "priv_password": "PrivPass123",
    "update_password": "on_create",
    "state": "present",
}


class TestSnmpParser:
    def test_parses_enabled_server_group_and_user(self):
        parsed = parse_running_config_snmp(RUNNING_CONFIG_SAMPLE)

        assert parsed["server_enabled"] is True
        assert parsed["groups"] == [
            {
                "name": "snmpgroup",
                "security_model": "v3",
                "security_level": "authPriv",
                "read_view": "readview",
                "write_view": "writeview",
                "notify_view": "notifyview",
            }
        ]
        assert parsed["users"] == [
            {
                "name": "snmpuser",
                "group": "snmpgroup",
                "version": "3",
                "auth_protocol": "sha",
                "priv_protocol": "des",
            }
        ]

    def test_parses_disabled_server(self):
        parsed = parse_running_config_snmp(DISABLED_SAMPLE)

        assert parsed["server_enabled"] is False
        assert parsed["groups"] == []
        assert parsed["users"] == []

    def test_server_state_unknown_when_absent(self):
        parsed = parse_running_config_snmp('hostname "switch-01"\n')

        assert parsed["server_enabled"] is None

    def test_parses_unquoted_names(self):
        sample = (
            "snmp-server group snmpgroup smode v3 slev authPriv\n"
            "snmp-server user snmpuser snmpgroup 3 auth sha pass priv des pass2\n"
        )
        parsed = parse_running_config_snmp(sample)

        assert parsed["groups"][0]["name"] == "snmpgroup"
        assert parsed["users"][0]["name"] == "snmpuser"
        assert parsed["users"][0]["group"] == "snmpgroup"

    def test_parses_legacy_user_syntax(self):
        sample = (
            "snmp-server user admin local group2 smode v3 slev authPriv "
            "cmode MD5 cpwd 11111 emode DES epwd 22222\n"
        )
        parsed = parse_running_config_snmp(sample)

        user = parsed["users"][0]
        assert user["name"] == "admin"
        assert user["group"] == "group2"
        assert user["version"] == "v3"
        assert user["auth_protocol"] == "MD5"
        assert user["priv_protocol"] == "DES"

    def test_empty_output(self):
        assert parse_running_config_snmp("") == {
            "server_enabled": None,
            "groups": [],
            "users": [],
        }


class TestSnmpGroupBuilder:
    def test_build_exact_group_command(self):
        assert build_group_command(GROUP) == (
            'snmp-server group "snmpgroup" smode v3 slev authPriv '
            "read readview write writeview notify notifyview"
        )

    def test_group_absent_from_empty_config(self):
        assert build_group_delta(GROUP, current_groups=[]) == [
            'snmp-server group "snmpgroup" smode v3 slev authPriv '
            "read readview write writeview notify notifyview"
        ]

    def test_group_already_in_sync(self):
        current = {
            "name": "snmpgroup",
            "security_model": "v3",
            "security_level": "authPriv",
            "read_view": "readview",
            "write_view": "writeview",
            "notify_view": "notifyview",
        }
        assert build_group_delta(GROUP, current_groups=[current]) is None

    def test_group_view_change_reapplies(self):
        current = {
            "name": "snmpgroup",
            "security_model": "v3",
            "security_level": "authPriv",
            "read_view": "oldview",
            "write_view": "writeview",
            "notify_view": "notifyview",
        }
        commands = build_group_delta(GROUP, current_groups=[current])
        assert commands == [build_group_command(GROUP)]

    def test_group_security_change_replaces_group(self):
        current = {
            "name": "snmpgroup",
            "security_model": "v1",
            "security_level": "noAuthNoPriv",
            "read_view": "readview",
            "write_view": "writeview",
            "notify_view": "notifyview",
        }
        commands = build_group_delta(GROUP, current_groups=[current])
        assert commands[0] == (
            'no snmp-server group "snmpgroup" smode v1 slev noAuthNoPriv'
        )
        assert commands[1] == build_group_command(GROUP)

    def test_absent_group_removes_existing(self):
        current = {
            "name": "snmpgroup",
            "security_model": "v3",
            "security_level": "authPriv",
        }
        target = dict(GROUP, state="absent")
        assert build_group_delta(target, current_groups=[current]) == [
            'no snmp-server group "snmpgroup" smode v3 slev authPriv'
        ]

    def test_absent_missing_group_is_idempotent(self):
        target = dict(GROUP, state="absent")
        assert build_group_delta(target, current_groups=[]) is None

    def test_group_name_too_long(self):
        with pytest.raises(ValueError, match="maximum is 16 characters"):
            build_group_command(dict(GROUP, name="this_name_is_way_too_long"))

    def test_group_name_with_space_rejected(self):
        with pytest.raises(ValueError, match="must not contain spaces"):
            build_group_command(dict(GROUP, name="bad group"))

    def test_invalid_security_level(self):
        with pytest.raises(ValueError, match="security_level"):
            build_group_command(dict(GROUP, security_level="badlevel"))


class TestSnmpUserBuilder:
    def test_build_exact_user_command(self):
        assert build_user_command(USER) == (
            'snmp-server user "snmpuser" "snmpgroup" 3 '
            "auth sha AuthPass123 priv des PrivPass123"
        )

    def test_redacted_user_command_hides_passwords(self):
        redacted = redact_user_command(USER)
        assert "AuthPass123" not in redacted
        assert "PrivPass123" not in redacted
        assert redacted == (
            'snmp-server user "snmpuser" "snmpgroup" 3 '
            "auth sha <redacted> priv des <redacted>"
        )

    def test_new_user_delta_has_redacted_copy(self):
        commands = build_user_delta(USER, current_users=[])
        assert commands[0]["command"] == build_user_command(USER)
        assert "AuthPass123" not in commands[0]["redacted"]
        assert "PrivPass123" not in commands[0]["redacted"]

    def test_user_already_in_sync(self):
        current = {
            "name": "snmpuser",
            "group": "snmpgroup",
            "version": "3",
            "auth_protocol": "sha",
            "priv_protocol": "des",
        }
        assert build_user_delta(USER, current_users=[current]) is None

    def test_update_password_always_reapplies(self):
        current = {
            "name": "snmpuser",
            "group": "snmpgroup",
            "version": "3",
            "auth_protocol": "sha",
            "priv_protocol": "des",
        }
        target = dict(USER, update_password="always")
        commands = build_user_delta(target, current_users=[current])
        assert len(commands) == 1
        assert commands[0]["command"] == build_user_command(target)

    def test_user_protocol_change_recreates(self):
        current = {
            "name": "snmpuser",
            "group": "snmpgroup",
            "version": "3",
            "auth_protocol": "md5",
            "priv_protocol": "des",
        }
        commands = build_user_delta(USER, current_users=[current])
        assert commands[0]["command"] == 'no snmp-server user "snmpuser"'
        assert commands[1]["command"] == build_user_command(USER)

    def test_absent_user_removes_existing(self):
        current = {"name": "snmpuser", "group": "snmpgroup", "version": "3"}
        target = dict(USER, state="absent")
        assert build_user_delta(target, current_users=[current]) == [
            {
                "command": build_user_delete_command(current),
                "redacted": build_user_delete_command(current),
            }
        ]

    def test_absent_missing_user_is_idempotent(self):
        target = dict(USER, state="absent")
        assert build_user_delta(target, current_users=[]) is None

    def test_v1_user_has_no_auth(self):
        target = {
            "name": "legacy",
            "group": "snmpgroup",
            "version": "1",
            "state": "present",
        }
        assert build_user_command(target) == (
            'snmp-server user "legacy" "snmpgroup" 1'
        )

    def test_v3_missing_auth_password_rejected(self):
        target = dict(USER, auth_password=None)
        with pytest.raises(ValueError, match="auth_password is required"):
            build_user_command(target)

    def test_v3_missing_priv_password_rejected(self):
        target = dict(USER, priv_password=None)
        with pytest.raises(ValueError, match="priv_password is required"):
            build_user_command(target)

    def test_privacy_without_auth_rejected(self):
        target = dict(USER, auth_protocol="none", auth_password=None)
        with pytest.raises(ValueError, match="privacy requires"):
            build_user_command(target)


class TestSnmpServerModule:
    @staticmethod
    def _module(params=None, check_mode=True):
        module = MagicMock()
        module.params = {
            "host": "192.0.2.10",
            "port": 22,
            "username": "admin",
            "password": "",
            "enable_password": "",
            "read_timeout": 30,
            "state": "present",
            "groups": [],
            "users": [],
            "save_config": False,
        }
        module.params.update(params or {})
        module.check_mode = check_mode
        module._verbosity = 4
        return module

    @staticmethod
    def _connection():
        net_connect = MagicMock()
        net_connect.__enter__.return_value = net_connect
        return net_connect

    def test_check_mode_reports_commands_without_sending(self):
        module = self._module(
            {"groups": [GROUP], "users": [USER]}, check_mode=True
        )
        net_connect = self._connection()

        with patch(
            "plugins.modules.jetstream_snmp_server.ConnectHandler",
            return_value=net_connect,
        ), patch(
            "plugins.modules.jetstream_snmp_server.get_current_snmp",
            return_value={
                "server_enabled": False,
                "groups": [],
                "users": [],
            },
        ), patch(
            "plugins.modules.jetstream_snmp_server.send_command"
        ) as mock_send:
            mod.run_module(module)

        net_connect.config_mode.assert_not_called()
        mock_send.assert_not_called()
        result = module.exit_json.call_args.kwargs
        assert result["changed"] is True
        assert result["check_mode"] is True
        assert result["commands_sent"] == []
        assert "AuthPass123" not in repr(result)
        assert "PrivPass123" not in repr(result)

    def test_already_configured_is_idempotent(self):
        module = self._module(
            {"groups": [GROUP], "users": [USER]}, check_mode=False
        )
        net_connect = self._connection()

        with patch(
            "plugins.modules.jetstream_snmp_server.ConnectHandler",
            return_value=net_connect,
        ), patch(
            "plugins.modules.jetstream_snmp_server.get_current_snmp",
            return_value={
                "server_enabled": True,
                "groups": [
                    {
                        "name": "snmpgroup",
                        "security_model": "v3",
                        "security_level": "authPriv",
                        "read_view": "readview",
                        "write_view": "writeview",
                        "notify_view": "notifyview",
                    }
                ],
                "users": [
                    {
                        "name": "snmpuser",
                        "group": "snmpgroup",
                        "version": "3",
                        "auth_protocol": "sha",
                        "priv_protocol": "des",
                    }
                ],
            },
        ), patch(
            "plugins.modules.jetstream_snmp_server.send_command"
        ) as mock_send:
            mod.run_module(module)

        mock_send.assert_not_called()
        net_connect.config_mode.assert_called_once()
        result = module.exit_json.call_args.kwargs
        assert result["changed"] is False

    def test_absent_state_disables_server(self):
        module = self._module({"state": "absent"}, check_mode=True)
        net_connect = self._connection()

        with patch(
            "plugins.modules.jetstream_snmp_server.ConnectHandler",
            return_value=net_connect,
        ), patch(
            "plugins.modules.jetstream_snmp_server.get_current_snmp",
            return_value={
                "server_enabled": True,
                "groups": [],
                "users": [],
            },
        ), patch(
            "plugins.modules.jetstream_snmp_server.send_command"
        ) as mock_send:
            mod.run_module(module)

        mock_send.assert_not_called()
        result = module.exit_json.call_args.kwargs
        assert result["changed"] is True
        assert result["cmd"] == ""
        assert result["steps"][0]["commands"] == ["no snmp-server"]

    def test_rejected_command_fails(self):
        module = self._module({"state": "present"}, check_mode=False)
        net_connect = self._connection()

        with patch(
            "plugins.modules.jetstream_snmp_server.ConnectHandler",
            return_value=net_connect,
        ), patch(
            "plugins.modules.jetstream_snmp_server.get_current_snmp",
            return_value={
                "server_enabled": False,
                "groups": [],
                "users": [],
            },
        ), patch(
            "plugins.modules.jetstream_snmp_server.send_command",
            return_value="Error: Bad command",
        ):
            with pytest.raises(ValueError, match="Switch rejected SNMP command"):
                mod.run_module(module)
