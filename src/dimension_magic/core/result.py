"""AI の返答の末尾にある結果ブロック(DM_RESULT)を読み取る。形式は Issue #7 で合意。

    DM_RESULT
    result: pass          (pass / fail / needs_human)
    reason: 1 行の理由
    commit: 対象のコミット

ブロックが無い・形式が不正なときは None を返す。呼び出し側は推測で合格にせず、人間待ちにする。
"""
import re
from dataclasses import dataclass

from .workflow import Outcome

_MARK = "DM_RESULT"
_LINE = re.compile(r"^\s*(result|reason|commit)\s*:\s*(.*?)\s*$", re.IGNORECASE)
_OUTCOMES = {"pass": Outcome.PASS, "fail": Outcome.FAIL, "needs_human": Outcome.NEEDS_HUMAN}


@dataclass(frozen=True)
class ParsedResult:
    outcome: Outcome
    reason: str
    commit: str


def parse_result(output: str) -> ParsedResult | None:
    """出力の中で最後の DM_RESULT ブロックを読む。"""
    lines = output.splitlines()
    starts = [i for i, ln in enumerate(lines) if ln.strip() == _MARK]
    if not starts:
        return None
    fields: dict[str, str] = {}
    for ln in lines[starts[-1] + 1:]:
        m = _LINE.match(ln)
        if m:
            fields[m.group(1).lower()] = m.group(2)
        elif ln.strip() and not ln.strip().startswith("```"):
            break   # ブロックの終わり
    outcome = _OUTCOMES.get(fields.get("result", "").lower())
    if outcome is None:
        return None
    return ParsedResult(outcome, fields.get("reason", ""), fields.get("commit", ""))
