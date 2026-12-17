"""Unit tests for jetstream_static_routes and static_routes module_utils."""

from unittest.mock import MagicMock, patch

import pytest

from plugins.module_utils.collector import ResultCollector
from plugins.module_utils.static_routes.static_route_builder import (
    build_static_route_delta,
)
from plugins.module_utils.static_routes.static_route_parsers import (
    get_current_static_routes,
    parse_running_config_static_routes,
)
from plugins.modules import jetstream_static_routes as mod


RUNNING_CONFIG_SAMPLE = """
!
hostname "switch-01"
!
ip route 0.0.0.0 0.0.0.0 10.10.10.1
ip route 192.168.20.0 255.255.255.0 10.10.10.2 155
!
interface vlan 1
 ip address 10.10.10.10 255.255.255.0
!
"""


class TestStaticRouteParsers:
    def test_parse_running_config_static_routes(self):
        parsed = parse_running_config_static_routes(RUNNING_CONFIG_SAMPLE)
        assert parsed == [
            {
                "destination": "0.0.0.0",
                "mask": "0.0.0.0",
                "gateway": "10.10.10.1",
                "distance": None,
            },
            {
                "destination": "192.168.20.0",
                "mask": "255.255.255.0",
                "gateway": "10.10.10.2",
                "distance": 155,
            },
        ]

    def test_parse_empty_output(self):
        assert parse_running_config_static_routes("") == []

    def test_parse_ignores_invalid_ipv4_addresses(self):
        output = (
            "ip route 999.999.999.999 255.255.255.0 10.10.10.2\n"
            "ip route 0.0.0.0 0.0.0.0 10.10.10.1\n"
        )
        assert parse_running_config_static_routes(output) == [
            {
                "destination": "0.0.0.0",
                "mask": "0.0.0.0",
                "gateway": "10.10.10.1",
                "distance": None,
            }
        ]

    def test_get_current_static_routes_queries_view(self):
        net_connect = MagicMock()
        with patch(
            "plugins.module_utils.static_routes.static_route_parsers.send_command",
            return_value=RUNNING_CONFIG_SAMPLE,
        ) as mock_send:
            routes = get_current_static_routes(net_connect)

        mock_send.assert_called_once()
        assert net_connect is mock_send.call_args[0][0]
        assert routes[0]["gateway"] == "10.10.10.1"

    def test_get_current_static_routes_accepts_no_routes(self):
        net_connect = MagicMock()
        with patch(
            "plugins.module_utils.static_routes.static_route_parsers.send_command",
            return_value='!\nhostname "switch-01"\n!\n',
        ):
            assert get_current_static_routes(net_connect) == []

    def test_get_current_static_routes_refuses_empty_read(self):
        net_connect = MagicMock()
        with patch(
            "plugins.module_utils.static_routes.static_route_parsers.send_command",
            return_value="",
        ):
            with pytest.raises(RuntimeError, match="refusing to apply changes"):
                get_current_static_routes(net_connect)


