# chokud.ai

複数アプリを置けるモノレポです。

| ディレクトリ | 内容 |
| --- | --- |
| `apps/site/` | GitHub Pages向けサイト。React検索ページと既存の静的ページ |
| `apps/actions/` | AtCoder収集CLI、検索API、公開する要約データ |

## サイト

Node.js 24.22.1で以下を実行します。

```sh
cd apps/site
npm ci
npm run build
npm run preview
```

`dist/`に既存ページと`/pages/takahashi-actions.html`が出力されます。ローカルのAPIを使う場合は`VITE_API_URL=http://localhost:8000 npm run build`とします。

ガチャは`/pages/takahashi-gacha.html`、行動検索とカード一覧は`/pages/takahashi-actions.html`、個別カードは`/pages/cards/<問題ID>.html`です。個別カードのHTMLはビルド時に生成され、Xへの共有用メタタグに画像・タイトル・説明を含めます。ガチャと図鑑のページにも日本語の説明入りOGP画像を設定しています。従来の`/pages/takahashi-card.html?id=<問題ID>`も表示できます。画像は Cloudflare R2 の`chokudai`バケットから`https://images.chokud.ai/card-images-webp-v2/<問題ID>.webp`で読み込みます。ログインや回数制限はなく、ブラウザで抽選します。1021件の正式目録`apps/actions/data/gacha-catalog.json`をビルド時に検証し、ノーマル70%・レア22%・SR7%・SSR1%の確率で抽選します。各レア度内は等確率です。抽選履歴は保存しません。`npm test`で抽選境界を確認できます。

Webのローカル開発では、`apps/site/`で次のコマンドを使います。APIの接続先を変えるときは開発サーバーを再起動してください。

```sh
npm run dev:local   # ローカルAPI（http://127.0.0.1:8000）
npm run dev:server  # 公開API（https://actions-api.chokud.ai）
```

起動後は`http://127.0.0.1:5173/`を開きます。検索ページは`http://127.0.0.1:5173/pages/takahashi-actions.html`です。

`npm run dev`もローカルAPIを使います。別のAPIに向ける場合は`API_PROXY_TARGET=https://example.com npm run dev`のように指定できます。開発中はViteが`/api`を指定先へ転送するため、API側のCORS設定を変える必要はありません。ローカルAPIを使うときは下記のComposeも起動してください。公開ビルドのAPI接続先は引き続き`VITE_API_URL`で指定します。

GitHub Pagesの公開元を **GitHub Actions** に変更し、リポジトリ変数`ACTIONS_API_URL`に公開APIのHTTPSオリジンを設定してください。独自ドメイン`chokud.ai`はPages設定で維持してください。`main`へのpushでPagesが更新されます。

## 収集とAPI

### ガチャ目録と画像の準備

12Bモデルのレア度分類から本番用目録を生成し、説明文には`actions.json`の`short_summary`を使います。31Bモデルによるレア度の再検証は行いません。2012〜2014年の追加73件はキャッシュ済みの問題文を確認し、短い説明文とレア度を手動で付けました。画像用プロンプトと ComfyUI での画像生成は [ガチャ制作手順](docs/gacha-production.md) を参照してください。全体・ABC・ARC・AGC・AHC の初登場コンテストに含まれる13件を SSR に固定しています。

Python依存関係には`uv`を使います。LM Studioのローカルサーバーを起動してから実行します。collectorは開始時に要約用と数式整形用のモデルを`takahashi-`で始まる専用インスタンスとして読み込み、TTLを設定せず、処理の終了時にアンロードします。数式整形ではthinkingをオフにします。
`apps/actions/.env.example`を`apps/actions/.env`にコピーし、`LM_STUDIO_MODEL`に要約用モデルのIDを設定します。数式整形に別のモデルを使う場合は`LM_STUDIO_MATH_MODEL`にそのIDを設定します。空欄なら要約用モデルを使います。接続先は`LM_STUDIO_URL`、Bearerトークンは`LM_STUDIO_BEARER_TOKEN`で設定できます。トークンが不要なら空欄にしてください。環境変数は`.env`より優先され、`--lm-url`と`--model`は各設定より優先されます。

```sh
cd apps/actions
uv sync --frozen
uv run --frozen python -m backend.collector --start 2025-04-01 --end 2025-04-30
```

指定期間はコンテスト開始日の日本時間で両端を含みます。CLIは過去コンテスト全種別を調べ、問題IDで重複排除します。一覧探索中はページごとの対象数、処理中はコンテスト・問題の位置と追加・更新・スキップ・失敗件数、最後に合計を表示します。AtCoderへのアクセスは1本ずつ、5秒以上の間隔を空け、HTMLを`.cache/atcoder/`へ保存します。日本語の問題文がない場合は英語の問題文を使い、Takahashiや低橋などの表記も対象にします。試行時には`--max-pages 1`を指定できます。要約は高橋くんの状況や行動を最大5文で生成し、その要約だけをLLMに渡して文中の数式を整形します。別々の問題の要約は最大4件まで並列に処理します。`summarized_on`（日本時間の日付）と`summary_prompt_sha256`とともに`apps/actions/data/actions.json`へ逐次保存されます。同じ期間で再実行すると、プロンプトの識別子がない、または現在の識別子と異なる既存の要約も更新されます。内容を確認して`main`へ反映してください。問題文はGit管理しません。

APIのローカル起動:

```sh
cd apps/actions
docker compose up --build
curl --get --data-urlencode 'q=ウナギ' --data-urlencode 'mode=keyword' 'http://localhost:8000/api/actions'
```

リモートリポジトリのデータを参照せず、手元の`data/actions.json`を使う場合:

```sh
cd apps/actions
docker compose -f compose.yaml -f compose.local.yaml up --build
```

このモードでは`data/actions.json`を読み込み、変更を最短60秒間隔（既定は5分）で索引に反映します。`POLL_SECONDS=60`で間隔を変更できます。検索モデルは初回起動時に別途取得されます。

公開時はComposeのAPIをHTTPSリバースプロキシの背後で動かし、`FRONTEND_ORIGIN=https://chokud.ai`を設定します。ローカルのViteプレビューからAPIを使う場合は、Compose起動時に`FRONTEND_ORIGIN=http://127.0.0.1:4173`を指定します。`DATA_URL`は公開リポジトリ`main`のJSONファイルを指し、APIは5分ごとにファイルをダウンロードしてSHA-256の差分を調べます。差分があれば索引を更新し、失敗時は前の索引を使います。GitHubのAPIキーは使いません。検索方式は`hybrid`（既定）、`keyword`、`semantic`です。`rarity`には`all`（既定）、`normal`、`rare`、`sr`、`ssr`を指定できます。埋め込みモデルは`intfloat/multilingual-e5-small`の固定リビジョンを使い、初回起動時にモデルを取得します。

サーバーでは、共通の`reverse-proxy` Dockerネットワーク作成後に次のComposeを起動します。APIのポートはホストへ公開しません。

```sh
cd apps/actions
docker compose -f compose.server.yaml up -d --build
curl https://actions-api.chokud.ai/health
```

`actions-api.chokud.ai`のDNSをサーバーに向けた後、`setup`リポジトリの`server/playbook.yml`を`--tags proxy`で適用してnginxの設定とLet's Encrypt証明書を反映します。GitHubリポジトリ変数`ACTIONS_API_URL`は`https://actions-api.chokud.ai`に設定します。
