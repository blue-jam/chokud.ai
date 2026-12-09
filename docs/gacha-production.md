# ガチャ目録・画像の制作

現在のガチャ画面は既存の 948 件を等確率で引くプレビューです。正式公開までに、原文に基づくレア度と画像の検査が必要です。

## 一つのコマンドで候補生成から確認対象の選定まで

`apps/actions/.env` に、文章生成用の LM Studio モデル、画像検査用の画像対応モデル、LocalAI の画像生成モデルを設定します。`LM_STUDIO_URL` は `/v1` で終わる URL、`LOCALAI_URL` はオリジンを指定します。認証が必要なら `LM_STUDIO_BEARER_TOKEN` と `LOCALAI_TOKEN` も設定します。トークンは Git に保存しません。

```dotenv
LM_STUDIO_URL=http://127.0.0.1:1234/v1
LM_STUDIO_MODEL=文章生成モデルID
# 別モデルで再検証する場合だけ指定: LM_STUDIO_VERIFY_MODEL=再検証モデルID
LM_STUDIO_VISION_MODEL=画像対応モデルID
LOCALAI_URL=http://127.0.0.1:8080
LOCALAI_MODEL=画像生成モデルID
```

別マシンの LocalAI には HTTPS の認証付きリバースプロキシか SSH トンネルで接続できます。SSH トンネルの例:

```sh
ssh -N -L 8080:127.0.0.1:8080 user@localai-machine
```

実行するコマンドは次の一つです。`--limit 3` は先頭の 3 問だけを選び、レア度判定から画像検査・確認対象の抽出まで全ステップを通します。既存の生成物がある場合も確認対象はこの 3 問に絞ります。特定の問題 1 件なら `--task-id abc034_a` も指定できます。全件を処理するときは `--limit` を外して同じコマンドを実行します。途中で失敗した場合も同じコマンドを再実行します。

```sh
cd apps/actions
uv run --frozen python -m backend.gacha_production --limit 3
```

このコマンドは順に次を実行します。

1. キャッシュ済みの AtCoder 問題文全文（入出力・制約・サンプルを含む）でレア度を一次分類する。再検証は一次分類を見せずに要約だけで独立に判定し、不一致・不確か・要約不足・機械的な補正がある場合だけ全文で再判定する。`LM_STUDIO_VERIFY_MODEL` を設定すれば再検証に別モデルを使える。既存の原文確認済みレア度修正も適用する。
2. 問題文全文と `data/card-image-style.txt` の共通画風から、LM Studio の thinking をオフにして画像用プロンプト本文を作る。JSON 形式は使わず、そのテキストを LocalAI に渡す。
3. LocalAI でカード画像を生成し、モデル・seed・プロンプト・設定のハッシュを保存する。
4. LM Studio の画像対応モデルに各画像と問題文を渡し、内容の一致、文字・ロゴ、描画の破綻、不確かな判定を記録する。
5. LLM が疑いを示した画像・レア度と、合格画像からレア度・コンテスト種別を考慮して乱数 seed を固定して抽出した最大 20 件を `.cache/gacha-production/check-plan.json` にまとめる。

処理開始前に LocalAI への接続を確認します。生成物はすべて `.cache/gacha-production/` 以下に保存します。生成済みで入力と設定が一致するものは再利用します。LM Studio へのリクエストは各段階で最大 4 件を並列に送り、`--lm-workers 1` から `4` で変更できます。モデル、共通画風、画像設定を変更した場合は `--work-dir` で新しい保存先を指定し、画像版も `--image-version` で変えてください。解像度と推論ステップ数は `--size`、`--step` で指定できます。

## 最後の人手確認

`check-plan.json` に挙がった画像とレア度を原文と照合してください。画像に疑いがあるものはすべて確認し、残りは抜き取りで確認します。レア度も一次分類と再検証の不一致、LLM が不確かとしたもの、抜き取り対象を確認します。抜き取りで誤りが見つかった場合は同種のカードを追加確認し、プロンプトや検査方法を直して再実行します。画像対応モデルの検出能力を既知の誤りを含む画像で確かめるまでは公開しません。

候補と画像は公開サイトには自動コピーされません。レア度目録の公開や検査を終えた画像の WebP 化は、最終確認が終わってから行います。

API の形式は [LM Studio の構造化出力](https://lmstudio.ai/docs/developer/openai-compat/structured-output)、[画像入力](https://lmstudio.ai/docs/developer/rest/chat)、[LocalAI の画像生成](https://localai.io/features/image-generation/) に従います。採用モデルで seed の再現性と PNG 出力を確認してください。
