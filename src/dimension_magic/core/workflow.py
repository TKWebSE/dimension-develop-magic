"""工程の結果から、次の Status とやり直し回数を決める。外部に一切触れない純粋なロジック。"""
from dataclasses import dataclass
from enum import Enum

from .status import RUNNING, WAITING, Stage, Status

# やり直しは 1 件の Issue につき合計 3 回まで。超えたら Blocked(人間待ち)。
MAX_RETRIES = 3


class Outcome(str, Enum):
    """工程が終わったときの結果。"""

    PASS = "pass"                    # 合格(工程の成果物ができた)
    FAIL = "fail"                    # 不合格(テスト失敗・レビュー指摘など)。実装へ差し戻す
    NEEDS_HUMAN = "needs_human"      # 要件確認・権限や環境の問題。人間待ち
    START_FAILED = "start_failed"    # AI の起動に失敗
    TIMEOUT = "timeout"              # 制限時間超過
    CRASHED = "crashed"              # AI が異常終了(終了コードが 0 以外)


@dataclass(frozen=True)
class Decision:
    """次の状態。retries は「やり直しに数えた回数」の累計。"""

    status: Status
    retries: int


def decide(stage: Stage, outcome: Outcome, retries: int) -> Decision:
    """工程の結果から、次の Status とやり直し回数を決める。"""
    if outcome is Outcome.NEEDS_HUMAN:
        # 要件確認・権限や環境は、回数に数えず人間へ渡す
        return Decision(Status.BLOCKED, retries)

    if outcome is Outcome.PASS:
        # 合格: 実装 → テスト待ち、テスト → レビュー待ち、レビュー → マージ判断
        passed = {
            Stage.IMPLEMENT: Status.READY_TEST,
            Stage.TEST: Status.READY_REVIEW,
            Stage.REVIEW: Status.READY_MERGE,
        }
        return Decision(passed[stage], retries)

    # ここから先は「やり直し」。回数を 1 つ増やし、上限を超えたら Blocked。
    retries += 1
    if retries > MAX_RETRIES:
        return Decision(Status.BLOCKED, retries)

    if outcome is Outcome.FAIL:
        # テスト失敗・レビュー指摘は、実装へ差し戻す
        return Decision(Status.READY_IMPLEMENT, retries)

    # 起動失敗・時間超過・異常終了: 同じ工程の「待ち」に戻して再試行する
    return Decision(WAITING[stage], retries)


def can_start(status: Status) -> bool:
    """この Status の Issue を、AI 起動の対象として拾ってよいか。"""
    return status in WAITING.values()


def running_status(stage: Stage) -> Status:
    """起動に成功したあとに変える「実行中」の Status。"""
    return RUNNING[stage]
