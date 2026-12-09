# ログイン・Go 検索 API・高橋くんガチャ 設計案

> **2026-12-09 の実装方針変更:** ログイン、AtCoder 連携、回数制限、利用者ごとの保存、Go 検索 API 移行は今回の実装対象から外した。ガチャは GitHub Pages 上で誰でも何度でも引ける。審査済みのレア度目録が揃うまでは、既存の 948 件を等確率で引くプレビューとし、一次分類と原文確認済みの修正を反映したレア度を表示する。審査済み目録の公開後はノーマル 70%、レア 22%、SR 7%、SSR 1% を適用する。以下の認証・API・DB 設計は旧案として残す。カードの判定基準、初登場特例、ComfyUI 画像生成と審査基準は継続して使用する。

> レア度の種類数は可能ならノーマル > レア > SR > SSR にしたい。原文の判定基準に合うものだけを昇格・訂正し、件数を合わせるためだけの変更はしない。一次分類で不足している SR を優先して原文確認する。

作成日: 2026-12-08。更新日: 2026-12-09。これは実装前の設計であり、数値を「暫定」と記した箇所は運営上の調整対象とする。

## 1. 現状と方針

- `apps/site/` は GitHub Pages 上の静的サイト。検索画面だけ React、二つのゲームは `legacy/assets/shooter.js` と `legacy/assets/jump.js` で動く。
- VS chokudai のスコアはブラウザ内だけで計算する。choku jump の自己ベストは `localStorage` に保存する。両ゲームはこの設計の対象外とし、スコアのサーバー保存・ランキング・ログイン連携は行わない。入力の自動生成を十分に防ぐことが難しいため。
- `apps/actions/backend/app.py` は検索専用の読み取り API。Python の収集 CLI はそのまま維持する。分析済みの `data/actions.json` は現在 948 件で、問題 ID・要約・出典 URL はあるが、ガチャのレア度はない。初登場の判定には、この分析済みデータを使う。
- 認証は Firebase Authentication、公開 API は検索も含めて Go に統一する。検索 API を使うのはこのサービスだけなので、公開時に既存 Python 検索 API を Go 版へ直接リプレースし、移行期間は設けない。AtCoder データ生成 CLI は Python のままとする。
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
  Actions --> CatalogGen[基準に沿った LLM 生成・検証]
  CatalogGen --> Catalog[公開カード目録]
  Catalog --> Go
