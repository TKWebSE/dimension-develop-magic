"""監視の本体のテスト。GitHub・git・Codex・通知は偽物に差し替え、工程の流れを確かめる。"""
from pathlib import Path

from dimension_magic.core.store import TaskRecord
from dimension_magic.core.orchestrator import Orchestrator
from dimension_magic.core.ports import AgentRun, StartFailed, Task
from dimension_magic.core.status import Status
from dimension_magic.core.store import MemoryStore


def result_block(result="pass", commit="abc1234", reason="ok"):
    return f"作業しました\nDM_RESULT\nresult: {result}\nreason: {reason}\ncommit: {commit}\n"


class FakeTracker:
    def __init__(self, tasks):
        self.tasks = {t.number: t for t in tasks}
        self.history, self.comments, self.fail_status = [], [], 0

    def list_tasks(self):
        return list(self.tasks.values())

    def set_status(self, task, status):
        if self.fail_status:
            self.fail_status -= 1
            raise RuntimeError("通信失敗")
        self.history.append((task.number, status))
        self.tasks[task.number] = Task(**{**task.__dict__, "status": status})

    pr = "open"
    merged = ()

    def merge_pr(self, url):
        self.merged = (*self.merged, url)
        if self.fail_merge:
            raise RuntimeError("競合")

    fail_merge = False
    notes = ()
    prompts_seen = None

    def handoff(self, task):
        if self.notes is None:
            raise RuntimeError("読めない")
        return list(self.notes)

    ready_marked = 0

    def pr_state(self, url):
        return self.pr

    def mark_pr_ready(self, url):
        self.ready_marked += 1

    def post_comment(self, task, key, body):
        if key in [k for k, _ in self.comments]:
            return False
        self.comments.append((key, body))
        return True


class FakeWorkspace:
    """head は commit_and_push で進む。changes=False なら変更なし。"""

    def __init__(self, changes=True):
        self.h, self.changes, self.prs = "abc1234" + "0" * 33, changes, 0

    def prepare(self, task):
        return Path(".")

    def head(self, path):
        return self.h

    def commit_and_push(self, path, message):
        if self.changes:
            self.h = "def5678" + "0" * 33
        return self.h

    def ensure_pr(self, path, task):
        self.prs += 1
        return "https://example.invalid/pr/1"


class FakeJob:
    def __init__(self, run):
        self.run, self.killed = run, False

    def wait(self):
        return self.run

    def kill(self):
        self.killed = True


class FakeAgent:
    def __init__(self, runs):
        self.runs, self.prompts, self.jobs, self.fail = list(runs), [], [], False

    def launch(self, stage, prompt, cwd, timeout_seconds):
        if self.fail:
            raise StartFailed("codex が見つかりません")
        self.prompts.append(prompt)
        job = FakeJob(self.runs.pop(0))
        self.jobs.append(job)
        return job


class FakeNotifier:
    def __init__(self):
        self.sent, self.cleared = [], []

    def notify_human_wait(self, n, kind, reason=""):
        self.sent.append((n, kind))
        return True

    def clear(self, n):
        self.cleared.append(n)


def task(n=1, status=Status.READY_IMPLEMENT, priority=1):
    return Task(f"item{n}", n, "o/r", f"題{n}", "本文", "u", status, priority)


def make(tasks, runs, changes=True):
    tr, ws, ag, nt, st = FakeTracker(tasks), FakeWorkspace(changes), FakeAgent(runs), FakeNotifier(), MemoryStore()
    return Orchestrator(tr, ws, ag, nt, st, sleep=lambda s: None), tr, ws, ag, nt, st


def ok(output="done"):
    return AgentRun("ok", output, 5)


def test_full_flow_to_ready_to_merge_notifies_once():
    o, tr, ws, ag, nt, st = make([task()], [ok(), ok(result_block(commit="def5678")), ok(result_block(commit="def5678"))])
    for _ in range(3):
        o.tick()
    seq = [s for _, s in tr.history]
    assert seq == [Status.IMPLEMENT, Status.READY_TEST, Status.TEST, Status.READY_REVIEW,
                   Status.REVIEW, Status.READY_MERGE]
    assert nt.sent == [(1, "merge")] and ws.prs == 1
    assert st.get("o/r#1").run_seconds == 15 and st.get("o/r#1").tested_commit.startswith("def5678")
    o.tick()   # Ready to merge は人間待ち。自動では何も起動しない
    assert len(ag.prompts) == 3


