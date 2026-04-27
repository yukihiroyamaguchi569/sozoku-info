---
name: test
description: このプロジェクトの全テストを pytest で実行する。ユーザーが「テスト走らせて」「/test」と入力したとき、または編集後にテスト実行を求められたときに使う。
---

# test

このリポジトリ (sozoku-info) でテストを実行するときは必ず以下のコマンドを使う。

## 全テスト実行（デフォルト）

```bash
.venv/bin/pytest tests/ -q
```

## 引数があったときは pytest の -k フィルタに渡す

ユーザーが `/test pipeline` のように引数を付けたとき:

```bash
.venv/bin/pytest tests/ -q -k "<引数>"
```

## 結果の報告

実行後は短く要約して報告する:
- pass / fail / skip の件数
- fail があれば該当テスト名と失敗の要点（traceback の本質的な行のみ）
- 全部 pass なら 1 行で「全件 pass」と伝える

長い stdout はそのまま貼り付けないこと。
