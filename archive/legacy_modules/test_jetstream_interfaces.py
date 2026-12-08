import re
import unittest
import unittest.mock as mock

from netmiko.exceptions import ReadTimeout

from plugins.module_utils.collector import ResultCollector
from plugins.module_utils.config_mode import INTERFACE_CONFIG_PROMPT
from plugins.module_utils.interfaces.interface_builder import build_commands, _port_name
from plugins.module_utils.interfaces.interface_classes import (
    InterfaceConfig,
    RunningConfigInterface,
    diff_interface,
)
from plugins.modules.jetstream_interfaces import configure_interface, run_module


class TestJetstreamInterfaces(unittest.TestCase):
    def test_port_name(self):
        self.assertEqual(_port_name("1/0/1"), "gigabitEthernet 1/0/1")
        self.assertEqual(_port_name("1/0/1", "te"), "ten-gigabitEthernet 1/0/1")
        self.assertEqual(_port_name("fastEthernet 1/0/2"), "fastEthernet 1/0/2")
        with self.assertRaises(ValueError):
            _port_name("1/0/1", "invalid_type")

    def test_build_commands(self):
        iface = {
            "name": "1/0/5",
            "description": "Uplink",
            "enabled": True,
            "speed": "1000",
            "pvid": 100,
            "vlans_untagged": [100],
            "vlans_tagged": [200, 300],
        }
        cmds = build_commands(iface)
        self.assertEqual(cmds[0], "interface gigabitEthernet 1/0/5")
        self.assertIn("description Uplink", cmds)
        self.assertIn("no shutdown", cmds)
        self.assertIn("speed 1000", cmds)
        self.assertIn("switchport pvid 100", cmds)
        self.assertIn("switchport general allowed vlan 100 untagged", cmds)
        self.assertIn("switchport general allowed vlan 200,300 tagged", cmds)
        self.assertEqual(cmds[-1], "exit")

    def test_build_commands_acceptable_frame_type(self):
        tagged = build_commands({"name": "1/0/1", "acceptable_frame_type": "tagged"})
        self.assertIn("switchport acceptable frame tagged", tagged)

        all_frames = build_commands({"name": "1/0/1", "acceptable_frame_type": "all"})
        self.assertIn("switchport acceptable frame all", all_frames)

        omitted = build_commands({"name": "1/0/1"})
        self.assertTrue(
            all("acceptable-frame-type" not in c for c in omitted)
        )

    def test_configure_interface_check_mode(self):
        collector = ResultCollector()
        collector.set_basic_info(switch="192.0.2.10", check_mode=True)

        iface = {
            "name": "1/0/8",
            "enabled": False,
        }
        configure_interface(None, iface, collector, check_mode=True)

        step = collector._steps[-1]
        self.assertTrue(step["changed"])
        self.assertIn("shutdown", step["commands"])
        self.assertEqual(step["name"], "configure_interface:1/0/8")

    def test_configure_interface_live_mode_mock(self):
        collector = ResultCollector()
        collector.set_basic_info(switch="192.0.2.10", check_mode=False)

        fake_conn = mock.MagicMock()
        fake_conn.send_command_timing.return_value = ""
        fake_conn.find_prompt.side_effect = [
            "switch(config)#",      # ensure_global_config
            "switch(config-if)#",   # after entering the interface
        ]

        iface = {
            "name": "1/0/1",
            "description": "Server Port",
        }
        with mock.patch("plugins.modules.jetstream_interfaces.send_command", return_value=""):
            configure_interface(fake_conn, iface, collector, check_mode=False)

        self.assertTrue(collector.changed)
        step = collector._steps[-1]
        self.assertTrue(step["changed"])
        self.assertIn("interface gigabitEthernet 1/0/1", step["commands"])

    def test_configure_interface_waits_for_interface_prompt(self):
        collector = ResultCollector()
        collector.set_basic_info(switch="192.0.2.10", check_mode=False)

        global_prompt = "test-switch-01-smo5x(config)#"
        interface_prompt = "test-switch-01-smo5x(config-if)#"
        current_prompt = global_prompt

        conn = mock.MagicMock()

        def find_prompt(**kwargs):
            return current_prompt

        def send_command(command_string, expect_string, **kwargs):
            nonlocal current_prompt
            if (
                command_string.startswith("interface ")
                and expect_string == INTERFACE_CONFIG_PROMPT
            ):
                current_prompt = interface_prompt
            return ""

        conn.find_prompt.side_effect = find_prompt
        conn.send_command.side_effect = send_command
        conn.send_command_timing.return_value = ""

        iface = {
            "name": "1/0/1",
            "description": "Server Port",
        }
        config = InterfaceConfig(
            "Tw1/0/1", "Enable", "Auto", "Auto", "Disable", "Old description"
        )
        running = RunningConfigInterface(
            name="1/0/1",
            port_type="gigabitEthernet",
            description="Old description",
        )

        configure_interface(
            conn,
            iface,
            collector,
            check_mode=False,
            config=config,
            running=running,
        )

        self.assertTrue(collector.changed)
        self.assertEqual(current_prompt, interface_prompt)

    def test_noop_sends_nothing(self):
        collector = ResultCollector()
        collector.set_basic_info(switch="192.0.2.10", check_mode=False)

        iface = {
            "name": "1/0/1",
            "port_type": "gigabitEthernet",
            "speed": None,
            "enabled": None,
            "description": None,
            "pvid": None,
            "vlans_untagged": [],
            "vlans_tagged": [],
            "vlans_disabled": [],
            "acceptable_frame_type": "all",
        }
        config = InterfaceConfig("Tw1/0/1", "Enable", "Auto", "Auto", "Disable", "")
        running = RunningConfigInterface(
            name="1/0/1", port_type="gigabitEthernet"
        )

        configure_interface(
            None, iface, collector, check_mode=False, config=config, running=running
        )

        step = collector._steps[-1]
        self.assertFalse(step["changed"])
        self.assertEqual(step["commands"], [])

    def test_run_module_check_mode_skips_config_mode(self):
        module = mock.MagicMock()
        module.params = {
            "host": "192.0.2.10",
            "port": 22,
            "username": "admin",
            "password": "pw",
            "enable_password": "",
            "read_timeout": None,
            "interfaces": [
                {
                    "name": "1/0/1",
                    "port_type": "gigabitEthernet",
                    "speed": None,
                    "enabled": None,
                    "description": None,
                    "pvid": None,
                    "vlans_untagged": [],
                    "vlans_tagged": [],
                    "vlans_disabled": [],
                    "acceptable_frame_type": "all",
                }
            ],
        }
        module.check_mode = True
        module._verbosity = 0

        conn = mock.MagicMock()
        conn.__enter__.return_value = conn
        config = InterfaceConfig("Tw1/0/1", "Enable", "Auto", "Auto", "Disable", "")
        running = RunningConfigInterface(
            name="1/0/1", port_type="gigabitEthernet"
        )

        with mock.patch(
            "plugins.modules.jetstream_interfaces.ConnectHandler", return_value=conn
        ), mock.patch(
            "plugins.modules.jetstream_interfaces.get_interface_configuration",
            return_value=[config],
        ), mock.patch(
            "plugins.modules.jetstream_interfaces.get_running_config",
            return_value=[running],
        ):
            run_module(module)

        conn.config_mode.assert_not_called()
        module.exit_json.assert_called_once()

    def test_run_module_matches_config_mode_prompt(self):
        module = mock.MagicMock()
        module.params = {
            "host": "192.0.2.10",
            "port": 22,
            "username": "admin",
            "password": "pw",
            "enable_password": "",
            "read_timeout": None,
            "interfaces": [
                {
                    "name": "1/0/1",
                    "port_type": "gigabitEthernet",
                    "speed": None,
                    "enabled": None,
                    "description": "TestGiGE",
                    "pvid": None,
                    "vlans_untagged": [],
                    "vlans_tagged": [],
                    "vlans_disabled": [],
                    "acceptable_frame_type": "all",
                }
            ],
        }
        module.check_mode = False
        module._verbosity = 0

        base_prompt = "test-switch-01-samnvm"
        config_prompt = "test-switch-01-samnv(config)#"
        conn = mock.MagicMock()
        conn.base_prompt = base_prompt

        def config_mode(pattern=""):
            if not re.search(pattern or re.escape(base_prompt), config_prompt):
                raise ReadTimeout("Timed out waiting for config-mode prompt")

        conn.config_mode.side_effect = config_mode
        conn.__enter__.return_value = conn
        config = InterfaceConfig(
            "Tw1/0/1", "Enable", "Auto", "Auto", "Disable", "TestGiGE"
        )
        running = RunningConfigInterface(
            name="1/0/1", port_type="gigabitEthernet", description="TestGiGE"
        )

        with mock.patch(
            "plugins.modules.jetstream_interfaces.ConnectHandler", return_value=conn
        ), mock.patch(
            "plugins.modules.jetstream_interfaces.get_interface_configuration",
            return_value=[config],
        ), mock.patch(
            "plugins.modules.jetstream_interfaces.get_running_config",
            return_value=[running],
        ):
            run_module(module)

        module.exit_json.assert_called_once()
        self.assertIs(module.exit_json.call_args.kwargs["changed"], False)


