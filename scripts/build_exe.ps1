# Windows 用の .exe を作る(PowerShell で、リポジトリの直下から実行する)
#   使い方:  .\scripts\build_exe.ps1
#   できあがり: dist\DimensionDevelopMagic.exe
# 画面のファイル(gui\web)を .exe に同梱する。認証情報はビルドに含めない。
$ErrorActionPreference = "Stop"

# 依存のインストール(アプリ本体と PyInstaller)
python -m pip install --upgrade pip
python -m pip install -e . pyinstaller

# 1 つの .exe にまとめる。--icon でタスクバーやエクスプローラーの絵を専用のものにする(assets\icon.ico)。--windowed はコンソール窓を出さない指定。
python -m PyInstaller --noconfirm --clean --onefile --windowed `
    --name DimensionDevelopMagic `
    --icon assets\icon.ico `
    --paths src `
    --add-data "src\dimension_magic\gui\web;dimension_magic\gui\web" `
    --add-data "assets;assets" `
    src\dimension_magic\main.py

Write-Host "完了: dist\DimensionDevelopMagic.exe"
