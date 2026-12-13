"""Codex の起動と制限時間の管理。第1版は Codex のみ(docs/requirements.md)。

結果は RunResult の kind で返し、core の Outcome へ変換する。
- 起動できなかった → start_failed (進行中に変えない)
- 制限時間を超えた → timeout (停止して失敗として記録)
- 異常終了 → failed
"""
import os
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from dimension_magic.core.redact import redact
from dimension_magic.core.workflow import Outcome

# 既定の Codex 起動コマンド。プロンプトは標準入力("-")で渡す。
DEFAULT_COMMAND = ("codex", "exec", "--sandbox", "workspace-write", "-")

# 結果に残す出力の最大文字数(コメントやログを肥大させない)
MAX_OUTPUT = 4000


@dataclass(frozen=True)
class RunResult:
    """Codex 1 回分の実行結果。output は伏せ字済み。"""

    kind: Literal["ok", "start_failed", "timeout", "failed"]
    output: str
    seconds: float

    @property
    def started(self) -> bool:
        """起動に成功したか。False なら Status を「実行中」に変えてはいけない。"""
        return self.kind != "start_failed"


class CodexJob:
    """起動済みの Codex 1 回分。wait で終わりを待ち、kill で止める。"""

    def __init__(self, proc: subprocess.Popen, prompt: str, timeout_seconds: int):
        self._proc, self._prompt, self._timeout = proc, prompt, timeout_seconds
        self._began = time.monotonic()

    def wait(self) -> RunResult:
        """終了まで待つ。制限時間を超えたらプロセスごと止める。"""
        try:
            out, err = self._proc.communicate(self._prompt, timeout=self._timeout)
        except subprocess.TimeoutExpired:
            self.kill()
            out, err = self._proc.communicate()
            return RunResult("timeout", _clip((out or "") + (err or "")), time.monotonic() - self._began)
        kind = "ok" if self._proc.returncode == 0 else "failed"
        return RunResult(kind, _clip((out or "") + (err or "")), time.monotonic() - self._began)

    def kill(self) -> None:
        """Codex と、その子プロセスを止める。Windows は子まで確実に止めるため taskkill を使う。"""
        if self._proc.poll() is not None:
            return
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(self._proc.pid), "/T", "/F"],
                           capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        else:
            self._proc.kill()


def launch_codex(prompt: str, cwd: Path, timeout_seconds: int,
                 command: tuple[str, ...] = DEFAULT_COMMAND) -> CodexJob:
    """Codex を起動する。起動できなければ OSError を投げる(呼び出し側で起動失敗として扱う)。"""
    proc = subprocess.Popen(
        list(command), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=cwd,
        text=True, encoding="utf-8", errors="replace",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return CodexJob(proc, prompt, timeout_seconds)


def run_codex(prompt: str, cwd: Path, timeout_seconds: int,
              command: tuple[str, ...] = DEFAULT_COMMAND) -> RunResult:
    """Codex を 1 回実行して結果を返す。timeout_seconds を超えたら停止する。"""
    began = time.monotonic()
    try:
        job = launch_codex(prompt, cwd, timeout_seconds, command)
    except OSError as e:
        # コマンドが無い・実行権限がない等。起動できていない
        return RunResult("start_failed", _clip(str(e)), time.monotonic() - began)
    return job.wait()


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


def _clip(text: str) -> str:
    """伏せ字をかけ、長すぎる出力は末尾だけ残す。"""
    text = redact(text)
    return text if len(text) <= MAX_OUTPUT else "…" + text[-MAX_OUTPUT:]
