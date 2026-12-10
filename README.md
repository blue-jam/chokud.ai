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

ガチャは `/pages/takahashi-gacha.html`、図鑑と行動検索は `/pages/takahashi-actions.html`、個別カードは `/pages/cards/<問題ID>.html` です。ガチャと図鑑は同じ API のカードデータを使います。抽選はブラウザで行い、ノーマル 70%・レア 22%・SR 7%・SSR 1% です。各レア度内は等確率です。個別カードの HTML と共有用 OGP は GitHub Pages のビルド時に生成します。従来の `/pages/takahashi-card.html?id=<問題ID>` も使えます。

Webのローカル開発では、`apps/site/`で次のコマンドを使います。APIの接続先を変えるときは開発サーバーを再起動してください。

```sh
npm run dev:local   # ローカルAPI（http://127.0.0.1:8000）
npm run dev:server  # 公開API（https://actions-api.chokud.ai）
```

起動後は`http://127.0.0.1:5173/`を開きます。検索ページは`http://127.0.0.1:5173/pages/takahashi-actions.html`です。

`npm run dev`もローカルAPIを使います。別のAPIに向ける場合は`API_PROXY_TARGET=https://example.com npm run dev`のように指定できます。開発中はViteが`/api`を指定先へ転送するため、API側のCORS設定を変える必要はありません。ローカルAPIを使うときは下記のComposeも起動してください。公開ビルドのAPI接続先は引き続き`VITE_API_URL`で指定します。

GitHub Pagesの公開元を **GitHub Actions** に変更し、リポジトリ変数`ACTIONS_API_URL`に公開APIのHTTPSオリジンを設定してください。独自ドメイン`chokud.ai`はPages設定で維持してください。`main`へのpushでPagesが更新されます。

## 高橋くんカードの追加

LM Studio と ComfyUI を起動して、期間を指定します。初回設定、画像のアップロード、失敗時の再実行は [カード制作手順](docs/gacha-production.md) を参照してください。

```sh
cd apps/actions
uv run --frozen python -m backend.cards.gacha_production --start 2025-04-01 --end 2025-04-30
```

公開用データは `apps/actions/data/actions.json` です。画像を R2 にアップロードし、このファイルを `main` に反映すると、API が約 5 分ごとに取り込みます。カード追加に API の再デプロイは不要です。

## API のローカル起動

```sh
cd apps/actions
docker compose up --build
curl --get --data-urlencode 'q=ウナギ' --data-urlencode 'mode=keyword' 'http://localhost:8000/api/actions'
```

手元の `data/actions.json` で確認する場合は、`docker compose -f compose.yaml -f compose.local.yaml up --build` を使います。ローカル・GitHub ともに既定の更新間隔は 300 秒で、ローカル Compose では `POLL_SECONDS` で変更できます（最短 60 秒）。更新に失敗した場合は前回の索引で提供を続けます。

検索 API の `mode` は `hybrid`（既定）、`keyword`、`semantic`、`rarity` は `all`（既定）、`normal`、`rare`、`sr`、`ssr` を指定できます。埋め込みモデルは `intfloat/multilingual-e5-small` の固定リビジョンを使い、初回利用時に取得します。

## 本番 API のデプロイ

サーバーの配置先は root 所有の `/var/chokud.ai` です。初回は管理者が公開リポジトリをこのパスにクローンし、共通の `reverse-proxy` Docker ネットワークと `actions-api.chokud.ai` の HTTPS 設定を用意します。プロキシ設定は `setup` リポジトリの `server/playbook.yml` を使います。GitHub のリポジトリ変数 `ACTIONS_API_URL` は `https://actions-api.chokud.ai` です。

```sh
sudo git clone https://github.com/blue-jam/chokud.ai.git /var/chokud.ai
```

API のコードを更新する場合は、同じチェックアウトを更新し、ルートの Compose を実行します。

```sh
cd /var/chokud.ai
sudo git pull --ff-only
sudo docker compose up -d --build --wait
curl --fail https://actions-api.chokud.ai/health
```

プロジェクト名は `chokud-actions`、永続ボリュームは `chokud-actions_action-state` です。API ポートは共通 Docker ネットワークでのみ公開します。旧配置からの移行でも既存の索引とボリュームをそのまま引き継ぎます。

API コンテナは UID/GID 10001 で実行します。root で作られた既存の永続ボリュームを移行するときは、API を停止した状態で一度だけ所有者を変更します。

```sh
cd /var/chokud.ai
sudo docker compose stop api
sudo docker run --rm --user 0 -v chokud-actions_action-state:/state chokud-actions-api chown -R 10001:10001 /state
sudo docker compose up -d --build --wait
```
