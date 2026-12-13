"""環境チェック。実機で「動くか」を、AI を起動する前に確かめる(git・gh・Codex・Claude Code・Project)。

各項目は 1 行の結果(ok / ng / skip と、直し方)で返す。コマンドは run で差し替えられる(テスト用)。
"""
import subprocess
from dataclasses import dataclass
from typing import Callable

from dimension_magic.core.redact import redact
from dimension_magic.integrations.process import resolve_command

Runner = Callable[[list[str]], tuple[int, str]]


@dataclass(frozen=True)
class Check:
    name: str
    state: str      # ok / ng / skip
    detail: str     # 見つけたもの、または直し方


def default_run(args: list[str]) -> tuple[int, str]:
    """コマンドを実行し、(終了コード, 出力) を返す。見つからなければ終了コード 127。"""
    try:
        args = resolve_command(tuple(args))   # codex.cmd などの Windows の CLI も見つける
        r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except FileNotFoundError:
        return 127, "見つかりません"
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, str(e)
    return r.returncode, ((r.stdout or "") + (r.stderr or "")).strip()


def run_checks(owner: str, project_number: int, agents: set[str], run: Runner = default_run) -> list[Check]:
    """使う AI(agents)に応じて、必要な項目だけ確認する。"""
    out = []

    def tool(name: str, args: list[str], fix: str, needed: bool = True):
        if not needed:
            out.append(Check(name, "skip", "今の設定では使いません"))
            return
        code, text = run(args)
        out.append(Check(name, "ok" if code == 0 else "ng",
                         redact(text.splitlines()[0]) if code == 0 and text else fix))

    tool("git", ["git", "--version"], "Git をインストールしてください")
    tool("GitHub CLI (gh)", ["gh", "--version"], "GitHub CLI をインストールしてください")
    code, text = run(["gh", "auth", "status"])
    out.append(Check("GitHub ログイン", "ok" if code == 0 else "ng",
                     "ログイン済み" if code == 0 else "gh auth login を実行してください"))
    code, text = run(["gh", "project", "view", str(project_number), "--owner", owner, "--format", "json"])
    out.append(Check("Project を読める", "ok" if code == 0 else "ng",
                     f"{owner} の Project {project_number}" if code == 0
                     else "gh auth refresh -s project を実行し、オーナーと番号が合っているか確認してください"))
    tool("Codex", ["codex", "--version"], "Codex をインストールしてログインしてください", "codex" in agents)
    tool("Claude Code", ["claude", "--version"], "Claude Code をインストールしてログインしてください", "claude" in agents)
    return out