```

永続 DB は、既存サーバーで単一 Go プロセスを動かす前提なら SQLite の WAL モードを第一候補とする。再構築可能な検索インデックスとは**別ファイル・別ボリューム**に置き、バックアップと復元を必須にする。複数 API インスタンスを動かす段階で PostgreSQL に移す。カード目録は判定基準を固定して LLM で生成し、Git 管理の JSON などで検証・レビューした後、公開処理で DB に反映する。抽選履歴と利用者データは Git に入れない。

## 2. ログインと AtCoder 連携

1. Firebase Authentication の Google ログインを最初のログイン方法とする。未ログインでも既存のゲーム、検索、カード目録の閲覧は可能。ガチャ・コレクション・称号はログイン必須とする。Google の表示名は自動公開せず、別途表示名を設定する。
2. ガチャの解放には AtCoder ID の**所有確認**を要求する。ユーザーが ID を入力すると Go API が短時間有効なランダムな確認コードを発行する。ユーザーが AtCoder の公開プロフィール「所属」欄へ一時的に記入し、Go API が公開プロフィールの一致を確認する。確認後は元の所属へ戻せる。AtCoder FAQ は所属の変更が可能と案内している。[AtCoder FAQ](https://atcoder.jp/faq?lang=ja) この方式は [AtCoder Authentication API の公開設計](https://github.com/kenkoooo/atcoder-auth) と同じ欄を使うが、外部の beta サービスにログインを依存させない。
3. 確認コードには発行者の Firebase `uid`、対象 AtCoder ID、有効期限、試行回数を紐付ける。プロフィール取得先は `atcoder.jp` に固定し、任意 URL は受け取らない。同じ AtCoder ID は同時に一人にだけ紐付ける。連携先変更はガチャ残回数の再計算や二重取得を招くため、通常操作では禁止し、誤連携時は管理者が履歴を確認して修正する。
4. 利用者がアカウントを削除した場合は、Firebase アカウントに加え、表示名・AtCoder 連携・同期結果・コレクション・抽選履歴・称号・管理履歴など、その利用者に紐付くサービス側のデータを削除する。連携解除だけの場合はアカウントと抽選履歴を維持し、新規同期・抽選を停止する。バックアップ内の個人データは削除要求から 30 日以内に消す。公開プロフィールは利用者が明示的に公開を選んだ場合だけ有効にし、表示するのは設定済みの表示名と選択中の称号だけとする。AtCoder ID、Firebase `uid`、Google の名前、所持カード、抽選履歴は公開しない。削除方法と公開範囲を画面とプライバシー方針に明記する。

## 3. 検索 API の Go 移行

`GET /api/actions` の URL、`q`・`mode`・`page`、`items`・`total`・`page` の応答形式を維持する。公開済みの `keyword`、`semantic`、`hybrid` を Go で実装する。認証不要のままとし、既存の検索画面からそのまま利用できるようにする。

- `actions.json` の取得、SHA-256 による差分検知、入力検証、失敗時の旧インデックス継続利用を Go に移す。既存の Python 収集 CLI が生成した同じ JSON を読む。
- キーワード検索は SQLite FTS5 と短い語の部分一致、タイトル一致の優先、日付順を現行 `search.py` と比較して再現する。通常の一覧表示とページ分割も含める。
- 意味検索は現在の `intfloat/multilingual-e5-small` の固定リビジョンを基準に、**文書とクエリの埋め込み、正規化、内積順位**を Go 側で実行する。モデル形式・トークナイザー・推論ランタイムの対応を先に検証し、モデルを変える場合は検索品質と再索引コストを比較する。意味検索だけ Python の常駐サービスへ委譲する案は、Go 統一の完了形には含めない。
- `hybrid` は現行のキーワード順位と意味順位の統合式を再現する。検索インデックスは元データとモデル版から再生成できるものとして扱い、構築中は旧インデックスを配信し、完成後に切り替える。
- 公開前には同じ `actions.json` と代表的な日本語・英語クエリを Python 版と Go 版へ送り、件数、上位結果、ページ境界、エラー応答、応答時間、メモリ使用量を比較する。埋め込みの数値差による順位変動は個別確認する。`keyword`・`semantic`・`hybrid` の品質が許容範囲に収まり、再構築と障害復旧を確認する。

確認後は公開 API を Go 版に一度で切り替え、Python API を停止する。公開サイトとの接続確認も切り替え時に行う。並行運用や段階的な移行は行わない。

## 4. 高橋くんガチャ

### カード目録

1 問題 ID (`task_id`) を 1 種のカードとする。`actions.json` の全 948 件を生成対象とし、以下の基準を確定してから LLM にカード目録を生成させる。カードには問題タイトル、短い紹介、AtCoder 出典 URL、レア度、判定理由、`character_tags`・`theme_tags`、初登場特例、審査状態、目録版を持たせる。出典へのリンクを常に表示し、問題文全文は複製しない。

| レア度 | 判定基準 |
| --- | --- |
| ノーマル | 設定・行動が通常考えられる |
| レア | 数値を考えると通常考えられない設定・行動、または青木くん・すぬけくん・りんごさん等の別キャラクターが関わる |
| SR | 設定が少しシュール。王様、パンチで道路上の障害物を破壊する等 |
| SSR | 設定が極めてシュール。高橋くんが毒入りの食べ物やカードを食べる、高橋くんがワープや魔法を使う、高橋くんがロボット掃除機である等。下記の初登場特例も SSR とする |

複数条件に当てはまる場合は、より高いレア度を採用する。初登場特例に該当するカードは、内容に関係なく SSR とする。数値・登場人物・行動・非現実的な要素は、問題文の本文だけでなく、入力形式・制約・サンプル入出力とその説明も読んで判定する。

生成時は各出典 URL の HTML をまず `collector.py` と同じ `apps/actions/.cache/atcoder/` から読む。キャッシュキーは URL の SHA-256 とし、同じ URL のキャッシュがある限り AtCoder へ再取得しない。現在の 948 件は全件キャッシュ済み。キャッシュがない問題だけ `collector.Fetcher.get()` を使い、同実装の robots.txt 確認、5 秒以上のリクエスト間隔、再試行制御を適用する。`collector.statement()` は「問題文」節のみを抽出するため目録生成には流用せず、キャッシュ済み HTML から本文、入力・出力形式、制約、サンプル入出力とその説明を欠けなく抽出して LLM に渡す。`task_id`、タイトル、要約、出典 URL と上記基準・特例一覧も併せて渡し、短い紹介、レア度、具体的な判定理由、タグを構造化 JSON で出力させる。要約は補助情報とし、レア度の根拠には使わない。問題文を全文取得できない場合や記述が曖昧な場合は審査状態を `要確認` とし、原文を確認してから生成・修正する。未確認の内容を補作せず、判定理由には該当する基準と問題の設定・数値を簡潔に記す。

公開前に、全 `task_id` の過不足・重複、問題文の取得完了、出典との対応、JSON の形式、レア度と特例 11 種の整合性、タグの表記を機械的に検証する。機械検査で検出した `要確認`・矛盾・欠損は人が原文と照合して修正する。残りからレア度とコンテスト種別に偏りが出ないよう **20 件以上**を抽出し、人が原文と照合する。抽出に使った乱数 seed と対象 `task_id` を保存する。抜き取りで誤りが見つかった場合は同種のカードを追加確認し、必要なら生成・検査基準を修正して再検査する。生成に使った基準版・プロンプト版・モデル・問題文全文を含む入力データのハッシュと修正履歴を目録とともに記録し、再生成時の差分をレビューする。

### カード画像（ComfyUI）

- 公開目録の全 `task_id` に対し、**1 種 1 枚、計 948 枚**の固有画像を ComfyUI で生成する。カードの絵はその問題の設定・行動を表し、タイトル・紹介・レア度・出典は HTML の文字として画像の外に表示する。生成画像に文字、問題文、AtCoder のロゴや既存の挿絵を描き込まない。
- 画像用プロンプトは、審査済み目録の紹介と問題文の確認済み事実から作る。要約だけを根拠にしない。登場人物、道具、場所、行動を明示し、記述のない服装・容姿などは共通のキャラクター設定に従う。高橋くんの見た目、画風、構図、色使いを固定するため、承認済みの基準画像と共通プロンプトを版管理する。特例やレア度は枠・背景色などカード UI に反映し、画像内の出来事を誇張して判定理由を変えない。
- バッチ生成には ComfyUI から **API 形式**で書き出したワークフローを固定して使う。使用モデル・追加ノード・ワークフロー JSON・プロンプト雛形・解像度・seed の決め方を版管理する。`task_id` ごとに同じ設定を再現可能にし、失敗分だけ再実行できるようにする。ローカル ComfyUI では `POST /prompt` にワークフローを投入し、`GET /history/{prompt_id}` で完了を確認し、`GET /view` から生成物を取得する。[ComfyUI の API 例](https://docs.comfy.org/development/comfyui-server/api-examples)
- 絵の承認後、表示用にサイズ・形式を統一した WebP を `apps/site/legacy/assets/cards/<画像版>/<task_id>.webp` へ置く。元画像、生成ログ、途中経過は公開サイトから分離して保管する。Git 管理の画像マニフェストには、`task_id`、画像版、公開パス、SHA-256、元データ・プロンプト・ワークフロー・モデルの版、seed、審査状態を記録する。画像の差し替えでは旧ファイルを残し、新しい画像版と目録版で参照先を切り替える。
- 公開前に 948 件の目録と画像の `task_id` が一対一で一致すること、欠損・重複、ファイル形式・寸法・容量、ハッシュ、パスの安全性を機械的に検証する。画像内容の機械検査で原文にない描写、別カードとの取り違え、人物の破綻、読める文字やロゴの混入の疑いを検出する。検出分は人が確認・修正する。残りからレア度とコンテスト種別に偏りが出ないよう **20 件以上**を抽出し、人が画像と原文を照合する。抽出に使った乱数 seed と対象 `task_id` を保存する。抜き取りで誤りが見つかった場合は同種の画像を追加確認し、必要なら生成・検査基準を修正して再検査する。検査と抜き取り確認を通過した画像を承認済みとする。画像内容の機械検査が十分に判定できない場合は公開を延期し、検査方法を整えてから再検査する。承認済み画像がないカードは公開目録に含めない。
- `GET /api/cards`、抽選結果、コレクションの各カードには、GitHub Pages のサイトを基準に解決する `/assets/cards/<画像版>/<task_id>.webp` 形式のルート相対パスと、絵の内容を簡潔に伝える代替テキストを返す。API とサイトは別オリジンなので、API のオリジンを基準に画像 URL を組み立てない。画面は画像を遅延読み込みし、読み込めない場合はタイトル・紹介・レア度・出典を含むテキスト表示を維持する。カードの識別やレア度の判定を画像だけに依存させない。

### 初登場特例（確定）

分析済みの [actions.json](../apps/actions/data/actions.json) に基づき、高橋くんが**全コンテストを通じて初めて登場したコンテスト**と、**ABC・ARC・AGC・AHC の各タイプで初めて登場したコンテスト**を次のとおり確定する。それぞれのコンテストに含まれる高橋くんの対象問題は、同じコンテスト内に複数あっても**すべて SSR** とする。タイプは問題 ID で判定する。

| 区分 | 初登場コンテスト | 開催日 | SSR 対象の `task_id` |
| --- | --- | --- | --- |
| 全体 | CODE FESTIVAL 2015 予選B (`code-festival-2015-qualb`) | 2015-10-25 | `codefestival_2015_qualB_b`、`codefestival_2015_qualB_c` |
| ABC | AtCoder Beginner Contest 034 (`abc034`) | 2016-03-12 | `abc034_a`、`abc034_c` |
| ARC | AtCoder Regular Contest 060 (`arc060`) | 2016-08-28 | `arc060_a`、`arc060_c` |
| AGC | AtCoder Grand Contest 001 (`agc001`) | 2016-07-16 | `agc001_a`、`agc001_b`、`agc001_d`、`agc001_e` |
| AHC | AtCoder Heuristic Contest 001 (`ahc001`) | 2021-03-06 | `ahc001_a` |

特例は合計 11 種のカードに適用する。カード目録には特例の区分と根拠となるコンテスト ID を記録する。今後、既存カードのレア度を訂正する場合は履歴を残し、表示の変更と称号の再計算方針を公開する。

### 回数・抽選・所持

- 解いた問題数は、連携済み AtCoder ID の公開提出から **AC になった異なる `problem_id` の数**と定義する。同じ問題への複数 AC は 1 件。公開されない提出や反映遅延は数に入らない。[AtCoder Problems の提出 API](https://github.com/kenkoooo/AtCoderProblems/blob/main/doc/api.md) は非公式で、1 回に最大 500 件を返すため、サーバーでページ取得・提出 ID 重複排除・差分更新・取得失敗時の再試行を行う。同 API の案内に従い、アクセス間隔を 5 秒超とし、利用者ごとの更新頻度も制限する。取得失敗時は前回確定数を維持し、新しい回数を付与しない。
- **抽選回数の確定ルール:** `累計権利回数 = 異なる AC 問題数 × 3 + 長期 AHC 参加回数 × 20 + Rated 参加回数 × 10 + Rated コンテストへの Unrated 参加回数 × 3 + 非 Rated コンテスト参加回数 × 3`。各コンテストは一度だけ数え、コンテスト開催中に対象 AtCoder ID から 1 回以上提出していることを参加条件とする。提出の結果は問わない。開催時間外の提出や登録だけでは参加とみなさない。
  - 長期 AHC は 20 回の区分に入れ、ほかの区分と重複して数えない。
  - Rated コンテストに Rated で参加した場合は 10 回。レーティング更新対象範囲から外れていて更新されない場合も 10 回とする（例: 黄色以上の人が ABC に参加）。
  - レーティング更新対象範囲内の Rated コンテストに自分で Unrated を選んで参加した場合は 3 回（例: 青以下の人が ABC に Unrated で参加）。
  - Rated でないコンテストへの参加は 3 回。ADT・AWC もこの区分に含める。
- `残回数 = max(0, 累計権利回数 - 消費済み回数)`。初回連携時も過去の AC 問題数と参加コンテストを反映し、以後の更新では増分だけ付与する。問題の AC 判定や参加判定が後から減っても、消費済み回数や引いたカードは取り消さない。初回無料分は設けない。
- 参加回数の同期では、コンテストの開催期間・Rated 区分・長期 AHC 区分・レーティング更新対象範囲と、利用者の開催中の提出および参加時の Rated / Unrated 区分を照合する。参加時の区分を取得する方法は実装前に確認する。Rated コンテストの参加時区分が公開データから確定できない場合は、そのコンテストの参加分を保留し、推定で 3 回または 10 回を付与しない。再同期で判定できた時点で付与する。コンテスト ID ごとに適用区分と付与回数を保存し、重複付与を防ぐ。取得失敗時は前回確定した参加回数を維持し、新しい回数を付与しない。
- **初期排出率（確定）:** ノーマル 70%、レア 22%、SR 7%、SSR 1%。確率表を定義して画面に掲示する。各レア度内は原則等確率。対象 0 件のレア度は抽選前に検知して公開設定を変更する。初回無料分は設けない。
- 乱数・抽選・残回数の減算は Go API が一つの DB トランザクションで行う。`request_id` を付けた再送は同じカードを返し、二重消費しない。クライアントから抽選結果・解答数・確率を受け取らない。目録版と確率版を抽選履歴に固定する。
- 同じカードを複数回引ける。抽選 1 回ごとに履歴を 1 件保存し、同じ種類を引いた場合も各 1 枚の取得日時を個別に保持する。コレクションではカードの種類ごとの所持枚数と、それぞれのカードを引いた日時の一覧を表示する。図鑑の完成度は種類数で数える。将来の交換・売却は本設計の対象外。

### 称号

称号は定義ファイルに ID、表示名、条件、判定版を持たせる。以下の 57 種を初期実装の対象とする。特記のない「所持」は、同じカードを複数枚引いても `task_id` ごとに 1 種と数える。各条件は独立に判定し、上位の称号を得ても下位の称号は保持する。

| ID | 表示名 | 付与条件 |
| --- | --- | --- |
| `first_card` | はじめの一枚 | カードを 1 種以上所持 |
| `collector_10` | 駆け出しコレクター | 異なるカードを 10 種以上所持 |
| `collector_50` | 高橋くん研究家 | 異なるカードを 50 種以上所持 |
| `collector_100` | 高橋くん博士 | 異なるカードを 100 種以上所持 |
| `aoki_card` | 青木くんの知り合い | `character_tags` に `aoki` を含むカードを 1 種以上所持 |
| `sunuke_card` | すぬけくんの知り合い | `character_tags` に `snuke` を含むカードを 1 種以上所持 |
| `apple_card` | りんごさんの知り合い | `character_tags` に `rng` を含むカードを 1 種以上所持 |
| `king_card` | 王様に会った | `theme_tags` に `king` を含むカードを 1 種以上所持 |
| `magic_card` | 魔法を見た | `theme_tags` に `magic` を含むカードを 1 種以上所持 |
| `robot_vacuum_card` | ロボット掃除機を発見 | `theme_tags` に `robot_vacuum` を含むカードを 1 種以上所持 |
| `debut_overall` | 高橋くんの原点 | 全体の初登場特例カード 2 種を両方所持 |
| `debut_abc` | ABC の原点 | ABC の初登場特例カード 2 種を両方所持 |
| `debut_arc` | ARC の原点 | ARC の初登場特例カード 2 種を両方所持 |
| `debut_agc` | AGC の原点 | AGC の初登場特例カード 4 種をすべて所持 |
| `debut_ahc` | AHC の原点 | AHC の初登場特例カード 1 種を所持 |
| `debut_all` | はじまりの目撃者 | 初登場特例カード 11 種をすべて所持 |

コンテスト種類別の称号を各 5 段階追加する。各欄は「称号 ID／表示名」。その行の種類に属するカードを、列見出しの種類数以上所持すると付与する。種類は `task_id` の先頭が `abc`・`arc`・`agc`・`ahc` に続いて数字と `_` を持つかで判定し、ほかのコンテストのカードは数えない。

| 種類 | 1 種 | 5 種 | 10 種 | 50 種 | 100 種 |
| --- | --- | --- | --- | --- | --- |
| ABC | `contest_abc_1`／ABC はじめの一歩 | `contest_abc_5`／ABC コレクター | `contest_abc_10`／ABC 愛好家 | `contest_abc_50`／ABC 研究家 | `contest_abc_100`／ABC マスター |
| ARC | `contest_arc_1`／ARC はじめの一歩 | `contest_arc_5`／ARC コレクター | `contest_arc_10`／ARC 愛好家 | `contest_arc_50`／ARC 研究家 | `contest_arc_100`／ARC マスター |
| AGC | `contest_agc_1`／AGC はじめの一歩 | `contest_agc_5`／AGC コレクター | `contest_agc_10`／AGC 愛好家 | `contest_agc_50`／AGC 研究家 | `contest_agc_100`／AGC マスター |
| AHC | `contest_ahc_1`／AHC はじめの一歩 | `contest_ahc_5`／AHC コレクター | `contest_ahc_10`／AHC 愛好家 | `contest_ahc_50`／AHC 研究家 | `contest_ahc_100`／AHC マスター |

レア度別にも各 5 段階を定義する。各欄は「称号 ID／表示名」。その行のレア度のカードを、列見出しの種類数以上所持すると付与する。レア度は確定したカード目録の値を使い、既存案のレア・SR・SSR の 1 種称号はこの表の最初の段階に含める。

| レア度 | 1 種 | 5 種 | 10 種 | 50 種 | 100 種 |
| --- | --- | --- | --- | --- | --- |
| ノーマル | `rarity_normal_1`／ノーマルはじめの一歩 | `rarity_normal_5`／ノーマルコレクター | `rarity_normal_10`／ノーマル愛好家 | `rarity_normal_50`／ノーマル研究家 | `rarity_normal_100`／ノーマルマスター |
| レア | `rare_card`／レア発見 | `rarity_rare_5`／レアコレクター | `rarity_rare_10`／レア愛好家 | `rarity_rare_50`／レア研究家 | `rarity_rare_100`／レアマスター |
| SR | `sr_card`／シュール発見 | `rarity_sr_5`／SR コレクター | `rarity_sr_10`／SR 愛好家 | `rarity_sr_50`／SR 研究家 | `rarity_sr_100`／SR マスター |
| SSR | `ssr_card`／超シュール発見 | `rarity_ssr_5`／SSR コレクター | `rarity_ssr_10`／SSR 愛好家 | `rarity_ssr_50`／SSR 研究家 | `rarity_ssr_100`／SSR マスター |

現行の `actions.json` では ABC 592 種、ARC 59 種、AGC 74 種、AHC 12 種なので、ARC・AGC・AHC の 100 種と AHC の 50 種は現時点では達成できない。レア度別の上限は目録生成後に確認する。達成可能なカード数に満たない称号も定義は保持し、目録の追加・訂正後に再評価する。

称号判定に使う `character_tags`・`theme_tags` も、カード目録の生成時に LLM が問題文に基づいて付ける。称号用タグの値と対象は、`aoki`＝青木くん、`snuke`＝すぬけくん、`rng`＝りんごさん、`king`＝王様、`magic`＝魔法、`robot_vacuum`＝ロボット掃除機とする。登場・設定が問題文で確認できる場合だけ付け、推測で補わない。公開前にタグの表記・根拠と各タグに該当するカードの存在を検証・レビューし、初登場特例の区分とともに確定した目録の値で判定する。初登場特例の称号は「初登場特例（確定）」の表にある `task_id` 集合と照合する。文章検索による曖昧な判定は使わない。条件成立時にサーバーが称号を付与し、利用者が選択中の称号をプロフィールに表示する。目録訂正時は称号を再評価し、付与・取消の監査履歴を残す。

## 5. API とデータ

| API | 認証 | 用途 |
| --- | --- | --- |
| `GET /api/actions` | 不要 | Go で検索を直接実行 |
| `GET /api/me` | 必須 | 自分の表示名・公開 ID と公開設定・AtCoder 連携状態を取得 |
| `PATCH /api/me` | 必須 | 自分の表示名・選択中の称号・プロフィール公開設定を更新 |
| `DELETE /api/me` | 必須 | Firebase アカウントと自分に紐付くサービス側データの削除を要求 |
| `GET /api/profiles/{public_id}` | 不要 | 公開表示名と選択中の称号だけを取得 |
| `POST /api/atcoder/link-challenges` | 必須 | AtCoder ID の所有確認コードを発行 |
| `POST /api/atcoder/links` | 必須 | 所有確認コードを検証し、AtCoder ID の連携を確定 |
| `POST /api/atcoder/sync` | 必須 | 解答数・コンテスト参加回数の更新要求。頻度制限付き |
| `GET /api/cards` | 不要 | 公開カード目録を取得 |
| `GET /api/gacha/status` | 必須 | 自分の残回数と排出率を取得 |
| `POST /api/gacha/draws` | 必須 | ガチャを抽選し、結果を確定 |
| `GET /api/collection` | 必須 | 自分のカードの種類別所持枚数と各枚の取得日時を取得 |
| `GET /api/titles` | 必須 | 自分の称号を取得 |

### 永続 DB のテーブル定義

以下は SQLite 用の初期スキーマ案。時刻は UTC の Unix 秒（`INTEGER`）とし、Go API が設定する。`uid` は検証済み Firebase ID トークンからのみ得る。`problem_id` は AtCoder Problems API の ID とし、カードの `task_id` と同一であるとは仮定しない。全接続で `PRAGMA foreign_keys = ON`、書き込み接続で WAL と `busy_timeout` を設定する。検索インデックスはこの DB に含めない。

```sql
CREATE TABLE users (
  uid TEXT PRIMARY KEY,
  public_id TEXT NOT NULL UNIQUE,     -- 公開 URL 用の推測困難な ID。Firebase uid は使わない
  display_name TEXT,
  selected_title_id TEXT,
  profile_is_public INTEGER NOT NULL DEFAULT 0 CHECK (profile_is_public IN (0, 1)),
  deletion_requested_at INTEGER,      -- 削除要求後は同期・抽選を受け付けない
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL,
  CHECK (display_name IS NULL OR length(display_name) BETWEEN 1 AND 40)
);

