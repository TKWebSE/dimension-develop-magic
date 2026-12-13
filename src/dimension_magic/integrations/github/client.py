"""GitHub との接続。`gh` コマンド(認証済み)を使い、Project の取得・Status 更新・コメント投稿を行う。

- 認証情報はこのコードで扱わない(gh が OS 側で管理する)。
- エラー文やログには redact をかけ、トークンを残さない。
- 外部コマンドの実行は run 引数で差し替えられる(テストでは偽物を渡す)。
"""
import json
import subprocess
from dataclasses import dataclass
from typing import Callable

from dimension_magic.core.redact import redact
from dimension_magic.core.status import Status

# コマンドを受け取り、標準出力を返す関数。失敗時は GitHubError を投げる。
Runner = Callable[[list[str]], str]

# Project の全件取得の上限。これに達したら取りこぼしの恐れがあるので警告する。
ITEM_LIMIT = 1000


class GitHubError(RuntimeError):
    """GitHub との通信・操作の失敗。メッセージは伏せ字済み。"""


def default_run(args: list[str], timeout: int = 60) -> str:
    """gh を実行して標準出力を返す。Windows ではコンソール窓を出さない。"""
    try:
        r = subprocess.run(
            args, capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        raise GitHubError(redact(f"{args[0]} を実行できません: {e}")) from e
    if r.returncode:
        raise GitHubError(redact(f"{' '.join(args[:3])} が失敗しました: {r.stderr[-800:]}"))
    return r.stdout.strip()


@dataclass(frozen=True)
class Item:
    """Project 内の Issue 1 件。status は Project の Status(未設定なら None)。"""

    item_id: str
    number: int
    repo: str          # "オーナー/リポジトリ"
    title: str
    body: str
    url: str
    status: Status | None


class GitHubClient:
    """Project「開発ハーネス」の読み書き。"""

    def __init__(self, owner: str, project_number: int,
                 allowed_repos: set[str] | None = None, run: Runner = default_run):
        self.owner = owner
        self.number = project_number
        self.allowed_repos = allowed_repos   # None なら全リポジトリ。許可リポジトリの指定方法は #11 で決める
        self._run = run
        self._ids: tuple[str, str, dict[str, str]] | None = None  # (project id, field id, 名前→選択肢 id)

    def _project_args(self, cmd: str, *extra: str) -> list[str]:
        return ["gh", "project", cmd, str(self.number), "--owner", self.owner, "--format", "json", *extra]

    def list_items(self) -> list[Item]:
        """Project の Issue を全件取得する。PR・下書き・閉じた Issue・対象外リポジトリは除く。"""
        data = json.loads(self._run(self._project_args("item-list", "--limit", str(ITEM_LIMIT))))
        raw = data.get("items", [])
        if len(raw) >= ITEM_LIMIT:
            raise GitHubError(f"Project の件数が上限({ITEM_LIMIT})に達しました。取りこぼしの恐れがあります。")
        items = []
        for it in raw:
            c = it.get("content") or {}
            if c.get("type") != "Issue" or str(c.get("state", "")).upper() == "CLOSED":
                continue
            repo = c.get("repository", "")
            if self.allowed_repos is not None and repo not in self.allowed_repos:
                continue
            items.append(Item(
                item_id=it["id"], number=c["number"], repo=repo, title=c.get("title", ""),
                body=c.get("body", ""), url=c.get("url", ""), status=_to_status(it.get("status")),
            ))
        return items

    def _load_ids(self) -> tuple[str, str, dict[str, str]]:
        """Status 更新に必要な ID を取得して覚える。"""
        if self._ids is None:
            project_id = json.loads(self._run(self._project_args("view")))["id"]
            fields = json.loads(self._run(self._project_args("field-list")))["fields"]
            field = next(f for f in fields if f["name"] == "Status")
            options = {o["name"]: o["id"] for o in field["options"]}
            missing = {s.value for s in Status} - options.keys()
            if missing:
                # 名前の食い違い。勝手に新設せず、人に直してもらう
                raise GitHubError(f"Project の Status に次の名前がありません: {sorted(missing)}")
            self._ids = (project_id, field["id"], options)
        return self._ids

    def set_status(self, item: Item, status: Status) -> None:
        """Issue の Status を更新する。失敗したら例外(呼び出し側は工程を進めない)。"""
        project_id, field_id, options = self._load_ids()
        self._run(["gh", "project", "item-edit", "--id", item.item_id, "--project-id", project_id,
                   "--field-id", field_id, "--single-select-option-id", options[status.value]])

    def post_comment(self, item: Item, key: str, body: str) -> bool:
        """工程コメントを投稿する。同じ key のコメントが既にあれば投稿しない(重複防止)。

        戻り値: 投稿したら True、既にあって何もしなければ False。
        """
        marker = f"<!-- dimension-magic:{key} -->"
        comments = json.loads(self._run(
            ["gh", "api", f"repos/{item.repo}/issues/{item.number}/comments", "--paginate"]))
        if any(marker in (c.get("body") or "") for c in comments):
            return False
        # 本文はファイル経由ではなく -f で渡す。コメントにも伏せ字をかける
        self._run(["gh", "api", f"repos/{item.repo}/issues/{item.number}/comments",
                   "-f", f"body={marker}\n{redact(body)}"])
        return True


    def handoff(self, item: Item, limit: int = 5, clip: int = 1500) -> list[str]:
        """前工程の引き継ぎ用に、直近のコメント本文を返す(古い順)。

        外部からの入力は扱わない(docs/requirements.md)ので、gh にログインしている本人(AI の投稿も本人名義)の
        コメントだけを使う。他人のコメントに紛れた指示を AI に渡さないため。
        """
        me = self._run(["gh", "api", "user", "--jq", ".login"]).strip()
        comments = json.loads(self._run(["gh", "api", f"repos/{item.repo}/issues/{item.number}/comments", "--paginate"]))
        mine = [c for c in comments if (c.get("user") or {}).get("login") == me and c.get("body")]
        return [redact(c["body"])[:clip] for c in mine[-limit:]]

    def pr_state(self, pr_url: str) -> str:
        """PR の状態を返す: open / merged / closed。"""
        data = json.loads(self._run(["gh", "pr", "view", pr_url, "--json", "state"]))
        return {"MERGED": "merged", "CLOSED": "closed"}.get(str(data.get("state", "")).upper(), "open")

    def mark_pr_ready(self, pr_url: str) -> None:
        """下書き PR をレビュー可能にする(マージはしない)。"""
        self._run(["gh", "pr", "ready", pr_url])


def _to_status(name: str | None) -> Status | None:
    """GitHub 上の名前を Status に変換する。未設定・未知の名前は None。"""
    try:
        return Status(name) if name else None
    except ValueError:
        return None
