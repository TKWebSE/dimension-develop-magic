"""画面の窓口と、クリスタルの色・行の種類のテスト。画面そのものは開かない。"""
import pytest

from dimension_magic.core.crystal import crystal_state, item_kind
from dimension_magic.core.status import Status
from dimension_magic.gui.api import Api, Snapshot, ViewItem


@pytest.mark.parametrize("on,err,statuses,expected", [
    (False, True, [Status.READY_MERGE], "off"),          # 監視OFFは最優先で灰
    (True, True, [Status.READY_MERGE], "err"),           # エラーは人間待ちより優先
    (True, False, [Status.READY_MERGE, Status.TEST], "wait"),
    (True, False, [Status.BLOCKED], "wait"),
    (True, False, [Status.TEST, Status.DONE], "run"),
    (True, False, [Status.BACKLOG, Status.DONE, Status.NOT_PLANNED], "none"),  # 候補だけなら緑
    (True, False, [], "none"),
])
def test_crystal_priority(on, err, statuses, expected):
    assert crystal_state(on, err, statuses) == expected


def test_item_kind():
    assert item_kind(Status.TEST, error=True) == "run"   # 色は Status で決まる。失敗の印は別に出す
    assert item_kind(Status.BLOCKED, error=True) == "err"
    assert item_kind(Status.READY_MERGE, error=True) == "err"
    assert item_kind(Status.READY_MERGE) == "wait"
    assert item_kind(Status.READY_TEST) == "run"
    assert item_kind(Status.DONE) == "done"
    assert item_kind(Status.BACKLOG) == "idle"


def test_initial_state_is_off():
    # 初期状態は監視OFF。ONにして初めて色が付く
    api = Api()
    assert api.get_state()["crystal"] == "off"
    assert api.set_monitor(True)["crystal"] == "wait"   # 見本データには人間待ちがある
    assert api.set_monitor(False)["crystal"] == "off"


def test_state_contains_execution_time_and_is_json_safe():
    import json
    state = Api(lambda: Snapshot([ViewItem(1, "テスト", Status.TEST, "Codex", 90)])).set_monitor(True)
    assert state["items"][0]["seconds"] == 90 and state["crystal"] == "run"
    json.dumps(state)   # JSON にできること(画面へ渡せる)


def test_error_item_turns_crystal_red():
    api = Api(lambda: Snapshot([ViewItem(1, "失敗", Status.BLOCKED, error=True)]))
    assert api.set_monitor(True)["crystal"] == "err"


def test_private_provider_is_not_public():
    # pywebview は公開メソッド・属性を JS へ出す。内部の provider は出さない名前であること
    assert [n for n in dir(Api) if not n.startswith("_")] == ["check_environment", "check_now", "get_settings", "get_state", "merge_pr", "open_link", "reopen", "save_settings", "set_monitor", "stop_running"]


def test_open_link_allows_only_github_https():
    opened = []
    api = Api(opener=opened.append)
    assert api.open_link("https://github.com/o/r/pull/1") and opened == ["https://github.com/o/r/pull/1"]
    for bad in ("http://github.com/x", "https://evil.example/https://github.com/", "file:///etc/passwd", None, 5):
        assert api.open_link(bad) is False
    assert len(opened) == 1


def test_state_has_connection_and_stop_info():
    snap = Snapshot([], checked_at=100.0, interval=30, conn_error="", can_stop=True)
    s = Api(lambda: snap).get_state()
    assert s["connected"] and s["can_stop"] and s["interval"] == 30 and s["checked_at"] == 100.0
    bad = Api(lambda: Snapshot([], checked_at=0, conn_error="接続できません")).get_state()
    assert bad["connected"] is False and bad["conn_error"]


def test_stop_running_calls_controller():
    class C:
        stopped = 0
        def start(self): pass
        def stop(self): pass
        def stop_running(self): C.stopped += 1; return True
    Api(controller=C()).stop_running()
    assert C.stopped == 1


def test_check_now_calls_controller_only_when_on():
    class C:
        woke = 0
        def start(self): pass
        def stop(self): pass
        def stop_running(self): return False
        def check_now(self): C.woke += 1
    api = Api(controller=C())
    api.check_now()
    assert C.woke == 0          # 監視が OFF のときは何もしない
    api.set_monitor(True)
    api.check_now()
    assert C.woke == 1


def test_index_html_has_no_duplicate_top_level_declarations():
    """画面のスクリプトで let / const / function の名前が重複すると、画面全体が動かなくなる(構文エラー)。"""
    import re
    from collections import Counter
    from pathlib import Path
    html = (Path(__file__).parent.parent / "src" / "dimension_magic" / "gui" / "web" / "index.html").read_text(encoding="utf-8")
    script = html[html.index("<script>"):html.index("</script>")]
    names = Counter()
    for line in script.splitlines():
        m = re.match(r"(?:async\s+)?(?:function\s+(\w+)|(?:let|const)\s+(\w+))", line)   # 行頭(最上位)の宣言だけ
        if m:
            names[m.group(1) or m.group(2)] += 1
        if line.startswith(("let ", "const ")):
            for extra in re.findall(r",\s*(\w+)\s*=", line):   # let a = 1, b = 2 の 2 つ目以降
                names[extra] += 1
    assert [n for n, c in names.items() if c > 1] == []


def test_merge_pr_only_for_ready_to_merge_pr_in_view():
    """マージは、画面にある「マージ判断待ち」の PR だけ。任意の URL は通さない。"""
    url = "https://github.com/o/r/pull/7"
    items = [ViewItem(1, "a", Status.READY_MERGE, pr_url=url), ViewItem(2, "b", Status.TEST, pr_url="https://github.com/o/r/pull/8")]
    merged = []
    api = Api(lambda: Snapshot(items), merger=merged.append)
    assert api.merge_pr(url) == {"ok": True} and merged == [url]
    assert api.merge_pr("https://github.com/o/r/pull/8")["ok"] is False   # まだ判断待ちではない
    assert api.merge_pr("https://evil.example/o/r/pull/7")["ok"] is False
    assert api.merge_pr("https://github.com/o/r/pull/9")["ok"] is False   # 一覧にない
    assert merged == [url]


def test_merge_pr_failure_hides_details():
    url = "https://github.com/o/r/pull/7"
    def boom(_): raise RuntimeError("token=secret")
    api = Api(lambda: Snapshot([ViewItem(1, "a", Status.READY_MERGE, pr_url=url)]), merger=boom)
    r = api.merge_pr(url)
    assert r["ok"] is False and "secret" not in r["error"]
    assert Api().merge_pr(url)["ok"] is False   # merger なし


def test_reopen_only_blocked_items():
    """Ready に戻せるのは、画面にある Blocked の Issue だけ。"""
    class C:
        def __init__(self): self.keys = []
        def start(self): pass
        def stop(self): pass
        def stop_running(self): return False
        def check_now(self): pass
        def reopen(self, key): self.keys.append(key); return True
    c = C()
    items = [ViewItem(1, "a", Status.BLOCKED, key="r#1"), ViewItem(2, "b", Status.TEST, key="r#2")]
    api = Api(lambda: Snapshot(items), controller=c)
    assert api.reopen("r#1") == {"ok": True} and c.keys == ["r#1"]
    assert api.reopen("r#2")["ok"] is False and api.reopen("r#9")["ok"] is False
    assert Api(lambda: Snapshot(items)).reopen("r#1")["ok"] is False
