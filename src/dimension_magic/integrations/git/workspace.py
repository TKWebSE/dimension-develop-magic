"""Issue ごとの作業フォルダ(git clone)を用意し、コミット・push・下書き PR を行う。

- フォルダ: <base_dir>/<オーナー>__<リポジトリ>/issue-<番号>
- ブランチ: agent/issue-<番号>。リモートにあればそれを、無ければ既定ブランチから作る。
- 認証は git / gh が OS 側で管理する。このコードでは扱わない。
- 外部コマンドの実行は run で差し替えられる(テストでは本物の git をローカルで使う)。
"""
import subprocess
from pathlib import Path
from typing import Callable

from dimension_magic.core.ports import Task
from dimension_magic.core.redact import redact

Runner = Callable[[list[str], Path | None], str]


class WorkspaceError(RuntimeError):
    """git / gh の失敗。メッセージは伏せ字済み。"""


def default_run(args: list[str], cwd: Path | None = None) -> str:
    """コマンドを実行して標準出力を返す。失敗したら WorkspaceError。"""
    try:
        r = subprocess.run(
            args, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        raise WorkspaceError(redact(f"{args[0]} を実行できません: {e}")) from e
    if r.returncode:
        raise WorkspaceError(redact(f"{' '.join(args[:3])} が失敗しました: {r.stderr[-800:]}"))
    return r.stdout.strip()


class GitWorkspace:
    """作業フォルダの管理。"""

    def __init__(self, base_dir: Path, run: Runner = default_run,
                 clone_url: Callable[[str], str] = lambda repo: f"https://github.com/{repo}.git"):
        self._base, self._run, self._url = base_dir, run, clone_url

    def _git(self, path: Path, *args: str) -> str:
        return self._run(["git", *args], path)

    def prepare(self, task: Task) -> Path:
        """clone(無ければ)して、専用ブランチを最新の状態にして返す。"""
        path = self._base / task.repo.replace("/", "__") / f"issue-{task.number}"
        if not (path / ".git").exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            self._run(["git", "clone", self._url(task.repo), str(path)], None)
        self._git(path, "fetch", "origin")
        branch = f"agent/issue-{task.number}"
        remote = self._git(path, "ls-remote", "--heads", "origin", branch)
        # 既にリモートにあればそれを続きとして使い、無ければ既定ブランチから作る
        start = f"origin/{branch}" if remote else f"origin/{self._default_branch(path)}"
        self._git(path, "checkout", "-f", "-B", branch, start)
        return path

    def _default_branch(self, path: Path) -> str:
        ref = self._git(path, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")   # origin/main
        return ref.split("/", 1)[1]

    def head(self, path: Path) -> str:
        return self._git(path, "rev-parse", "HEAD")

    def commit_and_push(self, path: Path, message: str) -> str:
        """変更があればコミットし、ブランチを push して、今のコミットを返す。"""
        self._git(path, "add", "-A")
        if self._git(path, "status", "--porcelain"):
            self._git(path, "-c", "user.name=Dimension Magic", "-c", "user.email=noreply@example.invalid",
                      "commit", "-m", message)
        # AI が自分でコミットしていた場合もあるので、変更の有無に関わらず push する
        self._git(path, "push", "-u", "origin", "HEAD")
        return self.head(path)

    def ensure_pr(self, path: Path, task: Task) -> str:
        """下書き PR を(無ければ)作り、URL を返す。マージはしない。"""
        branch = f"agent/issue-{task.number}"
        found = self._run(["gh", "pr", "list", "--repo", task.repo, "--head", branch,
                           "--json", "url", "--jq", ".[0].url"], path)
        if found:
            return found
        return self._run(["gh", "pr", "create", "--repo", task.repo, "--draft", "--head", branch,
                          "--title", f"#{task.number} {task.title}",
                          "--body", f"Closes #{task.number}\n\nAI が作成した下書き PR です。人が確認してからマージします。"],
                         path)
