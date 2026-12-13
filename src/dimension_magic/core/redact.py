"""ログや Issue のコメントに、認証情報を書かないための伏せ字処理。"""
import re

# GitHub のトークン(gho_ / ghp_ / github_pat_ など)と、Bearer 形式
_PATTERNS = [
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-]{20,}"),
    # Windows のユーザーフォルダ(PC 内の絶対パスを公開しない)
    re.compile(r"(?i)[A-Z]:\\Users\\[^\\\s]+"),
]


def redact(text: str) -> str:
    """トークンとユーザーフォルダのパスを伏せ字にして返す。"""
    for pattern in _PATTERNS:
        text = pattern.sub(lambda m: (m.group(1) if m.groups() else "") + "***", text)
    return text
