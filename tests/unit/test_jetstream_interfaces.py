"""Unit tests for jetstream_interfaces idempotent diffing."""

import unittest
from unittest.mock import MagicMock, patch

from plugins.module_utils.collector import ResultCollector
from plugins.module_utils.interfaces.interface_classes import (
    InterfaceConfig,
    RunningConfigInterface,
    _port_id,
    diff_interface,
)
from plugins.module_utils.interfaces.interface_parsers import parse_running_config
from plugins.modules.jetstream_interfaces import (
    _validate_vlan_membership,
    configure_interface,
    run_module,
)


def _desired(overrides=None):
    """Return a full interface entry with the Ansible-applied defaults."""
    entry = {
        "name": "1/0/1",
        "port_type": "two-gigabitEthernet",
        "speed": None,
        "enabled": None,
        "description": None,
        "pvid": None,
        "vlans_untagged": [],
        "vlans_tagged": [],
        "vlans_disabled": [],
        "acceptable_frame_type": None,
    }
    if overrides:
        entry.update(overrides)
    return entry


class TestPortId(unittest.TestCase):
    def test_normalisation(self):
        self.assertEqual(_port_id("1/0/1"), "1/0/1")
        self.assertEqual(_port_id("Tw1/0/1"), "1/0/1")
        self.assertEqual(_port_id("Te1/0/25"), "1/0/25")
        self.assertEqual(_port_id("two-gigabitEthernet 1/0/1"), "1/0/1")


