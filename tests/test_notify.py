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
