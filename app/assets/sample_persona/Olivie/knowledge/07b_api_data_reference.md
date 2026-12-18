# 取得できる情報から探すAPIガイド

Liteで表示している情報を、自作ツールやアトリエアプリでも利用するためのガイドです。APIを選ぶときは、取得情報・返却形式・権限・接続先を確認してください。
独自UIの「管理」→「利用可能なAPI一覧」で機能名・パス・権限を検索できます。所有者限定の Lite 安全診断は、条件を満たす場合に同一Wi-Fi用の候補を gateway.lan_origin で返します。

旧Gradioの一覧は本体の「外部接続」→「API・外部ツール」→「利用可能なAPI一覧・外部連携リファレンス」に表示されます。同じ一覧を `GET /api/v1/rooms/{room_id}/capabilities` からJSONで取得でき、ペルソナのアトリエ能力確認にも使われます。
以下は目的別の読み方と合成データの例です。例のフィールドは一部を省略しています。実際の全項目・型は本体の `/docs` で確認できます。

独自UIの発言操作は所有者専用です。`chat/messages/{entry_id}`のPUT／DELETEは編集／単発削除、`/mutation`のGETは結果照合です。`/regeneration`のPOSTは最新通常応答のtoolsなし生成・保存済み結果の反映・停止確認後の終了を明示的に区別し、GETは読取だけです。アトリエ権限には開放しません。[限定再生成の契約](../specs/CHAT_TEXT_REGENERATION.md)。通常テキストの編集では履歴ページの `edit_token` と明示確認を使います。履歴ページでは、画像付きなど編集の対象外でも単発削除できる行に `delete_token` が付きます。DELETEの照合用 `edit_token` にその値を渡します。 再生成の照合では、失敗時に理由コードと表示用の `failure_message` を返す場合があります。 過去発言からの場合は、対象の照合用トークンで `GET /regeneration/preview` を呼び、元の発言・添付数・置換の範囲を確認します。生成のPOSTに、応答の `revision` を `preview_revision` として指定します。

## 独自UIの起動と所有者認証

`POST /api/v1/desktop/launch-exchange` は本体PCの起動タブ専用です。プロキシを経由せず、60秒以内に使い切りの `code` を送ると所有者用の `token` を返します。外部連携やアトリエアプリでは使えません。
所有者専用の `GET /api/v1/desktop/system-extras` は `network` に起動画面 `desktop_ui_launch_mode` と参照専用の旧画面URL `legacy_gradio_url` を返します。PUTではほかの設定と一緒に最上位に `desktop_ui_launch_mode`（`desktop` または `gradio`）を指定します。

## 画像生成の指示テンプレート

所有者専用の `GET /api/v1/rooms/{room_id}/user-image-gen/options` で `template_revision` を取得します。`POST /api/v1/rooms/{room_id}/user-image-gen/templates` にその値を `revision` として渡し、`action` に `save` または `delete`、`name` に対象の名前を指定します。保存時は `instruction` が必要です。同名なら上書きします。全ルーム共通で、画像生成や外部送信は行いません。409の場合は最新の一覧を読み直してください。

## 所有者Tokenの再発行

[独自UIでの確認と再発行](02_ui_overview.md)には所有者認証を使います。`POST /api/v1/desktop/owner-token/rotate` は本文不要で旧Tokenを失効させ、新しい `token` を保存して返します。応答は保存禁止です。通常のセッション確認ではTokenを返しません。通信が切れた場合は自動再試行せず、本体PCで確認してください。API仕様は本体の `/openapi.json` で取得できます。

## Lite用クラウドの初回準備

準備ツールは所有者専用です。`GET /api/v1/desktop/lite-setup/runtime` で状態を確認し、導入・修復が必要なら同じパスの末尾に `/check` を付けてPOSTします。実行可能な場合だけ、確認した操作に対する10分間有効な使い捨ての `ticket` が返ります。同じパスの末尾に `/apply` を付け、`ticket` と `confirmed: true` をPOSTすると実行します。署名済み更新による修復では本体が再起動します。

`POST /api/v1/desktop/lite-setup/cloud` は所有者専用です。`action` の `open` は本体の状態を確認し、次の操作に限り使える `ticket` を返します。`check` と `account` はCloudflareの照会、`plan` は計画表示です。`login`、`prepare`（非公開の準備）、`publish`（公開）、`register`（保存済みキー1件の転送）、`route`（使用する接続とモデルの保存）はそれぞれ `confirmed: true` が必要です。`selection` は画面の候補番号、`subdomain` は公開名、`model` はモデルIDです。APIキーの値は入力しません。結果が不明な場合は操作を繰り返さず、状態を確認し直してください。

## 本体接続と独立モードの接続先

| 接続先 | 利用できる情報 | 認証とデータの時点 |
| :--- | :--- | :--- |
| 本体API Gateway `/api/v1/...` | 現在地・状態、履歴、ノート、手紙、アイテム、予定、管理情報など | 本体が稼働し到達できることが必要。所有者Token、または対象ルーム・アプリ権限に限定したアトリエTokenを使用 |
| Lite独立用Worker `/v1/...` | 現在セッション、引継ぎ会話、独立中の会話イベント、利用量、モデル一覧など | ペアリングした端末のaccess tokenを使用。本体Tokenやアトリエのscopeとは別の仕組み |

独立中の履歴は、お出かけ前に引き継いだ会話とWorkerに確定した新しい会話を組み合わせます。引継ぎデータの作成時刻と、独立中の最新イベントを区別してください。
独立中でも、本体が稼働して接続情報が残っていれば、Liteの記録・管理の一部から本体APIを参照できる場合があります。その取得元は本体です。PC停止中にWorkerだけでノートや本体の現在地を読み直せる機能ではありません。

## 本体APIで取得できる情報

`{room_id}` は対象ルームIDに置き換えます。「追加承認不要」も認証不要という意味ではなく、有効なアトリエTokenの対象ルームで使える範囲です。所有者Tokenは本体の接続用Tokenです。

