"""GitHubClient を core の Tracker として使えるようにする窓口(アダプタ)。"""
from dimension_magic.core.ports import Task
from dimension_magic.core.status import Status

from .client import GitHubClient


class GitHubTracker:
    """Project の Issue を Task として返し、Status 更新・コメントを GitHubClient へ渡す。"""

    def __init__(self, client: GitHubClient):
        self._c = client

    def list_tasks(self) -> list[Task]:
        return [Task(i.item_id, i.number, i.repo, i.title, i.body, i.url, i.status, i.priority)
                for i in self._c.list_items()]

    def set_status(self, task: Task, status: Status) -> None:
        self._c.set_status(task, status)   # item_id / repo / number だけを使うので Task をそのまま渡せる

    def post_comment(self, task: Task, key: str, body: str) -> bool:
        return self._c.post_comment(task, key, body)

    def handoff(self, task: Task) -> list[str]:
        return self._c.handoff(task)

    def pr_state(self, pr_url: str) -> str:
        return self._c.pr_state(pr_url)

    def mark_pr_ready(self, pr_url: str) -> None:
        self._c.mark_pr_ready(pr_url)

    def merge_pr(self, pr_url: str) -> None:
        self._c.merge_pr(pr_url)
