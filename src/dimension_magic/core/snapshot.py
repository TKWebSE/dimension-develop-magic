"""画面に出す状態(一覧とログ)。画面の部品に依存しない形で持つ。"""
from dataclasses import dataclass, field

from .status import Status


@dataclass(frozen=True)
class ViewItem:
    """Issue 一覧の 1 行。seconds は累計の実行時間(秒)。"""

    number: int
    title: str
    status: Status | None
    who: str = ""
    seconds: int = 0
    error: bool = False
    note: str = ""
    url: str = ""       # Issue の URL
    pr_url: str = ""    # PR の URL(まだ無ければ空)
    repo: str = ""      # リポジトリ名(owner/name)。番号は別リポジトリと重なる
    key: str = ""       # 画面での目印(repo#番号)。空なら番号だけで区別
    priority: int = 1   # 優先度(2=High / 1=Medium / 0=Low)


@dataclass(frozen=True)
class Snapshot:
    """画面に出す一瞬の状態。"""

    items: list[ViewItem] = field(default_factory=list)
    log: list[str] = field(default_factory=list)
    demo: bool = False
    checked_at: float = 0.0   # 最後に Project を確認できた時刻(epoch 秒)。0 なら未確認
    interval: float = 30.0    # 確認の間隔(秒)
    conn_error: str = ""     # GitHub に接続できないときの理由(伏せ字済み)。空なら正常
    can_stop: bool = False    # 実行中の AI があり、停止できるか
