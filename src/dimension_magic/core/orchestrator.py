"""監視の本体。Project を確認し、「待ち」の Issue を拾って AI を起動し、結果を Status に反映する。

外部(GitHub・git・Codex・通知・保存)はすべて ports 経由で受け取る。ここには外部の知識を置かない。
決まり(docs/requirements.md):
- 同時実行は、並列モードなら「工程ごとに 1 件(最大 3 件)」、そうでなければ 1 件。同じ Issue・同じ工程を二重起動しない。
- AI の起動に成功してから「実行中」へ変える。起動失敗では変えない。
- 更新に失敗したら工程を進めない。再試行でも同じコメントを重複投稿しない。
- やり直しは合計 3 回まで。超えたら Blocked。
"""
import threading
import time
from collections import deque
from pathlib import Path
from typing import Callable

from .ports import Agent, AgentRun, Notifier, StartFailed, Store, Task, Tracker, Workspace
from .prompts import build_prompt
from .result import parse_result
from .crystal import item_kind
from .snapshot import Snapshot, ViewItem
from .status import (RUNNING, Stage, Status, is_human_wait, stage_of_running, stage_of_waiting,
                     time_limit_seconds)
from .store import TaskRecord
from .workflow import MAX_RETRIES, Outcome, decide

_LABEL = {Stage.IMPLEMENT: "実装", Stage.TEST: "テスト", Stage.REVIEW: "レビュー"}
_OUTCOME_LABEL = {
    Outcome.PASS: "合格", Outcome.FAIL: "不合格(実装へ差し戻し)", Outcome.NEEDS_HUMAN: "要確認(人間待ち)",
    Outcome.START_FAILED: "起動に失敗", Outcome.TIMEOUT: "制限時間超過", Outcome.CRASHED: "異常終了",
}
# 完了に近い工程を先に処理する(レビュー > テスト > 実装)
_RANK = {Stage.REVIEW: 3, Stage.TEST: 2, Stage.IMPLEMENT: 1}
# 「エラー」として赤く示す結果
_ERRORS = {Outcome.START_FAILED, Outcome.TIMEOUT, Outcome.CRASHED}
_HIDDEN = {Status.BACKLOG, Status.NOT_PLANNED}   # 画面の一覧に出さない Status
_DONE_SHOWN = 5                                  # 一覧に出す Done の件数
IDLE_MIN_INTERVAL = 120.0                        # 作業が無いときの確認間隔の下限(秒)。設定が短くても、これより頻繁には確認しない
AUTO_READY_MAX = 2                               # 1 つの Issue を自動で Ready に戻す回数の上限(超えたら人に任せる)
_UPDATE_TRIES = 3                                # Status 更新の再試行回数