CREATE TABLE atcoder_link_challenges (
  id TEXT PRIMARY KEY,                 -- 乱数で作る推測困難な ID
  uid TEXT NOT NULL REFERENCES users(uid),
  atcoder_id TEXT NOT NULL,
  code_hash BLOB NOT NULL,           -- 確認コードの原文は保存しない
  expires_at INTEGER NOT NULL,
  attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
  consumed_at INTEGER,
  created_at INTEGER NOT NULL,
  CHECK (expires_at > created_at)
);
CREATE INDEX idx_link_challenges_uid_created
  ON atcoder_link_challenges(uid, created_at DESC);

CREATE TABLE atcoder_links (
  uid TEXT PRIMARY KEY REFERENCES users(uid),
  atcoder_id TEXT NOT NULL,
  challenge_id TEXT NOT NULL UNIQUE REFERENCES atcoder_link_challenges(id),
  verified_at INTEGER NOT NULL,
  revoked_at INTEGER
);
CREATE UNIQUE INDEX idx_atcoder_links_active_id
  ON atcoder_links(atcoder_id) WHERE revoked_at IS NULL;

CREATE TABLE atcoder_syncs (
  uid TEXT PRIMARY KEY REFERENCES atcoder_links(uid),
  solved_count INTEGER NOT NULL DEFAULT 0 CHECK (solved_count >= 0),
  submission_cursor INTEGER NOT NULL DEFAULT 0 CHECK (submission_cursor >= 0),
  checked_at INTEGER,                 -- 最後に正常完了した同期
  last_attempt_at INTEGER,            -- 同期頻度制限用
  CHECK (checked_at IS NULL OR last_attempt_at IS NOT NULL)
);
CREATE TABLE atcoder_solved_problems (
  uid TEXT NOT NULL REFERENCES atcoder_links(uid),
  problem_id TEXT NOT NULL,
  first_ac_submission_id INTEGER NOT NULL,
  confirmed_at INTEGER NOT NULL,
  PRIMARY KEY (uid, problem_id)
);