class TestDiffInterface(unittest.TestCase):
    def test_match_returns_none(self):
        desired = _desired({
            "speed": "auto",
            "enabled": True,
            "description": "Uplink",
            "pvid": 10,
            "vlans_untagged": [10],
            "vlans_tagged": [20, 30],
            "acceptable_frame_type": "all",
        })
        config = InterfaceConfig("Tw1/0/1", "Enable", "Auto", "Auto", "Disable", "Uplink")
        running = RunningConfigInterface(
            name="1/0/1",
            port_type="two-gigabitEthernet",
            description="Uplink",
            pvid=10,
            vlans_untagged=[10],
            vlans_tagged=[30, 20],  # order-insensitive
            acceptable_frame_type="all",
        )
        self.assertIsNone(diff_interface(desired, config, running))

    def test_drift_returns_exact_delta(self):
        desired = _desired({
            "speed": "1000",
            "enabled": False,
            "description": "Server Port",
            "pvid": 20,
            "vlans_untagged": [20],
            "vlans_tagged": [30],
            "vlans_disabled": [40],
            "acceptable_frame_type": "tagged",
        })
        config = InterfaceConfig("Tw1/0/1", "Enable", "Auto", "Auto", "Disable", "")
        running = RunningConfigInterface(
            name="1/0/1", port_type="two-gigabitEthernet", vlans_tagged=[40]
        )

        self.assertEqual(
            diff_interface(desired, config, running),
            {
                "name": "1/0/1",
                "port_type": "two-gigabitEthernet",
                "enabled": False,
                "speed": "1000",
                "description": "Server Port",
                "pvid": 20,
                "vlans_untagged": [20],
                "vlans_tagged": [30],
                "vlans_disabled": [40],
                "acceptable_frame_type": "tagged",
            },
        )

    def test_omitted_settings_are_not_managed(self):
        # Everything omitted (defaults only) -> nothing to change.
        desired = _desired()
        config = InterfaceConfig("Tw1/0/1", "Enable", "10G", "Auto", "Disable", "Uplink")
        running = RunningConfigInterface(
            name="1/0/1",
            port_type="two-gigabitEthernet",
            description="Uplink",
            pvid=10,
            vlans_untagged=[10],
            acceptable_frame_type="tagged",
        )
        self.assertIsNone(diff_interface(desired, config, running))

    def test_pvid_one_matches_omitted_running_config(self):
        desired = _desired({"pvid": 1})
        config = InterfaceConfig("Tw1/0/1", "Enable", "Auto", "Auto", "Disable", "")
        running = RunningConfigInterface(
            name="1/0/1", port_type="two-gigabitEthernet"
        )
        self.assertIsNone(diff_interface(desired, config, running))

    def test_vlan_membership_is_additive(self):
        desired = _desired({"vlans_tagged": [20]})
        config = InterfaceConfig("Tw1/0/1", "Enable", "Auto", "Auto", "Disable", "")
        running = RunningConfigInterface(
            name="1/0/1", port_type="two-gigabitEthernet", vlans_tagged=[11]
        )
        self.assertEqual(
            diff_interface(desired, config, running),
            {
                "name": "1/0/1",
                "port_type": "two-gigabitEthernet",
                "description": "",
                "vlans_tagged": [20],
            },
        )

        # The switch keeps 11 and adds 20; the second run must converge.
        running_after = RunningConfigInterface(
            name="1/0/1",
            port_type="two-gigabitEthernet",
            vlans_tagged=[11, 20],
        )
        self.assertIsNone(diff_interface(desired, config, running_after))

    def test_disabled_vlans_idempotency(self):
        config = InterfaceConfig("Tw1/0/1", "Enable", "Auto", "Auto", "Disable", "")
        running = RunningConfigInterface(
            name="1/0/1",
            port_type="two-gigabitEthernet",
            vlans_tagged=[10],
            vlans_untagged=[1],
        )
        # VLAN 20 is not in tagged or untagged -> already disabled.
        self.assertIsNone(
            diff_interface(_desired({"vlans_disabled": [20]}), config, running)
        )
        # VLAN 10 is in tagged, VLAN 20 is absent -> only 10 needs disabling.
        delta = diff_interface(
            _desired({"vlans_disabled": [10, 20]}), config, running
        )
        self.assertEqual(delta["vlans_disabled"], [10])

    def test_vlan1_untagged_is_implicit_when_no_interface_block(self):
        self.assertIsNone(
            diff_interface(_desired({"vlans_untagged": [1]}), running=None)
        )

    def test_vlan1_untagged_is_implicit_on_bare_interface(self):
        running = parse_running_config(
            "interface two-gigabitEthernet 1/0/1\n  spanning-tree\n"
        )[0]
        self.assertIsNone(
            diff_interface(_desired({"vlans_untagged": [1]}), running=running)
        )

    def test_vlan1_disabled_from_implicit_untagged(self):
        running = parse_running_config(
            "interface two-gigabitEthernet 1/0/1\n  spanning-tree\n"
        )[0]
        delta = diff_interface(_desired({"vlans_disabled": [1]}), running=running)
        self.assertEqual(delta["vlans_disabled"], [1])

    def test_disabled_vlans_default_port_vlan1(self):
        config = InterfaceConfig("Tw1/0/1", "Enable", "Auto", "Auto", "Disable", "")
        # running is None (default port with VLAN 1 untagged):
        # disabling non-1 VLANs is a no-op.
        self.assertIsNone(
            diff_interface(_desired({"vlans_disabled": [10, 20]}), config, None)
        )
        # disabling VLAN 1 triggers a change for VLAN 1 only.
        delta = diff_interface(_desired({"vlans_disabled": [1, 10]}), config, None)
        self.assertEqual(delta["vlans_disabled"], [1])

    def test_speed_normalisation(self):
        # Module token '10000' == switch display '10G'.
        desired = _desired({"speed": "10000"})
        config = InterfaceConfig("Te1/0/25", "Enable", "10G", "Full", "Disable", "")
        running = RunningConfigInterface(name="1/0/25", port_type="ten-gigabitEthernet")
        self.assertIsNone(diff_interface(desired, config, running))

        # '1000' vs 'Auto' differs.
        desired = _desired({"speed": "1000"})
        config = InterfaceConfig("Tw1/0/1", "Enable", "Auto", "Auto", "Disable", "")
        self.assertEqual(
            diff_interface(desired, config, running)["speed"], "1000"
        )

    def test_empty_description_clears(self):
        desired = _desired({"description": ""})
        config = InterfaceConfig("Tw1/0/1", "Enable", "Auto", "Auto", "Disable", "Old")
        running = RunningConfigInterface(name="1/0/1", port_type="two-gigabitEthernet", description="Old")
        delta = diff_interface(desired, config, running)
        self.assertIsNone(delta["description"])  # None -> 'no description'

    def test_default_pvid_is_unchanged_when_omitted_from_running_config(self):
        running = parse_running_config("interface two-gigabitEthernet 1/0/1\n")[0]
        self.assertIsNone(diff_interface(_desired({"pvid": 1}), running=running))
        self.assertEqual(diff_interface(_desired({"pvid": 10}), running=running)["pvid"], 10)

    def test_pvid_one_is_unchanged_when_interface_block_absent(self):
        # No interface block in running-config means VLAN 1; the switch never
        # prints `switchport pvid 1`, so this must not resend forever.
        self.assertIsNone(diff_interface(_desired({"pvid": 1}), running=None))
        self.assertEqual(diff_interface(_desired({"pvid": 10}), running=None)["pvid"], 10)


