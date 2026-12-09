# ログイン・Go 検索 API・高橋くんガチャ 設計案

作成日: 2026-12-08。更新日: 2026-12-09。これは実装前の設計であり、数値を「暫定」と記した箇所は運営上の調整対象とする。

## 1. 現状と方針

- `apps/site/` は GitHub Pages 上の静的サイト。検索画面だけ React、二つのゲームは `legacy/assets/shooter.js` と `legacy/assets/jump.js` で動く。
- VS chokudai のスコアはブラウザ内だけで計算する。choku jump の自己ベストは `localStorage` に保存する。両ゲームはこの設計の対象外とし、スコアのサーバー保存・ランキング・ログイン連携は行わない。入力の自動生成を十分に防ぐことが難しいため。
- `apps/actions/backend/app.py` は検索専用の読み取り API。Python の収集 CLI はそのまま維持する。分析済みの `data/actions.json` は現在 948 件で、問題 ID・要約・出典 URL はあるが、ガチャのレア度はない。初登場の判定には、この分析済みデータを使う。
- 認証は Firebase Authentication、公開 API は検索も含めて Go に統一する。既存 Python 検索 API は比較・移行のためだけに残し、Go 版が同等に動作することを確認してから停止する。AtCoder データ生成 CLI は Python のままとする。
- サイトは引き続き GitHub Pages で配信し、Go API は既存の HTTPS リバースプロキシ配下に置く。ブラウザは認証済みリクエストに Firebase ID トークンを付ける。Go は Admin SDK でトークンを検証し、得た `uid` を利用者 ID とする。クライアントから送られた `uid` は信用しない。[Firebase の ID トークン検証手順](https://firebase.google.com/docs/auth/admin/verify-id-tokens)

```mermaid
flowchart LR
  Browser[GitHub Pages / 検索・ガチャ] --> Firebase[Firebase Authentication]
  Browser --> Go[Go 公開 API]
  Go --> DB[(利用者・ガチャ DB)]
  Go --> Index[(検索インデックス)]
  Go --> ACP[AtCoder Problems 公開 API]
  PythonCLI[Python 収集 CLI] --> Actions[actions.json]
  Actions --> Go
  Actions --> Catalog[審査済みカード目録]
  Catalog --> Go
```

永続 DB は、既存サーバーで単一 Go プロセスを動かす前提なら SQLite の WAL モードを第一候補とする。再構築可能な検索インデックスとは**別ファイル・別ボリューム**に置き、バックアップと復元を必須にする。複数 API インスタンスを動かす段階で PostgreSQL に移す。カード目録は Git 管理の JSON などでレビューし、公開処理で DB に反映する。抽選履歴と利用者データは Git に入れない。

## 2. ログインと AtCoder 連携

1. Firebase Authentication の Google ログインを最初のログイン方法とする。未ログインでも既存のゲーム、検索、カード目録の閲覧は可能。ガチャ・コレクション・称号はログイン必須とする。Google の表示名は自動公開せず、必要な場合だけ別途表示名を設定する。
2. ガチャの解放には AtCoder ID の**所有確認**を要求する。ユーザーが ID を入力すると Go API が短時間有効なランダムな確認コードを発行する。ユーザーが AtCoder の公開プロフィール「所属」欄へ一時的に記入し、Go API が公開プロフィールの一致を確認する。確認後は元の所属へ戻せる。AtCoder FAQ は所属の変更が可能と案内している。[AtCoder FAQ](https://atcoder.jp/faq?lang=ja) この方式は [AtCoder Authentication API の公開設計](https://github.com/kenkoooo/atcoder-auth) と同じ欄を使うが、外部の beta サービスにログインを依存させない。
3. 確認コードには発行者の Firebase `uid`、対象 AtCoder ID、有効期限、試行回数を紐付ける。プロフィール取得先は `atcoder.jp` に固定し、任意 URL は受け取らない。同じ AtCoder ID は同時に一人にだけ紐付ける。連携先変更はガチャ残回数の再計算や二重取得を招くため、通常操作では禁止し、誤連携時は管理者が履歴を確認して修正する。
4. Firebase アカウント削除時のコレクション・抽選履歴の扱い、公開表示名、AtCoder ID の公開範囲を画面とプライバシー方針に明記する。連携を解除しても過去に確定した抽選履歴は監査用に保持する期間を決める。

## 3. 検索 API の Go 移行

`GET /api/actions` の URL、`q`・`mode`・`page`、`items`・`total`・`page` の応答形式を維持する。公開済みの `keyword`、`semantic`、`hybrid` を Go で実装する。認証不要のままとし、既存の検索画面を変更せずに移行できるようにする。

- `actions.json` の取得、SHA-256 による差分検知、入力検証、失敗時の旧インデックス継続利用を Go に移す。既存の Python 収集 CLI が生成した同じ JSON を読む。
- キーワード検索は SQLite FTS5 と短い語の部分一致、タイトル一致の優先、日付順を現行 `search.py` と比較して再現する。通常の一覧表示とページ分割も含める。
- 意味検索は現在の `intfloat/multilingual-e5-small` の固定リビジョンを基準に、**文書とクエリの埋め込み、正規化、内積順位**を Go 側で実行する。モデル形式・トークナイザー・推論ランタイムの対応を先に検証し、モデルを変える場合は検索品質と再索引コストを比較する。意味検索だけ Python の常駐サービスへ委譲する案は、Go 統一の完了形には含めない。
- `hybrid` は現行のキーワード順位と意味順位の統合式を再現する。検索インデックスは元データとモデル版から再生成できるものとして扱い、構築中は旧インデックスを配信し、完成後に切り替える。
- 移行判定では同じ `actions.json` と代表的な日本語・英語クエリを Python 版と Go 版へ送り、件数、上位結果、ページ境界、エラー応答、応答時間、メモリ使用量を比較する。埋め込みの数値差による順位変動は個別確認する。`keyword`・`semantic`・`hybrid` の品質が許容範囲に収まり、再構築と障害復旧を確認してから Python API を停止する。

移行中は公開サイトから Python API を使い続け、Go 版を非公開環境で比較する。これにより公開 API の二重運用期間を短くし、切り替え後の常時稼働 API は Go だけにする。

## 4. 高橋くんガチャ

### カード目録

1 問題 ID (`task_id`) を 1 種のカードとする。カードには問題タイトル、短い紹介、AtCoder 出典 URL、レア度、判定理由、審査状態、目録版を持たせる。`actions.json` の要約は候補抽出の材料であり、機械判定だけでレア度を公開しない。人が原文の文脈と数値を確認する。出典へのリンクを常に表示し、問題文全文は複製しない。

| レア度 | 判定基準 |
| --- | --- |
| ノーマル | 設定・行動が通常考えられる |
| レア | 数値を考えると通常考えられない設定・行動、または青木くん・すぬけくん・りんごさん等の別キャラクターが関わる。両方あってもまずレアと判定する |
| SR | 設定が少しシュール。王様、パンチで道路上の障害物を破壊する等 |
| SSR | 設定が極めてシュール。毒入りの食べ物、カードを食べる、ワープ、魔法、ロボット掃除機等。下記の初登場特例も SSR とする |

複数条件に当てはまる場合は、上位のシュールさを優先して人が最終判定する。初登場特例に該当するカードは、内容に関係なく SSR とする。

### 初登場特例（確定）

分析済みの [actions.json](../apps/actions/data/actions.json) に基づき、高橋くんが**全コンテストを通じて初めて登場したコンテスト**と、**ABC・ARC・AGC・AHC の各タイプで初めて登場したコンテスト**を次のとおり確定する。それぞれのコンテストに含まれる高橋くんの対象問題は、同じコンテスト内に複数あっても**すべて SSR** とする。タイプは問題 ID ではなく、出典 URL のコンテスト ID で判定する。

| 区分 | 初登場コンテスト | 開催日 | SSR 対象の `task_id` |
| --- | --- | --- | --- |
| 全体 | CODE FESTIVAL 2015 予選B (`code-festival-2015-qualb`) | 2015-10-25 | `codefestival_2015_qualB_b`、`codefestival_2015_qualB_c` |
| ABC | AtCoder Beginner Contest 034 (`abc034`) | 2016-03-12 | `abc034_a`、`abc034_c` |
| ARC | AtCoder Regular Contest 060 (`arc060`) | 2016-08-28 | `arc060_a`、`arc060_c` |
| AGC | AtCoder Grand Contest 001 (`agc001`) | 2016-07-16 | `agc001_a`、`agc001_b`、`agc001_d`、`agc001_e` |
| AHC | AtCoder Heuristic Contest 001 (`ahc001`) | 2021-03-06 | `ahc001_a` |

特例は合計 11 種のカードに適用する。カード目録には特例の区分と根拠となるコンテスト ID を記録する。今後、既存カードのレア度を訂正する場合は履歴を残し、表示の変更と称号の再計算方針を公開する。

### 回数・抽選・所持

- 解いた問題数は、連携済み AtCoder ID の公開提出から **AC になった異なる `problem_id` の数**と定義する。同じ問題への複数 AC は 1 件。公開されない提出や反映遅延は数に入らない。[AtCoder Problems の提出 API](https://github.com/kenkoooo/AtCoderProblems/blob/main/doc/api.md) は非公式で、1 回に最大 500 件を返すため、サーバーでページ取得・提出 ID 重複排除・差分更新・取得失敗時の再試行を行う。同 API の案内に従い、アクセス間隔を 1 秒超とし、利用者ごとの更新頻度も制限する。取得失敗時は前回確定数を維持し、新しい回数を付与しない。
- **暫定ルール:** `累計権利回数 = floor(異なる AC 問題数 / 10)`。`残回数 = 累計権利回数 - 消費済み回数`。初回連携時も過去の AC 数を反映し、以後の更新で増分だけ付与する。必要なら初回無料分を別項目で加える。解答数が後から減った場合でも、消費済み回数や引いたカードを取り消さず、残回数は 0 を下限とする。
- **暫定排出率:** ノーマル 70%、レア 22%、SR 7%、SSR 1%。SSR の目録が公開できるまで SSR 枠は抽選対象に入れず、確率表を再定義して画面に掲示する。各レア度内は原則等確率。対象 0 件のレア度は抽選前に検知して公開設定を変更する。
- 乱数・抽選・残回数の減算は Go API が一つの DB トランザクションで行う。`request_id` を付けた再送は同じカードを返し、二重消費しない。クライアントから抽選結果・解答数・確率を受け取らない。目録版と確率版を抽選履歴に固定する。
- 同じカードを複数回引ける。コレクションはカードごとの所持枚数と初回入手日時を表示し、図鑑の完成度は種類数で数える。将来の交換・売却は本設計の対象外。

### 称号

称号は定義ファイルに ID、表示名、条件、判定版を持たせる。例: 異なるカード 10 種、SSR 1 種、青木くん関連とすぬけくん関連を各 1 種、初登場コンテストの全カードを所持。カードに `character_tags`・`theme_tags`・初登場特例の区分を人手で付け、文章検索による曖昧な判定は使わない。条件成立時にサーバーが称号を付与し、利用者が選択中の称号をプロフィールに表示する。目録訂正時は称号を再評価し、付与・取消の監査履歴を残す。

## 5. API とデータ

| API | 認証 | 用途 |
| --- | --- | --- |
| `GET /api/actions` | 不要 | Go で検索を直接実行 |
| `GET /api/me` / `PATCH /api/me` | 必須 | 表示名・連携状態 |
| `POST /api/atcoder/link-challenges` / `POST /api/atcoder/links` | 必須 | 所有確認コードの発行・連携確定 |
| `POST /api/atcoder/sync` | 必須 | 解答数の更新要求。頻度制限付き |
| `GET /api/cards` / `GET /api/gacha/status` | 前者不要、後者必須 | 図鑑と残回数・確率 |
| `POST /api/gacha/draws` / `GET /api/collection` / `GET /api/titles` | 必須 | 抽選・所持一覧・称号 |

主なテーブルは `users(uid, display_name, ...)`、`atcoder_links(uid, atcoder_id, verified_at, ...)`、`atcoder_syncs(uid, solved_count, cursor, checked_at, ...)`、`cards(task_id, rarity, review_status, catalog_version, ...)`、`draws(id, uid, request_id, task_id, probability_version, drawn_at, ...)`、`user_cards(uid, task_id, quantity, first_drawn_at)`、`user_titles(uid, title_id, awarded_at, ...)`。`atcoder_id` と `(uid, request_id)` は DB 制約でも一意にする。ガチャ消費回数は確定した `draws` の件数から求め、別カウンタとの不整合を避ける。検索インデックスは別の再構築可能な DB とする。

認証必須 API はトークン検証、入力サイズ制限、厳格な CORS、CSRF を生じない Bearer トークン方式、ログからのトークン除外を適用する。SQLite のバックアップは定期取得と復元演習を行う。サービスアカウント鍵は Git に入れず、サーバーの秘密情報として管理する。

## 6. 実装順と完了条件

1. **Go 検索 API:** `actions.json` の更新、索引、3 種の検索を移植する。代表クエリと障害時の挙動を比較して切り替え、Python API を停止する。収集 CLI は Python のまま。
2. **認証・永続化:** Firebase ログイン、Go API の認証処理、DB、表示名、AtCoder ID 所有確認。未ログインの既存ページは動作し続ける。
3. **ガチャ目録:** 分析済みの 948 件から候補を審査し、カード・レア度・タグをレビュー可能なファイルとして追加。確定した初登場特例の 11 種を SSR として登録する。
4. **解答数・ガチャ:** 公開 AC 提出の同期、権利回数、抽選のトランザクション、コレクション、称号。並行抽選と再送で二重消費しないことを確認する。
5. **運用:** 監視、バックアップ復元、AtCoder Problems API 障害時の表示と再同期手順を整える。

公開前に確定する事項は、ガチャの「何問で 1 回」と排出率、初回無料分の有無、カードの審査体制である。暫定値は設定として版管理し、既存の抽選履歴へ遡って適用しない。
