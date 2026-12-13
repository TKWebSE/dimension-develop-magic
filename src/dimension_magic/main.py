"""アプリの起動口。ここから画面(gui)を立ち上げる。"""
from dimension_magic.gui.app import run


def main() -> int:
    """アプリを起動する。画面を閉じると終了する。"""
    return run()


if __name__ == "__main__":
    raise SystemExit(main())