| 目的 | GETパス | 主な情報・絞り込み | アトリエの必要権限 |
| :--- | :--- | :--- | :--- |
| 現在地・動機・感情を見る | `/api/v1/rooms/{room_id}/status` | `current_location`、`drives`、`current_expression`、`persistent_emotions`、`arousal`・件数・日付、`active_goals_count`、`profile_image_path` | 追加承認不要 |
| アラーム一覧を読む | `/api/v1/desktop/alarms` | 時刻、曜日または日付、対象ルーム、内容、緊急通知、一覧の版 | 所有者限定 |
| クローゼットを読む | `/api/v1/rooms/{room_id}/closet` | ユーザーとペルソナの服、装い、メモ、姿見参照、ユーザーの適用元。画像は `/closet/image?path=...` | 所有者限定 |
| 所持品を管理 | `/api/v1/rooms/{room_id}/closet/inventory` | GET で自分・ペルソナの一覧と版を取得。POST で同じ版を指定し編集・複製・削除・受け渡し・服に登録 | 所有者限定 |
| クローゼット素材を管理 | `/api/v1/rooms/{room_id}/closet/assets` | POST で同じ版を指定し服と外見参照画像を追加・削除、または姿見を生成 | 所有者限定 |
| 情景画像の操作候補を読む | `/api/v1/rooms/{room_id}/scenery/image-controls` | 仮想現在地、登録先、画風、季節・時間帯、画像生成の有効状態 | 所有者限定 |
| 適用中の情景描写を読む | `/api/v1/rooms/{room_id}/scenery` | `source`、`location_name`、`text`。保存済みの描写または世界設定を読み取る | 所有者限定 |
| 移動先を選ぶ | `/api/v1/rooms/{room_id}/locations` | 現在地と`locations[].id/name/area` | 追加承認不要 |
| 会話・音楽カード・通知案内を読む | `/api/v1/rooms/{room_id}/chat/history` | `messages[]`。`limit=1〜50`、既定12。本文、話者、ID、時刻、モデル、添付パス | `read_chat` |
| 会話の受領と送信保留を確認する | `/api/v1/rooms/{room_id}/chat/recovery` | `recovery_context`が必要。保留の受領を返し、所有者接続では独立お出かけ中を示す`send_block_reason`も確認できる | `read_chat` |
| 本体のアバター・表情素材を確認する | `/api/v1/rooms/{room_id}/avatar/expressions` | ルームの表示モード・構図・呼吸設定・静止画と動画の版。`/video/{slot}?version=...` で登録済みの動画を取得 | 所有者限定 |
| 背景透過のプレビュー | `POST /api/v1/rooms/{room_id}/avatar/expressions/background-preview` | 所有者限定。`slot` と保存画像の `version` または新規画像のバイト列を指定。既定の `engine=local` はPC内で処理。`engine=ai` は画像全体をGeminiへ送信して有料でマスクを生成（任意の `model` を指定可）。透過PNGを返し、保存はしません。 |
| 2.5D用の深度を確認・変更する | `/api/v1/rooms/{room_id}/avatar/expressions/depth/{slot}` | 所有者限定。GETは `version` 指定でPNGと `X-Nexus-Depth-Source`（ai / local）、未生成なら204。任意の `blur`（-1は自動、0〜20px）と `edge_extend`（既定true）は本体PCで再計算。表情設定の `breathing.depth_blur` と `breathing.depth_edge_extend` に保存できます。POST `/generate` は `version` と任意の `model` で画像全体をGeminiに送信し有料生成。DELETE `/ai?version=…` でAI深度を削除。 |
| 本体PCのモデルを取得する | `/api/v1/desktop/avatar-models` | 所有者限定。GETはONNX Runtimeと導入状況、容量、ライセンス、保存先を確認。POST `/download` は `model_id`（cutout / depth）と `confirmed: true` で外部から取得し、SHA-256検証後に保存。 |
| StopWatchの瞬き差分を確認する | `/api/v1/rooms/{room_id}/avatar/blink?target=stopwatch` | 待機画像は `slot=idle` または省略、握り返し画像は `slot=grip`。画像別に元画像、瞬きの版、視線設定、画像割り当て版と構図を返す。検出・生成・保存・差分取得にも同じ指定を使う | 所有者限定 |
| 本体の表情ごとの瞬きを編集する | `/api/v1/rooms/{room_id}/avatar/blink?slot=thinking` | GETで元画像・目元・版・半目の寄せ方・視線を確認。PUTで差分や視線を保存。`slot` 省略時は待機画像 | 所有者限定 |
| 本体の表情とStopWatchの待機画像の視線を調整する | `/api/v1/rooms/{room_id}/avatar/blink` | GETの `gaze_settings` は未調整なら `null`。PUTでは `source_sha256`、`revision`、保存済みの `eyes`、`gaze` と一緒に `gaze_settings` を送る。移動量 `amount`（1〜10）、なじませ方 `softness`（0〜100）、頻度 `frequency`（5〜100）、`eyes` 順の `irises` 2件を整数の百分率で指定。各楕円は目元枠内の中心 `x, y` と直径 `width`（10〜90）、`height`（10〜96） | 所有者限定 |
| 左右の目をPCで検出する | `POST /api/v1/rooms/{room_id}/avatar/blink/detect` | 元画像の `source_sha256` を指定し、両目の矩形または `eyes: null` を返す。外部送信なし | 所有者限定 |
| 瞬きの試作と取得 | `/api/v1/rooms/{room_id}/avatar/blink/preview`、`/image` | POSTで目元周辺を外部モデルに送り1枚試作。GETで指定版の保存済みコマを取得 | 所有者限定 |
| 生成画像・アイテム画像を見る | `/api/v1/rooms/{room_id}/assets` | `path`必須。画像バイナリを返す。履歴・状態・アイテムに含まれる画像パスを指定 | `read_items` |
| 生成済み音声を聴く | `/api/v1/rooms/{room_id}/audio` | `path`必須。音声バイナリを返す。音声の生成は別途`POST .../tts` | `use_voice` |
| 記憶を検索する | `/api/v1/rooms/{room_id}/memory/search` | `query`必須、`limit=1〜20`。`results[].type/content/metadata` | `read_memory` |
| ノート・日記等を読む | `/api/v1/rooms/{room_id}/notes/{note_type}` | `content`、`headings`、`content_hash`、更新時刻、編集可否。下記の読取指定に対応 | `read_notes` |
| 手紙を探す | `/api/v1/rooms/{room_id}/letters` | `unread_count`とid・件名・作成日時・既読状態。`limit=1〜200`、既定100 | `read_letters` |
| 手紙本文を読む | `/api/v1/rooms/{room_id}/letters/{letter_id}` | `body`、作成日時、既読日時。GET は閲覧専用 | `read_letters` |
| 所持品・配置アイテムを読む | `/api/v1/rooms/{room_id}/items` | `target=user/persona/location`、`location`。id・名前・個数・説明・画像パス | `read_items` |
| 予定を表示する | `/api/v1/rooms/{room_id}/calendar/events` | `days=1〜31`、既定7。共有範囲内の予定の件名・開始/終了・終日・場所 | `read_calendar` |
| Twitter下書きを確認する | `/api/v1/rooms/{room_id}/twitter/drafts` | `drafts[]`の本文・警告・返信先・画像パス。取得では投稿しない | `read_twitter` |
| 自律行動の設定を確認する | `/api/v1/rooms/{room_id}/autonomy` | 有効状態、行動間隔、予約間隔、quiet hours、`preset` | `read_autonomy` |
| Push登録状況を調べる | `/api/v1/rooms/{room_id}/push/status` | 登録端末数、端末別の成功/失敗時刻・失敗数。通知本文一覧ではない | `manage_push` |

