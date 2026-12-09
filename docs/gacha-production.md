# ガチャ目録・画像の制作

現在のガチャ画面は既存の 948 件を等確率で引くプレビューです。表示するレア度は `apps/actions/data/gacha-preview-rarities.json` の一次分類に原文確認済みの修正を反映したもので、正式な排出率には使いません。レア度の確定には、全件の LLM 候補を原文と照合して審査済み目録を作る必要があります。画像は承認済み目録から作成し、公開前に別途審査します。

## 1. LM Studio で目録候補を生成

`apps/actions/.env` に `LM_STUDIO_URL` と `LM_STUDIO_MODEL` を設定します。必要なら `LM_STUDIO_BEARER_TOKEN` も設定します。実行時の環境変数を優先します。

```sh
cd apps/actions
uv sync --frozen
uv run --frozen python -m backend.catalog_source
uv run --frozen python -m backend.catalog_classify --limit 3
uv run --frozen python -m backend.catalog_classify
uv run --frozen python -m backend.catalog_generate --limit 3
uv run --frozen python -m backend.catalog_generate
```

`catalog_source` は URL の SHA-256 に対応する `.cache/atcoder/*.html` を使用し、問題文・入力・出力・制約・サンプルを `.cache/catalog-source.json` にまとめます。948 件のキャッシュが揃っていないと失敗します。`catalog_classify` は LM Studio のネイティブ API で thinking を **off** にし、レア度だけを `.cache/catalog-classifications-v2/` に一次分類します。明確な語がある場合は機械的な下限も付け、その根拠を保存します。`catalog_generate` はモデルの既定 thinking が **on** であることを確認し、構造化出力が使える互換 API で一次分類を原文と照合して紹介、レア度、理由、タグを `.cache/catalog-verified/` に保存します。分類の不一致は `classification_disagreed` に記録します。同じ入力・モデルの既存結果は飛ばすため、途中失敗後は同じコマンドを再実行できます。候補は常に `needs_review` で保存されます。

各候補の `description`、`rarity`、`rarity_reason`、タグを原文と照合し、必要なら修正して `review_status` を `approved` にします。全件の機械検査に加えて、設計書に記した偏りのない 20 件以上の抜き取り確認と記録を行います。審査が済んだら次を実行します。

原文を確認して変更したレア度は `apps/actions/data/rarity-review-decisions.json` に問題 ID、原文の短い引用、判定理由とともに保存します。生成済み候補にもこの決定を再適用します。現在は rare から SR への昇格を含む 16 件を記録しています。件数と対象漏れは `uv run --frozen python -m backend.catalog_audit` で確認できます。分布を整える目的だけで昇格せず、全件の原文確認後に最終的な分布を判断します。

モデル比較は `uv run --frozen python -m backend.catalog_benchmark --models google/gemma-4-12b-qat llm-jp-4.1-8b-thinking` で再現できます。2026-12-09 の4問の試行では Gemma が4/4・計1.23秒、llm-jp が2/4・計30.11秒でした。llm-jp は LM Studio の `reasoning: off` を受け付けないため、既定の設定で比較しました。この少数試行では Gemma を採用し、全件の正確さは検証段階で確認します。

```sh
uv run --frozen python -m backend.catalog_publish --version v1
```

公開目録は `apps/actions/data/gacha-catalog.json` に出力されます。全 948 件、出典、問題文ハッシュ、審査状態、初登場特例、レア度ごとの対象数を検査します。サイトビルドも同じ目録の件数・レア度を検査します。

## 2. 別マシンの ComfyUI を呼び出す

ComfyUI からワークフローを **API 形式**で書き出し、使用モデル、追加ノード、基準画像、共通プロンプト、画像版とともに版管理します。ComfyUI 側のモデルと追加ノードを準備した後、別マシンへは HTTPS の認証付きリバースプロキシ、または SSH トンネルで接続します。SSH トンネルの例:

```sh
ssh -N -L 8188:127.0.0.1:8188 user@comfy-machine
```

別のターミナルで `COMFYUI_URL=http://127.0.0.1:8188` を設定します。HTTPS プロキシの場合はそのオリジンを指定し、Bearer 認証を使う場合は `COMFYUI_TOKEN` に設定します。トークンは Git に保存しません。

入力 JSON は配列で、各要素に `task_id`、確認済み事実から作った `prompt`、`review_status: "approved"` を入れます。全件のプロンプトを審査した後にバッチを実行します。

```json
[
  {"task_id": "abc001_a", "prompt": "承認済みの場面説明と共通画風", "review_status": "approved"}
]
```

```sh
cd apps/actions
COMFYUI_URL=http://127.0.0.1:8188 \
uv run --frozen python -m backend.card_images \
  --cards .cache/approved-image-prompts.json \
  --workflow .cache/comfy-workflow-api.json \
  --image-version v1 --model-id model-and-checkpoint-version \
  --positive-node 6 --seed-node 3 --output-node 9
```

ノード ID は書き出したワークフローに合わせて指定します。正のプロンプト入力 `text`、サンプラーの `seed`、1 枚を保存する出力ノードが必要です。生成物とハッシュ・seed・ワークフローハッシュを `.cache/card-images/` に保存します。同じ設定の生成済み画像は再利用し、設定が変わった画像は上書きせず新しい画像版を使います。画像は `needs_review` のまま保存され、現時点では公開サイトへコピーしません。

ComfyUI の API 呼び出し形式は [公式 API 例](https://docs.comfy.org/development/comfyui-server/api-examples) に従います。
