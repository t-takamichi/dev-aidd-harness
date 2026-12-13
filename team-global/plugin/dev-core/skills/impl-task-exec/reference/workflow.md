# ワークフロー詳細

## ファイル構成

`{プロジェクトDir}/_work/impl-{ID}/`（作業用。コミット不要）

| ファイル | 内容 | 作成者 |
|----------|------|--------|
| `investigation.md` | 既存コード・規約・テスト環境・先行タスクの調査結果 | code-investigator |
| `impl-plan.md` | 実装前詳細設計（クラス構成・変更手順・テストケース表） | メイン |
| `verify-result.txt` | ビルド・テスト・Lint・diff スコープ検査の出力 | preflight-and-verify.py |
| `diff.patch` | レビュアーに渡す現在の `git diff`（未追跡ファイル含む） | preflight-and-verify.py |
| `review-{n}.md` | n 回目のレビュー結果（レビュアーの返答をメインが保存） | メイン |

## エージェントへの依頼テンプレート

サブエージェントは会話を読めない。次の項目をすべてプロンプトに含める。

### code-investigator

```
対象MSルート: {絶対パス}
タスク詳細: {task.md の絶対パス}
タスク一覧: {README.md の絶対パス}
決定ログ: {decisions.md の絶対パス}
書き出し先: {_work/impl-{ID}/investigation.md の絶対パス}
返答: 要約（15行以内）と懸念点だけ返す。詳細は書き出し先に書く。
```

### impl-reviewer

```
レビュー回: {n}回目
対象MSルート: {絶対パス}
タスク詳細: {task.md の絶対パス}
決定ログ: {decisions.md の絶対パス}
実装前詳細設計: {_work/impl-{ID}/impl-plan.md の絶対パス}
差分パッチ: {_work/impl-{ID}/diff.patch の絶対パス}
機械チェック結果: {_work/impl-{ID}/verify-result.txt の絶対パス}
前回の指摘: {_work/impl-{ID}/review-{n-1}.md の絶対パス。1回目は「なし」}
```

## 小規模ルート（規模 S のタスク）

- 手順4の `impl-plan.md` は作成するが、ユーザーへの事前確認を省略して手順5の実装へ進んでよい（ただし設計判断が分かれる箇所がある場合は確認する）。
- 機械チェックと `impl-reviewer`（最低1回）は省略しない。
