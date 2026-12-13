"""工程ごとの AI の呼び分け(ルーター・割り当ての読み取り・Claude Code のコマンド)のテスト。"""
import sys
from pathlib import Path

import pytest

from dimension_magic.core.ports import StartFailed
from dimension_magic.core.router import AgentRouter
from dimension_magic.core.status import Stage
from dimension_magic.integrations.claude.agent import CHECK, IMPLEMENT, ClaudeAgent
from dimension_magic.integrations.cli_agent import CliAgent
from dimension_magic.integrations.registry import build_router, parse_assignment


class Rec:
    """どの工程で呼ばれたかを覚える偽の Agent。"""

    def __init__(self, name, calls):
        self.name, self.calls = name, calls

    def launch(self, stage, prompt, cwd, timeout_seconds):
        self.calls.append((self.name, stage))
        return object()


def test_router_dispatches_by_stage():
    calls = []
    r = AgentRouter({Stage.IMPLEMENT: Rec("codex", calls), Stage.TEST: Rec("claude", calls),
                     Stage.REVIEW: Rec("claude", calls)})
    for s in Stage:
        r.launch(s, "p", Path("."), 1)
    assert calls == [("codex", Stage.IMPLEMENT), ("claude", Stage.TEST), ("claude", Stage.REVIEW)]


def test_router_unassigned_stage_is_start_failed():
    with pytest.raises(StartFailed):
        AgentRouter({Stage.IMPLEMENT: Rec("codex", [])}).launch(Stage.TEST, "p", Path("."), 1)


def test_parse_assignment_and_registry_errors():
    assert parse_assignment("implement=codex, test=claude") == {"implement": "codex", "test": "claude"}
    for bad in ("implement", "implement=", "=codex"):
        with pytest.raises(ValueError):
            parse_assignment(bad)
    with pytest.raises(ValueError):
        build_router({"implement": "gpt"})
    with pytest.raises(ValueError):
        build_router({"deploy": "codex"})
    assert build_router({"implement": "codex", "test": "claude", "review": "claude"}) is not None


def test_claude_permissions_differ_by_stage():
    # 実装だけが編集を許可され、テスト・レビューは読み取り専用(plan)
    assert "acceptEdits" in IMPLEMENT and "plan" in CHECK and "acceptEdits" not in CHECK
    assert "-p" in IMPLEMENT and "Bash(git:*)" not in CHECK   # 検証側は git の全操作を許さない
    assert ClaudeAgent is not None


def test_cli_agent_uses_stage_command_and_reports_missing_command(tmp_path: Path):
    py = (sys.executable, "-c", "import sys; print('STAGE-' + sys.stdin.read())")
    agent = CliAgent(py, {Stage.TEST: (sys.executable, "-c", "print('TEST-CMD')")})
    assert "STAGE-hi" in agent.launch(Stage.IMPLEMENT, "hi", tmp_path, 10).wait().output
    assert "TEST-CMD" in agent.launch(Stage.TEST, "hi", tmp_path, 10).wait().output
    with pytest.raises(StartFailed):
        CliAgent(("dimension-magic-no-such-command",)).launch(Stage.REVIEW, "x", tmp_path, 1)


def test_router_labels_and_comment_introduces_agent():
    from dimension_magic.core.orchestrator import _comment
    from dimension_magic.core.store import TaskRecord
    from dimension_magic.core.workflow import Outcome
    r = build_router({"implement": "codex", "test": "claude", "review": "claude"})
    assert r.label(Stage.IMPLEMENT) == "Codex" and r.label(Stage.TEST) == "Claude Code"
    assert AgentRouter({}).label(Stage.REVIEW) == "AI"                      # 割り当てなしは「AI」
    c = _comment(Stage.REVIEW, Outcome.PASS, "問題なし", TaskRecord("o/r#1"), None, r.label(Stage.REVIEW))
    assert "**Claude Code**（レビュー担当）です" in c and "レビュー工程" in c
