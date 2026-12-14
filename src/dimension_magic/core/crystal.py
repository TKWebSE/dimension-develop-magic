"""クリスタルの色と、Issue 行の種類を決める。画面から独立した判断なので core に置く。

優先順位(上ほど優先): 監視OFF=灰 > エラー=血の赤 > 人間待ち=紫 > 進行中=青 > Issueなし=緑
(docs/requirements.md の「クリスタルの色」)
"""
from typing import Iterable

from .status import RUNNING, WAITING, Status, is_human_wait

# 自動実行の対象になっている(待ち or 実行中)Status
_ACTIVE = set(WAITING.values()) | set(RUNNING.values())


def crystal_state(on: bool, has_error: bool, statuses: Iterable[Status | None]) -> str:
    """クリスタルの状態を返す: off / err / wait / run / none。"""
    statuses = [s for s in statuses if s is not None]
    if not on:
        return "off"
    if has_error:
        return "err"
    if any(is_human_wait(s) for s in statuses):
        return "wait"
    if any(s in _ACTIVE for s in statuses):
        return "run"
    return "none"


def item_kind(status: Status | None, error: bool = False) -> str:
    """Issue 行の見た目の種類: err(対応が必要な失敗) / retry(自動でやり直し中の失敗) / wait / run / done / idle。色だけに頼らずラベルも併用する。"""
    if error:
        # 自動でやり直す待ち・実行中の失敗は、御主人様の対応が要らないので赤にしない(琥珀)
        return "retry" if status in _ACTIVE and not is_human_wait(status) else "err"
    if status is not None and is_human_wait(status):
        return "wait"
    if status in _ACTIVE:
        return "run"
    if status is Status.DONE:
        return "done"
    return "idle"
