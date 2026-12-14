"""アプリの起動口。ここで部品をつないで画面を立ち上げる。"""
from dimension_magic.core.monitor import Monitor
from dimension_magic.core.orchestrator import Orchestrator
from dimension_magic.core.store import MemoryStore
from dimension_magic.gui.api import Api
from dimension_magic.gui.app import run
from dimension_magic.integrations.doctor import run_checks
from dimension_magic.integrations.git.workspace import GitWorkspace
from dimension_magic.integrations.github.client import GitHubClient
from dimension_magic.integrations.github.tracker import GitHubTracker
from dimension_magic.integrations.notify.toast import Notifier, NullNotifier
from dimension_magic.integrations.registry import build_router
from dimension_magic.storage.config import Config, agents_from_env, data_dir
from dimension_magic.storage.json_store import JsonStore
from dimension_magic.storage.settings import SettingsStore


def build_api(config: Config | None = None) -> Api:
    """本物の部品をつないだ Api を作る。監視は初期 OFF のまま(御主人様が ON にする)。"""
    settings = SettingsStore(data_dir() / "settings.json")
    cfg = config or settings.load()
    client = GitHubClient(cfg.owner, cfg.project_number, set(cfg.repos))
    orch = Orchestrator(
        GitHubTracker(client), GitWorkspace(cfg.base_dir / "work"), build_router(agents_from_env(cfg.agents)),
        Notifier() if cfg.notify else NullNotifier(),
        JsonStore(cfg.base_dir / "records.json"), interval=cfg.interval_seconds,
        auto_merge=cfg.auto_merge, auto_ready=cfg.auto_ready, parallel=True,   # 実装・テスト・レビューを、工程ごとに 1 件ずつ同時に進める(最大 3 件)
    )
    agents = agents_from_env(cfg.agents)
    return Api(orch.snapshot, Monitor(orch, cfg.interval_seconds), settings=settings,
               merger=client.merge_pr,
               checker=lambda: run_checks(cfg.owner, cfg.project_number, set(agents.values())))


def main() -> int:
    """アプリを起動する。画面を閉じると終了する。"""
    return run(build_api())


if __name__ == "__main__":
    raise SystemExit(main())