履歴の添付パスを読む権限と、画像本体を取得する`read_items`は別です。画像付き会話ビューでは、両方の承認が必要になります。
手紙の既読化はオーナー専用の `POST /api/v1/rooms/{room_id}/letters/{letter_id}/read` で行います。Push状態の取得では無効な登録情報を整理することがあります。記憶検索は構成により検索用Embeddingの外部API送信・費用を伴います。

### 履歴の音楽カード・通知・ツール案内

`role: "system"`の`content`には、PC向けに整形した音楽カードや通知・タイマー設定・現在地変更・ツール失敗等の案内が入ります。音楽はMarkdown形式の曲名・理由・検索リンクで、曲の専用JSON配列や音声データではありません。
`[RAW_RESULT]`以下の内部結果は返しません。通知ツールが記録した通知本文と、ツールの実行結果を知らせる案内は別の履歴行になることがあります。
添付画像は`attachments[]`から取得します。 添付画像以外も同じattachments[]のルーム相対パスから認証付きで取得し、PDF・音声・動画は開くかダウンロード、テキスト系は内容を読み取れます。会話用の添付は POST .../uploads?chat_attachment=true で1件ずつ保存し、1回の送信につき最大10件、各20 MiB以下、合計50 MiB以下です。送信前のPOST .../chat/attachments/checkは形式・サイズ・選択モデルだけを確認し、受領記録や外部送信を発生させません。案内・添付を持つ行も履歴件数に含まれます。履歴は保存済みの表示情報で、現在稼働中のタイマー一覧や自律行動の全タイムラインを返すAPIではありません。

受領記録付きの会話では、ペルソナの返答画像も、POSTの返答・保存済み応答の照合・履歴の `attachments[]` に同じルーム相対パスで入ります。表示はルームの認証付き画像APIを使います。保存した返答の復旧で画像生成やアイテム操作は再実行されません。
`include_thoughts=true`は所有者Tokenで明示したときだけ利用でき、さらに本体の表示設定に従います。アトリエの`read_chat`承認だけでは取得できません。

### ノート・記憶の読み方

`note_type`は`research`（研究）、`creative`（創作）、`diary`（日記）、`notepad`（メモ帳）、`dream`（夢日記）、`episodic`（エピソード）です。

- `headings_only=true`: 見出し一覧だけを取得。
- `heading=<見出し>`: 選んだセクションを取得。URLエンコードして指定。
- `latest=true`: 最新の一件を取得。夢日記・エピソードにも利用可能。
- `strict_read=true`: G2用の副作用なし読取。失敗を空扱いせず、通常ノートの自動移行・初期化も行いません。省略時は従来互換です。
- 研究・創作の本文更新は`write_notes`と`PUT`が必要です。`base_hash`で更新前の内容を照合します。日記・夢・エピソードは読み取り専用です。G2候補の共有メモ帳更新は所有者専用PUT `notes/notepad`で、`content`と取得済み`base_hash`が必須です。`write_notes`承認だけでは利用できません。

## 独自UIの本体更新・再起動

所有者認証で `GET /api/v1/desktop/system` から稼働バージョン・起動ID・操作状態を取得できます。
`POST /api/v1/desktop/system/check` は更新先バージョンを照会します。`POST /api/v1/desktop/system/operations` は `action`（`update` または `restart`）、`boot_id`、UUIDの `request_id` を受け取り、更新時は確認した `target_version` も要求します。ブラウザーは操作を再送せず、状態を読み直して復帰を確認します。

スマホ版Liteの更新は所有者認証が必要です。`GET /api/v1/desktop/lite-update` は操作状態を返し、`POST /api/v1/desktop/lite-update/check` は登録済み接続の配信中の版と更新先を照会します。`POST /api/v1/desktop/lite-update/operations` は確認済みの `offer_id` と `action`（`apply`、`resume`、`reauthenticate`）、`confirmed: true` を受け付けます。`resume` は同じ接続と資産digestの操作記録を照合し、配信後の結果確認のみを行います。

## 独自UIの会話ログのバックアップ・復元

所有者認証の `GET /api/v1/rooms/{room}/chat/backups` で一覧を取得し、同じパスの `POST` で今月のログをバックアップします。`GET …/chat/backups/preview?backup_id=…` は対象月・作成日時・ログとバックアップの照合値を返します。`POST …/chat/backups/restore` はそのIDと両方の照合値、`confirmed: true` を指定します。対象月の復元と復元直前の保全を行い、会話索引を保留します。

## 所有者Tokenで確認できる本体管理情報

Liteが利用していても、以下はアトリエアプリへ無条件に公開するAPIではありません。アプリの承認へscopeを追加しても所有者限定のAPIは利用できません。

| GETパス | 取得できる情報 |
| :--- | :--- |
| `/api/v1/rooms` | 本体にあるルームのID・表示名・説明・現在地 |
| `/api/v1/rooms/{room_id}/api-key` | 登録キーの表示名・共通/個別の選択状態。キー本体は返さない |
| `/api/v1/rooms/{room_id}/response-settings` | 実効プロバイダ・モデル・キー名・回転設定・共通/個別の値・候補・`revision` |
| `/api/v1/rooms/{room_id}/user-memo` | ユーザーからペルソナへの置き手紙の`body`・`content_hash`・更新時刻 |
| `/api/v1/rooms/{room_id}/temporary-location` | 一時的現在地の適用状態・名前・情景文・写真有無と画像URL、更新確認用の `revision` |
| `/api/v1/rooms/{room_id}/temporary-location/saved` | 保存済み一時地点の一覧 |
| `/api/v1/rooms/{room_id}/temporary-location/saved-entry` | `name`で選んだ保存地点の情景・写真。取得だけでは適用しない |
| `/api/v1/rooms/{room_id}/chat/active` | 進行中の本体接続チャット要求。タイマー一覧ではない |
| `/api/v1/lite-travel/standby` | 本体が管理するお出かけ前データの準備状況 |
| `/api/v1/lite-travel/diagnostics` | 本体とLite用クラウドの互換性・運用診断 |

一時的現在地の写真は専用の`.../temporary-location/image`、保存写真は`.../temporary-location/saved-image?name=...`から取得します。どちらも所有者Token限定です。

## 独立Workerで取得できる情報

以下のパスは本体URLではなく、設定したLite用クラウドURLへ送ります。Liteの通常利用では`/v1/health`以外に端末のaccess tokenを使用し、期限切れ時の更新はrefresh tokenで行います。provider profilesとそのmodelsはWorkerの管理用owner tokenも受理します。本体TokenやアトリエTokenを流用しません。

