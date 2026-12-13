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
    assert item_kind(Status.TEST, error=True) == "err"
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
    assert [n for n in dir(Api) if not n.startswith("_")] == ["get_state", "set_monitor"]
