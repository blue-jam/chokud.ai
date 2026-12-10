# ガチャ目録・画像の制作

ガチャ画面は 1021 件の本番用レア度目録を読み込みます。古い問題から追加した73件は手動分類し、本番用と同じスクリプトで画像を生成しました。WebPはCloudflare R2の`chokudai/card-images-webp-v2/`に配置し、`images.chokud.ai`から配信します。

## レア度分類と画像生成

`apps/actions/.env` に、文章生成用の LM Studio モデル、ComfyUI の接続先と API 形式のワークフローを設定します。`LM_STUDIO_URL` は `/v1` で終わる URL、`COMFYUI_URL` はオリジンを指定します。認証が必要なら `LM_STUDIO_BEARER_TOKEN` と `COMFYUI_TOKEN` も設定します。トークンは Git に保存しません。

```dotenv
LM_STUDIO_URL=http://127.0.0.1:1234/v1
LM_STUDIO_MODEL=文章生成モデルID
LM_STUDIO_PROMPT_MODEL_OVERRIDES='{"abc213_d":"別モデルID","もう一つの問題ID":"別モデルID"}'
COMFYUI_URL=http://127.0.0.1:8188
COMFYUI_MODEL=animagine-xl-4.0
COMFYUI_WORKFLOW=data/comfy-workflow-api.json
COMFYUI_POSITIVE_NODE=6
COMFYUI_NEGATIVE_NODE=7
COMFYUI_SEED_NODE=3
COMFYUI_OUTPUT_NODE=9
COMFYUI_SIZE_NODE=5
COMFYUI_STEP_NODE=3
```

別マシンの ComfyUI には HTTPS の認証付きリバースプロキシか SSH トンネルで接続できます。SSH トンネルの例:

```sh
ssh -N -L 8188:127.0.0.1:8188 user@comfy-machine
```

実行するコマンドは次の一つです。`--limit 3` は先頭の 3 問だけを選び、レア度分類から画像生成まで実行します。特定の問題 1 件なら `--task-id abc034_a` も指定できます。全件を処理するときは `--limit` を外して同じコマンドを実行します。途中で失敗した場合も同じコマンドを再実行します。

```sh
cd apps/actions
uv run --frozen python -m backend.gacha_production --limit 3
```

このコマンドは順に次を実行します。

1. キャッシュ済みの AtCoder 問題文全文（入出力・制約・サンプルを含む）で12Bモデルがレア度を分類する。31Bモデルによる再検証は行わない。説明文には `actions.json` の `short_summary` を使う。本番用の `data/gacha-catalog.json` は後述のコマンドで、分類結果と原文確認済みの修正から生成する。
2. 問題文全文と `data/card-image-style.txt` の共通画風から、LM Studio の thinking をオフにして英語の Positive / Negative タグを JSON で作る。品質タグと除外タグの共通部分を加え、それぞれを ComfyUI ワークフローのノード 6 / 7 に渡す。問題文にない性別や髪色は例から流用しない。
3. ComfyUI でカード画像を生成し、モデル・seed・プロンプト・設定のハッシュを保存する。生成した PNG を WebP に変換する。

処理開始前に ComfyUI への接続を確認します。生成物はすべて `.cache/gacha-production/` 以下に保存します。元の PNG と生成記録は画像版ごとの `card-images-comfyui-v2/` などに残し、WebP だけを別の `card-images-webp-v2/` などに保存します。WebP フォルダを手動で R2 にアップロードできます。生成済みで入力と設定が一致するものは再利用します。LM Studio へのリクエストは各段階で最大 4 件を並列に送り、`--lm-workers 1` から `4` で変更できます。全体のモデル、共通画風、画像設定を変更した場合は `--work-dir` で新しい保存先を指定し、画像版も `--image-version` で変えてください。特定の問題だけ画像用プロンプトのモデルを変える場合は、後述の設定を使って同じ保存先で再実行できます。標準設定は 1024×1024、28 steps、CFG 6、`euler_ancestral` / `normal` です。縦長なら `--size 832x1216`、横長なら `--size 1216x832`、steps を変えるなら `--step` で指定できます。ComfyUI でワークフローを「API 形式」で書き出し、ファイルパスと各ノード ID を設定してください。正負のプロンプトを受け取る 2 つの `text`、サンプラーの `seed`・`steps`、画像サイズの `width`・`height`、1 枚を保存する `SaveImage` ノードが必要です。チェックポイントはワークフロー側で指定します。`COMFYUI_MODEL` には使用チェックポイントとワークフローの版を識別できる文字列を指定します。

画像用プロンプトの JSON 解析に 3 回失敗した問題は `card-image-prompts/.failures/<問題ID>.json` に記録し、残りの問題の処理を続けます。同じコマンドを再実行して生成に成功すると、該当する失敗記録を削除します。

特定の問題だけ画像用プロンプトの生成モデルを変える場合は、`LM_STUDIO_PROMPT_MODEL_OVERRIDES` に問題 ID と LM Studio のモデル ID の対応を JSON で設定します。指定されていない問題の画像用プロンプトとレア度分類には `LM_STUDIO_MODEL` を使います。既存の生成結果は問題ごとのモデル ID で判定されるため、設定後に同じコマンドを実行すれば対象の問題だけ生成し直します。設定を外して再実行すると、それらの問題は元のモデルで再生成されます。

レア度目録は次のコマンドで本番用データとして保存します。サイトのビルド時に自動で読み込まれます。

```sh
cd apps/actions
uv run --frozen python -m backend.catalog_publish --version v1
```

API の形式は [LM Studio の構造化出力](https://lmstudio.ai/docs/developer/openai-compat/structured-output)、[ComfyUI の API 例](https://docs.comfy.org/development/comfyui-server/api-examples) に従います。採用モデルで seed の再現性と PNG 出力を確認してください。
