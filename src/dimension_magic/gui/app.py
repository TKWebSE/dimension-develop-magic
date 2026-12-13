"""画面の起動。pywebview(Windows では WebView2)で web/index.html を表示する。"""
from pathlib import Path

from .api import Api

# 画面のファイルの場所。PyInstaller で固めたときも同じ相対位置に置く。
WEB_DIR = Path(__file__).parent / "web"


def run(api: Api | None = None) -> int:
    """ウィンドウを開く。閉じるまで戻らない。"""
    import webview  # 重い部品なので、画面を出すときだけ読み込む

    webview.create_window(
        "DIMENSION DEVELOP MAGIC", str(WEB_DIR / "index.html"),
        js_api=api or Api(), width=1280, height=820, min_size=(900, 640),
    )
    webview.start()
    return 0