| GETパス | 主な情報・引数 |
| :--- | :--- |
| `/v1/health` | Workerの状態、build・API/PWA/schema互換情報、capabilities（認証不要） |
| `/v1/travel-sessions/current` | 現在の`session`、複数ペルソナの`personas[]`、経路・状態、`inherited_recent_messages`、`snapshot_created_at` |
| `/v1/standby-snapshots` | `snapshots[]`の世代・作成/期限日時・準備状態・persona manifest。全記憶の本文ではない |
| `/v1/travel-sessions/{session_id}/personas/{persona_id}/events` | `after_sequence`以降の`events[]`、`next_cursor`、`missing_sequences` |
| `/v1/travel-sessions/{session_id}/usage-summary` | 既知費用、価格不明件数、予約額、予算・警告・停止状態。`persona_id`でペルソナ別に絞れる |
| `/v1/provider-profiles` | AI接続の表示名・provider・有効状態。Secret値は返さない |
| `/v1/provider-profiles/{profile_id}/models` | モデル候補・利用可否・料金表の版。`refresh=1`で再取得 |
| `/v1/message-requests/{client_message_id}` | 送信要求の状態・確定済みevent ID等。未確定送信の再照会にも使用 |

予算の明示増額は登録端末のaccess tokenで `PUT /v1/travel-sessions/{session_id}/budget` を使用します。
`scope`（`session`／`persona`）、ペルソナ範囲なら`persona_id`、確認時点の`expected`と新しい`limits`
（各`daily_limit_usd`／`session_limit_usd`）、`confirmed: true`が必要です。今回の有限上限の増額だけを許可し、
既存の無制限項目は`null`を維持します。古い上限・送信中・帰宅後は拒否し、次回初期値や保留額を変えず、自動送信しません。

単一ペルソナの旧セッションでは`/v1/travel-sessions/{session_id}/events`を使います。イベントは100件単位で取得し、必要なら返された`next_cursor`を次の`after_sequence`へ渡します。
Workerのイベント本文に音楽カードがあればLiteで表示できますが、本体のツール実行やPC側のツール結果をWorkerへ追加する機能ではありません。
Workerには本体ノート・手紙・現在地・稼働タイマー・思考を直接取得する同等のGET APIはありません。完全なペルソナsnapshotの本文をGETで読むAPIもありません。外部AI向けの書き出しは明示同意付きの別操作です。

## 本体APIの返却例

以下はすべて架空のデータです。画像パスやIDは、実際には取得結果にある値を使います。

### 現在地と状態

取得先: `GET /api/v1/rooms/{room_id}/status`
```json
{
  "room_id": "example-room",
  "display_name": "サンプル",
  "current_location": "庭",
  "drives": {"boredom": 0.2, "curiosity": 0.6},
  "current_expression": "joy",
  "arousal": 0.4,
  "arousal_sample_count": 3,
  "arousal_date": "2026-10-21",
  "persistent_emotions_available": true,
  "persistent_emotions": [
    {"category": "joy", "name": "喜び", "enabled": true, "status": "active", "presentation_status": "active", "intensity": 0.8, "started_at": "2026-10-21T03:00:00Z", "current_intensity": 0.4}
  ],
  "active_goals_count": 1,
  "profile_image_path": "profile.png",
  "updated_at": "2026-10-21T09:00:00Z"
}
```

ルーム状態の任意項目 `body_response` は、鼓動連動が有効で取得できた場合に `bpm_delta` と `beat_multiplier` のみを返します。省略時は従来の計算を使えます。オーナー専用の `desktop-record-emotions` では感情ごとの係数を追加・更新でき、PATCH でルームの鼓動連動 `heartbeat_enabled`、会話提示 `context_enabled`、触れ合い連動 `touch_enabled` を revision 照合付きで保存します。いずれも初期オフで、省略した設定は変わりません。GET と PATCH の `touch_notice` は利用条件を満たさないときの案内です。POST `desktop-record-emotions/preview` は保存せず試算します。

持続感情の一覧は、独自項目を含む本人の申告記録です。`intensity`は申告値、`started_at`は申告日時、
`current_intensity`は取得時点の減衰参考値です。未申告は`status="unreported"`で数値・日時がnullとなり、0と異なります。
`status`は保存上の状態、`presentation_status`は表示用で、`active`・`unreported`・`settled`・`expired`・
`below_threshold`・`disabled`・`invalid`・`unsupported`を返します。`expired`は本人による終了ではありません。
`persistent_emotions_available=false`は読取不能で、未申告や空一覧と同一視しません。理由・revision・設定編集機能は公開しません。

`arousal`は記憶整理・想起のために使う内部スコアの本日平均です。対話に加え、内省で問いを解決した際の記録も含みます。
有効記録数`arousal_sample_count=0`では実測値がなく、`arousal=0.5`は互換用の値です。
件数nullは取得不明、`arousal_date`は集計対象日です。UI110ではLiteの画面表示を外し、APIの値・件数・日付と内部処理は維持します。
既存の記録がないルームへ状態GETを行っても、感情値・申告時刻・設定・ログ・索引を新規作成／変更しません。

### 音楽カードを含む履歴

取得先: `GET /api/v1/rooms/{room_id}/chat/history`
```json
{
  "room_id": "example-room",
  "messages": [
    {
      "role": "system",
      "speaker": "tool_result:recommend_music:example-call",
      "message_id": "example-message",
      "content": "🛠️ ## 音楽推薦カード\n\n1. **Example Song** - Example Artist\n   - 聴く/探す: [YouTube](https://www.youtube.com/results?search_query=Example+Song)",
      "thoughts": "",
      "attachments": []
    },
    {
      "role": "agent",
      "content": "この曲が合いそうです。",
      "timestamp": "2026-10-20T12:00:00Z",
      "model": "example-model",
      "attachments": ["generated_images/example.png"]
    }
  ]
}
```

### 所持アイテム

取得先: `GET /api/v1/rooms/{room_id}/items`
```json
{
  "room_id": "example-room",
  "target": "user",
  "items": [{"id": "example-item", "name": "お茶", "amount": 2, "image_path": "items/example.png"}]
}
```

### ノートの選択セクション

取得先: `GET /api/v1/rooms/{room_id}/notes/{note_type}`

独自UIの厳密読取（`strict_read=true`）で日記に `latest=true` を指定すると、日付見出しと時刻で判定した最新の1件を返します。日付区切りを判定できない旧形式は全文表示から確認できます。
```json
{
  "room_id": "example-room",
  "note_type": "research",
  "title": "研究ノート",
  "content": "葉の形を比べました。",
  "headings": ["2026-10-20 12:00 - 葉の形を比べました。"],
  "content_hash": "0000000000000000000000000000000000000000000000000000000000000000",
  "editable": true
}
```

