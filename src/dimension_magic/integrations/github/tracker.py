"""GitHubClient を core の Tracker として使えるようにする窓口(アダプタ)。"""
from dimension_magic.core.ports import Task
from dimension_magic.core.status import Status

from .client import GitHubClient


class GitHubTracker:
    """Project の Issue を Task として返し、Status 更新・コメントを GitHubClient へ渡す。"""

    def __init__(self, client: GitHubClient):
        self._c = client

    def list_tasks(self) -> list[Task]:
        return [Task(i.item_id, i.number, i.repo, i.title, i.body, i.url, i.status)
                for i in self._c.list_items()]

    def set_status(self, task: Task, status: Status) -> None:
        self._c.set_status(task, status)   # item_id / repo / number だけを使うので Task をそのまま渡せる

    def post_comment(self, task: Task, key: str, body: str) -> bool:
        return self._c.post_comment(task, key, body)
