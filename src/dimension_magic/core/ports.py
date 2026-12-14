"""core が外部に求める窓口(インターフェース)。実体は integrations に置く。

core はここだけを知り、GitHub・git・Codex・通知の具体的な実装を知らない。
"""
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

from .status import Stage, Status
from .store import TaskRecord


@dataclass(frozen=True)
class Task:
    """Project 内の Issue 1 件。"""

    item_id: str
    number: int
    repo: str
    title: str
    body: str
    url: str
    status: Status | None
    priority: int = 1   # 優先度。2=High、1=Medium(未設定も同じ)、0=Low。大きいほど先に拾う

    @property
    def key(self) -> str:
        """記録の保存に使う、リポジトリをまたいで一意な名前。"""
        return f"{self.repo}#{self.number}"


@dataclass(frozen=True)
class AgentRun:
    """AI 1 回分の実行結果。kind は ok / failed(異常終了) / timeout。"""

    kind: Literal["ok", "failed", "timeout"]
    output: str
    seconds: float


class StartFailed(Exception):
    """AI を起動できなかった。この場合、Status を「実行中」にしてはいけない。"""


class AgentJob(Protocol):
    def wait(self) -> AgentRun: ...
    def kill(self) -> None: ...


class Agent(Protocol):
    def launch(self, stage: Stage, prompt: str, cwd: Path, timeout_seconds: int) -> AgentJob:
        """工程に応じて AI を起動する。起動できなければ StartFailed を投げる。"""


class Tracker(Protocol):
    def list_tasks(self) -> list[Task]: ...
    def set_status(self, task: Task, status: Status) -> None: ...
    def post_comment(self, task: Task, key: str, body: str) -> bool: ...
    def handoff(self, task: Task) -> list[str]:
        """前工程の引き継ぎ(本人のコメント。古い順)。"""

    def pr_state(self, pr_url: str) -> str:
        """PR の状態: open / merged / closed。"""

    def mark_pr_ready(self, pr_url: str) -> None:
        """下書き PR をレビュー可能にする。"""

    def merge_pr(self, pr_url: str) -> None:
        """PR をマージする(オートマージが ON のとき)。"""


class Workspace(Protocol):
    def prepare(self, task: Task) -> Path:
        """作業フォルダを用意し、専用ブランチを最新にして返す。"""

    def head(self, path: Path) -> str:
        """今のコミットを返す。"""

    def commit_and_push(self, path: Path, message: str) -> str:
        """変更があればコミットし、push して、今のコミットを返す。"""

    def ensure_pr(self, path: Path, task: Task) -> str:
        """下書き PR を(無ければ)作り、URL を返す。"""


class Notifier(Protocol):
    def notify_human_wait(self, issue_number: int, kind: str, reason: str = "") -> bool: ...
    def clear(self, issue_number: int) -> None: ...


class Store(Protocol):
    def get(self, key: str) -> TaskRecord: ...
    def put(self, record: TaskRecord) -> None: ...
    def put(self, record: TaskRecord) -> None: ...
