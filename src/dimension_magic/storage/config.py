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
    repos: tuple[str, ...] = ("*",)   # 既定は「Project に入っているものすべて」。毎回リポジトリを設定しなくてよい
    interval_seconds: float = 120.0
    auto_merge: bool = True       # レビュー合格(Ready to merge)の PR を、アプリが自動でマージする
    auto_ready: bool = True       # 失敗で Blocked になった Issue を、自動で実装待ちへ戻す(回数に上限あり)
    notify: bool = True           # Windows 通知。OFF でも画面の人間待ち一覧には残る
    base_dir: Path = field(default_factory=data_dir)
    # 工程ごとに使う AI(codex / claude)。既定は全工程 Codex。環境変数 DM_AGENTS で変えられる
    # 例: DM_AGENTS=implement=codex,test=claude,review=claude
    agents: dict[str, str] = field(default_factory=lambda: {"implement": "codex", "test": "codex", "review": "codex"})


def agents_from_env(default: dict[str, str]) -> dict[str, str]:
    """環境変数 DM_AGENTS があれば、指定した工程だけ上書きする。"""
    from dimension_magic.integrations.registry import parse_assignment
    text = os.environ.get("DM_AGENTS", "")
    return {**default, **parse_assignment(text)} if text.strip() else dict(default)
