"""設定。既定値のまま動き、保存先だけを環境に合わせる。対象リポジトリの決め方は Issue #11 で決める。"""
import os
from dataclasses import dataclass, field
from pathlib import Path


def data_dir() -> Path:
    """作業記録・作業フォルダの保存先。Windows は %LOCALAPPDATA%、それ以外はホーム配下。"""
    root = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    return Path(root) / "DimensionDevelopMagic"


@dataclass(frozen=True)
class Config:
    owner: str = "TKWebSE"
    project_number: int = 1
    repos: tuple[str, ...] = ("TKWebSE/dimension-develop-magic",)
    interval_seconds: float = 30.0
    base_dir: Path = field(default_factory=data_dir)
