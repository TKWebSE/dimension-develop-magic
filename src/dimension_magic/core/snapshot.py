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


@dataclass(frozen=True)
class Snapshot:
    """画面に出す一瞬の状態。"""

    items: list[ViewItem] = field(default_factory=list)
    log: list[str] = field(default_factory=list)
    demo: bool = False