class TestStaticRouteBuilder:
    def test_add_route_without_distance(self):
        route = {
            "destination": "0.0.0.0",
            "mask": "0.0.0.0",
            "gateway": "10.10.10.1",
            "distance": None,
            "state": "present",
        }
        assert build_static_route_delta(route, current_routes=[]) == [
            "ip route 0.0.0.0 0.0.0.0 10.10.10.1"
        ]

    def test_add_route_with_distance(self):
        route = {
            "destination": "192.168.20.0",
            "mask": "255.255.255.0",
            "gateway": "10.10.10.2",
            "distance": 155,
            "state": "present",
        }
        assert build_static_route_delta(route, current_routes=[]) == [
            "ip route 192.168.20.0 255.255.255.0 10.10.10.2 155"
        ]

    def test_add_route_with_default_distance_omits_distance(self):
        route = {
            "destination": "192.168.20.0",
            "mask": "255.255.255.0",
            "gateway": "10.10.10.2",
            "distance": 1,
            "state": "present",
        }
        assert build_static_route_delta(route, current_routes=[]) == [
            "ip route 192.168.20.0 255.255.255.0 10.10.10.2"
        ]

    def test_present_route_already_in_sync(self):
        current = [
            {
                "destination": "0.0.0.0",
                "mask": "0.0.0.0",
                "gateway": "10.10.10.1",
                "distance": None,
            }
        ]
        route = {
            "destination": "0.0.0.0",
            "mask": "0.0.0.0",
            "gateway": "10.10.10.1",
            "distance": None,
            "state": "present",
        }
        assert build_static_route_delta(route, current_routes=current) is None

    def test_present_route_distance_one_matches_default(self):
        # The switch omits the default distance (1) from running-config.
        current = [
            {
                "destination": "192.168.20.0",
                "mask": "255.255.255.0",
                "gateway": "10.10.10.2",
                "distance": None,
            }
        ]
        route = {
            "destination": "192.168.20.0",
            "mask": "255.255.255.0",
            "gateway": "10.10.10.2",
            "distance": 1,
            "state": "present",
        }
        assert build_static_route_delta(route, current_routes=current) is None

    def test_present_route_updates_distance(self):
        current = [
            {
                "destination": "192.168.20.0",
                "mask": "255.255.255.0",
                "gateway": "10.10.10.2",
                "distance": 100,
            }
        ]
        route = {
            "destination": "192.168.20.0",
            "mask": "255.255.255.0",
            "gateway": "10.10.10.2",
            "distance": 155,
            "state": "present",
        }
        assert build_static_route_delta(route, current_routes=current) == [
            "no ip route 192.168.20.0 255.255.255.0 10.10.10.2",
            "ip route 192.168.20.0 255.255.255.0 10.10.10.2 155",
        ]

    def test_present_route_updates_distance_from_default(self):
        # Parsed ``None`` means the route sits at the default distance (1); a
        # different desired distance removes it without a distance and re-adds it.
        current = [
            {
                "destination": "192.168.20.0",
                "mask": "255.255.255.0",
                "gateway": "10.10.10.2",
                "distance": None,
            }
        ]
        route = {
            "destination": "192.168.20.0",
            "mask": "255.255.255.0",
            "gateway": "10.10.10.2",
            "distance": 2,
            "state": "present",
        }
        assert build_static_route_delta(route, current_routes=current) == [
            "no ip route 192.168.20.0 255.255.255.0 10.10.10.2",
            "ip route 192.168.20.0 255.255.255.0 10.10.10.2 2",
        ]

    def test_present_route_updates_distance_to_default(self):
        current = [
            {
                "destination": "192.168.20.0",
                "mask": "255.255.255.0",
                "gateway": "10.10.10.2",
                "distance": 2,
            }
        ]
        route = {
            "destination": "192.168.20.0",
            "mask": "255.255.255.0",
            "gateway": "10.10.10.2",
            "distance": 1,
            "state": "present",
        }
        assert build_static_route_delta(route, current_routes=current) == [
            "no ip route 192.168.20.0 255.255.255.0 10.10.10.2",
            "ip route 192.168.20.0 255.255.255.0 10.10.10.2",
        ]

    def test_present_route_zero_distance_is_not_default(self):
        # Only a *missing* distance means the default; a parsed ``0`` does not.
        current = [
            {
                "destination": "192.168.20.0",
                "mask": "255.255.255.0",
                "gateway": "10.10.10.2",
                "distance": 0,
            }
        ]
        route = {
            "destination": "192.168.20.0",
            "mask": "255.255.255.0",
            "gateway": "10.10.10.2",
            "distance": 1,
            "state": "present",
        }
        assert build_static_route_delta(route, current_routes=current) == [
            "no ip route 192.168.20.0 255.255.255.0 10.10.10.2",
            "ip route 192.168.20.0 255.255.255.0 10.10.10.2",
        ]

    def test_absent_route_removes_existing(self):
        current = [
            {
                "destination": "0.0.0.0",
                "mask": "0.0.0.0",
                "gateway": "10.10.10.1",
                "distance": None,
            }
        ]
        route = {
            "destination": "0.0.0.0",
            "mask": "0.0.0.0",
            "gateway": "10.10.10.1",
            "state": "absent",
        }
        assert build_static_route_delta(route, current_routes=current) == [
            "no ip route 0.0.0.0 0.0.0.0 10.10.10.1"
        ]

    def test_absent_route_omits_distance(self):
        current = [
            {
                "destination": "198.51.100.0",
                "mask": "255.255.255.0",
                "gateway": "10.10.10.2",
                "distance": 155,
            }
        ]
        route = {
            "destination": "198.51.100.0",
            "mask": "255.255.255.0",
            "gateway": "10.10.10.2",
            "state": "absent",
        }
        assert build_static_route_delta(route, current_routes=current) == [
            "no ip route 198.51.100.0 255.255.255.0 10.10.10.2"
        ]

    def test_absent_route_already_missing(self):
        route = {
            "destination": "0.0.0.0",
            "mask": "0.0.0.0",
            "gateway": "10.10.10.1",
            "state": "absent",
        }
        assert build_static_route_delta(route, current_routes=[]) is None

    @pytest.mark.parametrize("bad_distance", [0, -1, 256])
    def test_invalid_distance_raises(self, bad_distance):
        route = {
            "destination": "0.0.0.0",
            "mask": "0.0.0.0",
            "gateway": "10.10.10.1",
            "distance": bad_distance,
            "state": "present",
        }
        with pytest.raises(ValueError, match="between 1 and 255"):
            build_static_route_delta(route, current_routes=[])