CREATE TABLE contests (
  contest_id TEXT PRIMARY KEY,
  starts_at INTEGER NOT NULL,
  ends_at INTEGER NOT NULL,
  is_rated INTEGER NOT NULL CHECK (is_rated IN (0, 1)),
  is_long_ahc INTEGER NOT NULL CHECK (is_long_ahc IN (0, 1)),
  rating_range TEXT,                  -- 判定に使った公開範囲の原表記
  source_version TEXT NOT NULL,
  CHECK (ends_at > starts_at)
);
CREATE TABLE contest_participations (
  uid TEXT NOT NULL REFERENCES atcoder_links(uid),
  contest_id TEXT NOT NULL REFERENCES contests(contest_id),
  category TEXT NOT NULL CHECK (category IN
    ('long_ahc', 'rated', 'rated_unrated', 'non_rated')),
  granted_draws INTEGER NOT NULL CHECK (granted_draws IN (3, 10, 20)),
  evidence_submission_id INTEGER NOT NULL, -- 開催時間内の提出
  rating_evidence TEXT,              -- Rated / Unrated 判定の出典と値
  checked_at INTEGER NOT NULL,
  PRIMARY KEY (uid, contest_id),
  CHECK ((category = 'long_ahc' AND granted_draws = 20)
      OR (category = 'rated' AND granted_draws = 10)
      OR (category IN ('rated_unrated', 'non_rated') AND granted_draws = 3))
);
CREATE INDEX idx_participations_contest ON contest_participations(contest_id);

