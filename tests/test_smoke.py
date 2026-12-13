"""雛形が正しく組み上がっていることを確かめる最小のテスト。"""
import importlib

from dimension_magic.main import main

# 要件定義書のフォルダ構成にあるパッケージ。増減したら文書も直す。
PACKAGES = [
    "dimension_magic.gui",
    "dimension_magic.core",
    "dimension_magic.integrations",
    "dimension_magic.integrations.github",
    "dimension_magic.integrations.codex",
    "dimension_magic.integrations.notify",
    "dimension_magic.integrations.git",
    "dimension_magic.storage",
]


def test_main_returns_zero(monkeypatch):
    # 起動口が正常終了(0)を返すこと。テストでは本物の画面を開かず、偽の run に差し替える
    monkeypatch.setattr("dimension_magic.main.run", lambda *a, **k: 0)
    assert main() == 0


def test_all_packages_importable():
    # 構成にあるパッケージがすべて読み込めること
    for name in PACKAGES:
        assert importlib.import_module(name) is not None