### 自律行動の設定

取得先: `GET /api/v1/rooms/{room_id}/autonomy`
```json
{
  "room_id": "example-room",
  "enabled": true,
  "inactivity_minutes": 120,
  "schedule_cooldown_minutes": 60,
  "quiet_hours_start": "00:00",
  "quiet_hours_end": "07:00",
  "preset": "normal"
}
```

### 既読にせず読む手紙

`GET /api/v1/rooms/{room_id}/letters/{letter_id}`で確認だけ行う例です。

取得先: `GET /api/v1/rooms/{room_id}/letters/{letter_id}`
```json
{
  "room_id": "example-room",
  "id": "example-letter",
  "title": "夕方の散歩",
  "body": "今日は庭を歩きました。",
  "created_at": "2026-10-20T12:00:00Z",
  "read_at": null
}
```

## アトリエアプリから取得する例

アプリは`nexus.json`で必要な`requested_scopes`を宣言し、ユーザーの承認を受けます。所有者Tokenをアプリのソースへ埋め込まず、同じアプリの`./_nexus/config`から対象ルームの短期Tokenを取得します。

```javascript
const cfg = await (await fetch("./_nexus/config", { cache: "no-store" })).json();
const room = encodeURIComponent(cfg.roomId);
const response = await fetch(`${cfg.apiBase}/api/v1/rooms/${room}/chat/history?limit=12`, {
  headers: { Authorization: `Bearer ${cfg.token}` }
});
if (!response.ok) throw new Error(`履歴取得失敗: ${response.status}`);
const { messages } = await response.json();
// contentは文字列として表示。独自HTMLとして直接流し込まない。
```

この例には`read_chat`の承認が必要です。401/403では設定を一度再取得して再試行し、それでも取得できなければ権限・接続状態を表示してください。画像も表示する場合は`read_items`を宣言し、`assets?path=...`で取得します。

共有メモ帳のCAS・旧形式・保存結果不明時の扱いは[専用仕様](../specs/RECORDS_AND_SHARED_NOTEPAD.md)を参照してください。稼働反映は別工程です。


## G2候補: 保存済み目標・問い・アクション・WM

所有者専用 `GET /api/v1/rooms/{room_id}/records/{record_type}?limit=200`。
record_typeはgoals／questions／actions／working、limitは1〜200です。read_memory／read_notes承認のアトリエアプリからは利用できません。
contentは表示項目だけのテキストで、hash／sizeも可視本文の値です。count／has_more／noticesで表示範囲を確認できます。
GETで初期化・移行・生成・状態更新をしません。未作成・既知空と破損／取得失敗503を区別します。
アクションは保存状態okでも実際の結果を未確認とし、引数・返却本文・内部情報を公開しません。
更新APIは追加していません。[項目・正本・制限](../specs/STORED_MEMORY_RECORD_VIEWS.md)。本体未反映。


## G2候補: 外観設定と既存画像

所有者専用の`GET/PUT /api/v1/rooms/{room_id}/appearance`を使います。
GETは共通・room差分・実効値・各revision、PUTは`{scope,base_revision,changes,inherit_all}`です。
changesは調整した項目だけ、古いnamespace基準は409。取得失敗と初期値を混ぜて保存しません。
選択中のメニュー背景色は `light_nav_active`／`dark_nav_active`（6桁HEX）です。「保存する」などの背景色は `light_accent_bg`／`dark_accent_bg`（6桁HEX）です。パネル背景の透明度は `panel_transparency`（整数0〜100、既定値0）です。

アバター画像の背後は `avatar_background_use_panel`（真偽値、既定 `true`）、`light_avatar_background`／`dark_avatar_background`（6桁HEX）、`avatar_background_transparency`（整数0〜100、既定0）です。現在地画像をアバター背景に選ぶと、ブラウザが縦横比を保ったまま枠全体を覆うように表示します。
全体背景に `background_fit`（`contain`／`cover`）、`background_x`／`background_y`（整数0〜100）、`background_blur`（整数0〜20 px）を保存できます。
GET `appearance/images`は画像なし／未対応／失敗とサイズ等を返します。表示可能な画像には元画像のSHA-256（`sha256`）が付きます。GET `appearance/images/{kind}`はavatar／sceneryの元画像です。
認証headerを使い、Tokenや任意pathをURLへ渡しません。既存の選択済みルーム内静止画だけを配信します。
[項目・継承・保存失敗・画像境界](../specs/DESKTOP_UI_APPEARANCE.md)。本体未反映。

### G2候補: ルーム別アップロード背景

採用済みの外観UIで静止画を背景に使う場合は、チャット添付とは別のowner_only APIを使います。
`uploads`へ保存した添付を背景へ流用したり、任意pathを指定したりする経路はありません。

| 操作 | API | 契約 |
|---|---|---|
| 保存済み背景の状態 | `GET /api/v1/rooms/{room_id}/appearance/background` | `revision`、`source`、画像の`missing/error/ready`、寸法・透過情報。GETは初期化・生成・状態更新をしない |
| 静止画保存 | `POST /api/v1/rooms/{room_id}/appearance/background` | raw PNG/JPEG/WebP、`If-Match`必須。20MiB・4000万画素まで。必要時`X-Appearance-Revision`と`show`を指定 |
| 背景ソース選択 | `PUT .../appearance/background` | `{base_revision,source,show?,appearance_revision?}`。`source`は`location`または`upload` |
| 背景設定の解除 | `DELETE .../appearance/background` | `{base_revision,confirmed:true}`。参照だけを外し、元画像・他ルーム素材は削除しない |
| 保存済みbytes | `GET .../appearance/background/image?revision=...` | 所有者認証とrevision一致が必要。元bytesをそのまま返す |

保存は専用領域への検証済みbytes確定後にroom configをCAS更新します。競合・保存結果不明では
端末の背景表示と未保存の選択を保持し、再読込や再接続で再送しません。保存完了後に応答だけ
失われた場合は新参照になり得るためGETで照合します。未保存Fileは認証文脈・タブ・
ルーム別のIndexedDB draftへ一時保持します。アトリエTokenや通常の`send_chat`／`uploads`には
公開せず、本体未反映のG2候補です。[保存と表示の詳細](../specs/DESKTOP_UI_APPEARANCE.md)。

### 開発候補：旧再生成と正式記録の互換性

