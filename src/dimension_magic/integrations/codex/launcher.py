"""Codex の起動。共通部品(integrations/process.py)に Codex のコマンドを渡す薄い包み。"""
from pathlib import Path

from dimension_magic.core.workflow import Outcome
from dimension_magic.integrations.process import ProcessJob, RunResult, launch_process, run_process

CodexJob = ProcessJob   # 以前の名前。中身は共通の ProcessJob

# 既定の Codex 起動コマンド。プロンプトは標準入力("-")で渡す。
DEFAULT_COMMAND = ("codex", "exec", "--sandbox", "workspace-write", "-")


def launch_codex(prompt: str, cwd: Path, timeout_seconds: int,
                 command: tuple[str, ...] = DEFAULT_COMMAND) -> ProcessJob:
    """Codex を起動する。起動できなければ OSError を投げる。"""
    return launch_process(command, prompt, cwd, timeout_seconds)


def run_codex(prompt: str, cwd: Path, timeout_seconds: int,
              command: tuple[str, ...] = DEFAULT_COMMAND) -> RunResult:
    """Codex を 1 回実行して結果を返す。timeout_seconds を超えたら停止する。"""
    return run_process(command, prompt, cwd, timeout_seconds)


def to_outcome(result: RunResult) -> Outcome:
    """起動・時間・終了コードの結果を、core の Outcome に変換する。

    注意: 終了コード 0 でも「合格」とは限らない。テスト・レビューの合否は DM_RESULT(core/result.py)で判定する。
    異常終了(終了コード 0 以外)は不合格ではなく CRASHED として、同じ工程を再試行する。
    """
    return {
        "ok": Outcome.PASS,
        "failed": Outcome.CRASHED,
        "start_failed": Outcome.START_FAILED,
        "timeout": Outcome.TIMEOUT,
    }[result.kind]