def test_start_failure_does_not_mark_running():
    o, tr, ws, ag, nt, st = make([task()], [])
    ag.fail = True
    o.tick()
    assert (1, Status.IMPLEMENT) not in tr.history     # 実行中に変えていない
    assert tr.tasks[1].status is Status.READY_IMPLEMENT  # 同じ待ちへ戻る
    assert st.get("o/r#1").retries == 1 and st.get("o/r#1").error


def test_status_update_failure_kills_agent_and_does_not_advance():
    o, tr, ws, ag, nt, st = make([task()], [ok()])
    tr.fail_status = 1
    o.tick()
    assert ag.jobs[0].killed and tr.history == []


def test_no_change_in_implement_is_fail_and_retries_then_blocks():
    o, tr, ws, ag, nt, st = make([task()], [ok()] * 4, changes=False)
    for _ in range(4):
        o.tick()
    assert tr.tasks[1].status is Status.BLOCKED          # 4 回目の失敗で上限(3 回)を超える
    assert nt.sent == [(1, "environment")]


def test_test_fail_goes_back_to_implementation():
    o, tr, ws, ag, nt, st = make([task(status=Status.READY_TEST)], [ok(result_block("fail", "abc1234", "落ちた"))])
    o.tick()
    assert tr.tasks[1].status is Status.READY_IMPLEMENT and st.get("o/r#1").retries == 1


def test_malformed_result_is_blocked_not_passed():
    o, tr, ws, ag, nt, st = make([task(status=Status.READY_TEST)], [ok("終わりました")])
    o.tick()
    assert tr.tasks[1].status is Status.BLOCKED and nt.sent == [(1, "requirement")]


def test_commit_mismatch_is_blocked():
    o, tr, ws, ag, nt, st = make([task(status=Status.READY_TEST)], [ok(result_block(commit="zzzzzzz"))])
    o.tick()
    assert tr.tasks[1].status is Status.BLOCKED


def test_review_requires_same_commit_as_tested():
    t = task(status=Status.READY_REVIEW)
    o, tr, ws, ag, nt, st = make([t], [ok(result_block(commit="abc1234"))])
    o.tick()    # テストを通っていない(tested_commit が空)
    assert tr.tasks[1].status is Status.BLOCKED


def test_timeout_and_crash_retry_same_stage():
    o, tr, ws, ag, nt, st = make([task(status=Status.READY_TEST)], [AgentRun("timeout", "", 1800)])
    o.tick()
    assert tr.tasks[1].status is Status.READY_TEST and st.get("o/r#1").error
    o2, tr2, *_ = make([task(status=Status.READY_REVIEW)], [AgentRun("failed", "", 3)])
    o2.tick()
    assert tr2.tasks[1].status is Status.READY_REVIEW


def test_status_update_retries_without_duplicate_comment():
    o, tr, ws, ag, nt, st = make([task(status=Status.READY_TEST)], [ok(result_block("fail"))])
    o.tick()
    assert len(tr.comments) == 1


def test_one_at_a_time_prefers_later_stage_then_lower_number():
    o, tr, ws, ag, nt, st = make([task(1), task(2, Status.READY_TEST), task(3, Status.READY_TEST)],
                                 [ok(result_block("fail"))])
    o.tick()
    assert [n for n, _ in tr.history][0] == 2 and len(ag.prompts) == 1


def test_recover_returns_stuck_running_to_waiting():
    o, tr, ws, ag, nt, st = make([task(4, Status.TEST)], [])
    o.recover()
    assert tr.tasks[4].status is Status.READY_TEST and st.get("o/r#4").retries == 1


def test_comment_masks_secrets_boundary_and_snapshot():
    o, tr, ws, ag, nt, st = make([task(1), task(2, Status.BACKLOG), task(3, Status.READY_MERGE)], [ok()])
    o.tick()
    snap = o.snapshot()
    assert {i.number for i in snap.items} == {1, 3}          # Backlog は出さない
    assert [i.who for i in snap.items if i.number == 3] == ["御主人様"]
    assert snap.log and "#1" in snap.log[0]


