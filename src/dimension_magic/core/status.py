"""Project の Status と、工程(実装・テスト・レビュー)の定義。

名前は GitHub Project「開発ハーネス」の Status と完全に一致させる。
勝手に新設・改名しない(docs/requirements.md の「ステータス」)。
"""
from enum import Enum


class Status(str, Enum):
    """Project の Status 11個。値は GitHub 上の名前そのもの。"""

    BACKLOG = "Backlog"
    READY_IMPLEMENT = "Ready for implementation"
    IMPLEMENT = "Implementation"
    READY_TEST = "Ready for testing"
    TEST = "Testing"
    READY_REVIEW = "Ready for review"
    REVIEW = "Review"
    READY_MERGE = "Ready to merge"
    DONE = "Done"
    NOT_PLANNED = "Not planned"
    BLOCKED = "Blocked"


class Stage(str, Enum):
    """AI が担当する工程。"""

    IMPLEMENT = "implement"
    TEST = "test"
    REVIEW = "review"


# 工程ごとの「待ち」と「実行中」の Status
WAITING = {
    Stage.IMPLEMENT: Status.READY_IMPLEMENT,
    Stage.TEST: Status.READY_TEST,
    Stage.REVIEW: Status.READY_REVIEW,
}
RUNNING = {
    Stage.IMPLEMENT: Status.IMPLEMENT,
    Stage.TEST: Status.TEST,
    Stage.REVIEW: Status.REVIEW,
}

# 制限時間(分)。暫定値。運用して調整する(docs/requirements.md)。
TIME_LIMIT_MINUTES = {Stage.IMPLEMENT: 60, Stage.TEST: 30, Stage.REVIEW: 20}


def time_limit_seconds(stage: Stage) -> int:
    """工程の制限時間を秒で返す。"""
    return TIME_LIMIT_MINUTES[stage] * 60


def stage_of_waiting(status: Status) -> Stage | None:
    """「待ち」の Status なら、起動すべき工程を返す。それ以外は None(自動実行しない)。"""
    for stage, waiting in WAITING.items():
        if waiting == status:
            return stage
    return None


def stage_of_running(status: Status) -> Stage | None:
    """「実行中」の Status なら、その工程を返す。それ以外は None。"""
    for stage, running in RUNNING.items():
        if running == status:
            return stage
    return None


def is_human_wait(status: Status) -> bool:
    """人間待ち(マージ判断 / Blocked)か。通知とクリスタルの紫の対象。"""
    return status in (Status.READY_MERGE, Status.BLOCKED)
