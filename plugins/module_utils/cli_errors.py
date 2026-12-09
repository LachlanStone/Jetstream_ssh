"""Detect CLI error text the switch prints without failing the session."""

import re

# The switch prints a rejected command and returns to the prompt, so Netmiko
# does not raise. Phrasings observed on JetStream:
#   "Error: ...", "% Error: ...", "Invalid input: ...", "Incomplete command.",
#   "Operation failed. This group already exists."
# Match any of them, case-insensitively, on their own line.
CLI_ERROR = re.compile(
    r"^\s*%?\s*(?:error\b|invalid input\b|incomplete command\b|operation failed\b)",
    re.IGNORECASE,
)


def find_cli_error(output):
    """Return the first line of *output* the switch used to reject a command.

    Args:
        output (str): Raw output returned by ``send_command()``.

    Returns:
        str|None: The stripped error line, or None when the command succeeded.
    """
    for line in (output or "").splitlines():
        if CLI_ERROR.match(line):
            return line.strip()
    return None
