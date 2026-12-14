"""画面から変えられる設定(Project・許可リポジトリ・確認間隔・Windows 通知)。settings.json に保存する。

画面から来る値は信用せず、ここで検証する。保存した設定は、アプリを再起動したときに反映する。
"""
import json
import os
import re
from dataclasses import dataclass, replace
from pathlib import Path

from .config import Config

_REPO = re.compile(r"^!?(\*|[A-Za-z0-9_.-]+/([A-Za-z0-9_.-]+|\*))$")   # オーナー/名前、オーナー/*、先頭の ! は除外
# 以前の既定値。保存された設定がこれと同じなら、利用者が選んだものではないので新しい既定へ移す
_OLD_DEFAULT_REPOS = ("TKWebSE/dimension-develop-magic",)
_OWNER = re.compile(r"^[A-Za-z0-9-]+$")
MIN_INTERVAL, MAX_INTERVAL = 10, 3600
# 選べる AI と工程(integrations/registry.py の FACTORIES と同じ。テストで一致を確認する)
AI_CHOICES = ("codex", "claude")
STAGES = ("implement", "test", "review")
DEFAULT_AGENTS = {s: "codex" for s in STAGES}


class SettingsError(ValueError):
    """設定の値が正しくない。メッセージは画面にそのまま出せる日本語。"""


def validate(data: dict) -> dict:
    """画面から来た辞書を検証し、保存できる形にそろえる。"""
    try:
        owner = str(data["owner"]).strip()
        number = int(data["project_number"])
        interval = int(data["interval_seconds"])
    except (KeyError, TypeError, ValueError):
        raise SettingsError("入力が正しくありません。") from None
    repos = data.get("repos", [])
    if isinstance(repos, str):
        repos = repos.replace(",", "\n").splitlines()
    repos = [str(r).strip() for r in repos if str(r).strip()]
    if not _OWNER.match(owner):
        raise SettingsError("オーナー名は英数字とハイフンだけにしてください。")
    if number < 1:
        raise SettingsError("Project の番号は 1 以上にしてください。")
    if not MIN_INTERVAL <= interval <= MAX_INTERVAL:
        raise SettingsError(f"確認の間隔は {MIN_INTERVAL}〜{MAX_INTERVAL} 秒にしてください。")
    bad = [r for r in repos if not _REPO.match(r)]
    if bad:
        raise SettingsError(f"リポジトリは「オーナー/名前」(全部なら「*」か「オーナー/*」、除外は先頭に !)の形で入れてください: {bad[0]}")
    if not any(not r.startswith("!") for r in repos):
        raise SettingsError("許可するリポジトリを 1 つ以上入れてください(除外だけでは何も許可されません)。")
    agents = {**DEFAULT_AGENTS, **(data.get("agents") or {})}
    if set(agents) != set(STAGES) or any(a not in AI_CHOICES for a in agents.values()):
        raise SettingsError("使う AI は、実装・テスト・レビューそれぞれ codex か claude を選んでください。")
    return {"owner": owner, "project_number": number, "interval_seconds": interval,
            "repos": sorted(set(repos)), "notify": bool(data.get("notify", True)),
            "auto_merge": bool(data.get("auto_merge", True)),
            "auto_ready": bool(data.get("auto_ready", True)), "agents": agents}


@dataclass
class SettingsStore:
    """設定の読み書き。壊れていたら既定値に戻す。"""

    path: Path

    def load(self) -> Config:
        """保存された設定を反映した Config を返す。無い・壊れているときは既定値。"""
        base = Config()
        try:
            v = validate(json.loads(self.path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            return base
        repos = tuple(v["repos"])
        if repos == _OLD_DEFAULT_REPOS:
            repos = base.repos   # 以前の既定のまま(一度も変えていない)なら、新しい既定へ切り替える
        return replace(base, owner=v["owner"], project_number=v["project_number"], repos=repos,
                       interval_seconds=float(v["interval_seconds"]), notify=v["notify"], auto_merge=v["auto_merge"], auto_ready=v["auto_ready"],
                       agents=v["agents"])

    def current(self) -> dict:
        """画面に出す現在の設定。"""
        c = self.load()
        return {"owner": c.owner, "project_number": c.project_number, "repos": list(c.repos),
                "interval_seconds": int(c.interval_seconds), "notify": c.notify, "auto_merge": c.auto_merge, "auto_ready": c.auto_ready,
                "agents": dict(c.agents)}

    def save(self, data: dict) -> dict:
        """検証して保存する。壊れないよう置き換えで書く。"""
        v = validate(data)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(v, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)
        return self.current()