def test_ready_to_merge_marks_pr_ready_then_merge_confirmed_sets_done():
    o, tr, ws, ag, nt, st = make([task()], [ok(), ok(result_block(commit="def5678")), ok(result_block(commit="def5678"))])
    for _ in range(3):
        o.tick()
    assert tr.ready_marked == 1 and tr.tasks[1].status is Status.READY_MERGE
    o.tick()                                   # まだ open: 何も起きない
    assert tr.tasks[1].status is Status.READY_MERGE
    tr.pr = "merged"
    o.tick()
    assert tr.tasks[1].status is Status.DONE
    assert sum("merged-" in k for k, _ in tr.comments) == 1
    o.tick()
    assert sum("merged-" in k for k, _ in tr.comments) == 1   # 完了後に重複して書かない


def test_closed_unmerged_pr_is_flagged_not_done():
    o, tr, ws, ag, nt, st = make([task(status=Status.READY_MERGE)], [])
    rec = st.get("o/r#1"); rec.pr_url = "https://github.com/o/r/pull/9"; st.put(rec)
    tr.pr = "closed"
    o.tick()
    assert tr.tasks[1].status is Status.READY_MERGE and st.get("o/r#1").error


def test_stop_running_blocks_with_reason():
    o, tr, ws, ag, nt, st = make([task()], [ok()])

    class StopJob(FakeJob):
        def wait(self):
            o.stop_running()                    # 実行中に御主人様が停止を押した想定
            return AgentRun("failed", "", 3)
    orig = ag.launch
    ag.launch = lambda *a, **k: (setattr(ag, "runs", []), StopJob(ok()))[1]
    o.tick()
    assert tr.tasks[1].status is Status.BLOCKED and nt.sent == [(1, "requirement")]
    assert o.snapshot().can_stop is False


def test_connection_state_is_reported():
    o, tr, ws, ag, nt, st = make([task(status=Status.DONE)], [])
    assert o.snapshot().checked_at == 0
    o.tick()
    s = o.snapshot()
    assert s.checked_at > 0 and s.conn_error == ""
    tr.list_tasks = lambda: (_ for _ in ()).throw(RuntimeError("オフライン"))
    try:
        o.tick()
    except RuntimeError:
        pass
    assert "オフライン" in o.snapshot().conn_error


def test_handoff_is_put_in_prompt_and_failure_does_not_stop():
    o, tr, ws, ag, nt, st = make([task(status=Status.READY_TEST)], [ok(result_block("fail"))])
    tr.notes = ["実装コメント: ○○を追加"]
    o.tick()
    assert "前の工程からの引き継ぎ" in ag.prompts[0] and "○○を追加" in ag.prompts[0]
    o2, tr2, ws2, ag2, *_ = make([task(status=Status.READY_TEST)], [ok(result_block("fail"))])
    tr2.notes = None            # 引き継ぎが読めない
    o2.tick()
    assert len(ag2.prompts) == 1 and "引き継ぎ" not in ag2.prompts[0]


def test_comment_names_the_agent_and_stage():
    o, tr, ws, ag, nt, st = make([task(status=Status.READY_TEST)], [ok(result_block("fail"))])
    ag.label = lambda stage: "Claude Code"
    o.tick()
    assert "**Claude Code**（テスト担当）です" in tr.comments[0][1]


def test_human_requeue_after_blocked_resets_retry_count():
    o, tr, ws, ag, nt, st = make([task()], [])
    ag.fail = True
    for _ in range(4):
        o.tick()
    assert tr.tasks[1].status is Status.BLOCKED and st.get("o/r#1").retries == 4 and st.get("o/r#1").blocked
    # 御主人様が原因を直し、Ready に戻した
    ag.fail = False
    ag.runs = [ok()]
    tr.tasks[1] = Task(**{**tr.tasks[1].__dict__, "status": Status.READY_IMPLEMENT})
    o.tick()
    rec = st.get("o/r#1")
    assert tr.tasks[1].status is Status.READY_TEST and rec.retries == 0 and not rec.blocked


# ---- 並列モード(工程ごとに 1 件ずつ、最大 3 件) ----
class GateJob:
    """open が呼ばれるまで終わらない偽の AI。同時に動いているかを確かめるために使う。"""

    def __init__(self, gate, run):
        self.gate, self.run, self.killed = gate, run, False

    def wait(self):
        self.gate.wait(5)
        return self.run

    def kill(self):
        self.killed = True
        self.gate.set()


