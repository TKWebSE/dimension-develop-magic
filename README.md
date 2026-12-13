# dimension-develop-magic
異次元を作り出す魔術

GitHub の Issue を AI(Codex)に実装させ、人がレビューして取り込む開発ハーネス。要件は `docs/requirements.md`。

## 開発(Windows / Python 3.11 以上)
```powershell
python -m pip install -e ".[dev]"
python -m pytest        # テスト
python -m dimension_magic.main   # 画面を起動
```

## .exe を作る
```powershell
.\scripts\build_exe.ps1
```
`dist\DimensionDevelopMagic.exe` ができる。画面の表示には Windows の WebView2 が必要(Windows 11 は標準で入っている)。
実行には `git`・`gh`・`codex` のインストールとログインが別途必要。

## 決まり
- 作業前に `AGENTS.md` と `docs/` を読む。
- マージは人が行う(AI は自分でマージしない)。