class TestStaticRouteModule:
    def test_configure_static_route_check_mode(self):
        net_connect = MagicMock()
        collector = ResultCollector()
        route = {
            "destination": "0.0.0.0",
            "mask": "0.0.0.0",
            "gateway": "10.10.10.1",
            "distance": None,
            "state": "present",
        }
        mod.configure_static_route(
            net_connect, route, collector, check_mode=True, current_routes=[]
        )
        result = collector.return_info()
        assert result["changed"] is True
        step = result["steps"][0]
        assert step["name"] == "configure_static_route:0.0.0.0/0.0.0.0->10.10.10.1"
        assert step["changed"] is True
        net_connect.send_command.assert_not_called()

    def test_configure_static_route_already_in_sync(self):
        net_connect = MagicMock()
        collector = ResultCollector()
        route = {
            "destination": "0.0.0.0",
            "mask": "0.0.0.0",
            "gateway": "10.10.10.1",
            "distance": None,
            "state": "present",
        }
        current = [dict(route, distance=None)]
        mod.configure_static_route(
            net_connect, route, collector, check_mode=False, current_routes=current
        )
        result = collector.return_info()
        assert result["changed"] is False
        assert result["steps"][0]["changed"] is False
        net_connect.send_command.assert_not_called()

    def test_configure_static_route_distance_one_matches_default(self):
        # Reported scenario: route already at the switch default distance (no
        # number printed); requesting ``distance: 1`` must not reconfigure it.
        net_connect = MagicMock()
        collector = ResultCollector()
        collector.set_basic_info(switch="192.0.2.10", check_mode=False, verbosity=3)
        route = {
            "destination": "0.0.0.0",
            "mask": "0.0.0.0",
            "gateway": "10.10.10.1",
            "distance": 1,
            "state": "present",
        }
        current = [dict(route, distance=None)]
        with patch.object(mod, "send_command") as mock_send, patch.object(
            mod, "ensure_global_config"
        ):
            mod.configure_static_route(
                net_connect, route, collector, check_mode=False, current_routes=current
            )
        result = collector.return_info()
        assert result["changed"] is False
        assert result["steps"][0]["changed"] is False
        assert result["steps"][0]["commands"] == []
        mock_send.assert_not_called()

    def test_configure_static_route_raises_on_rejected_command(self):
        net_connect = MagicMock()
        collector = ResultCollector()
        route = {
            "destination": "0.0.0.0",
            "mask": "0.0.0.0",
            "gateway": "10.10.10.300",
            "distance": None,
            "state": "present",
        }
        with patch.object(mod, "ensure_global_config"), patch.object(
            mod, "send_command", return_value="Invalid input: 10.10.10.300"
        ):
            with pytest.raises(RuntimeError, match="failed"):
                mod.configure_static_route(
                    net_connect, route, collector, check_mode=False, current_routes=[]
                )

    def test_configure_static_route_records_partial_commands(self):
        net_connect = MagicMock()
        collector = ResultCollector()
        collector.set_basic_info(switch="192.0.2.10", check_mode=False, verbosity=4)
        route = {
            "destination": "192.168.20.0",
            "mask": "255.255.255.0",
            "gateway": "10.10.10.2",
            "distance": 155,
            "state": "present",
        }
        current = [dict(route, distance=100)]
        with patch.object(mod, "ensure_global_config"), patch.object(
            mod, "send_command", side_effect=["", "Invalid input: 10.10.10.2"]
        ):
            with pytest.raises(RuntimeError, match="failed"):
                mod.configure_static_route(
                    net_connect,
                    route,
                    collector,
                    check_mode=False,
                    current_routes=current,
                )

        result = collector.return_info()
        assert result["changed"] is True
        assert result["commands_sent"] == [
            "no ip route 192.168.20.0 255.255.255.0 10.10.10.2"
        ]

    def test_run_module_rejects_bad_distance_before_connecting(self):
        fake_module = MagicMock()
        fake_module.params = {
            "host": "192.168.0.1",
            "port": 22,
            "username": "admin",
            "password": "secret",
            "enable_password": "",
            "routes": [
                {
                    "destination": "0.0.0.0",
                    "mask": "0.0.0.0",
                    "gateway": "10.10.10.1",
                    "distance": 0,
                    "state": "present",
                }
            ],
        }
        fake_module.check_mode = False
        fake_module._verbosity = 0

        with patch.object(mod, "ConnectHandler") as mock_connect, patch.object(
            mod, "build_device", return_value={}
        ):
            with pytest.raises(ValueError, match="between 1 and 255"):
                mod.run_module(fake_module)

        mock_connect.assert_not_called()

    def test_run_module_rejects_duplicate_route_before_connecting(self):
        fake_module = MagicMock()
        route = {
            "destination": "0.0.0.0",
            "mask": "0.0.0.0",
            "gateway": "10.10.10.1",
            "distance": None,
            "state": "present",
        }
        fake_module.params = {
            "host": "192.168.0.1",
            "port": 22,
            "username": "admin",
            "password": "secret",
            "enable_password": "",
            "routes": [route, dict(route, distance=155)],
        }
        fake_module.check_mode = False
        fake_module._verbosity = 0

        with patch.object(mod, "ConnectHandler") as mock_connect, patch.object(
            mod, "build_device", return_value={}
        ):
            with pytest.raises(ValueError, match="Duplicate static route"):
                mod.run_module(fake_module)

        mock_connect.assert_not_called()

    def test_configure_static_route_applies_command(self):
        net_connect = MagicMock()
        collector = ResultCollector()
        route = {
            "destination": "0.0.0.0",
            "mask": "0.0.0.0",
            "gateway": "10.10.10.1",
            "distance": 155,
            "state": "present",
        }
        with patch.object(mod, "ensure_global_config") as mock_global, patch.object(
            mod, "send_command", return_value=""
        ) as mock_send:
            mod.configure_static_route(
                net_connect, route, collector, check_mode=False, current_routes=[]
            )

        mock_global.assert_called_once_with(net_connect)
        mock_send.assert_called_once()
        assert mock_send.call_args[0][1] == "ip route 0.0.0.0 0.0.0.0 10.10.10.1 155"
        result = collector.return_info()
        assert result["changed"] is True

    def test_run_module_empty_routes(self):
        fake_module = MagicMock()
        fake_module.params = {
            "host": "192.168.0.1",
            "port": 22,
            "username": "admin",
            "password": "secret",
            "enable_password": "",
            "routes": [],
        }
        fake_module.check_mode = False
        fake_module._verbosity = 0

        with patch.object(mod, "ConnectHandler") as mock_connect:
            mod.run_module(fake_module)

        mock_connect.assert_not_called()
        fake_module.exit_json.assert_called_once()
        assert fake_module.exit_json.call_args.kwargs["changed"] is False