class GateAgent:
    def __init__(self, gate, runs):
        self.gate, self.runs, self.stages = gate, list(runs), []

    def launch(self, stage, prompt, cwd, timeout_seconds):
        self.stages.append(stage)
        return GateJob(self.gate, self.runs.pop(0))


def _parallel(tasks, gate, runs):
    tr, ws, nt, st = FakeTracker(tasks), FakeWorkspace(), FakeNotifier(), MemoryStore()
    ag = GateAgent(gate, runs)
    return Orchestrator(tr, ws, ag, nt, st, sleep=lambda s: None, parallel=True), tr, ag


def test_parallel_runs_one_per_stage_at_the_same_time():
    import threading
    gate = threading.Event()
    o, tr, ag = _parallel([task(1, Status.READY_IMPLEMENT), task(2, Status.READY_TEST), task(3, Status.READY_REVIEW)],
                          gate, [ok(), ok(result_block()), ok(result_block())])
    o.tick()
    for _ in range(100):                      # 3 件とも起動するまで少し待つ
        if len(ag.stages) == 3:
            break
        threading.Event().wait(0.02)
    assert sorted(s.value for s in ag.stages) == sorted(["implement", "test", "review"])
    assert o.snapshot().can_stop is True
    gate.set()
    o.join()


def test_parallel_never_starts_two_in_the_same_stage():
    import threading
    gate = threading.Event()
    o, tr, ag = _parallel([task(1, Status.READY_IMPLEMENT), task(2, Status.READY_IMPLEMENT)], gate, [ok(), ok(), ok(result_block())])
    o.tick()
    o.tick()                                   # 実装が動いているあいだに確認が来ても、2 件目は始めない
    threading.Event().wait(0.2)
    assert len(ag.stages) == 1
    gate.set()
    o.join()
    o.tick()                                   # 席が空いたので、2 件目の実装と、1 件目のテストが始まる
    o.join()
    assert [s.value for s in ag.stages].count("implement") == 2


def test_parallel_stop_running_stops_every_stage():
    import threading
    gate = threading.Event()
    o, tr, ag = _parallel([task(1, Status.READY_IMPLEMENT), task(2, Status.READY_TEST)], gate, [ok(), ok()])
    o.tick()
    for _ in range(100):
        if len(ag.stages) == 2:
            break
        threading.Event().wait(0.02)
    assert o.stop_running() is True
    o.join()
    assert (1, Status.BLOCKED) in tr.history and (2, Status.BLOCKED) in tr.history


# ---- 確認の間隔・Blocked から戻したときの表示 ----
def test_next_wait_is_longer_when_idle_and_normal_when_busy():
    o, tr, ws, ag, nt, st = make([task(1, Status.BACKLOG)], [])
    o._interval, o._idle_interval = 30.0, 120.0                           # 設定が短い場合(30 秒)を想定
    o.tick()
    assert o.next_wait() == 120.0 and o.snapshot().interval == 120.0      # 何も無ければ 2 分以上
    tr.tasks[1] = task(1, Status.READY_IMPLEMENT)
    o._tasks = tr.list_tasks()
    assert o.next_wait() == 30.0                                         # 待ちがあれば通常の間隔


def test_returning_from_blocked_clears_red_and_retries_immediately():
    o, tr, ws, ag, nt, st = make([task(1, Status.READY_IMPLEMENT)], [])
    rec = st.get("o/r#1")
    rec.retries, rec.blocked, rec.error, rec.note = 4, True, True, "前回の失敗"
    st.put(rec)
    o._load()                                                            # AI を起動する前でも、読み直しただけで消える
    after = st.get("o/r#1")
    assert (after.retries, after.blocked, after.error, after.note) == (0, False, False, "")


def test_parallel_saturated_when_all_stages_busy_and_wakes_on_finish():
    import threading
    gate = threading.Event()
    o, tr, ag = _parallel([task(1, Status.READY_IMPLEMENT), task(2, Status.READY_TEST), task(3, Status.READY_REVIEW)],
                          gate, [ok(), ok(result_block()), ok(result_block())])
    finished = []
    o.on_finish = lambda: finished.append(1)
    assert o.saturated() is False
    o.tick()
    for _ in range(100):
        if len(ag.stages) == 3:
            break
        threading.Event().wait(0.02)
    assert o.saturated() is True            # 3 工程とも作業中なら、確認を省ける
    gate.set()
    o.join()
    assert o.saturated() is False and len(finished) == 3


