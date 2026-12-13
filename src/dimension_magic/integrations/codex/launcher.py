"""Codex の起動と制限時間の管理。第1版は Codex のみ(docs/requirements.md)。

結果は RunResult の kind で返し、core の Outcome へ変換する。
- 起動できなかった → start_failed (進行中に変えない)
- 制限時間を超えた → timeout (停止して失敗として記録)
- 異常終了 → failed
"""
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


def run_codex(prompt: str, cwd: Path, timeout_seconds: int,
              command: tuple[str, ...] = DEFAULT_COMMAND) -> RunResult:
    """Codex を 1 回実行する。timeout_seconds を超えたら停止する。"""
    began = time.monotonic()
    try:
        r = subprocess.run(
            list(command), input=prompt, cwd=cwd, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout_seconds,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as e:
        # run() は時間切れで子プロセスを終了させる。出てきた分だけ残す
        return RunResult("timeout", _clip(_text(e.stdout) + _text(e.stderr)), time.monotonic() - began)
    except OSError as e:
        # コマンドが無い・実行権限がない等。起動できていない
        return RunResult("start_failed", _clip(str(e)), time.monotonic() - began)
    kind = "ok" if r.returncode == 0 else "failed"
    return RunResult(kind, _clip((r.stdout or "") + (r.stderr or "")), time.monotonic() - began)


def to_outcome(result: RunResult) -> Outcome:
    """起動・時間・終了コードの結果を、core の Outcome に変換する。

    注意: 終了コード 0 でも「合格」とは限らない。テスト・レビューの合否は、
    AI の出力形式(#7)が決まってから判定する。ここでは実装工程の PASS 判定にだけ使う。
    """
    return {
        "ok": Outcome.PASS,
        "failed": Outcome.FAIL,
        "start_failed": Outcome.START_FAILED,
        "timeout": Outcome.TIMEOUT,
    }[result.kind]


def _text(value) -> str:
    """TimeoutExpired の出力は bytes のことがあるので文字列にそろえる。"""
    if value is None:
        return ""
    return value.decode("utf-8", "replace") if isinstance(value, bytes) else value


def _clip(text: str) -> str:
    """伏せ字をかけ、長すぎる出力は末尾だけ残す。"""
    text = redact(text)
    return text if len(text) <= MAX_OUTPUT else "…" + text[-MAX_OUTPUT:]
