"""工程(実装・テスト・レビュー)ごとに、使う AI を呼び分ける。

core は AI の種類を知らない。どの工程にどの Agent を割り当てるかだけを持つ。
割り当てのない工程は、起動失敗として扱う(別の AI へ勝手に切り替えない)。
"""
from pathlib import Path

from .ports import Agent, AgentJob, StartFailed
from .status import Stage


class AgentRouter:
    """Agent の窓口(ports.Agent)を満たし、工程に応じて割り当てた Agent へ渡す。"""

    def __init__(self, agents: dict[Stage, Agent], labels: dict[Stage, str] | None = None):
        self._agents = dict(agents)
        self._labels = dict(labels or {})   # 工程ごとの AI の表示名(コメントで名乗るのに使う)

    def label(self, stage: Stage) -> str:
        """その工程を担当する AI の表示名。割り当てがなければ「AI」。"""
        return self._labels.get(stage, "AI")

    def launch(self, stage: Stage, prompt: str, cwd: Path, timeout_seconds: int) -> AgentJob:
        agent = self._agents.get(stage)
        if agent is None:
            raise StartFailed(f"{stage.value} 工程に使う AI が設定されていません")
        return agent.launch(stage, prompt, cwd, timeout_seconds)
