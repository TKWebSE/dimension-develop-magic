# AI向けの指示

- 使用するAIは Codex と Claude Code。どの工程にどちらを使うかは設定で決める（既定は全工程 Codex）。
- 作業前に `docs/requirements.md` と `docs/coding-standards.md` を読む。
- 要件にないことや未決事項は、推測で進めず人に確認する。
- 自動マージしない。マージは人が行う。
- GitHubのステータス名を勝手に新設・改名しない。
- テストやレビューを実行していない場合は、そのとおり報告する。
- IssueやPRにコメントを書くときは、最初に自分がどのAI（Codex / Claude Code）で、どの工程（実装 / テスト / レビュー）の担当かを名乗る。
- Issue は `docs/issue-template.md` の型（欄）で書かれている。欄が足りない・矛盾・未決のときは、推測で進めず人に確認する。依存する Issue が未完了なら着手しない。