class TestConfigureInterface(unittest.TestCase):
    def test_switch_errors_stop_configuration(self):
        for error in ("Error: Bad command", "% Invalid input", "Incomplete command"):
            with self.subTest(error=error):
                collector = ResultCollector()
                collector.set_basic_info(switch="192.0.2.10")
                config = InterfaceConfig("Tw1/0/1", "Enable", "Auto", "Auto", "Disable")
                running = RunningConfigInterface(
            name="1/0/1", port_type="two-gigabitEthernet", vlans_tagged=[40]
        )
                conn = MagicMock()
                with patch("plugins.modules.jetstream_interfaces.ensure_global_config"), \
                     patch("plugins.modules.jetstream_interfaces.require_config_mode"), \
                     patch("plugins.modules.jetstream_interfaces.send_command",
                           side_effect=["", error]) as send:
                    with self.assertRaisesRegex(RuntimeError, "1/0/1.*speed 1000") as raised:
                        configure_interface(conn, _desired({"speed": "1000"}), config,
                                            running, collector, check_mode=False)
                self.assertIn(error, str(raised.exception))
                self.assertEqual(send.call_count, 2)
                conn.send_command_timing.assert_not_called()
                self.assertFalse(collector.changed)

    def test_error_on_exit_is_reported(self):
        collector = ResultCollector()
        collector.set_basic_info(switch="192.0.2.10")
        config = InterfaceConfig("Tw1/0/1", "Enable", "Auto", "Auto", "Disable")
        conn = MagicMock()
        conn.send_command_timing.return_value = "Error: Bad command"
        with patch("plugins.modules.jetstream_interfaces.ensure_global_config"), \
             patch("plugins.modules.jetstream_interfaces.require_config_mode"), \
             patch("plugins.modules.jetstream_interfaces.send_command", return_value=""):
            with self.assertRaisesRegex(RuntimeError, "exit.*Error: Bad command"):
                configure_interface(conn, _desired({"speed": "1000"}), config,
                                    None, collector, check_mode=False)

    def test_check_mode_match_is_unchanged(self):
        collector = ResultCollector()
        collector.set_basic_info(switch="192.0.2.10", check_mode=True)

        desired = _desired({"enabled": True})
        config = InterfaceConfig("Tw1/0/1", "Enable", "Auto", "Auto", "Disable", "")
        running = RunningConfigInterface(
            name="1/0/1", port_type="two-gigabitEthernet", vlans_tagged=[40]
        )

        configure_interface(None, desired, config, running, collector, check_mode=True)

        self.assertFalse(collector.changed)
        step = collector._steps[-1]
        self.assertFalse(step["changed"])
        self.assertEqual(step["commands"], [])

    def test_check_mode_minimal_drift(self):
        collector = ResultCollector()
        collector.set_basic_info(switch="192.0.2.10", check_mode=True)

        desired = _desired({"description": "New Desc"})
        config = InterfaceConfig("Tw1/0/1", "Enable", "Auto", "Auto", "Disable", "Old Desc")
        running = RunningConfigInterface(name="1/0/1", port_type="two-gigabitEthernet", description="Old Desc")

        configure_interface(None, desired, config, running, collector, check_mode=True)

        self.assertTrue(collector.changed)
        step = collector._steps[-1]
        self.assertTrue(step["changed"])
        self.assertEqual(
            step["commands"],
            [
                "interface two-gigabitEthernet 1/0/1",
                'description "New Desc"',
                "exit",
            ],
        )

    def test_check_mode_full_drift(self):
        collector = ResultCollector()
        collector.set_basic_info(switch="192.0.2.10", check_mode=True)

        desired = _desired({
            "name": "1/0/2",
            "speed": "1000",
            "enabled": False,
            "description": "Server Port",
            "pvid": 20,
            "vlans_untagged": [20],
            "vlans_tagged": [30],
            "vlans_disabled": [40],
            "acceptable_frame_type": "tagged",
        })
        config = InterfaceConfig("Tw1/0/2", "Enable", "Auto", "Auto", "Disable", "")
        running = RunningConfigInterface(
            name="1/0/2", port_type="two-gigabitEthernet", vlans_tagged=[40]
        )

        configure_interface(None, desired, config, running, collector, check_mode=True)

        step = collector._steps[-1]
        self.assertTrue(step["changed"])
        self.assertEqual(
            step["commands"],
            [
                "interface two-gigabitEthernet 1/0/2",
                "shutdown",
                "speed 1000",
                "switchport pvid 20",
                "switchport general allowed vlan 20 untagged",
                "switchport general allowed vlan 30 tagged",
                "no switchport general allowed vlan 40",
                "switchport acceptable frame tagged",
                'description "Server Port"',
                "exit",
            ],
        )

    def test_acceptable_frame_type_all_reset(self):
        collector = ResultCollector()
        collector.set_basic_info(switch="192.0.2.10", check_mode=True)

        desired = _desired({"acceptable_frame_type": "all"})
        config = InterfaceConfig("Tw1/0/1", "Enable", "Auto", "Auto", "Disable", "")
        running = RunningConfigInterface(name="1/0/1", port_type="two-gigabitEthernet", acceptable_frame_type="tagged")

        configure_interface(None, desired, config, running, collector, check_mode=True)

        step = collector._steps[-1]
        self.assertTrue(step["changed"])
        self.assertEqual(
            step["commands"],
            [
                "interface two-gigabitEthernet 1/0/1",
                "switchport acceptable frame all",
                "exit",
            ],
        )


