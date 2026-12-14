"""許可リポジトリの指定(全部・除外)の判定のテスト。"""
import pytest

from dimension_magic.core.repos import repo_allowed
from dimension_magic.storage.settings import SettingsError, validate

GOOD = {"owner": "TKWebSE", "project_number": 1, "interval_seconds": 120, "notify": True}


def test_exact_and_wildcard():
    assert repo_allowed("A/x", ["A/x"]) and not repo_allowed("A/y", ["A/x"])
    assert repo_allowed("A/anything", ["A/*"]) and not repo_allowed("B/x", ["A/*"])


def test_exclusion_wins_and_case_insensitive():
    pats = ["TKWebSE/*", "!TKWebSE/yugiohtenkai"]
    assert repo_allowed("TKWebSE/Spoootify", pats)
    assert not repo_allowed("tkwebse/YugiohTenkai", pats)   # 除外が優先、大文字小文字は区別しない


def test_star_allows_every_repo_in_the_project():
    assert repo_allowed("B/x", ["*"]) and not repo_allowed("B/x", ["*", "!B/*"])
    assert validate({**GOOD, "repos": "*"})["repos"] == ["*"]


def test_nothing_allowed_by_default():
    assert not repo_allowed("A/x", []) and not repo_allowed("A/x", ["!A/x"])


def test_validate_accepts_patterns_and_rejects_exclusion_only():
    v = validate({**GOOD, "repos": "TKWebSE/*\n!TKWebSE/yugiohtenkai"})
    assert v["repos"] == ["!TKWebSE/yugiohtenkai", "TKWebSE/*"]
    with pytest.raises(SettingsError):
        validate({**GOOD, "repos": "!TKWebSE/x"})
    with pytest.raises(SettingsError):
        validate({**GOOD, "repos": "TKWebSE/a*"})   # * は名前の全部としてだけ使える