CREATE TABLE catalog_versions (
  version TEXT PRIMARY KEY,
  criteria_version TEXT NOT NULL,
  prompt_version TEXT NOT NULL,
  model_id TEXT NOT NULL,
  input_sha256 TEXT NOT NULL,
  published_at INTEGER NOT NULL
);
CREATE TABLE card_revisions (
  task_id TEXT NOT NULL,
  catalog_version TEXT NOT NULL REFERENCES catalog_versions(version),
  title TEXT NOT NULL,
  description TEXT NOT NULL,
  source_url TEXT NOT NULL,
  image_path TEXT NOT NULL,          -- GitHub Pages サイト基準の版付き静的アセット
  image_alt TEXT NOT NULL,
  image_sha256 TEXT NOT NULL,
  rarity TEXT NOT NULL CHECK (rarity IN ('normal', 'rare', 'sr', 'ssr')),
  rarity_reason TEXT NOT NULL,
  review_status TEXT NOT NULL CHECK (review_status IN ('approved', 'needs_review')),
  debut_category TEXT CHECK (debut_category IN ('overall', 'abc', 'arc', 'agc', 'ahc')),
  debut_contest_id TEXT,
  PRIMARY KEY (task_id, catalog_version),
  CHECK ((debut_category IS NULL) = (debut_contest_id IS NULL)),
  CHECK (debut_category IS NULL OR rarity = 'ssr')
);
CREATE TABLE cards (
  task_id TEXT PRIMARY KEY,
  catalog_version TEXT NOT NULL,
  FOREIGN KEY (task_id, catalog_version)
    REFERENCES card_revisions(task_id, catalog_version)
);
CREATE TABLE card_tags (
  task_id TEXT NOT NULL,
  catalog_version TEXT NOT NULL,
  tag_type TEXT NOT NULL CHECK (tag_type IN ('character', 'theme')),
  tag TEXT NOT NULL,
  PRIMARY KEY (task_id, catalog_version, tag_type, tag),
  FOREIGN KEY (task_id, catalog_version)
    REFERENCES card_revisions(task_id, catalog_version)
);
CREATE INDEX idx_card_tags_lookup ON card_tags(tag_type, tag, task_id);

