"""画面(JavaScript)から呼ばれる窓口。画面は core だけを知り、GitHub や Codex へ直接触れない。

今は「見本データ」を返す。実際の監視・実行(core と integrations をつなぐ処理)は別の Issue で
実装し、provider を差し替えるだけで画面が動くようにしてある。
"""
from dataclasses import dataclass, field
from typing import Callable

from dimension_magic.core.crystal import crystal_state, item_kind
from dimension_magic.core.status import Status


@dataclass(frozen=True)
class ViewItem:
    """Issue 一覧の 1 行。seconds は実行時間(秒)。"""

    number: int
    title: str
    status: Status | None
    who: str = ""
    seconds: int = 0
    error: bool = False
    note: str = ""


@dataclass(frozen=True)
class Snapshot:
    """画面に出す一瞬の状態。"""

    items: list[ViewItem] = field(default_factory=list)
    log: list[str] = field(default_factory=list)
    demo: bool = False


def demo_snapshot() -> Snapshot:
    """見本データ(実データではない)。画面案と同じ内容。"""
    return Snapshot(
        demo=True,
        items=[
            ViewItem(12, "設定画面を追加", Status.IMPLEMENT, "Codex", 754),
            ViewItem(11, "通知の重複を防ぐ", Status.READY_MERGE, "御主人様", 1450,
                     note="テストとレビューは合格しました。差分を確認してマージを判断してください。"),
            ViewItem(10, "ログの保存", Status.TEST, "Codex", 482),
            ViewItem(9, "監視のON/OFF", Status.DONE, "", 1907),
        ],
        log=["10:42 #11 を人間待ちに変更し、通知しました", "10:31 #12 Codex を起動しました"],
    )


class Api:
    """pywebview が JavaScript へ公開する。公開メソッドは get_state と set_monitor だけ。"""

    def __init__(self, provider: Callable[[], Snapshot] = demo_snapshot):
        self._provider = provider     # アンダースコア始まりは公開されない
        self._on = False              # 初期状態は監視OFF(docs/requirements.md)

    def get_state(self) -> dict:
        """画面に出す状態を、JSON にできる形で返す。"""
        snap = self._provider()
        has_error = any(i.error for i in snap.items)
        return {
            "on": self._on,
            "demo": snap.demo,
            "crystal": crystal_state(self._on, has_error, [i.status for i in snap.items]),
            "items": [
                {"number": i.number, "title": i.title,
                 "status": i.status.value if i.status else "未設定",
                 "kind": item_kind(i.status, i.error), "who": i.who,
                 "seconds": i.seconds, "note": i.note}
                for i in snap.items
            ],
            "log": snap.log,
        }

    def set_monitor(self, on: bool) -> dict:
        """監視のON/OFFを切り替え、最新の状態を返す。"""
        self._on = bool(on)
        return self.get_state()
