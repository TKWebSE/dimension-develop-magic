"""AI の CLI(Codex・Claude Code など)を起動して制限時間内に待つ、共通の部品。

結果は RunResult の kind で返す。
- 起動できなかった → start_failed (進行中に変えない)
- 制限時間を超えた → timeout (プロセスごと停止して失敗として記録)
- 異常終了 → failed
プロンプトは標準入力で渡す(コマンドラインに長文や秘密を載せない)。
"""
import os
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from dimension_magic.core.redact import redact

# 結果に残す出力の最大文字数(コメントやログを肥大させない)
MAX_OUTPUT = 4000


@dataclass(frozen=True)
class RunResult:
    """AI 1 回分の実行結果。output は伏せ字済み。"""

    kind: Literal["ok", "start_failed", "timeout", "failed"]
    output: str
    seconds: float

    @property
    def started(self) -> bool:
        """起動に成功したか。False なら Status を「実行中」に変えてはいけない。"""
        return self.kind != "start_failed"


class ProcessJob:
    """起動済みの AI 1 回分。wait で終わりを待ち、kill で止める。"""

    def __init__(self, proc: subprocess.Popen, prompt: str, timeout_seconds: int):
        self._proc, self._timeout = proc, timeout_seconds
        self._began = time.monotonic()
        # 指示文は起動の直後に渡す。wait まで待つと、その間に Claude Code が「標準入力が来ない」と
        # 3 秒で諦めて異常終了する(起動後に Status を更新している間など)。
        stdin = getattr(proc, "stdin", None)
        if stdin is not None:
            proc.stdin = None   # 以降の communicate は標準入力に触らない(こちらで閉じる)
            threading.Thread(target=_feed, args=(stdin, prompt), name="feed-stdin", daemon=True).start()

    def wait(self) -> RunResult:
        """終了まで待つ。制限時間を超えたらプロセスごと止める。"""
        try:
            out, err = self._proc.communicate(timeout=self._timeout)
        except subprocess.TimeoutExpired:
            self.kill()
            out, err = self._proc.communicate()
            return RunResult("timeout", _clip((out or "") + (err or "")), time.monotonic() - self._began)
        kind = "ok" if self._proc.returncode == 0 else "failed"
        return RunResult(kind, _clip((out or "") + (err or "")), time.monotonic() - self._began)

    def kill(self) -> None:
        """プロセスと、その子プロセスを止める。Windows は子まで確実に止めるため taskkill を使う。"""
        if self._proc.poll() is not None:
            return
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(self._proc.pid), "/T", "/F"],
                           capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        else:
            self._proc.kill()


def _feed(stdin, prompt: str) -> None:
    """標準入力へ指示文を書いて閉じる。相手が先に終わっていても(壊れたパイプ)、何もせず終える。"""
    try:
        stdin.write(prompt)
        stdin.flush()
    except OSError:
        pass
    finally:
        try:
            stdin.close()
        except OSError:
            pass


def resolve_command(command: tuple[str, ...]) -> list[str]:
    """先頭のコマンド名を、PATH から探した実際の場所に置き換える。

    Windows の npm でインストールした CLI(codex.cmd など)は、名前だけでは起動できず
    「WinError 2: 指定されたファイルが見つかりません」になる。shutil.which は PATHEXT(.cmd など)も見るので、
    見つけた場所を渡せば起動できる。見つからなければ、何が無いのかが分かる OSError にする。
    """
    found = shutil.which(command[0]) or _known_location(command[0])
    if found is None:
        raise FileNotFoundError(f"コマンド「{command[0]}」が見つかりません。インストールとログイン、PATH を確認してください")
    return [found, *command[1:]]


def _known_location(name: str) -> str | None:
    """PATH に無いときの、よくあるインストール先。

    アプリをエクスプローラーから起動すると、後から追加した PATH が反映されていないことがある
    (ターミナルでは動くのに、アプリからは見つからない)。その場合に備えて、既定の場所も探す。
    """
    local = os.environ.get("LOCALAPPDATA", "")
    roaming = os.environ.get("APPDATA", "")
    home = str(Path.home())
    candidates = {
        "codex": [(local, "Programs", "OpenAI", "Codex", "bin", "codex.exe"), (roaming, "npm", "codex.cmd")],
        "claude": [(home, ".local", "bin", "claude.exe"), (roaming, "npm", "claude.cmd"), (local, "Programs", "claude", "claude.exe")],
    }.get(name, [])
    for parts in candidates:
        if parts[0] and (f := Path(*parts)).is_file():
            return str(f)
    if name == "claude" and local:
        # WinGet 版: Links の入口、または Packages 配下の実体(フォルダ名は版ごとに違うので探す)
        winget = Path(local) / "Microsoft" / "WinGet"
        for f in [winget / "Links" / "claude.exe", *sorted(winget.glob("Packages/Anthropic.ClaudeCode_*/claude.exe"))]:
            if f.is_file():
                return str(f)
    return None


def launch_process(command: tuple[str, ...], prompt: str, cwd: Path, timeout_seconds: int) -> ProcessJob:
    """起動する。起動できなければ OSError を投げる(呼び出し側で起動失敗として扱う)。"""
    if not Path(cwd).is_dir():
        # Windows では作業フォルダが無いときも「WinError 2」になり、コマンドが無いのと区別できないため、先に確かめる
        raise FileNotFoundError("作業フォルダが見つかりません")
    proc = subprocess.Popen(
        resolve_command(command), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=cwd,
        text=True, encoding="utf-8", errors="replace",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return ProcessJob(proc, prompt, timeout_seconds)


def run_process(command: tuple[str, ...], prompt: str, cwd: Path, timeout_seconds: int) -> RunResult:
    """1 回実行して結果を返す。"""
    began = time.monotonic()
    try:
        job = launch_process(command, prompt, cwd, timeout_seconds)
    except OSError as e:
        return RunResult("start_failed", _clip(str(e)), time.monotonic() - began)
    return job.wait()


def _clip(text: str) -> str:
    """伏せ字をかけ、長すぎる出力は末尾だけ残す。"""
    text = redact(text)
    return text if len(text) <= MAX_OUTPUT else "…" + text[-MAX_OUTPUT:]
