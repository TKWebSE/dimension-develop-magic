"""作業記録を JSON ファイルに保存する。途中で止まっても壊れないよう、書き込みは置き換えで行う。"""
import json
import os
import threading
from pathlib import Path

from dimension_magic.core.store import TaskRecord


class JsonStore:
    """TaskRecord を 1 つの JSON ファイルに保存する(Store の実装)。"""

    def __init__(self, path: Path):
        self._path, self._lock = path, threading.Lock()
        self._data: dict[str, dict] = {}
        try:
            self._data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass   # 無い・壊れているときは空から始める

    def get(self, key: str) -> TaskRecord:
        with self._lock:
            return TaskRecord.from_dict(self._data.get(key, {"key": key}))

    def put(self, record: TaskRecord) -> None:
        with self._lock:
            self._data[record.key] = record.to_dict()
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._data, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, self._path)   # 原子的に置き換える
