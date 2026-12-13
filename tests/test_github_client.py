"""GitHub 接続のテスト。gh は偽物に差し替え、通信しない。"""
import json

import pytest

from dimension_magic.core.status import Status
from dimension_magic.integrations.github.client import GitHubClient, GitHubError, Item


def _item(num, status="Ready for implementation", repo="o/r", state="OPEN", type_="Issue", prio=None):
    return {"id": f"PVTI_{num}", "status": status, "優先度": prio,
            "content": {"type": type_, "number": num, "repository": repo, "title": f"t{num}",
                        "body": "b", "url": f"u{num}", "state": state}}


def _graphql(items, after=""):
    """軽い問い合わせの応答を、item-list 形式の項目から作る(100 件ずつページ分け)。"""
    start = int(after) if after else 0
    page = items[start:start + 100]
    nodes = []
    for it in page:
        c = it["content"]
        nodes.append({"id": it["id"], "fieldValueByName": {"name": it["status"]} if it["status"] else None,
                      "prio": {"name": it["優先度"]} if it.get("優先度") else None,
                      "content": {"__typename": c["type"], "number": c["number"], "title": c["title"],
                                  "body": c["body"], "url": c["url"], "state": c["state"],
                                  "repository": {"nameWithOwner": c["repository"]}}})
    more = start + 100 < len(items)
    return {"data": {"repositoryOwner": {"projectV2": {"items": {
        "pageInfo": {"hasNextPage": more, "endCursor": str(start + 100)}, "nodes": nodes}}}}}


class Fake:
    """呼ばれたコマンドを記録し、あらかじめ決めた出力を返す偽の gh。"""

    def __init__(self, items=None, comments=None):
        self.calls, self.items, self.comments = [], items or [], comments or []

    @staticmethod
    def _after(args):
        return next((a[6:] for a in args if a.startswith("after=")), "")

    def __call__(self, args):
        self.calls.append(args)
        cmd = args[2] if args[:2] == ["gh", "project"] else args[1]
        if args[:3] == ["gh", "api", "graphql"]:
            return json.dumps(_graphql(self.items, after=self._after(args)))
        if cmd == "item-list":
            return json.dumps({"items": self.items})
        if cmd == "view":
            return json.dumps({"id": "PVT_1"})
        if cmd == "field-list":
            opts = [{"name": s.value, "id": f"opt_{i}"} for i, s in enumerate(Status)]
            return json.dumps({"fields": [{"name": "Status", "id": "F1", "options": opts}]})
        if cmd == "api":
            return json.dumps(self.comments)
        return ""


def test_list_items_filters_non_issues_closed_and_other_repos():
    fake = Fake([_item(1), _item(2, type_="PullRequest"), _item(3, state="CLOSED"), _item(4, repo="x/y")])
    items = GitHubClient("me", 1, {"o/r"}, run=fake).list_items()
    assert [i.number for i in items] == [1]
    assert items[0].status is Status.READY_IMPLEMENT


def test_unknown_status_becomes_none():
    items = GitHubClient("me", 1, run=Fake([_item(1, status="謎")])).list_items()
    assert items[0].status is None


def test_set_status_uses_option_id():
    fake = Fake()
    item = Item("PVTI_1", 1, "o/r", "t", "b", "u", Status.BACKLOG)
    GitHubClient("me", 1, run=fake).set_status(item, Status.TEST)
    edit = next(c for c in fake.calls if "item-edit" in c)
    assert edit[edit.index("--single-select-option-id") + 1] == f"opt_{list(Status).index(Status.TEST)}"


def test_missing_status_name_is_an_error():
    class Missing(Fake):
        def __call__(self, args):
            if "field-list" in args:
                return json.dumps({"fields": [{"name": "Status", "id": "F", "options": [{"name": "Backlog", "id": "o"}]}]})
            return super().__call__(args)
    item = Item("PVTI_1", 1, "o/r", "t", "b", "u", None)
    with pytest.raises(GitHubError):
        GitHubClient("me", 1, run=Missing()).set_status(item, Status.TEST)


def test_post_comment_is_not_duplicated():
    item = Item("PVTI_1", 1, "o/r", "t", "b", "u", None)
    first = Fake(comments=[])
    assert GitHubClient("me", 1, run=first).post_comment(item, "impl-1", "本文") is True
    assert any("-f" in c for c in first.calls)
    # 同じ key のコメントが既にあれば投稿しない
    second = Fake(comments=[{"body": "<!-- dimension-magic:impl-1 -->\n本文"}])
    assert GitHubClient("me", 1, run=second).post_comment(item, "impl-1", "本文") is False
    assert not any("-f" in c for c in second.calls)


def test_comment_body_is_redacted():
    item = Item("PVTI_1", 1, "o/r", "t", "b", "u", None)
    fake = Fake()
    GitHubClient("me", 1, run=fake).post_comment(item, "k", "token ghp_" + "a" * 30)
    posted = next(c for c in fake.calls if "-f" in c)
    assert "ghp_" not in posted[-1]


def test_list_items_uses_light_query_not_item_list():
    fake = Fake([_item(1)])
    GitHubClient("me", 1, run=fake).list_items()
    assert any(c[:3] == ["gh", "api", "graphql"] for c in fake.calls)
    assert not any("item-list" in c for c in fake.calls)


def test_list_items_pages_through_more_than_100():
    fake = Fake([_item(n) for n in range(1, 151)])
    items = GitHubClient("me", 1, run=fake).list_items()
    assert len(items) == 150


def test_falls_back_to_item_list_when_light_query_fails():
    class Broken(Fake):
        def __call__(self, args):
            if args[:3] == ["gh", "api", "graphql"]:
                raise GitHubError("query failed")
            return super().__call__(args)
    items = GitHubClient("me", 1, run=Broken([_item(1)])).list_items()
    assert [i.number for i in items] == [1]


def test_rate_limit_is_not_retried_with_heavy_call():
    class Limited(Fake):
        def __call__(self, args):
            self.calls.append(args)
            raise GitHubError("API rate limit already exceeded")
    fake = Limited()
    with pytest.raises(GitHubError):
        GitHubClient("me", 1, run=fake).list_items()
    assert not any("item-list" in c for c in fake.calls)


def test_priority_is_read_from_project_field_default_medium():
    fake = Fake([_item(1, prio="Low"), _item(2), _item(3, prio="High")])
    items = {i.number: i.priority for i in GitHubClient("me", 1, run=fake).list_items()}
    assert items == {1: 0, 2: 1, 3: 2}      # Low=0、未設定=Medium=1、High=2