CREATE TABLE probability_versions (
  version TEXT PRIMARY KEY,
  published_at INTEGER NOT NULL
);
CREATE TABLE probability_weights (
  version TEXT NOT NULL REFERENCES probability_versions(version),
  rarity TEXT NOT NULL CHECK (rarity IN ('normal', 'rare', 'sr', 'ssr')),
  basis_points INTEGER NOT NULL CHECK (basis_points BETWEEN 0 AND 10000),
  PRIMARY KEY (version, rarity)
);
CREATE TABLE gacha_settings (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  catalog_version TEXT NOT NULL REFERENCES catalog_versions(version),
  probability_version TEXT NOT NULL REFERENCES probability_versions(version),
  updated_at INTEGER NOT NULL
);

CREATE TABLE draws (
  id TEXT PRIMARY KEY,
  uid TEXT NOT NULL REFERENCES users(uid),
  request_id TEXT NOT NULL,
  task_id TEXT NOT NULL,
  catalog_version TEXT NOT NULL,
  probability_version TEXT NOT NULL REFERENCES probability_versions(version),
  drawn_at INTEGER NOT NULL,
  UNIQUE (uid, request_id),
  FOREIGN KEY (task_id, catalog_version)
    REFERENCES card_revisions(task_id, catalog_version)
);
CREATE INDEX idx_draws_user_time ON draws(uid, drawn_at DESC, id DESC);
CREATE INDEX idx_draws_user_card ON draws(uid, task_id, drawn_at, id);

