"""core のステータス遷移とやり直し回数のテスト。外部なしで動く。"""
import pytest

from dimension_magic.core.redact import redact
from dimension_magic.core.status import (
    RUNNING, WAITING, Stage, Status, is_human_wait, stage_of_running,
    stage_of_waiting, time_limit_seconds,
)
from dimension_magic.core.workflow import (
    MAX_RETRIES, Decision, Outcome, can_start, decide,
)


def test_status_names_match_project():
    # GitHub Project の Status 名と一致していること(11個)
    names = {s.value for s in Status}
    assert len(names) == 11
    assert "Ready for implementation" in names and "Blocked" in names


def test_pass_moves_forward():
    # 合格すると次の「待ち」へ進み、レビュー合格でマージ判断になる
    assert decide(Stage.IMPLEMENT, Outcome.PASS, 0) == Decision(Status.READY_TEST, 0)
    assert decide(Stage.TEST, Outcome.PASS, 0) == Decision(Status.READY_REVIEW, 0)
    assert decide(Stage.REVIEW, Outcome.PASS, 0) == Decision(Status.READY_MERGE, 0)


@pytest.mark.parametrize("stage", [Stage.TEST, Stage.REVIEW])
def test_fail_returns_to_implementation(stage):
    # テスト失敗・レビュー指摘は実装へ差し戻し、回数に数える
    assert decide(stage, Outcome.FAIL, 0) == Decision(Status.READY_IMPLEMENT, 1)


@pytest.mark.parametrize("outcome", [Outcome.START_FAILED, Outcome.TIMEOUT])
def test_start_failure_and_timeout_retry_same_stage(outcome):
    # 起動失敗・時間超過は同じ工程の待ちに戻して再試行する
    assert decide(Stage.TEST, outcome, 0) == Decision(Status.READY_TEST, 1)


def test_retry_limit_blocks_after_three():
    # 3 回までは再試行できるが、4 回目で Blocked
    assert decide(Stage.IMPLEMENT, Outcome.TIMEOUT, MAX_RETRIES - 1).status is Status.READY_IMPLEMENT
    assert decide(Stage.IMPLEMENT, Outcome.TIMEOUT, MAX_RETRIES).status is Status.BLOCKED
    assert decide(Stage.REVIEW, Outcome.FAIL, MAX_RETRIES).status is Status.BLOCKED


def test_needs_human_blocks_without_counting():
    # 要件確認・権限や環境は回数に数えず Blocked
    assert decide(Stage.TEST, Outcome.NEEDS_HUMAN, 1) == Decision(Status.BLOCKED, 1)


def test_only_waiting_statuses_can_start():
    # 自動実行の対象は「待ち」の 3 つだけ
    startable = {s for s in Status if can_start(s)}
    assert startable == set(WAITING.values())
    assert not can_start(Status.BACKLOG) and not can_start(Status.READY_MERGE)


def test_stage_lookup_and_limits():
    assert stage_of_waiting(Status.READY_REVIEW) is Stage.REVIEW
    assert stage_of_running(Status.TEST) is Stage.TEST
    assert stage_of_waiting(Status.TEST) is None
    assert [time_limit_seconds(s) for s in Stage] == [3600, 1800, 1200]
    assert set(RUNNING) == set(WAITING) == set(Stage)


def test_human_wait():
    assert is_human_wait(Status.READY_MERGE) and is_human_wait(Status.BLOCKED)
    assert not is_human_wait(Status.REVIEW)


def test_redact_removes_tokens_and_user_paths():
    # トークンとユーザーフォルダのパスが伏せ字になること
    text = "token ghp_" + "a" * 30 + " at C:\\Users\\taro\\work"
    out = redact(text)
    assert "ghp_" not in out and "taro" not in out and "***" in out