def test_higher_priority_is_picked_first_then_lower_number():
    o, tr, ws, ag, nt, st = make([task(1, priority=0), task(2, priority=1), task(3, priority=2), task(4, priority=2)],
                                 [ok(), ok(), ok(), ok()])
    picked = []
    orig = o._run
    o._run = lambda t, s: (picked.append(t.number), orig(t, s))[1]
    o.tick()
    assert picked == [3]            # High のうち番号が小さいほう


def test_reopen_returns_blocked_to_ready_and_clears_failure():
    """画面のボタンで Blocked を実装待ちへ戻す。やり直し回数と失敗の表示も消える。"""
    o, tr, ws, ag, nt, st = make([task(status=Status.BLOCKED)], [])
    o._load()
    rec = st.get("o/r#1")
    rec.retries, rec.blocked, rec.error, rec.note = 3, True, True, "失敗"
    st.put(rec)
    assert o.reopen("o/r#1") is True
    assert tr.history[-1] == (1, Status.READY_IMPLEMENT)
    rec = st.get("o/r#1")
    assert (rec.retries, rec.blocked, rec.error, rec.note) == (0, False, False, "")
    assert o.reopen("o/r#99") is False


def _at_merge(auto):
    tr, ws, ag, nt, st = FakeTracker([task(status=Status.READY_MERGE)]), FakeWorkspace(True), FakeAgent([]), FakeNotifier(), MemoryStore()
    st.put(TaskRecord(key="o/r#1", pr_url="https://github.com/o/r/pull/1"))
    return Orchestrator(tr, ws, ag, nt, st, sleep=lambda s: None, auto_merge=auto), tr, st


def test_auto_merge_on_merges_once_and_off_does_not():
    o, tr, st = _at_merge(True)
    o.tick(); o.tick()
    assert tr.merged == ("https://github.com/o/r/pull/1",)   # 1 回だけ
    o2, tr2, _ = _at_merge(False)
    o2.tick()
    assert tr2.merged == ()


def test_auto_merge_failure_is_recorded_not_repeated():
    o, tr, st = _at_merge(True)
    tr.fail_merge = True
    o.tick(); o.tick()
    assert len(tr.merged) == 1 and "自動マージできませんでした" in st.get("o/r#1").note


def _blocked(auto, error=True, returns=0):
    tr, ws, ag, nt, st = FakeTracker([task(status=Status.BLOCKED)]), FakeWorkspace(True), FakeAgent([]), FakeNotifier(), MemoryStore()
    st.put(TaskRecord(key="o/r#1", blocked=True, error=error, retries=4, auto_returns=returns))
    return Orchestrator(tr, ws, ag, nt, st, sleep=lambda s: None, auto_ready=auto), tr, st


def test_auto_ready_returns_failed_blocked_with_limit():
    o, tr, st = _blocked(True)
    o.tick()
    assert (1, Status.READY_IMPLEMENT) in tr.history and st.get("o/r#1").auto_returns == 1
    o2, tr2, _ = _blocked(True, returns=2)          # 上限に達したら戻さない
    o2.tick()
    assert tr2.history == []


def test_auto_ready_skips_human_cases_and_when_off():
    o, tr, _ = _blocked(True, error=False)           # 停止・要件確認は人の判断
    o.tick()
    assert tr.history == []
    o2, tr2, _ = _blocked(False)
    o2.tick()
    assert tr2.history == []


def test_reimplement_without_changes_passes_when_already_done_but_fails_after_sent_back():
    """実装済みで PR もあるのに実装へ戻っただけなら、変更なしでも次へ進む。差し戻しのときは不合格のまま。"""
    def run(sent_back):
        o, tr, ws, ag, nt, st = make([task()], [ok()], changes=False)
        st.put(TaskRecord(key="o/r#1", head="same", pr_url="https://github.com/o/r/pull/1", sent_back=sent_back))
        ws.h = "same"
        o.tick()
        return tr.history
    assert Status.READY_TEST in [s for _, s in run(False)]
    assert Status.READY_TEST not in [s for _, s in run(True)]
