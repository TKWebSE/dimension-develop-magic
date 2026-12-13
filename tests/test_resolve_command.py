"""コマンドの場所の解決。Windows の codex.cmd のように、名前だけでは起動できない CLI に備える。"""
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from dimension_magic.integrations import process
from dimension_magic.integrations.doctor import default_run
from dimension_magic.integrations.process import launch_process, resolve_command


@pytest.mark.skipif(sys.platform == "win32", reason="シェルスクリプトの偽コマンドは Windows では起動できない")
def test_resolves_through_path(tmp_path: Path, monkeypatch):
    tool = tmp_path / "dm_fake_tool"
    tool.write_text("#!/bin/sh\ncat\n", encoding="utf-8")
    tool.chmod(tool.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    assert resolve_command(("dm_fake_tool", "-x"))[0] == str(tool) and resolve_command(("dm_fake_tool", "-x"))[1:] == ["-x"]
    assert "hello" in launch_process(("dm_fake_tool",), "hello", tmp_path, 10).wait().output


def test_uses_resolved_path_for_cmd_shims(monkeypatch, tmp_path: Path):
    # Windows: 名前だけの "codex" ではなく、which が見つけた codex.CMD の場所で起動する
    monkeypatch.setattr(process.shutil, "which", lambda name: r"C:\\npm\\codex.CMD" if name == "codex" else None)
    seen = {}

    class P:
        def __init__(self, argv, **kw): seen["argv"] = argv
    monkeypatch.setattr(subprocess, "Popen", P)
    launch_process(("codex", "exec", "-"), "x", tmp_path, 5)
    assert seen["argv"] == [r"C:\\npm\\codex.CMD", "exec", "-"]


def test_missing_command_message_names_the_command(tmp_path: Path):
    with pytest.raises(FileNotFoundError) as e:
        launch_process(("dm-no-such-cli",), "x", tmp_path, 5)
    assert "dm-no-such-cli" in str(e.value) and "インストール" in str(e.value)
    code, text = default_run(["dm-no-such-cli", "--version"])
    assert code != 0 and "見つかりません" in text


def test_doctor_default_run_finds_real_command():
    code, text = default_run([sys.executable, "--version"])
    assert code == 0 and "Python" in text


def test_falls_back_to_known_install_location(monkeypatch, tmp_path: Path):
    # PATH に無くても、既定のインストール先(Codex アプリの bin など)にあれば見つける
    exe = tmp_path / "Programs" / "OpenAI" / "Codex" / "bin" / "codex.exe"
    exe.parent.mkdir(parents=True)
    exe.write_text("", encoding="utf-8")
    monkeypatch.setattr(process.shutil, "which", lambda name: None)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert resolve_command(("codex", "exec", "-"))[0] == str(exe)
    with pytest.raises(FileNotFoundError):
        resolve_command(("dm-unknown-cli",))


def test_missing_workdir_is_reported_separately(tmp_path: Path):
    with pytest.raises(FileNotFoundError) as e:
        launch_process((sys.executable, "-c", "pass"), "x", tmp_path / "なし", 5)
    assert "作業フォルダ" in str(e.value) and str(tmp_path) not in str(e.value)   # パスは公開コメントに載せない


def test_finds_winget_claude(monkeypatch, tmp_path: Path):
    exe = tmp_path / "Microsoft" / "WinGet" / "Packages" / "Anthropic.ClaudeCode_Microsoft.Winget.Source_x" / "claude.exe"
    exe.parent.mkdir(parents=True)
    exe.write_text("", encoding="utf-8")
    monkeypatch.setattr(process.shutil, "which", lambda name: None)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path / "none"))
    # 実機に claude が入っていても影響されないよう、ホームも空のフォルダにする
    monkeypatch.setattr(process.Path, "home", classmethod(lambda cls: tmp_path / "home"))
    assert resolve_command(("claude", "-p"))[0] == str(exe)


def test_prompt_is_sent_right_after_launch_not_at_wait(tmp_path: Path):
    """起動後に wait まで間が空いても、相手は指示文をすぐ受け取る(Claude Code は 3 秒で諦めるため)。"""
    import time
    job = launch_process((sys.executable, "-c", "import sys; sys.stdout.write(sys.stdin.read())"), "こんにちは", tmp_path, 10)
    time.sleep(1.0)                                   # wait を呼ばずに待つ。ここで指示文を受け取って終わっているはず
    assert job._proc.poll() is not None
    assert "こんにちは" in job.wait().output
