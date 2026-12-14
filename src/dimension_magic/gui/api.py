"""画面(JavaScript)から呼ばれる窓口。画面は core だけを知り、GitHub や Codex へ直接触れない。

今は「見本データ」を返す。実際の監視・実行(core と integrations をつなぐ処理)は別の Issue で
実装し、provider を差し替えるだけで画面が動くようにしてある。
"""
import re
import webbrowser
from typing import Callable, Protocol

from dimension_magic.core.crystal import crystal_state, item_kind
from dimension_magic.core.snapshot import Snapshot, ViewItem
from dimension_magic.core.status import Status


class Controller(Protocol):
    """監視の開始・停止(core の Monitor)。"""

    def start(self) -> None: ...
    def stop(self) -> None: ...
    def stop_running(self) -> bool: ...
    def check_now(self) -> None: ...
    def reopen(self, key: str) -> bool: ...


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

    def __init__(self, provider: Callable[[], Snapshot] = demo_snapshot, controller: Controller | None = None,
                 opener: Callable[[str], object] = webbrowser.open, settings=None,
                 checker: Callable[[], list] | None = None,
                 merger: Callable[[str], object] | None = None):
        self._provider = provider     # アンダースコア始まりは公開されない
        self._controller = controller  # None なら見本表示のみ(監視しない)
        self._opener = opener          # 既定のブラウザで開く(テストでは差し替える)
        self._settings = settings      # SettingsStore。None なら設定画面は使えない
        self._checker = checker        # 環境チェック。None なら使えない
        self._merger = merger          # PR をマージする。None なら使えない
        self._on = False              # 初期状態は監視OFF(docs/requirements.md)

    def get_state(self) -> dict:
        """画面に出す状態を、JSON にできる形で返す。"""
        snap = self._provider()
        has_error = any(item_kind(i.status, i.error) == "err" for i in snap.items)   # 自動でやり直す失敗は赤にしない
        return {
            "on": self._on,
            "demo": snap.demo,
            "crystal": crystal_state(self._on, has_error, [i.status for i in snap.items]),
            "items": [
                {"number": i.number, "title": i.title,
                 "status": i.status.value if i.status else "未設定",
                 "kind": item_kind(i.status, i.error), "who": i.who,
                 "seconds": i.seconds, "note": i.note, "url": i.url, "pr_url": i.pr_url,
                 "retry": bool(i.error and item_kind(i.status, i.error) != "err"), "repo": i.repo, "key": i.key or str(i.number), "priority": i.priority}
                for i in snap.items
            ],
            "log": snap.log,
            "checked_at": snap.checked_at,
            "interval": snap.interval,
            "conn_error": snap.conn_error,
            "connected": not snap.conn_error and snap.checked_at > 0,
            "can_stop": snap.can_stop,
        }

    def set_monitor(self, on: bool) -> dict:
        """監視のON/OFFを切り替え、最新の状態を返す。"""
        self._on = bool(on)
        if self._controller:
            self._controller.start() if self._on else self._controller.stop()
        return self.get_state()

    def stop_running(self) -> dict:
        """実行中の AI を止める。止められたら True の意味で、最新の状態を返す。"""
        if self._controller:
            self._controller.stop_running()
        return self.get_state()

    def check_now(self) -> dict:
        """待たずに、すぐ Project を確認する(監視が ON のときだけ効く)。最新の状態を返す。"""
        if self._controller and self._on:
            self._controller.check_now()
        return self.get_state()

    def get_settings(self) -> dict:
        """現在の設定を返す。設定が使えないときは空。"""
        return self._settings.current() if self._settings else {}

    def save_settings(self, data: dict) -> dict:
        """設定を検証して保存する。結果は {ok, settings or error}。反映は再起動後。"""
        if not self._settings:
            return {"ok": False, "error": "設定は使えません。"}
        try:
            return {"ok": True, "settings": self._settings.save(data)}
        except ValueError as e:   # SettingsError は ValueError
            return {"ok": False, "error": str(e)}

    def check_environment(self) -> list[dict]:
        """git・gh・Project・AI のコマンドが使える状態かを確かめる。"""
        if not self._checker:
            return []
        return [{"name": c.name, "state": c.state, "detail": c.detail} for c in self._checker()]

    def open_link(self, url: str) -> bool:
        """Issue や PR を既定のブラウザで開く。github.com の https だけ許可する(任意の URL は開かない)。"""
        if not isinstance(url, str) or not url.startswith("https://github.com/"):
            return False
        self._opener(url)
        return True

    def merge_pr(self, url: str) -> dict:
        """御主人様がボタンを押した PR をマージする。結果は {ok, error}。

        画面に出ている「マージ判断待ち」の PR だけが対象(任意の URL はマージしない)。
        """
        if not self._merger:
            return {"ok": False, "error": "マージは使えません。"}
        ok_url = isinstance(url, str) and re.fullmatch(r"https://github\.com/[\w.-]+/[\w.-]+/pull/\d+", url)
        target = [i for i in self._provider().items
                  if i.pr_url == url and i.status is Status.READY_MERGE] if ok_url else []
        if not target:
            return {"ok": False, "error": "マージできる PR ではありません。"}
        try:
            self._merger(url)
        except Exception:   # 失敗の詳細(認証情報を含みうる)は画面に出さない
            return {"ok": False, "error": "マージできませんでした。競合や必要な確認が残っていないか、PR を開いて見てください。"}
        if self._controller and self._on:
            self._controller.check_now()   # マージ済みをすぐ確認して Done へ進める
        return {"ok": True}

    def reopen(self, key: str) -> dict:
        """Blocked の Issue を実装待ちへ戻す(画面のボタン)。結果は {ok, error}。"""
        if not self._controller or not isinstance(key, str):
            return {"ok": False, "error": "戻せません。"}
        item = next((i for i in self._provider().items if i.key == key), None)
        if item is None or item.status is not Status.BLOCKED:
            return {"ok": False, "error": "Blocked の Issue ではありません。"}
        try:
            ok = self._controller.reopen(key)
        except Exception:   # 詳細(認証情報を含みうる)は出さない
            ok = False
        return {"ok": True} if ok else {"ok": False, "error": "戻せませんでした。GitHub への接続を確認してください。"}
