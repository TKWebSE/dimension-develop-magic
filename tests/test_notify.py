"""通知のテスト。実際には鳴らさず、偽の送信関数で確かめる。"""
import pytest

from dimension_magic.integrations.notify.toast import Notifier


class Spy:
    """送信を記録するだけの偽物。"""

    def __init__(self, ok=True):
        self.sent, self.ok = [], ok

    def __call__(self, title, body):
        self.sent.append((title, body))
        return self.ok


def test_notifies_once_per_issue_and_kind():
    spy = Spy()
    n = Notifier(spy)
    assert n.notify_human_wait(7, "merge") is True
    assert n.notify_human_wait(7, "merge") is False   # 読み直しても鳴らさない
    assert n.notify_human_wait(7, "environment") is True  # 種類が違えば通知する
    assert len(spy.sent) == 2
    assert "#7" in spy.sent[0][0] and "マージ" in spy.sent[0][0]


def test_clear_allows_notifying_again():
    spy = Spy()
    n = Notifier(spy)
    n.notify_human_wait(7, "merge")
    n.clear(7)
    assert n.notify_human_wait(7, "merge") is True
    assert len(spy.sent) == 2


def test_failure_does_not_raise_or_repeat():
    spy = Spy(ok=False)
    n = Notifier(spy)
    assert n.notify_human_wait(1, "requirement") is False   # 通知できなくても例外にしない
    assert n.notify_human_wait(1, "requirement") is False
    assert len(spy.sent) == 1                                 # 鳴らし直さない


def test_unknown_kind_is_rejected():
    with pytest.raises(ValueError):
        Notifier(Spy()).notify_human_wait(1, "なぞ")


def test_toast_script_uses_env_and_escapes_and_falls_back():
    from dimension_magic.integrations.notify import toast
    s = toast._SCRIPT
    # 文面は環境変数から読み、XML に入れる前にエスケープする(Issue のタイトルによる注入を防ぐ)
    assert "$env:DM_TITLE" in s and "SecurityElement]::Escape($env:DM_TITLE)" in s and "SecurityElement]::Escape($env:DM_BODY)" in s
    assert "ToastGeneric" in s and "ShowBalloonTip" in s        # トースト、失敗時はバルーン
    assert "{title}" not in s and "{body}" not in s
    assert toast._icon_path().endswith("icon.png")              # リポジトリ内の絵が見つかる
