"""Codex を core の Agent として使えるようにする窓口。"""
from dimension_magic.integrations.cli_agent import CliAgent

from .launcher import DEFAULT_COMMAND


class CodexAgent(CliAgent):
    """Codex。全工程で同じコマンド(ワークスペース内だけ書き込み可)。"""

    def __init__(self, command: tuple[str, ...] = DEFAULT_COMMAND):
        super().__init__(command)