class TestRunModule(unittest.TestCase):
    def test_missing_port_fails_before_any_configuration_in_both_modes(self):
        for check_mode in (False, True):
            with self.subTest(check_mode=check_mode):
                module = MagicMock()
                module.params = {"host": "192.0.2.10", "interfaces": [
                    _desired({"name": "1/0/1"}),
                    _desired({"name": "1/0/999", "acceptable_frame_type": "all"}),
                ]}
                module.check_mode = check_mode
                module._verbosity = 0
                config = InterfaceConfig("Tw1/0/1", "Enable", "Auto", "Auto", "Disable")
                with patch("plugins.modules.jetstream_interfaces.build_device", return_value={}), \
                     patch("plugins.modules.jetstream_interfaces.ConnectHandler"), \
                     patch("plugins.modules.jetstream_interfaces.get_interface_configuration",
                           return_value=[config]), \
                     patch("plugins.modules.jetstream_interfaces.get_running_config", return_value=[]), \
                     patch("plugins.modules.jetstream_interfaces.configure_interface") as configure:
                    with self.assertRaisesRegex(RuntimeError, "1/0/999"):
                        run_module(module)
                configure.assert_not_called()
                module.exit_json.assert_not_called()

    def test_check_mode_skips_config_mode(self):
        module = MagicMock()
        module.params = {"host": "192.0.2.10", "interfaces": []}
        module.check_mode = True
        module._verbosity = 0

        conn = MagicMock()
        conn.__enter__.return_value = conn

        with patch(
            "plugins.modules.jetstream_interfaces.build_device", return_value={}
        ), patch(
            "plugins.modules.jetstream_interfaces.ConnectHandler",
            return_value=conn,
        ), patch(
            "plugins.modules.jetstream_interfaces.get_interface_configuration",
            return_value=[],
        ), patch(
            "plugins.modules.jetstream_interfaces.get_running_config",
            return_value=[],
        ):
            run_module(module)

        conn.config_mode.assert_not_called()
        module.exit_json.assert_called_once()

    def test_unreadable_running_config_fails_before_any_configuration(self):
        module = MagicMock()
        module.params = {"host": "192.0.2.10", "interfaces": [_desired({"name": "1/0/1"})]}
        module.check_mode = False
        module._verbosity = 0
        config = InterfaceConfig("Tw1/0/1", "Enable", "Auto", "Auto", "Disable")
        with patch("plugins.modules.jetstream_interfaces.build_device", return_value={}), \
             patch("plugins.modules.jetstream_interfaces.ConnectHandler"), \
             patch("plugins.modules.jetstream_interfaces.get_interface_configuration",
                   return_value=[config]), \
             patch("plugins.modules.jetstream_interfaces.get_running_config", return_value=[]), \
             patch("plugins.modules.jetstream_interfaces.configure_interface") as configure:
            with self.assertRaisesRegex(RuntimeError, "refusing to apply changes"):
                run_module(module)
        configure.assert_not_called()
        module.exit_json.assert_not_called()

    def test_empty_interfaces_skips_connection(self):
        module = MagicMock()
        module.params = {"host": "192.0.2.10", "interfaces": []}
        module.check_mode = False
        module._verbosity = 0

        with patch("plugins.modules.jetstream_interfaces.build_device", return_value={}), \
             patch("plugins.modules.jetstream_interfaces.ConnectHandler") as connect:
            run_module(module)

        connect.assert_not_called()
        module.exit_json.assert_called_once()
        self.assertFalse(module.exit_json.call_args.kwargs["changed"])

    def test_duplicate_vlan_in_one_category_fails_before_connecting(self):
        module = MagicMock()
        module.params = {"host": "192.0.2.10", "interfaces": [
            _desired({"vlans_tagged": [20, 20]}),
        ]}

        with patch("plugins.modules.jetstream_interfaces.build_device") as build, \
             patch("plugins.modules.jetstream_interfaces.ConnectHandler") as connect:
            with self.assertRaisesRegex(
                ValueError, "VLAN 20 is listed twice in vlans_tagged"
            ):
                run_module(module)

        build.assert_not_called()
        connect.assert_not_called()
        module.exit_json.assert_not_called()

    def test_vlan_in_two_categories_fails_before_connecting(self):
        for first, second in (
            ("vlans_untagged", "vlans_tagged"),
            ("vlans_untagged", "vlans_disabled"),
            ("vlans_tagged", "vlans_disabled"),
        ):
            with self.subTest(first=first, second=second):
                module = MagicMock()
                module.params = {"host": "192.0.2.10", "interfaces": [
                    _desired({first: [110], second: [110]}),
                ]}

                with patch("plugins.modules.jetstream_interfaces.build_device") as build, \
                     patch("plugins.modules.jetstream_interfaces.ConnectHandler") as connect:
                    with self.assertRaisesRegex(
                        ValueError,
                        f"VLAN 110 is listed in both {first} and {second}",
                    ):
                        run_module(module)

                build.assert_not_called()
                connect.assert_not_called()
                module.exit_json.assert_not_called()

    def test_vlan_validation_accepts_distinct_vlans(self):
        _validate_vlan_membership(_desired({
            "vlans_untagged": [10],
            "vlans_tagged": [20, 30],
            "vlans_disabled": [40],
        }))


if __name__ == "__main__":
    unittest.main()
