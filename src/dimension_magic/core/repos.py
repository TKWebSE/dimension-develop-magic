"""許可リポジトリの指定を判定する。

指定の書き方(1 行に 1 つ):
- `オーナー/名前`   そのリポジトリだけを許可する
- `オーナー/*`     そのオーナーのすべてのリポジトリを許可する
- `*`              Project に入っているすべてのリポジトリを許可する(Project に入れられるのは持ち主だけ)
- `!オーナー/名前`  除外する(許可より優先)。`!オーナー/*` も書ける
GitHub の名前は大文字小文字を区別しないので、比較も区別しない。
"""
from typing import Iterable


def _split(pattern: str) -> tuple[bool, str, str]:
    """指定を (除外か, オーナー, 名前または*) に分ける。"""
    p = pattern.strip()
    excluded = p.startswith("!")
    body = p.lstrip("!")
    if body == "*":
        return excluded, "*", "*"   # すべてのリポジトリ
    owner, _, name = body.partition("/")
    return excluded, owner.lower(), name.lower()


def _matches(repo: str, owner: str, name: str) -> bool:
    r_owner, _, r_name = repo.lower().partition("/")
    return (owner == "*" or r_owner == owner) and (name == "*" or r_name == name)


def repo_allowed(repo: str, patterns: Iterable[str]) -> bool:
    """repo(オーナー/名前)が、指定のどれかに合い、除外には合わないとき True。"""
    allowed = False
    for pattern in patterns:
        excluded, owner, name = _split(pattern)
        if _matches(repo, owner, name):
            if excluded:
                return False   # 除外が最優先
            allowed = True
    return allowed
