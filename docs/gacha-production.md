# 高橋くんカードの追加

公開用のデータは [`apps/actions/data/actions.json`](../apps/actions/data/actions.json) にあります。各行に問題 ID、出典、`summary`、`short_summary`、レア度、画像 URL を持ちます。ガチャ、図鑑、個別カードは API からこのデータを取得し、共有用 OGP の HTML は GitHub Pages のビルドで同じファイルから生成されます。

## 初回設定

`apps/actions/.env.example` を `apps/actions/.env` にコピーし、LM Studio と ComfyUI の設定を入力します。LM Studio の URL は `/v1` で終わる URL、ComfyUI の URL はオリジンを指定します。認証が必要な場合は `LM_STUDIO_BEARER_TOKEN` と `COMFYUI_TOKEN` を設定します。環境変数が `.env` より優先されます。

- `LM_STUDIO_MODEL` は要約・分類・画像プロンプトに使うモデル ID です。`LM_STUDIO_MATH_MODEL` を設定すると数式整形だけ別モデルを使います。
- `COMFYUI_MODEL` は使用するチェックポイントとワークフローを識別する文字列です。`COMFYUI_WORKFLOW` に ComfyUI から API 形式で書き出した JSON を指定します。付属のワークフローを使う場合は、チェックポイントを ComfyUI 側に置きます。
- ワークフローに合わせて `COMFYUI_POSITIVE_NODE`、`COMFYUI_NEGATIVE_NODE`、`COMFYUI_SEED_NODE`、`COMFYUI_OUTPUT_NODE`、`COMFYUI_SIZE_NODE`、`COMFYUI_STEP_NODE` を設定します。画像出力には `SaveImage` ノードを使います。

## 生成と公開

LM Studio と ComfyUI を起動し、期間を指定します。日付はコンテスト開始日の日本時間で、両端を含みます。

```sh
cd apps/actions
uv run --frozen python -m backend.cards.gacha_production --start 2025-04-01 --end 2025-04-30
```

このコマンドで AtCoder の過去コンテストを調べ、該当する問題の要約と短い概要、レア度、画像プロンプト、PNG と WebP を生成します。日本語の問題文がなければ英語を使います。初登場の特例に該当するカードは SSR です。すべての生成が完了したカードを `data/actions.json` に追加します。既に登録済みのカードはスキップします。

一部の問題が失敗すると、成功したカードを保存し、失敗を表示して終了コード 1 を返します。同じ期間・設定で再実行すると、`.cache/cards/` の要約・分類・プロンプト・画像を再利用できます。AtCoder の HTML は `.cache/atcoder/` に保存されます。中断した ComfyUI ジョブは、ジョブが残っていれば同じジョブから再開します。作業ディレクトリを変えるには `--work-dir` を指定します。取得を試す際は `--max-pages 1` でアーカイブの走査を 1 ページに限定できます。

1. 追加された要約と画像を確認します。
2. `.cache/cards/card-images-webp-v2/` の新しい WebP を Cloudflare R2 の `chokudai` バケットの `card-images-webp-v2/` にアップロードし、`image_url` で取得できることを確認します。
3. `data/actions.json` を `main` に反映します。API は約 5 分ごとに GitHub 上のファイルを確認します。同じ変更で GitHub Pages の OGP も更新されます。

画像の標準設定は 1024×1024、28 steps です。`--size` と `--step` で変更できます。画像設定を変更して未登録カードの画像を作り直す場合は、`--image-version` を変えて生成し、新しい画像版と同じ名前のプレフィックスへアップロードしてください。特定の問題だけ画像プロンプト用モデルを変えるには、`LM_STUDIO_PROMPT_MODEL_OVERRIDES` に `{"問題ID":"モデルID"}` の形式で設定します。