class TestDiffInterfacePortType(unittest.TestCase):
    """diff_interface must use the hardware port_type from running config."""

    def _running(self, port_type="two-gigabitEthernet"):
        return RunningConfigInterface(name="1/0/1", port_type=port_type)

    def test_running_port_type_wins_over_default(self):
        """When port_type is omitted/defaulted in the playbook, diff_interface
        must use the type from running-config — not the Ansible default
        'gigabitEthernet' — so the ``interface`` command targets the right
        hardware type (regression: 'Pattern not detected: config-if')."""
        # Simulate what Ansible injects when port_type is not set by the user.
        desired = {
            "name": "1/0/1",
            "port_type": "gigabitEthernet",  # Ansible default
            "description": "NoPortType",
            "speed": None,
            "enabled": None,
            "pvid": None,
            "vlans_untagged": [],
            "vlans_tagged": [],
            "vlans_disabled": [],
            "acceptable_frame_type": "all",
        }
        running = self._running(port_type="two-gigabitEthernet")
        delta = diff_interface(desired, config=None, running=running)
        # The delta must carry the hardware type, not the Ansible default.
        self.assertIsNotNone(delta)
        self.assertEqual(delta.get("port_type"), "two-gigabitEthernet")

    def test_running_port_type_wins_even_when_explicit(self):
        """Even if the caller explicitly writes port_type: gigabitEthernet, the
        hardware type from running-config takes precedence — so we never send
        a command the switch cannot accept."""
        desired = {
            "name": "1/0/1",
            "port_type": "gigabitEthernet",
            "description": "changed",
            "speed": None,
            "enabled": None,
            "pvid": None,
            "vlans_untagged": [],
            "vlans_tagged": [],
            "vlans_disabled": [],
            "acceptable_frame_type": "all",
        }
        running = self._running(port_type="ten-gigabitEthernet")
        delta = diff_interface(desired, config=None, running=running)
        self.assertIsNotNone(delta)
        self.assertEqual(delta.get("port_type"), "ten-gigabitEthernet")

    def test_fallback_to_desired_when_no_running(self):
        """When running-config is unavailable, the desired port_type is used."""
        desired = {
            "name": "1/0/1",
            "port_type": "ten-gigabitEthernet",
            "description": "changed",
        }
        delta = diff_interface(desired, config=None, running=None)
        self.assertIsNotNone(delta)
        self.assertEqual(delta.get("port_type"), "ten-gigabitEthernet")

    def test_build_commands_uses_running_port_type(self):
        """End-to-end: diff_interface + build_commands emits the correct
        ``interface <hardware-type> <port>`` command."""
        from plugins.module_utils.interfaces.interface_builder import build_commands
        desired = {
            "name": "1/0/3",
            "port_type": "gigabitEthernet",  # Ansible default
            "description": "Test",
            "speed": None,
            "enabled": None,
            "pvid": None,
            "vlans_untagged": [],
            "vlans_tagged": [],
            "vlans_disabled": [],
            "acceptable_frame_type": "all",
        }
        running = self._running(port_type="two-gigabitEthernet")
        delta = diff_interface(desired, config=None, running=running)
        self.assertIsNotNone(delta)
        cmds = build_commands(delta)
        self.assertEqual(cmds[0], "interface two-gigabitEthernet 1/0/3")


if __name__ == "__main__":
    unittest.main()