旧`POST /api/v1/rooms/{room_id}/chat/regenerate`は、正式な送信受領・改訂記録があるroomでは
記録を失う巻き戻しを行わず409と理由を返します。所有者専用の
`chat/messages/{entry_id}/regeneration` は、最新通常テキスト1応答の差し替えと、停止を確認して継続承認した最新の未応答USERへの返答追記を扱います。過去発言からの再生成では確認済みの範囲を差し替えます。元発言の使用時データがあれば補足として参照します。
`chat/recovery` の `reply_recovery_candidates` と `recovered_reply_sources` は、この経路の画面表示に使う送信IDの情報です。所有者認証時の `reply_card` には、停止・未応答として確認できた発言のIDと、会話にひもづく `food_uses` を返します。各行はアイテムの `name`、`count`、`state`（`reserved` または `confirmed`）を持ちます。`reserved` は返答が正式保存されるまで消費を確定しない取り置き中、`confirmed` は消費済みです。既存の確定済み飲食結果も含みます。旧形式で `state` が省略された行は、既存互換のため `confirmed` として表示します。`food_unavailable` または未対応の状態は、使用結果を確認できないものとして成功扱いしません。味や食感はカードの応答へ含めません。
返答の正式保存と元の自分の発言の削除が競合する場合、取り置きの確定または取消のどちらか一方だけを成立させます。確定前の削除では元の所持品・配置先へ取り置きを戻し、確定後の削除では使用済みの個数を戻しません。通信断後は所有者の `chat/recovery` と `chat/messages/{entry_id}/mutation` で、正式な返答または削除の証拠がある取り置きだけを確定・解除できます。発言変更自体や生成は再実行しません。アトリエアプリによる会話復旧状態の取得は読み取り専用です。旧routeのscope・payloadは変更せず、新scopeも追加しません。通常送信・末尾追記と従来roomは維持します。
RAW保存や旧backup復元は正式情報対応の経路が整うまで保留です。本体へは未反映です。

### 開発候補：独自UIの接続確認

通常APIの`/desktop/`で独自UIの画面を配信します。`GET /api/v1/desktop/session`は所有者Token限定で、
表示契約の`context`と操作別の`message_actions`（`edit: false`、`delete: true`、`regenerate: true`）を返します。旧クライアント向けの`message_writes`は`false`です。APIの所有者認証を有効にしてください。
Tokenや個人設定は返さず、アトリエTokenでは利用できません。
APIカタログの公開区分は`owner_only`、新しいscopeはありません。認証情報はAuthorization headerへ渡します。
[配信・認証仕様](../specs/DESKTOP_UI_SERVING.md)。LiteのURL・配信・認証は変更しません。


## 独自UIのワールド・ビルダー

所有者限定の `GET /api/v1/rooms/{room_id}/world-settings` は、旧本体と共用する世界設定の `raw` 全文、`areas`（エリア名→場所名→本文）、保存用の `version` を返します。ファイルの修復・移行や現在地変更は行いません。現行の保存先は、旧本体の解決関数と同じルーム内 `spaces/world_settings.txt` です。

同じパスへのPUTは `version` と `operation` が必須です。`add_area` は `area`、`upsert_place` は `area`・`place`・`content`、`delete_place` は `area`・`place`、`raw` は `raw` を指定します。構造化編集では対象外のテキストを保持します。見出しの重複などにより対象が曖昧な場合は422で拒否します。古い版は409で拒否し、入力を自動で再送しません。外出中や保存結果が不明な場合も保存を保留します。アトリエアプリ用トークンでは利用できません。

## 独自UIの記憶・知識設定

所有者限定の `GET /api/v1/rooms/{room_id}/memory-context` で、ルームの送信コンテキスト設定値、選択肢、保存版を取得します。同じパスの `PUT` に `revision` と変更した項目だけを `changes` として渡します。旧画面も使うルーム設定へ保存し、版が変わった場合は409を返します。設定の読み書きだけでは検索や要約は始まりません。

## 独自UIのグループ会話

所有者限定の `POST /api/v1/rooms/{room_id}/chat/group` は、通常の正式送信項目に `group: {participants, director, rounds, hide_thoughts}` を追加します。送信IDと参加者・進行設定を結び付け、同じIDの再送では保存済み結果を照合します。参加ルームの履歴にテキストを保存し、生成途中からの自動再実行は行いません。

## 独自UIのモデル・プロバイダー

所有者認証の `GET /api/v1/desktop/provider-connections` は接続先の名前、URL、キー登録状態と、カスタム接続先の固定IDを返します。同じパスの `PUT` は `provider`（`openai`、`openrouter`、`custom`、`anthropic`）と `value` を受け取ります。カスタムは `name`・`url` と、編集時の `id` を指定します。カスタムの `value` は `null` で保持、空文字で解除です。保存時の接続試験はありません。

所有者認証の `GET /api/v1/desktop/gemini-keys` は `keys` に登録名 `name`、登録状態 `registered`、有料指定 `paid` を返します。同じパスの `PUT` は `{name, value, replace}` で追加・差し替え、`PATCH` は `{name, paid}` で一件の有料指定を保存します。削除は `GET /api/v1/desktop/gemini-keys/deletion?name=...` で影響と `confirmation` を確認し、`DELETE /api/v1/desktop/gemini-keys` に `{name, confirmation}` を渡します。確認後に対象や影響が変わった場合は409です。キーの値は本体の設定ファイルで管理し、応答に含めません。

所有者専用の `GET/PUT /api/v1/rooms/{room_id}/model-settings` を使います。
GETは共通設定、ルーム設定、適用中の会話設定、内部処理の選択値・実効値、選択肢と `revision` を返します。接続先は既存の登録名・参照で扱います。
PUTは `{scope,revision,changes}` の差分保存です。対象は会話の共通設定、ルーム個別、内部処理のいずれかで、ルームの `provider: "inherit"` は共通を使う設定です。古い改訂は409になります。
Embedding変更は `embedding_changed` で示します。索引再構築は旧本体の明示操作で実行します。

所有者専用の `POST /api/v1/rooms/{room_id}/model-settings/conversation-models` は `{scope,revision,provider,connection}` で、登録済みの接続先からモデル一覧を取得します。`scope` は会話の `common`・`room`、内部処理・委任・自動レビューの `internal`、埋め込み用の `embedding` です。Google検索は `common` のGemini候補を使います。`internal` ではGemini、OpenAI互換、OpenAI公式、Anthropicが使えます。`embedding` は `google` または `openai` で `connection` はnullです。古い接続設定は409、取得できない場合は503です。成功時は `{models}` を返します。結果を接続ごとの候補としてAPIプロセス内に保持し、GETの `options.refreshed_conversation_models` でも取得できます。設定ファイルと選択中のモデルはPUTで保存したときに変更されます。

## 独自UIのアバターに触れた出来事

