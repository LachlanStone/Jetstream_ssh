"""Tests for the shared CLI error detector."""

import pytest

from plugins.module_utils.cli_errors import find_cli_error


@pytest.mark.parametrize(
    "output",
    [
        "Error: invalid gateway\n",
        "% Error: command not found\n",
        "Invalid input: 10.10.10.300\n",
        "Incomplete command.\n",
        "Operation failed. This group already exists\n",
        "some echo\n  Error: VLAN 999 does not exist\n",
    ],
)
def test_detects_rejection(output):
    assert find_cli_error(output) is not None


@pytest.mark.parametrize(
    "output",
    [
        "",
        None,
        "ip route 0.0.0.0 0.0.0.0 10.10.10.1\n",
        "hostname \"switch-01\"\n",
        "errors are not reported here\n",
    ],
)
def test_accepts_success(output):
    assert find_cli_error(output) is None


def test_returns_the_offending_line():
    assert (
        find_cli_error("ok\nOperation failed. Route table is full\nmore\n")
        == "Operation failed. Route table is full"
    )
