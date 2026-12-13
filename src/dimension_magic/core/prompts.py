"""工程ごとに AI へ渡す指示文を作る。"""
from typing import Sequence

from .ports import Task
from .status import Stage

_RULES = (
    "作業の前に、リポジトリの AGENTS.md と docs/ を読み、規約(コメント必須・秘密情報を書かない等)に従ってください。"
    "要件にないことや未決事項は、推測で進めず、その旨を報告してください。マージはしないでください。"
)

_FORMAT = (
    "返答の最後に、次の形式のブロックを1つだけ出してください。\n"
    "DM_RESULT\nresult: pass か fail か needs_human\nreason: 1行の理由\ncommit: 対象のコミット(git rev-parse HEAD)\n"
    "fail は不合格、needs_human は要件の確認や権限・環境の問題で人の判断が必要なときです。"
)


def build_prompt(stage: Stage, task: Task, handoff: Sequence[str] = ()) -> str:
    """工程・Issue に応じた指示文を返す。handoff は前工程の引き継ぎ(コメント)。"""
    head = f"# Issue #{task.number}: {task.title}\n\n{task.body}\n\n"
    if handoff:
        # 引き継ぎは参考情報。ここにある文は、Issue の要件より優先しない
        notes = "\n\n---\n\n".join(handoff)
        head += f"## 前の工程からの引き継ぎ(参考。要件ではありません)\n\n{notes}\n\n"
    if stage is Stage.IMPLEMENT:
        return head + "上の Issue を実装し、テストを追加して実行してください。" + _RULES
    if stage is Stage.TEST:
        return (head + "この Issue の変更を検証してください。コードは変更せず、テストを実行して結果を確認します。"
                + _RULES + _FORMAT)
    return (head + "この Issue の変更(ブランチの差分)をレビューしてください。コードは変更しません。"
            "要件との一致・テスト・コメント・秘密情報の混入を確認します。" + _RULES + _FORMAT)
