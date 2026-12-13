"""環境チェックのテスト。コマンドは偽物に差し替える。"""
from dimension_magic.gui.api import Api
from dimension_magic.integrations.doctor import run_checks


def fake(missing=()):
    def run(args):
        if args[0] in missing or " ".join(args[:3]) in missing:
            return 127, "見つかりません"
        return 0, f"{args[0]} 1.0\n追加の行"
    return run


def by(checks):
    return {c.name: c for c in checks}


def test_all_ok_for_codex_only_skips_claude():
    c = by(run_checks("o", 1, {"codex"}, fake()))
    assert c["Codex"].state == "ok" and c["Claude Code"].state == "skip" and c["git"].state == "ok"


def test_missing_tools_are_ng_with_fix():
    c = by(run_checks("o", 1, {"codex", "claude"}, fake(missing=("codex", "gh auth status", "gh project view"))))
    assert c["Codex"].state == "ng" and "インストール" in c["Codex"].detail
    assert c["GitHub ログイン"].state == "ng" and "gh auth login" in c["GitHub ログイン"].detail
    assert c["Project を読める"].state == "ng" and "project" in c["Project を読める"].detail
    assert c["Claude Code"].state == "ok"


def test_secrets_in_tool_output_are_redacted():
    run = lambda a: (0, "git ghp_" + "a" * 30)
    assert "ghp_" not in by(run_checks("o", 1, set(), run))["git"].detail


def test_api_check_environment():
    api = Api(checker=lambda: run_checks("o", 1, {"codex"}, fake()))
    rows = api.check_environment()
    assert rows and set(rows[0]) == {"name", "state", "detail"} and Api().check_environment() == []
