# ※このファイルは UTF-8(BOM付き)で保存すること。BOM が無いと Windows 標準の PowerShell 5.1 で日本語が化ける。
# ローカル(Windows)で動かすための準備と起動。PowerShell で、リポジトリの直下から実行する。
#   使い方:  .\scripts\setup.ps1          準備してテストを実行し、画面を起動する
#            .\scripts\setup.ps1 -NoRun   準備とテストだけ行う
param([switch]$NoRun)
$ErrorActionPreference = "Stop"

# 必要なコマンドがあるか確認する。無ければ、何を入れるべきか表示して止まる
function Need($cmd, $hint) {
    if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) {
        throw "$cmd が見つかりません。$hint"
    }
}
Need python "Python 3.11 以上を入れてください(https://www.python.org/)。入れるとき『Add python.exe to PATH』にチェック。"
Need git "Git を入れてください(https://git-scm.com/)。"
Need gh "GitHub CLI を入れてください(https://cli.github.com/)。"

# Python のバージョン確認(3.11 以上)
$ver = python -c "import sys; print(sys.version_info >= (3, 11))"
if ($ver -ne "True") { throw "Python 3.11 以上が必要です。" }

# GitHub にログイン済みか確認する(ログインはご自身で行う。認証情報はここでは扱わない)
cmd /c "gh auth status >nul 2>&1"
if ($LASTEXITCODE -ne 0) { throw "GitHub にログインしてください: gh auth login" }

# Project を読み書きする権限(project)を追加する。ブラウザが開くので、案内に従う
Write-Host "Project の権限を確認します(必要ならブラウザで許可してください)"
gh auth refresh -s project

# 仮想環境を作って、依存と開発用の部品を入れる
if (-not (Test-Path .venv)) { python -m venv .venv }
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"

# テストを実行する(落ちたらここで止まる)
.\.venv\Scripts\python.exe -m pytest
if ($LASTEXITCODE -ne 0) { throw "テストが失敗しました。ここで止めます。" }

# codex の有無は警告だけ(画面の見本表示には不要)
if (-not (Get-Command codex -ErrorAction SilentlyContinue)) {
    Write-Warning "codex が見つかりません。AI の実行にはインストールとログインが必要です。"
}

if ($NoRun) { Write-Host "準備が完了しました。"; return }
Write-Host "画面を起動します"
.\.venv\Scripts\python.exe -m dimension_magic.main