所有者認証付きの通常送信 `POST /api/v1/rooms/{room_id}/chat` に、`source: "desktop_ui"` と `recovery_context` を指定した場合だけ、任意の `avatar_touches` を添えられます。最大8件で、各項目は `part`（`cheek` / `hand`）、`gesture`（`poke` / `hold` / `stroke`）、`count`（1〜99）、`duration_ms`（0〜120000）です。任意の `seconds_ago`（0〜1800）は元の発言送信を基準とした、最後の接触からの経過秒です。同じ送信IDで再試行するときは送信時の値を保ちます。本文と添付、および補足を同じ送信IDで照合し、同じIDで内容を変更すると409を返します。

出来事は今回のモデル入力の補足です。USER発言の保存本文は元のメッセージを使います。未開始の明示再開では保存済みの同じ補足を使います。未開始のまま継続を承認した場合に限り、受領状態の `avatar_touches_retryable: true` で端末が出来事を次の送信に回せることを示します。

所有者専用の `POST /api/v1/rooms/{room_id}/avatar-touch-events` は、1まとまりのタッチを保存します。`event_id`（UUIDv4）、`part`、`gesture`、`count`、`duration_ms`、`started_at`、`ended_at`（タイムゾーン付きISO 8601）を指定します。同一ルームの同じID・内容には既存の受領を返し、同じIDで時刻や内容が異なる場合は409になります。タッチ保存そのものではモデルを呼び出しません。

所有者専用の `GET /api/v1/rooms/{room_id}/avatar/touch-settings/{image_sha256}` は、ルームと画像のSHA-256でタッチ設定を読み、未保存なら `settings: null` を返します。同じURLの `PUT` は取得済みの `base_revision` と `settings` を受け取り、世代が違う場合は409になります。設定には `regions`、`wording`、`particles`、`two_finger` を含めます。範囲の中央と幅・高さは画像に対する百分率で、各範囲に有効状態、表示名、専用反応（`hand` / `cheek` / `none`）、任意の表現と助詞を持てます。専用反応の指定がない従来の「手」と「頬」はそれぞれ従来どおり反応します。タッチ設定の読取・保存でモデルは呼び出しません。

所有者専用の `GET /api/v1/rooms/{room_id}/avatar/contact-options` はユーザー側の部位一覧を返します。同じURLの `PUT` は `base_revision` と `options`（`id`・`name`）を受け取ります。初期項目も削除でき、一覧には最低1件が必要です。追加部位にはUUIDv4を使います。一覧はルーム単位で共用します。2本指割り当ては従来どおり画像ごとの設定です。

通常送信の `avatar_touches` とタッチ保存の両方で、任意の `contact`（`fingertip` / `lips` / `palm` または追加部位のUUIDv4）と、撫でに限り任意の `speed`（`slow` / `normal` / `fast`）を受け付けます。`contact_name` はタッチ時点の表示名で、追加部位では必須です。旧記録は省略した状態を保ち、再送は元の内容と照合します。

追加した部位は `part: "custom"` とし、`region_id`（UUIDv4）と `region_name`（1〜24文字、改行・制御文字なし）を送ります。この2項目は組で指定します。標準の頬と手は従来の形式です。部位名はイベントごとに保存し、同じ範囲を改名・削除しても受領済みイベントは当時の表示名を保ちます。

`hold` は長押しです。`wording`（任意、1〜32文字）には、触れた時点で設定されていた会話向けの動作表現を保持します。`particle`（任意、`を` / `に` / `へ` / 空文字）は、触れた時点で選ばれた助詞です。未応答カードから再生成した場合も、元の送信のタッチ情報を使います。

独自UIの通常会話で過去のタッチを尋ねたとき、受領時刻を基準に、サーバーの現地時間で当日かつ30分より前の同じルームの記録を最大16件、通常のモデル入力へ補足します。会話ログの表示本文は質問そのままです。

所有者専用の `PUT /api/v1/rooms/{room_id}/model-settings` で `scope` を `internal` とし、現在の `revision` と `changes.decision.model` を渡します。`gemini-decision-2` と `gemini-decision-1` は握手・頬撫で・対象チャットの記憶検索に共通です。空文字列で解除できます。保存時には判定を実行しません。

触れ合い連動と反映先が有効な場合、握手・頬撫での既存の判断に対象の感情名（カスタムを含む）と強さの目安を加えて Google に送ることがあります。追加の呼び出しはありません。推定の内容は公開状態の感情一覧や操作結果には含めません。

所有者専用の `POST /api/v1/rooms/{room_id}/avatar/hand-offers` は `{operation_id, region_id: "hand"}` を受け取ります。操作IDはUUIDv4です。判断モデルに Gemini Decision 2 または Gemini Decision 1 を設定している場合に限り、明示操作ごとに一度だけ Google AI Studio の Decisions API を呼びます。選択肢は握り返す・見送るの二つです。未設定時は差し出した記録だけを保存します。

`GET /api/v1/rooms/{room_id}/avatar/hand-offers/{operation_id}` は同じイベントを照合します。結果は `pending`（判断中）、`returned`（握り返した）、`declined`（見送った）、`undetermined`（未確定）、`off`（未設定）です。応答の `events` には差し出しと、確認された場合だけ握り返しを含みます。識別子は `room_id` と `event_id` の組です。応答に使った本文・ペルソナ設定・APIキーは返しません。

所有者専用の `POST /api/v1/rooms/{room_id}/avatar/cheek-strokes` は、頬撫での反応を割り当てた部位の一まとまり（`reaction: "cheek"`、`gesture: "stroke"`。従来の `part: "cheek"` も可）で受け取ります。同じ `event_id` と内容は同じ記録を参照し、判断モデルを再実行しません。`GET /api/v1/rooms/{room_id}/avatar/cheek-strokes/{event_id}` で結果を照合できます。結果は `pending`（判断中）、`reacted`（穏やかに反応）、`declined`（見送り）、`undetermined`（未確定）、`off`（判断なし）です。設定時は Gemini Decisions API に、部位・触れ方・速さ・長さ・回数、短く抜き出したペルソナ設定・直近の感情と会話最大2往復を渡します。応答や判断のための記憶検索・ツール実行は行いません。

独自UIの所有者送信では、受付時刻の直近30分の手の記録を同じルームの送信受領へひもづけます。正式返答の保存で自動添付を済ませ、同じ発言からの再生成はひもづいた使用時点の内容を参照します。新しいAPIの入力やレスポンス項目はありません。

独自UIの所有者向け `GET /api/v1/rooms/{room_id}/desktop-travel` は出発状態と完了済みの取込件数を返します。同じパスへのPOSTは `action: prepare|depart|return` に対応します。prepareは5分有効の `preview_id` を返し、departにその値を指定します。returnは選択ルームの単一ルームセッションに対して署名付き帰宅を行います。

### 独自UIのルーム作成と会話ログ取り込み

