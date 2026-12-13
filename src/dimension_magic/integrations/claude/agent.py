"""Claude Code(ヘッドレス実行 `claude -p`)を core の Agent として使えるようにする窓口。

プロンプトは標準入力で渡す。権限は工程ごとに絞る:
- 実装: ファイルの編集を許可(acceptEdits)。
- テスト・レビュー: コードを変更しない。編集は許可せず(plan: 読み取り専用)、検証に要る git とテストの実行だけ許す。
  権限が足りずに止まったときは、AI が DM_RESULT で needs_human を返す(推測で合格にしない)。
どの許可が妥当かは運用して調整する(docs/requirements.md)。コマンドは引数で差し替えられる。
"""
from dimension_magic.core.status import Stage
from dimension_magic.integrations.cli_agent import CliAgent

_BASE = ("claude", "-p", "--output-format", "text")

IMPLEMENT = (*_BASE, "--permission-mode", "acceptEdits",
             "--allowedTools", "Bash(git:*)", "Bash(python:*)", "Bash(pytest:*)")
CHECK = (*_BASE, "--permission-mode", "plan",
         "--allowedTools", "Bash(git diff:*)", "Bash(git log:*)", "Bash(git status:*)", "Bash(python -m pytest:*)",
         "Bash(pytest:*)")

DEFAULT_COMMANDS = {Stage.IMPLEMENT: IMPLEMENT, Stage.TEST: CHECK, Stage.REVIEW: CHECK}


class ClaudeAgent(CliAgent):
    """Claude Code。工程ごとに権限を変える。"""

    def __init__(self, commands=None):
        super().__init__(IMPLEMENT, commands or DEFAULT_COMMANDS)
