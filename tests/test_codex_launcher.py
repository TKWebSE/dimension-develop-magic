"""Codex 起動のテスト。本物の Codex の代わりに、Python 自身を偽の Codex として使う。"""
import sys
from pathlib import Path

from dimension_magic.core.workflow import Outcome
from dimension_magic.integrations.codex.launcher import run_codex, to_outcome


def _fake(code: str) -> tuple[str, ...]:
    # python -c "<code>" を Codex の代わりに実行する
    return (sys.executable, "-c", code)


def test_success_reads_prompt_from_stdin(tmp_path: Path):
    r = run_codex("こんにちは", tmp_path, 10, _fake("import sys; print(sys.stdin.read())"))
    assert r.kind == "ok" and r.started and "こんにちは" in r.output
    assert to_outcome(r) is Outcome.PASS


def test_missing_command_is_start_failed(tmp_path: Path):
    # コマンドが存在しない → 起動失敗。進行中に変えてはいけない
    r = run_codex("x", tmp_path, 10, ("dimension-magic-no-such-command",))
    assert r.kind == "start_failed" and not r.started
    assert to_outcome(r) is Outcome.START_FAILED


def test_timeout_stops_the_process(tmp_path: Path):
    r = run_codex("x", tmp_path, 1, _fake("import time; time.sleep(30)"))
    assert r.kind == "timeout" and r.seconds < 10
    assert to_outcome(r) is Outcome.TIMEOUT


def test_nonzero_exit_is_failed(tmp_path: Path):
    r = run_codex("x", tmp_path, 10, _fake("import sys; sys.exit(3)"))
    assert r.kind == "failed" and to_outcome(r) is Outcome.CRASHED


def test_output_is_redacted_and_clipped(tmp_path: Path):
    code = "print('ghp_' + 'a' * 30); print('x' * 10000)"
    r = run_codex("x", tmp_path, 10, _fake(code))
    assert "ghp_" not in r.output and len(r.output) <= 4001