CREATE TABLE user_cards (
  uid TEXT NOT NULL REFERENCES users(uid),
  task_id TEXT NOT NULL REFERENCES cards(task_id),
  quantity INTEGER NOT NULL CHECK (quantity > 0),
  first_drawn_at INTEGER NOT NULL,
  PRIMARY KEY (uid, task_id)
);

CREATE TABLE user_titles (
  uid TEXT NOT NULL REFERENCES users(uid),
  title_id TEXT NOT NULL,
  rule_version TEXT NOT NULL,
  awarded_at INTEGER NOT NULL,
  PRIMARY KEY (uid, title_id)
);
CREATE TABLE title_events (
  id TEXT PRIMARY KEY,
  uid TEXT NOT NULL REFERENCES users(uid),
  title_id TEXT NOT NULL,
  rule_version TEXT NOT NULL,
  action TEXT NOT NULL CHECK (action IN ('award', 'revoke')),
  reason TEXT NOT NULL,
  occurred_at INTEGER NOT NULL
);
CREATE INDEX idx_title_events_user_time
  ON title_events(uid, occurred_at DESC);

CREATE TABLE admin_events (
  id TEXT PRIMARY KEY,
  actor_id TEXT NOT NULL,
  uid TEXT NOT NULL REFERENCES users(uid),
  action TEXT NOT NULL,
  before_json TEXT NOT NULL,
  after_json TEXT NOT NULL,
  reason TEXT NOT NULL,
  occurred_at INTEGER NOT NULL
);
CREATE INDEX idx_admin_events_user_time
  ON admin_events(uid, occurred_at DESC);
