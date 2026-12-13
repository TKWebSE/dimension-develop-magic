"""Windows 通知。人間待ちに入ったときだけ、同じ内容を 1 回だけ出す。

追加ライブラリなし: PowerShell の通知(バルーン)を使う。
- 文面は環境変数で渡し、コマンド文字列に埋め込まない(Issue のタイトル等による注入を防ぐ)。
- 通知できなくても例外にしない。画面の人間待ち一覧には別に残る(docs/requirements.md)。
"""
import os
import subprocess
from typing import Callable

# 人間待ちの種類(要件の確認 / 権限・環境の対応 / マージ判断を区別する)
KINDS = {
    "requirement": "要件の確認が必要です",
    "environment": "権限や環境の対応が必要です",
    "merge": "マージの判断が必要です",
}

# 通知を出す PowerShell。タイトルと本文は環境変数 DM_TITLE / DM_BODY から読む。
_SCRIPT = r"""
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$n = New-Object System.Windows.Forms.NotifyIcon
$n.Icon = [System.Drawing.SystemIcons]::Information
$n.Visible = $true
$n.ShowBalloonTip(10000, $env:DM_TITLE, $env:DM_BODY, [System.Windows.Forms.ToolTipIcon]::Info)
Start-Sleep -Seconds 8
$n.Dispose()
"""

# 実際に通知を出す関数(タイトル, 本文) -> 成功したか
Sender = Callable[[str, str], bool]


def powershell_sender(title: str, body: str) -> bool:
    """PowerShell で通知を出す。Windows 以外や失敗では False を返す(例外にしない)。"""
    if os.name != "nt":
        return False
    try:
        subprocess.Popen(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", _SCRIPT],
            env={**os.environ, "DM_TITLE": title, "DM_BODY": body},
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return True
    except OSError:
        return False


class NullNotifier:
    """Windows 通知を OFF にしたときの代わり。通知は出さない(画面の人間待ち一覧には残る)。"""

    def notify_human_wait(self, issue_number: int, kind: str, reason: str = "") -> bool:
        return False

    def clear(self, issue_number: int) -> None:
        pass


class Notifier:
    """同じ状態を読み直すたびに鳴らさないよう、通知済みを覚えておく。"""

    def __init__(self, sender: Sender = powershell_sender):
        self._send = sender
        self._seen: set[tuple[int, str]] = set()   # (Issue 番号, 種類)

    def notify_human_wait(self, issue_number: int, kind: str, reason: str = "") -> bool:
        """人間待ちを通知する。戻り値は、今回通知を出せたか。

        同じ (Issue, 種類) は 2 回目以降は出さない。出せなかった場合も「通知済み」として
        数える(再起動までは鳴らし直さない)。一覧への表示は呼び出し側で行う。
        """
        if kind not in KINDS:
            raise ValueError(f"未知の種類: {kind}")
        key = (issue_number, kind)
        if key in self._seen:
            return False
        self._seen.add(key)
        title = f"#{issue_number} {KINDS[kind]}"
        return self._send(title, reason or "Issue または PR を開いて確認してください。")

    def clear(self, issue_number: int) -> None:
        """人間待ちが解消したら呼ぶ。次に人間待ちになったとき、また通知できる。"""
        self._seen = {k for k in self._seen if k[0] != issue_number}
