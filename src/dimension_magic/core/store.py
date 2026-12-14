"""Issue ごとの作業記録。やり直し回数・累計の実行時間・PR・テスト済みコミットなどを覚える。

再起動後の復旧(docs/requirements.md「注意点」)に使うので、保存先(Store)は差し替えられる。
"""
from dataclasses import asdict, dataclass, fields


@dataclass
class TaskRecord:
    """1 件の Issue の記録。key は「オーナー/リポジトリ#番号」。"""

    key: str
    retries: int = 0              # やり直しに数えた回数(合計3回まで)
    run_seconds: float = 0.0      # 累計の実行時間(秒)
    running_stage: str = ""       # 実行中の工程(空なら実行中ではない)
    started_at: float = 0.0       # 実行中の工程の開始時刻
    head: str = ""                # 実装で作った最新のコミット
    tested_commit: str = ""       # テストに合格したコミット(レビューは同じコミットを見る)
    pr_url: str = ""
    blocked: bool = False         # Blocked にした(人が待ち状態へ戻したら、やり直し回数を数え直す)
    error: bool = False           # エラーで止まっているか(クリスタルの赤)
    sent_back: bool = False       # テスト・レビューで不合格になり、実装へ差し戻された(直しが必要)
    auto_returns: int = 0         # 失敗で Blocked になったものを、自動で待ちへ戻した回数
    note: str = ""                # 画面に出す理由・留意点

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "TaskRecord":
        """保存された辞書から復元する。知らない項目は無視する。"""
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known})


class MemoryStore:
    """メモリ上だけの保存先。テスト用。"""

    def __init__(self):
        self._data: dict[str, dict] = {}

    def get(self, key: str) -> TaskRecord:
        return TaskRecord.from_dict(self._data.get(key, {"key": key}))

    def put(self, record: TaskRecord) -> None:
        self._data[record.key] = record.to_dict()