所有者認証で `POST /api/v1/desktop/rooms` にルーム名・表示名・説明・初期プロンプトを指定できます。`GET /api/v1/desktop/rooms/{room_id}` はプロフィールだけを返し、`PUT` は取得時の `revision` を照合します。フォルダIDは名前を変更したあとも変わりません。

`POST /api/v1/desktop/rooms/import/preview` はファイルとスレッド候補を確認します。`POST /api/v1/desktop/rooms/import` は選択したスレッドまたは指定の話者ヘッダーで新規ルームへ取り込みます。両方ともmultipartでファイルを受け取り、同名の取り込み先は409を返します。独自UIのAPIは送信全体256 MiBまでで、公式形式はファイル1件、汎用形式は最大16件です。ZIPから読み出す会話JSONも256 MiBまでです。`format` は `chatgpt`、`claude`、`generic` のいずれかで、ファイルは `files` として渡します。取り込み時は `room_name` と `user_display_name` を指定し、公式形式では `thread_ids` にプレビューのIDのJSON配列、汎用形式では `user_header` と `agent_header` に行頭の話者ヘッダーを渡します。

独自UIのアラームは `POST /api/v1/desktop/alarms` で登録し、`PUT /api/v1/desktop/alarms/{alarm_id}` と同じパスの DELETE で変更・削除します。変更は本文、削除はクエリに一覧の `revision` を含めます。クローゼットの `PUT .../closet/outfit` と `PUT .../closet/user-scope` も読取時の版を指定します。いずれも所有者限定です。

独自UIのアバター差し替えでは、所有者限定の `PUT .../avatar/expressions` へ `touch_transfer`（前の画像のSHA-256、タッチ設定の版、調整済みの範囲）を渡せます。差し替え先に設定があればその画像の設定を優先し、前の画像の設定も残します。


独自UIの情景画像は所有者専用の `POST .../scenery/image-controls/prompt` と `POST .../scenery/image-controls/generate` に `location`・`style` を明示して処理します。押下時に既存のAI接続でプロンプト出力、または画像生成を行います。 `POST .../scenery/image-controls/custom` は `location`・`season`・`time_of_day`・`file` を multipart で受け、PNG・JPEG・WebPの静止画を既存の情景画像として登録します。表示は既存の `.../appearance/images/scenery` を使用します。

所有者による `PUT /api/v1/rooms/{room_id}/autonomy/settings` は、従来の間隔設定に加え `quiet_hours_start` と `quiet_hours_end` を `HH:MM` で受け取ります。ルームの `autonomous_settings` に指定された項目を保存します。


ウォッチリストの一覧には所属グループIDとグループ一覧を含めます。同じ所有者向けAPIの `POST /watchlist-groups` で作成し、`PUT /watchlist-groups/{group_id}/schedule` で巡回設定と所属URLを更新して件数を返します。`DELETE /watchlist-groups/{group_id}` は確認した所属件数を `expected_count` に指定します。所属の変更は `PUT /watchlist/{entry_id}/group` を使います。

独自UIの所有者向け自律行動管理は `/api/v1/rooms/{room_id}/desktop-autonomy` 配下です。`/guidelines` はGET・PUT、`/watchlist` はGET・POST、`/watchlist/{entry_id}` はPUT・DELETE、`/watchlist-check` はPOSTです。書き置きには既存の `/api/v1/rooms/{room_id}/user-memo` のGET・PUTを使います。


所有者向けペルソナ設定は `GET /api/v1/desktop/rooms/{room_id}/persona/{kind}` で本文と照合版を取得します。`kind` は `system_prompt` または `core_memory` です。同じ経路へのPUTでは `loaded_room_id`、`revision`、`body` を送ります。読込元と保存先または照合版が一致しない場合は409を返します。


独自UIの知識ファイルは所有者向けの `/api/v1/rooms/{room_id}/desktop-knowledge` で一覧と索引状態を取得します。`/files` へのPOSTで複数登録（multipartの `files`）、DELETEでクエリ `name` のファイルを削除します。`/index` へのPOSTは索引更新を受け付けます。更新後の状態は一覧APIで確認できます。


独自UIの手順記憶は所有者向けの `GET /api/v1/rooms/{room_id}/desktop-skills` で一覧と新規テンプレートを取得します。`/{scope}/{procedure_id}` で本文（GET）、作成（POST）、更新（PUT）、削除（DELETE）を扱います。更新と削除は `revision` と `loaded_room_id` で照合します。範囲は `private` または `shared` です。

独自UIのリサーチ・テーマは所有者向けの `/api/v1/rooms/{room_id}/desktop-research-topics` で一覧（GET）と登録（POST）を扱います。`/{sub_id}` で編集（PUT）と削除（DELETE）、`/{sub_id}/enabled`（PUT）で停止・再開します。`/{sub_id}/preview`（GET）は保存済みの研究スレッドを表示し、`/{sub_id}/run`（POST）は既存の手動委任を開始します。

所有者向けの `GET /api/v1/rooms/{room_id}/desktop-delegation` はルームの委任一覧を返します。`GET /{task_id}` で進捗・実行ログ・結果を確認でき、`POST /{task_id}/research-notes` で完了した調査の成果を同じルームへ取り込みます。

所有者向け `GET /api/v1/rooms/{room_id}/desktop-delegation-settings` は委任の保存値・適用中の基本設定・作業範囲を返します。`PUT /common` と `PUT /room` でそれぞれ共通・ルーム設定を保存します。保存時に取得した `revision` を照合します。

所有者向け `/api/v1/rooms/{room_id}/desktop-atelier` の `GET /works` は現行または屋根裏部屋の一覧を返します。`GET /works/{work_id}` は完全一致IDの開示済み作品のみ返します。`GET /apps` は選択ルームのアプリと配信状態、`GET /apps/{app_name}/qr` はスマホ用の接続先のQR画像を返します。

同じ所有者向けアトリエAPIの `GET /files?folder=…` は選択ルームの作業フォルダー内の項目を返し、`GET /files/download?path=…` は相対パスを再照合して1件を添付として返します。

所有者向けアトリエAPIの `GET /apps` は配信の保存値・稼働状態・HTTPS設定状態も返します。`PUT /serve` は `revision` を照合して保存し、配信の起動または停止結果を返します。`POST /serve/tailscale` は、稼働中の配信に対応するTailscale HTTPSを設定します。

所有者向けアトリエAPIの `GET /permissions` は許可待ち・有効な許可を返します。`POST /permissions` は `app_id` と `scope` を指定し、`grant`・`deny`・`revoke` を行います。書き込みの許可には `write_confirmed`、外部発信の許可には `outward_confirmed` が必要です。

所有者向けの `GET /api/v1/rooms/{room_id}/desktop-autonomy/project-read` で探索先・場面別の許可を取得します。`PUT` で取得時の `revision` と会話・自律行動の許可を保存します。
