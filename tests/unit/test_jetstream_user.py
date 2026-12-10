from unittest.mock import MagicMock, patch

import unittest

from plugins.module_utils.collector import ResultCollector
from plugins.modules.jetstream_user import (
    _extract_user_entry,
    _raise_on_cli_error,
    parse_user_output,
    manage_users,
    run_module,
)


class TestJetstreamUser(unittest.TestCase):
    def test_parse_user_output_key_value(self):
        sample = """
User Name: admin
Privilege: admin
Status: enable

User Name: auditor
Privilege: guest
Status: enable
"""
        parsed = parse_user_output(sample)
        self.assertIn("admin", parsed)
        self.assertEqual(parsed["admin"]["privilege"], "admin")
        self.assertIn("auditor", parsed)
        self.assertEqual(parsed["auditor"]["privilege"], "guest")

    def test_parse_user_output_table(self):
        sample = """
User Name        Privilege        Status
----------------------------------------
admin            admin            enable
operator_1       operator         enable
power1           power_user       enable
user1            user             enable
guest1           guest            enable
"""
        parsed = parse_user_output(sample)
        self.assertEqual(len(parsed), 5)
        self.assertEqual(parsed["admin"]["privilege"], "admin")
        self.assertEqual(parsed["operator_1"]["privilege"], "operator")
        self.assertEqual(parsed["power1"]["privilege"], "power_user")
        self.assertEqual(parsed["user1"]["privilege"], "user")
        self.assertEqual(parsed["guest1"]["privilege"], "guest")

    def test_parse_user_output_account_list(self):
        """Real SG3428X output: Index, User-Name, User-Type columns."""
        sample = """
    Index     User-Name                                                           User-Type
    -----     ---------                                                           ---------
    1         admin                                                               Admin
    2         test_operator                                                       Operator
    3         ts_admin                                                            Admin
    5         ts_power                                                            Power User
    6         ts_user                                                             User
"""
        parsed = parse_user_output(sample)
        self.assertEqual(parsed["admin"]["privilege"], "admin")
        self.assertEqual(parsed["test_operator"]["privilege"], "operator")
        self.assertEqual(parsed["ts_admin"]["privilege"], "admin")
        self.assertEqual(parsed["ts_power"]["privilege"], "power_user")
        self.assertEqual(parsed["ts_user"]["privilege"], "user")
        self.assertNotIn("1", parsed)

    def test_manage_users_check_mode(self):
        collector = ResultCollector()
        collector.set_basic_info(switch="192.0.2.10", check_mode=True, verbosity=4)

        user_entries = [
            {
                "name": "netops",
                "privilege": "admin",
                "password_type": "secret",
                "encryption_type": 0,
                "password": "MySecretPassword123",
                "state": "present",
            },
            {
                "name": "old_user",
                "state": "absent",
            },
        ]

        with self.assertLogs("netmiko", level="INFO") as logged:
            changed = manage_users(
                net_connect=None,
                user_entries=user_entries,
                collector=collector,
                check_mode=True,
            )

        self.assertTrue(changed)
        steps = collector._steps
        self.assertEqual(len(steps), 2)  # create, remove
        self.assertTrue(steps[0]["changed"])
        self.assertIn("user name netops privilege admin secret 0 <redacted>", steps[0]["commands"])
        self.assertIn("no user name old_user", steps[1]["commands"])
        self.assertNotIn("MySecretPassword123", repr(collector.return_info()))
        self.assertNotIn("MySecretPassword123", "\n".join(logged.output))
        self.assertEqual(collector.return_info()["commands_sent"], [])

    def test_manage_users_check_mode_idempotent(self):
        """Check mode reports changed=False when user already matches switch state."""
        collector = ResultCollector()
        collector.set_basic_info(switch="192.0.2.10", check_mode=True, verbosity=4)

        class FakeNetConnect:
            def find_prompt(self, pattern=None):
                return "Switch#"

            def send_command(self, cmd, **kwargs):
                if "show user" in cmd:
                    return "User Name: netops\nPrivilege: admin\nStatus: enable\n"
                return ""

        user_entries = [
            {
                "name": "netops",
                "privilege": "admin",
                "password": "MySecretPassword123",
                "update_password": "on_create",
                "state": "present",
            },
        ]
        changed = manage_users(FakeNetConnect(), user_entries, collector, check_mode=True)
        self.assertFalse(changed)
        self.assertEqual(len(collector._steps), 0)

    def test_manage_users_check_mode_reports_planned_change(self):
        """Check mode reports changed=True when user does not match switch state."""
        collector = ResultCollector()
        collector.set_basic_info(switch="192.0.2.10", check_mode=True, verbosity=4)

        class FakeNetConnect:
            def find_prompt(self, pattern=None):
                return "Switch#"

            def send_command(self, cmd, **kwargs):
                if "show user" in cmd:
                    return "User Name: netops\nPrivilege: admin\nStatus: enable\n"
                return ""

        user_entries = [
            {
                "name": "netops",
                "privilege": "operator",
                "password": "MySecretPassword123",
                "state": "present",
            },
        ]
        changed = manage_users(FakeNetConnect(), user_entries, collector, check_mode=True)
        self.assertTrue(changed)
        self.assertEqual(len(collector._steps), 1)
        self.assertTrue(collector._steps[0]["changed"])
        self.assertEqual(collector.return_info()["commands_sent"], [])

    def test_manage_users_privilege_update_without_password(self):
        """Existing user privilege can be updated without password when update_password != always."""
        collector = ResultCollector()
        collector.set_basic_info(switch="192.0.2.10", check_mode=False, verbosity=4)

        class FakeNetConnect:
            def find_prompt(self, pattern=None):
                return "Switch#"

            def send_command(self, cmd, **kwargs):
                if "show user" in cmd:
                    return "User Name: netops\nPrivilege: admin\nStatus: enable\n"
                return ""

        user_entries = [
            {
                "name": "netops",
                "privilege": "operator",
                "update_password": "on_create",
                "state": "present",
            },
        ]
        changed = manage_users(FakeNetConnect(), user_entries, collector, check_mode=False)
        self.assertTrue(changed)
        self.assertEqual(len(collector._steps), 1)
        self.assertIn("user name netops privilege operator", collector._steps[0]["commands"][0])

    def test_manage_users_update_without_password_always_raises(self):
        """Existing user with update_password=always and no password raises ValueError."""
        collector = ResultCollector()
        user_entries = [
            {
                "name": "netops",
                "privilege": "admin",
                "update_password": "always",
                "state": "present",
            },
        ]
        with self.assertRaises(ValueError):
            manage_users(None, user_entries, collector, check_mode=True)

    def test_extract_user_entry_does_not_reuse_connection_password(self):
        """Top-level params must not fall back to the SSH login password."""
        top_level = _extract_user_entry(
            {"name": "netops", "password": "ssh-login-password", "user_password": None}
        )
        self.assertIsNone(top_level["password"])

        from_list = _extract_user_entry(
            {"name": "netops", "password": "list-password"}, from_users_list=True
        )
        self.assertEqual(from_list["password"], "list-password")

    def test_raise_on_cli_error_detects_prefixed_error(self):
        """Prefixed error lines were caught before the shared detector landed."""
        with self.assertRaisesRegex(ValueError, "Invalid parameter"):
            _raise_on_cli_error("Switch Error: Invalid parameter", "netops")

    def test_manage_users_raises_on_cli_error(self):
        """A rejected switch command fails the task instead of reporting success."""
        collector = ResultCollector()
        collector.set_basic_info(switch="192.0.2.10", check_mode=False)

        class FakeNetConnect:
            def find_prompt(self, pattern=None):
                return "Switch(config)#"

            def send_command(self, cmd, **kwargs):
                if "show user" in cmd:
                    return "User Name: netops\nPrivilege: admin\nStatus: enable\n"
                return (
                    "--------------------------------------------------^\n"
                    "Error: Invalid parameter. \n\nSwitch(config)#"
                )

        with self.assertRaisesRegex(ValueError, "Invalid parameter"):
            manage_users(
                FakeNetConnect(),
                [{"name": "netops", "privilege": "guest", "password": "pass1"}],
                collector,
            )

    def test_manage_users_deletion_preview_check_mode(self):
        """Check mode plans removal without sending commands."""
        collector = ResultCollector()
        collector.set_basic_info(switch="192.0.2.10", check_mode=True, verbosity=4)

        user_entries = [{"name": "old_user", "state": "absent"}]
        changed = manage_users(None, user_entries, collector, check_mode=True)
        self.assertTrue(changed)
        self.assertEqual(len(collector._steps), 1)
        self.assertTrue(collector._steps[0]["changed"])
        self.assertIn("no user name old_user", collector._steps[0]["commands"])
        self.assertEqual(collector.return_info()["commands_sent"], [])

    def test_manage_users_redacts_password_but_sends_original(self):
        password = "MySecretPassword123"
        command = f"user name netops privilege admin secret 0 {password}"
        collector = ResultCollector()
        collector.set_basic_info(switch="192.0.2.10", check_mode=False, verbosity=4)
        net_connect = object()

        with patch("plugins.modules.jetstream_user.send_command", side_effect=["", "", ""]) as send, self.assertLogs(
            "netmiko", level="INFO"
        ) as logged:
            changed = manage_users(
                net_connect,
                [{"name": "netops", "password": password}],
                collector,
            )

        self.assertTrue(changed)
        self.assertEqual(send.call_args_list[-1].kwargs["cmd"], command)
        result = collector.return_info()
        self.assertNotIn(password, repr(result))
        self.assertIn("<redacted>", repr(result))
        self.assertNotIn(password, "\n".join(logged.output))

    def test_invalid_username_length(self):
        collector = ResultCollector()
        user_entries = [{"name": "this_username_is_way_too_long_for_switch", "password": "pass"}]
        with self.assertRaises(ValueError):
            manage_users(None, user_entries, collector, check_mode=True)
    def test_idempotency_on_create(self):
        collector = ResultCollector()
        collector.set_basic_info(switch="192.0.2.10", check_mode=False)

        # Mock net_connect that returns existing users
        class FakeNetConnect:
            def find_prompt(self, pattern=None):
                return "Switch#"
            def send_command(self, cmd, **kwargs):
                if "show user" in cmd:
                    return "User Name: admin\nPrivilege: admin\nStatus: enable\n"
                return ""

        fake_conn = FakeNetConnect()
        user_entries = [
            {
                "name": "admin",
                "privilege": "admin",
                "password": "newpass",
                "update_password": "on_create",
                "state": "present",
            }
        ]
        changed = manage_users(fake_conn, user_entries, collector, check_mode=False)
        self.assertFalse(changed)
        self.assertEqual(len(collector._steps), 0)

    def test_password_required_on_create(self):
        collector = ResultCollector()
        user_entries = [{"name": "newuser", "privilege": "admin", "state": "present", "password": None}]
        with self.assertRaises(ValueError):
            manage_users(None, user_entries, collector, check_mode=True)

    def test_invalid_username_spaces(self):
        collector = ResultCollector()
        user_entries = [{"name": "bad user", "password": "pass"}]
        with self.assertRaises(ValueError):
            manage_users(None, user_entries, collector, check_mode=True)

    def test_run_module_check_mode_skips_config_mode(self):
        module = MagicMock()
        module.params = {
            "host": "192.0.2.10",
            "port": 22,
            "username": "admin",
            "password": "pw",
            "enable_password": "",
            "read_timeout": None,
            "name": "admin",
            "privilege": "admin",
            "password": "newpass",
            "password_type": "secret",
            "encryption_type": 0,
            "update_password": "on_create",
            "state": "present",
            "save_config": False,
            "users": [],
        }
        module.check_mode = True
        module._verbosity = 0

        conn = MagicMock()
        conn.__enter__.return_value = conn

        with patch(
            "plugins.modules.jetstream_user.build_device", return_value={}
        ), patch(
            "plugins.modules.jetstream_user.ConnectHandler", return_value=conn
        ), patch(
            "plugins.modules.jetstream_user.manage_users", return_value=False
        ):
            run_module(module)

        conn.config_mode.assert_not_called()
        module.exit_json.assert_called_once()


if __name__ == "__main__":
    unittest.main()