class Orchestrator:
    """tick で Project を確認し、待ちの Issue を拾って処理する。

    parallel=False: 1 回の tick で 1 件だけ、最後まで処理する(同時実行 1 件)。
    parallel=True : 工程(実装・テスト・レビュー)ごとに 1 件ずつ、別スレッドで同時に処理する(最大 3 件)。
    """

    def __init__(self, tracker: Tracker, workspace: Workspace, agent: Agent, notifier: Notifier,
                 store: Store, clock: Callable[[], float] = time.time,
                 sleep: Callable[[float], None] = time.sleep, interval: float = 120.0,
                 parallel: bool = False, idle_interval: float | None = None,
                 auto_merge: bool = False, auto_ready: bool = False):
        self.tracker, self.workspace, self.agent = tracker, workspace, agent
        self.notifier, self.store = notifier, store
        self._clock, self._sleep, self._interval = clock, sleep, interval
        self._checked_at, self._conn_error = 0.0, ""
        self._parallel = parallel
        self._auto_merge = auto_merge            # Ready to merge の PR を自動でマージする(設定で切り替え)
        self._auto_ready = auto_ready            # 失敗で Blocked になった Issue を自動で待ちへ戻す(上限 AUTO_READY_MAX 回)
        self._merge_tried: set[str] = set()      # 自動マージを試した PR(失敗を繰り返さない。再起動で解除)
        # 待ちも実行中も無いときの確認間隔。呼び出し回数を節約するため、通常の間隔より長くする
        self._idle_interval = idle_interval if idle_interval is not None else max(interval, IDLE_MIN_INTERVAL)
        self._lock = threading.Lock()     # 下の 3 つと _tasks を、複数の作業スレッドから守る
        self._jobs: dict[Stage, object] = {}   # 工程ごとの実行中の AI(停止操作用)
        self._stopped: set[Stage] = set()      # 御主人様が停止を押した工程
        self._busy: set[str] = set()           # 作業中の Issue(同じ Issue の二重起動を防ぐ)
        self._stage_of_busy: dict[str, Stage] = {}   # 作業中の Issue がいる工程(工程ごとに 1 件に絞る)
        self._workers: list[threading.Thread] = []
        self.on_finish: Callable[[], None] | None = None   # 作業が 1 件終わったら呼ぶ(監視がすぐ次を確認するため)
        self._tasks: list[Task] = []
        self._log: deque[str] = deque(maxlen=50)

    # ---- ログと画面用の状態 ----
    def log(self, message: str) -> None:
        """画面のログに 1 行足す(新しいものが上に出る)。"""
        self._log.append(f"{time.strftime('%H:%M', time.localtime(self._clock()))} {message}")

    def snapshot(self) -> Snapshot:
        """画面に渡す状態。一覧は Backlog / Not planned を除き、Done は新しい 5 件まで。"""
        items = []
        for t in self._tasks:
            if t.status is None or t.status in _HIDDEN:
                continue
            rec = self.store.get(t.key)
            seconds = rec.run_seconds + (self._clock() - rec.started_at if rec.running_stage else 0)
            running = stage_of_running(t.status)
            if running is not None:
                who = self._who(running)
            elif is_human_wait(t.status):
                who = "御主人様"
            else:
                who = ""
            items.append(ViewItem(t.number, t.title, t.status, who, int(seconds), rec.error, rec.note,
                                  t.url, rec.pr_url, t.repo, t.key, t.priority))
        # 並び: 対応が必要(エラー・人間待ち)→実行中→AI の待ち→Done。同じ中では優先度の高い順、番号の小さい順
        def order(i: ViewItem):
            kind = item_kind(i.status, i.error)
            return ({"err": 0, "wait": 0, "run": 1}.get(kind, 2), -i.priority, i.repo, i.number)
        done = sorted((i for i in items if i.status is Status.DONE), key=lambda i: -i.number)[:_DONE_SHOWN]
        rest = sorted((i for i in items if i.status is not Status.DONE), key=order)
        return Snapshot(items=rest + done, log=list(self._log)[::-1], checked_at=self._checked_at,
                        interval=self.next_wait(), conn_error=self._conn_error, can_stop=bool(self._jobs))

    # ---- 起動時の復旧 ----
    def recover(self) -> None:
        """「実行中」のまま残った Issue を、待ちへ戻す。再起動や停止で AI のプロセスは消えているため。

        同時実行は 1 件なので、起動時に実行中のものは必ず取り残し。やり直し回数に数える。
        """
        self._load()
        for t in self._tasks:
            stage = stage_of_running(t.status) if t.status else None
            if stage is None:
                continue
            self.log(f"#{t.number} は実行中のまま残っていたため、{_LABEL[stage]}の待ちへ戻します")
            rec = self.store.get(t.key)
            self._finish(t, stage, rec, Outcome.START_FAILED,
                         "前回の実行が途中で止まっていました(PC の停止・再起動など)")

    # ---- 1 回の確認 ----
    def stop_running(self) -> bool:
        """実行中の AI を止める(御主人様の操作)。止めた Issue は理由を残して Blocked にする。"""
        with self._lock:
            running = list(self._jobs.items())
            self._stopped.update(stage for stage, _ in running)
        for _, job in running:
            job.kill()
        return bool(running)

    def reopen(self, key: str) -> bool:
        """Blocked の Issue を、実装待ちへ戻す(御主人様が画面のボタンを押したとき)。戻せたら True。

        やり直し回数と失敗の表示は消す。Blocked 以外は戻さない。
        """
        task = next((t for t in self._tasks if t.key == key), None)
        if task is None or task.status is not Status.BLOCKED:
            return False
        self._update_status(task, Status.READY_IMPLEMENT)
        rec = self.store.get(task.key)
        rec.retries, rec.blocked, rec.error, rec.note, rec.auto_returns = 0, False, False, "", 0
        self.store.put(rec)
        self.log(f"#{task.number} を実装待ちへ戻しました")
        return True

    def saturated(self) -> bool:
        """3 つの工程がすべて作業中か。そうなら、確認しても新しく始められないので、確認を省ける。"""
        return self._parallel and len(set(self._stage_of_busy.values())) >= len(Stage)

    def next_wait(self) -> float:
        """次の確認までの秒数。待ち・実行中の作業があれば通常の間隔、何も無ければ長めにあける。

        すぐ確認したいときは、画面の「今すぐ確認」で待たずに確認できる。
        """
        busy = bool(self._jobs) or any(
            t.status and (stage_of_waiting(t.status) or stage_of_running(t.status)) for t in self._tasks)
        return self._interval if busy else max(self._interval, self._idle_interval)

    def _load(self) -> None:
        """Project を読み直す。通信の成否と時刻を、画面の接続状態のために覚える。"""
        try:
            self._tasks = self.tracker.list_tasks()
        except Exception as e:  # noqa: BLE001
            self._conn_error = str(e)[:200] or "接続できません"
            raise
        self._conn_error, self._checked_at = "", self._clock()
        self._clear_returned()
        self._auto_ready_blocked()

    def _clear_returned(self) -> None:
        """Blocked にした Issue を、人が待ちへ戻したら、すぐに赤い表示とやり直し回数を消す。

        AI が動き始めるのを待たずに消すことで、画面に前回の失敗が残らないようにする。
        """
        for t in self._tasks:
            if not (t.status and stage_of_waiting(t.status)):
                continue
            rec = self.store.get(t.key)
            if rec.blocked or rec.retries > MAX_RETRIES:
                rec.retries, rec.blocked, rec.error, rec.note = 0, False, False, ""
                self.store.put(rec)

    def _auto_ready_blocked(self) -> None:
        """失敗(再試行の上限超え・異常終了など)で Blocked になった Issue を、自動で実装待ちへ戻す。

        御主人様の停止・要件の確認が必要なもの(error でない Blocked)は戻さない。
        無限に繰り返さないよう、1 つの Issue につき AUTO_READY_MAX 回まで。
        """
        if not self._auto_ready:
            return
        for t in self._tasks:
            if t.status is not Status.BLOCKED:
                continue
            rec = self.store.get(t.key)
            if not (rec.blocked and rec.error) or rec.auto_returns >= AUTO_READY_MAX:
                continue
            n = rec.auto_returns + 1
            if self.reopen(t.key):
                rec = self.store.get(t.key)
                rec.auto_returns = n
                self.store.put(rec)
                self.log(f"#{t.number} を自動で実装待ちへ戻しました({n}/{AUTO_READY_MAX} 回目)")

    def _confirm_merges(self) -> None:
        """マージ待ちの PR が実際にマージされたかを確かめ、確認できたら Done にする(AI は使わない)。"""
        for t in self._tasks:
            rec = self.store.get(t.key)
            if t.status is not Status.READY_MERGE or not rec.pr_url:
                continue
            try:
                state = self.tracker.pr_state(rec.pr_url)
                if state == "merged":
                    self.tracker.post_comment(t, f"merged-{rec.pr_url}", "## マージを確認しました\n\nPR がマージされたため、完了にします。")
                    self.tracker.set_status(t, Status.DONE)
                    rec.error, rec.note = False, "マージを確認しました"
                    self.store.put(rec)
                    self.notifier.clear(t.number)
                    self.log(f"#{t.number} のマージを確認し、完了にしました")
                elif state == "open" and self._auto_merge and rec.pr_url not in self._merge_tried:
                    # 設定でオートマージが ON のとき、レビューまで合格した PR をマージする。失敗は 1 回だけ記録して人へ任せる
                    self._merge_tried.add(rec.pr_url)
                    try:
                        self.tracker.merge_pr(rec.pr_url)
                        self.log(f"#{t.number} の PR を自動でマージしました")
                    except Exception as e:  # noqa: BLE001
                        rec.note = "自動マージできませんでした。競合などがないか PR を確認し、手動でマージしてください"
                        self.store.put(rec)
                        self.log(f"#{t.number} の自動マージに失敗しました: {e}")
                elif state == "closed":
                    rec.error, rec.note = True, "PR がマージされずに閉じられています。確認してください"
                    self.store.put(rec)
            except Exception as e:  # noqa: BLE001 - 次の確認でやり直す
                self.log(f"#{t.number} のマージ確認に失敗しました: {e}")

    def tick(self) -> None:
        """Project を確認し、マージの確認と、拾える Issue の処理をする。"""
        self._load()
        self._confirm_merges()
        waiting = [(t, s) for t in self._tasks if t.status and (s := stage_of_waiting(t.status))]
        if not waiting:
            return
        if self._parallel:
            self._start_free_stages(waiting)
            return
        task, stage = max(waiting, key=lambda ts: (_RANK[ts[1]], ts[0].priority, -ts[0].number))
        self._run(task, stage)

    def _start_free_stages(self, waiting: list[tuple[Task, Stage]]) -> None:
        """空いている工程ごとに、待ちの Issue(番号の小さい順)を 1 件ずつ別スレッドで始める。"""
        self._workers = [w for w in self._workers if w.is_alive()]
        for stage in sorted(Stage, key=lambda s: -_RANK[s]):
            with self._lock:
                if any(st is stage for st in self._busy_stages()):
                    continue   # この工程は作業中
                candidates = sorted((t for t, s in waiting if s is stage and t.key not in self._busy),
                                    key=lambda t: (-t.priority, t.number))
                if not candidates:
                    continue
                task = candidates[0]
                self._busy.add(task.key)
                self._stage_of_busy[task.key] = stage
            worker = threading.Thread(target=self._work, args=(task, stage), name=f"work-{stage.value}", daemon=True)
            self._workers.append(worker)
            worker.start()

    def _busy_stages(self) -> list[Stage]:
        return list(self._stage_of_busy.values())

    def _work(self, task: Task, stage: Stage) -> None:
        """作業スレッドの本体。例外で落ちても、工程の席を必ず空ける。"""
        try:
            self._run(task, stage)
        except Exception as e:  # noqa: BLE001
            self.log(f"#{task.number} の{_LABEL[stage]}で想定外のエラーが起きました: {e}")
        finally:
            with self._lock:
                self._busy.discard(task.key)
                self._stage_of_busy.pop(task.key, None)
            if self.on_finish:
                self.on_finish()

    def join(self, timeout: float | None = None) -> None:
        """作業スレッドの完了を待つ(テストと終了処理用)。"""
        for w in list(self._workers):
            w.join(timeout)

    def _run(self, task: Task, stage: Stage) -> None:
        rec = self.store.get(task.key)
        self.notifier.clear(task.number)   # 人間待ちを抜けたので、次の人間待ちでまた通知できる
        if rec.blocked or rec.retries > MAX_RETRIES:
            # Blocked にしたものを、人が待ちへ戻した。原因は直したはずなので、やり直しの回数を数え直す
            rec.retries, rec.blocked, rec.error = 0, False, False
            self.store.put(rec)
        try:
            workdir = self.workspace.prepare(task)
            before = self.workspace.head(workdir)
        except Exception as e:  # noqa: BLE001 - 外部の失敗は理由を残して再試行に回す
            self._finish(task, stage, rec, Outcome.START_FAILED, f"作業フォルダを用意できませんでした: {e}")
            return
        try:
            job = self.agent.launch(stage, build_prompt(stage, task, self._handoff(task)), workdir,
                                    time_limit_seconds(stage))
        except StartFailed as e:
            self._finish(task, stage, rec, Outcome.START_FAILED, f"AI を起動できませんでした: {e}")
            return

        # 起動に成功してから「実行中」へ変える。変えられなければ AI を止めて、工程を進めない
        try:
            self.tracker.set_status(task, RUNNING[stage])
        except Exception as e:  # noqa: BLE001
            job.kill()
            self.log(f"#{task.number} を「実行中」にできなかったため中止しました: {e}")
            return
        rec.running_stage, rec.started_at, rec.error = stage.value, self._clock(), False
        self.store.put(rec)
        self.log(f"#{task.number} {_LABEL[stage]}を開始しました")

        with self._lock:
            self._jobs[stage] = job
            self._stopped.discard(stage)
        try:
            run = job.wait()
        finally:
            with self._lock:
                self._jobs.pop(stage, None)
        outcome, reason = self._judge(stage, task, rec, workdir, before, run)
        with self._lock:
            self._stopped.discard(stage)
        self._finish(task, stage, rec, outcome, reason, run)

    # ---- 結果の判定 ----
    def _judge(self, stage: Stage, task: Task, rec: TaskRecord, workdir: Path, before: str,
               run: AgentRun) -> tuple[Outcome, str]:
        if stage in self._stopped:
            return Outcome.NEEDS_HUMAN, "御主人様の操作で停止しました。内容を確認して、再開する場合は Ready に戻してください"
        if run.kind == "timeout":
            return Outcome.TIMEOUT, "制限時間を超えたため、停止しました"
        if run.kind == "failed":
            return Outcome.CRASHED, "AI が異常終了しました"
        try:
            if stage is Stage.IMPLEMENT:
                return self._judge_implement(task, rec, workdir, before)
            return self._judge_check(stage, rec, workdir, run)
        except Exception as e:  # noqa: BLE001
            return Outcome.START_FAILED, f"結果の反映に失敗しました: {e}"

    def _judge_implement(self, task: Task, rec: TaskRecord, workdir: Path, before: str):
        """実装: 変更をコミット・push し、下書き PR を用意する。変更が無ければ不合格(再試行)。"""
        after = self.workspace.commit_and_push(workdir, f"Resolve #{task.number}: {task.title}")
        if after == before:
            if rec.head == after and rec.pr_url and not rec.sent_back:
                # 前に実装済みで PR もある(再起動・Status の戻りで実装へ戻っただけ)。直す点は無いので、次の工程へ進める
                return Outcome.PASS, f"すでに実装済みです(コミット {after[:7]})。テストへ進みます"
            return Outcome.FAIL, "変更がありませんでした"
        rec.head = after
        rec.pr_url = rec.pr_url or self.workspace.ensure_pr(workdir, task)
        return Outcome.PASS, f"コミット {after[:7]} を下書き PR にしました"

    def _judge_check(self, stage: Stage, rec: TaskRecord, workdir: Path, run: AgentRun):
        """テスト・レビュー: AI の結果ブロックを読み、対象コミットを確かめる。不正なら推測せず人間待ち。"""
        parsed = parse_result(run.output)
        if parsed is None:
            return Outcome.NEEDS_HUMAN, "AI の結果の形式が不正でした(DM_RESULT を読み取れません)"
        head = self.workspace.head(workdir)
        if parsed.commit and not head.startswith(parsed.commit[:7]):
            return Outcome.NEEDS_HUMAN, "AI が報告したコミットが、実際の対象と一致しません"
        if stage is Stage.REVIEW and rec.tested_commit != head:
            return Outcome.NEEDS_HUMAN, "テスト後に差分が変わっています。前のテスト合格は使えません"
        if stage is Stage.TEST and parsed.outcome is Outcome.PASS:
            rec.tested_commit = head
        return parsed.outcome, parsed.reason or _OUTCOME_LABEL[parsed.outcome]

    # ---- 結果の反映 ----
    def _finish(self, task: Task, stage: Stage, rec: TaskRecord, outcome: Outcome, reason: str,
                run: AgentRun | None = None) -> None:
        """次の Status を決め、コメントを 1 回だけ投稿し、Status を更新して記録・通知する。"""
        decision = decide(stage, outcome, rec.retries)
        rec.retries = decision.retries
        rec.run_seconds += run.seconds if run else 0
        rec.running_stage, rec.started_at = "", 0.0
        rec.error = outcome in _ERRORS or (decision.status is Status.BLOCKED and outcome is not Outcome.NEEDS_HUMAN)
        rec.note = reason
        rec.blocked = decision.status is Status.BLOCKED
        if stage is Stage.IMPLEMENT and outcome is Outcome.PASS:
            rec.sent_back = False
        elif stage is not Stage.IMPLEMENT and outcome is Outcome.FAIL:
            rec.sent_back = True   # 直しが必要。実装で変更が無ければ、不合格のままにする
        # 同じ結果のコメントは重複させない(Status 更新の再試行でも 1 回だけ)
        key = f"{stage.value}-{rec.retries}-{outcome.value}-{rec.head[:7]}"
        try:
            self.tracker.post_comment(task, key, _comment(stage, outcome, reason, rec, run, self._who(stage)))
            self._update_status(task, decision.status)
        except Exception as e:  # noqa: BLE001 - 更新に失敗したら工程を進めない
            self.log(f"#{task.number} の更新に失敗しました。工程を進めません: {e}")
            self.store.put(rec)
            return
        self.store.put(rec)
        self.log(f"#{task.number} {_LABEL[stage]}: {_OUTCOME_LABEL[outcome]} → {decision.status.value}")
        if decision.status is Status.READY_MERGE:
            self._mark_ready(task, rec)
            self.notifier.notify_human_wait(task.number, "merge", reason)
        elif decision.status is Status.BLOCKED:
            kind = "requirement" if outcome is Outcome.NEEDS_HUMAN else "environment"
            self.notifier.notify_human_wait(task.number, kind, reason)

    def _who(self, stage: Stage) -> str:
        """この工程を担当した AI の名前。名乗りのコメントに使う。分からなければ「AI」。"""
        label = getattr(self.agent, "label", None)
        return label(stage) if callable(label) else "AI"

    def _handoff(self, task: Task) -> list[str]:
        """前工程の引き継ぎを読む。読めなくても作業は止めず、引き継ぎなしで進める。"""
        try:
            return self.tracker.handoff(task)
        except Exception as e:  # noqa: BLE001
            self.log(f"#{task.number} の引き継ぎを読めませんでした(引き継ぎなしで進めます): {e}")
            return []

    def _mark_ready(self, task: Task, rec: TaskRecord) -> None:
        """マージ判断に入ったら、下書き PR をレビュー可能にする。失敗しても止めず、ログに残す。"""
        if not rec.pr_url:
            return
        try:
            self.tracker.mark_pr_ready(rec.pr_url)
        except Exception as e:  # noqa: BLE001
            self.log(f"#{task.number} の PR をレビュー可能にできませんでした(手動で確認してください): {e}")

    def _update_status(self, task: Task, status: Status) -> None:
        """Status を更新する。一時的な失敗に備えて数回やり直す。"""
        for attempt in range(_UPDATE_TRIES):
            try:
                self.tracker.set_status(task, status)
                return
            except Exception:  # noqa: BLE001
                if attempt == _UPDATE_TRIES - 1:
                    raise
                self._sleep(2)


