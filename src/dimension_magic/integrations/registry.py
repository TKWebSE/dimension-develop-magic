"""AI の名前(codex / claude)から Agent を作る。工程ごとの割り当て(Config.agents)を読んで AgentRouter にする。"""
from dimension_magic.core.router import AgentRouter
from dimension_magic.core.status import Stage

from .claude.agent import ClaudeAgent
from .codex.agent import CodexAgent

# 使える AI。増やすときはここに足す(core は変更しない)
FACTORIES = {"codex": CodexAgent, "claude": ClaudeAgent}
# Issue のコメントで名乗るときの表示名
LABELS = {"codex": "Codex", "claude": "Claude Code"}


def build_router(assignment: dict[str, str]) -> AgentRouter:
    """assignment は {"implement": "codex", "test": "claude", ...}。知らない名前・工程は ValueError。"""
    made = {}
    agents, labels = {}, {}
    for stage_name, ai in assignment.items():
        try:
            stage = Stage(stage_name)
        except ValueError:
            raise ValueError(f"知らない工程です: {stage_name}(implement / test / review)") from None
        if ai not in FACTORIES:
            raise ValueError(f"知らない AI です: {ai}({' / '.join(FACTORIES)})")
        agents[stage] = made.setdefault(ai, FACTORIES[ai]())   # 同じ AI は 1 つを使い回す
        labels[stage] = LABELS[ai]
    return AgentRouter(agents, labels)


def parse_assignment(text: str) -> dict[str, str]:
    """"implement=codex,test=claude,review=claude" の形式を辞書にする。"""
    pairs = [p.strip() for p in text.split(",") if p.strip()]
    result = {}
    for p in pairs:
        name, sep, ai = p.partition("=")
        if not sep or not name.strip() or not ai.strip():
            raise ValueError(f"形式が正しくありません: {p}(例: implement=codex,test=claude)")
        result[name.strip()] = ai.strip()
    return result
