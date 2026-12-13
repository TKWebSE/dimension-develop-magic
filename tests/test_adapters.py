"""保存・git 作業フォルダ・監視スレッド・Codex 起動 job のテスト。"""
import subprocess
import sys
import threading
import time
from pathlib import Path

from dimension_magic.core.monitor import Monitor
from dimension_magic.core.ports import Task
from dimension_magic.core.result import parse_result
from dimension_magic.core.store import TaskRecord
from dimension_magic.core.workflow import Outcome
from dimension_magic.integrations.codex.launcher import launch_codex
from dimension_magic.integrations.git.workspace import GitWorkspace
from dimension_magic.storage.json_store import JsonStore


def test_parse_result_takes_last_block_and_rejects_invalid():
    text = "DM_RESULT\nresult: fail\nreason: a\ncommit: 1\n途中\nDM_RESULT\nresult: pass\nreason: b\ncommit: abc"
    r = parse_result(text)
    assert r.outcome is Outcome.PASS and r.reason == "b" and r.commit == "abc"
    assert parse_result("なし") is None and parse_result("DM_RESULT\nresult: maybe") is None


def test_json_store_roundtrip_and_corrupt(tmp_path: Path):
    p = tmp_path / "d" / "r.json"
    s = JsonStore(p)
    s.put(TaskRecord("o/r#1", retries=2, note="あ"))
    assert JsonStore(p).get("o/r#1").retries == 2 and JsonStore(p).get("o/r#9").retries == 0
    p.write_text("{壊れ", encoding="utf-8")
    assert JsonStore(p).get("o/r#1").retries == 0


def _git(cwd, *a):
    return subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def test_git_workspace_clone_branch_commit_push(tmp_path: Path):
    origin = tmp_path / "origin.git"
    seed = tmp_path / "seed"
    _git(tmp_path, "init", "--bare", "-b", "main", str(origin))
    _git(tmp_path, "init", "-b", "main", str(seed))
    (seed / "a.txt").write_text("1", encoding="utf-8")
    _git(seed, "add", "-A")
    _git(seed, "-c", "user.name=t", "-c", "user.email=t@e.invalid", "commit", "-m", "init")
    _git(seed, "push", str(origin), "main")
    _git(origin, "symbolic-ref", "HEAD", "refs/heads/main")

    ws = GitWorkspace(tmp_path / "work", clone_url=lambda repo: str(origin))
    t = Task("i", 5, "o/r", "題", "", "", None)
    path = ws.prepare(t)
    assert _git(path, "branch", "--show-current") == "agent/issue-5"
    before = ws.head(path)
    assert ws.commit_and_push(path, "m") == before          # 変更なし
    (path / "b.txt").write_text("2", encoding="utf-8")
    after = ws.commit_and_push(path, "add b")
    assert after != before and "agent/issue-5" in _git(origin, "branch")
    again = ws.prepare(t)                                     # 2 回目はリモートのブランチを続きとして使う
    assert ws.head(again) == after


def test_monitor_ticks_and_stops():
    calls = threading.Event()

    class O:
        def recover(self): pass
        def tick(self): calls.set()
        def log(self, m): pass

    m = Monitor(O(), interval=0.05)
    m.start()
    assert calls.wait(2)
    m.stop()


def test_monitor_waits_longer_after_rate_limit(monkeypatch):
    """呼び出し回数が上限のときは、通常の間隔ではなく長めに待つ(叩き続けない)。"""
    import dimension_magic.core.monitor as mon
    monkeypatch.setattr(mon, "RATE_LIMIT_WAIT", 0.5)
    ticks = []

    class O:
        def recover(self): pass
        def tick(self):
            ticks.append(1)
            raise RuntimeError("API rate limit already exceeded")
        def log(self, m): pass

    m = Monitor(O(), interval=0.01)
    m.start()
    time.sleep(0.2)
    m.stop()
    assert len(ticks) == 1   # 0.2 秒のあいだに 2 回目は来ない


def test_monitor_check_now_wakes_the_wait():
    """作業が無いときは長く待つが、「今すぐ確認」ですぐに次の確認へ進む。"""
    ticks = []

    class O:
        def recover(self): pass
        def tick(self): ticks.append(1)
        def next_wait(self): return 60.0     # 通常なら 1 分待つ
        def log(self, m): pass

    m = Monitor(O(), interval=0.01)
    m.start()
    time.sleep(0.2)
    assert len(ticks) == 1
    m.check_now()
    time.sleep(0.2)
    assert len(ticks) == 2
    m.stop()


def test_monitor_skips_ticks_while_saturated():
    """3 工程とも作業中のあいだは確認しない。作業が終わって起こされたら、確認を再開する。"""
    ticks = []
    state = {"full": True}

    class O:
        def recover(self): pass
        def tick(self): ticks.append(1)
        def saturated(self): return state["full"]
        def next_wait(self): return 0.01
        def log(self, m): pass

    o = O()
    m = Monitor(o, interval=0.01)
    m.start()
    time.sleep(0.2)
    assert ticks == []                      # 埋まっているので確認しない
    state["full"] = False
    o.on_finish()                           # 作業が終わった合図
    time.sleep(0.2)
    assert ticks
    m.stop()


def test_launch_codex_job_wait_and_kill(tmp_path: Path):
    job = launch_codex("hi", tmp_path, 10, (sys.executable, "-c", "import sys; print(sys.stdin.read())"))
    assert job.wait().kind == "ok"
    slow = launch_codex("x", tmp_path, 60, (sys.executable, "-c", "import time; time.sleep(30)"))
    slow.kill()
    assert slow.wait().kind == "failed"