def _comment(stage: Stage, outcome: Outcome, reason: str, rec: TaskRecord, run: AgentRun | None,
             who: str = "AI") -> str:
    """Issue に残す工程コメント。最初に「どの AI が、どの工程の担当か」を名乗り、結果・対象コミット・所要時間と、AI の出力の末尾を書く。"""
    lines = [f"## {_LABEL[stage]}工程: {_OUTCOME_LABEL[outcome]}", "",
             f"**{who}**（{_LABEL[stage]}担当）です。{_LABEL[stage]}工程を担当しました。", "", reason, ""]
    if rec.head:
        lines.append(f"- 対象コミット: `{(rec.tested_commit or rec.head)[:7]}`")
    if rec.pr_url:
        lines.append(f"- PR: {rec.pr_url}")
    if rec.retries:
        lines.append(f"- やり直し: {rec.retries} 回目(合計 3 回まで)")
    if run:
        lines.append(f"- 所要時間: {int(run.seconds)} 秒")
        # コードブロックを壊さないよう、出力中のバッククォート3つは置き換える
        tail = run.output[-1500:].replace("```", "'''")
        if tail.strip():
            lines += ["", "<details><summary>AI の出力(末尾)</summary>", "", "```", tail, "```", "</details>"]
    return "\n".join(lines)