```

`display_name` は日本語を含む Unicode 文字列をそのまま保存する。Go API は前後の空白を除去し、空文字・制御文字を拒否してから、Unicode コードポイントで 1～40 文字を検査する。ASCII だけに限定せず、画面でも同じ文字数基準と日本語の入力・表示を確認する。DB の `length()` は UTF-8 のコードポイント数を確認する最後の制約とする。表示名を未設定の間は Google の名前を流用しない。`public_id` は作成時にサーバーで乱数生成し、公開 URL に使う。`profile_is_public` は初期値 0 とし、表示名が設定されている利用者だけが公開を選べる。`GET /api/profiles/{public_id}` は公開中の利用者の表示名と選択中の称号だけを返し、非公開・削除中・存在しない利用者は同じ 404 応答にする。AtCoder ID と Firebase `uid` は返さない。`users.selected_title_id` は `user_titles` に含まれる称号だけを選択可能とし、付与・取消・選択の API トランザクションで検査する。選択中の称号が取り消されたら `NULL` に戻す。称号定義の正本は版付き定義ファイルとし、`user_titles` は現在の付与状態、`title_events` は付与・取消履歴とする。

`catalog_versions` と `card_revisions` は公開後に更新・削除しない。目録や画像の訂正時は新しい版の全カードと画像参照を検証してから、`cards` の参照先を一括更新する。版ごとの入力ハッシュと人による修正差分は Git 管理の目録にも残す。`image_path` は GitHub Pages サイト基準の `/assets/cards/<画像版>/<task_id>.webp` 形式に限定し、公開アセットの SHA-256 と `image_sha256` を照合する。API は `image_path` を `image_url` として返し、ブラウザはサイトのオリジンを基準に解決する。公開処理は `needs_review` が 0 件、対象 `task_id` に過不足がないこと、画像 948 枚の承認と参照先の存在、特例 11 種とタグ、出典 URL の整合性を検査する。`probability_weights` は公開前に 4 行の合計が 10000 であり、正の重みを持つレア度には公開カードが 1 種以上あると検査する。`gacha_settings` は 1 行だけ作り、`cards` の全行が同じ `catalog_version` を参照する状態と版の切り替えを一つの DB トランザクションで確定する。抽選時はその目録版と確率版を固定する。

同期は同一利用者について 1 件ずつ実行し、外部 API の必要な全ページ取得と分類が成功したときだけ `atcoder_solved_problems`、`contest_participations`、`atcoder_syncs` を確定する。`submission_cursor` は正常完了した最後の提出 ID とし、再取得範囲を重ねて遅延反映を拾う。全件再照合時に AC が減った場合は `atcoder_solved_problems` と `solved_count` を修正する。参加区分の根拠が取れないコンテストは権利を付けず、再同期で判定する。参加履歴の訂正時は根拠を `admin_events` に残す。`solved_count` は `atcoder_solved_problems` の件数に一致させる。通常の連携解除は `revoked_at` を記録し、同期と新規抽選を止める。`draws` は利用者に紐付けたまま保持する。再連携と連携先の管理者修正では、新旧 ID、理由、実施者、時刻を `admin_events` に記録し、同期済みデータと権利を再照合する。

残回数は `max(0, 3 × atcoder_syncs.solved_count + SUM(contest_participations.granted_draws) - COUNT(draws.id))`。`SUM` は利用者単位で集計し、`NULL` は 0 とする。初回無料分は加えない。`POST /api/gacha/draws` は `BEGIN IMMEDIATE` で開始し、まず `(uid, request_id)` の既存結果を返す。新規の場合だけ有効な連携（`revoked_at IS NULL`）・残回数・公開目録・確率版を確認してサーバー乱数で選び、`draws` への挿入と `user_cards` の加算を同じトランザクションで確定する。`user_cards` は `draws` から再構築可能な集計値で、`GET /api/collection` の各枚の ID と取得日時は `draws` から読む。復旧時は `draws` を基準に `user_cards` を再計算する。カード削除は履歴参照と所持情報を壊すため、公開後は行わない。

`DELETE /api/me` は `users.deletion_requested_at` を記録して認証必須 API の操作を停止し、Firebase アカウントとサービス側の関連行を削除する。削除要求後に発行済みトークンを提示されても、削除中の `uid` では新規操作を受け付けない。途中失敗時にも再実行できる手順と、Firebase 側で先に削除されたアカウントの関連行を掃除する定期照合を用意する。関連行は外部キー制約を満たす順に削除し、`admin_events` や `title_events` を含めて利用者のデータを残さない。バックアップは削除要求から 30 日以内に対象データが消える保存期間で世代管理し、復元時も Firebase 側に存在しないアカウントの関連行を再削除してから公開する。この期間と手順をプライバシー方針に記載する。

認証必須 API はトークン検証、入力サイズ制限、厳格な CORS、CSRF を生じない Bearer トークン方式、ログからのトークン除外を適用する。SQLite のバックアップは定期取得と復元演習を行う。サービスアカウント鍵は Git に入れず、サーバーの秘密情報として管理する。

## 6. 実装順と完了条件

1. **Go 検索 API:** `actions.json` の更新、索引、3 種の検索を移植する。代表クエリと障害時の挙動を公開前に確認し、Python API を Go 版へ直接リプレースする。収集 CLI は Python のまま。
2. **認証・永続化:** Firebase ログイン、Go API の認証処理、DB、表示名、AtCoder ID 所有確認。未ログインの既存ページは動作し続ける。
3. **ガチャ目録:** 上記の基準を固定し、分析済みの 948 件すべてについて `collector.py` の HTML キャッシュを優先して問題文全文を取得し、LLM でカード・レア度・タグを生成する。全件の形式・特例・出典を機械検査し、検出分と抜き取り分を人がレビューしてからファイルを公開する。確定した初登場特例の 11 種は SSR として登録する。
4. **カード画像:** 審査済み目録を基に ComfyUI で 948 枚を生成し、全件を機械検査し、検出分と抜き取り分の内容を人が確認する。版付き WebP、画像マニフェスト、代替テキストを目録に結び付け、承認済み画像が揃ってから公開する。
5. **解答数・コンテスト参加・ガチャ:** 公開 AC 提出とコンテスト参加の同期、区分別の権利回数、抽選のトランザクション、コレクション、称号。参加コンテストの重複付与を防ぎ、並行抽選と再送で二重消費しないことを確認する。カード目録・抽選結果・コレクションには対応する画像を表示する。
6. **運用:** 監視、バックアップ復元、AtCoder Problems API 障害時の表示と再同期手順を整える。

公開前に機械検査で画像内容を判定する方法を決め、既知の誤りを含む検証用画像と原文との照合で検出能力を確認する。検出能力が不足する場合は公開を延期する。カードと画像はそれぞれ 20 件以上を抜き取り確認する。初期排出率、初回無料分なし、公開プロフィールの範囲と公開選択、削除後のバックアップ保存期間は確定済みとする。排出率を将来変更する場合は新しい設定版として公開し、既存の抽選履歴へ遡って適用しない。
