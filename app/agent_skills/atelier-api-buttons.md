---
id: atelier-api-buttons
title: Atelier API buttons and Nexus Ark payloads
summary: アトリエAPI契約と旧再生成ガード、独自UIの所有者限定接続確認（GET /api/v1/desktop/session・表示契約と発言操作の可否）を確認する。
applies_to:
  workspace_kinds: [persona, persona_project_read]
  keywords: [app, pwa, アプリ, webアプリ, api, nexus, capabilities, send_chat, write_event, read_items, write_items, payload, scope, token, 送信, ボタン, 権限, 記録, チャット, アイテム, エラー]
  require_keywords: true
priority: 99
max_chars: 1700
---

独自UIの研究スレッド・問い・WM・持続感情の申告履歴（desktop-record-emotions の persistent_history）・持続感情設定（身体反応の試算・鼓動連動・会話提示・握手や頬撫での判断に感情名と強さの目安を送る任意設定を含む）・月次RAWログ・チェス、および手紙の既読化と削除はオーナー専用です。アトリエの既存 `read_letters` 承認で手紙本文を取得しても、既読状態は変化しません。

./_nexus/config no-store→apiBase/roomId/token/scopes;/api/v1/rooms/{roomId}/;nexus.json requested_scopes;safe/approval/owner_only。visible feedback/status area
スマホ接続案内の GET `/api/v1/desktop/mobile-connection` は独自UI所有者専用（owner_only）。起動中の公開状態（mode）、ポート（port）、接続先候補（candidates 内の kind、ip、url、qr）を返す。アトリエアプリから呼び出したり、所有者Tokenを要求したりしない。

所有者Token再発行は独自UI所有者専用。アトリエアプリからの呼び出しや所有者Tokenの入力要求は禁止。
owner_only POST /api/v1/desktop/launch-exchange は本体PCの起動専用（codeを1回だけtokenへ交換）。アトリエから使用不可。owner_only desktop/system-extras はGETのnetworkにdesktop_ui_launch_modeと読取専用legacy_gradio_url、PUT直下にdesktop_ui_launch_mode（desktop/gradio）。
owner_only world-settings GET:{raw,areas,version}、PUT:{version,operation:add_area|upsert_place|delete_place|raw,area?,place?,content?,raw?}。旧本体と同一世界設定。古い版409、曖昧な構造化編集422、現在地変更なし。アトリエアプリは利用不可。
send_chat,read_chat,read_items,write_items,read_letters,write_notes,use_voice,manage_push。RAW非公開、dream/episodic読取のみ。owner Token不可。
GET chat/recovery-context(send_chat)固定。chat:recovery_context,client_message_id,attachments:[chat_attachment=trueで保存したattachment_id]は画像・音声・動画・PDF・テキスト・Markdown・コードを最大10件/各20MiB/合計50MiB・配列順に保持。静止画専用のuploads?static_image=trueは従来経路。本文・画像digest固定。GET chat/requests/{id}(recovery_context),chat/recovery(read_chat)。所有者の再確認では独立お出かけ中にsend_block_reason=lite_travel。異payload409。不明/旧ID/異世代再送不可。owner_only resume本文投影/restart未開始/continue不明保持:要同意。 保存済み返答の `attachments[]` はルーム相対パス。履歴と受領照合で一致し、resumeは画像・ツールを再実行しない。
chat {"message":"..."}; events {"event_type":"..."}(type/content不可)。items/actions:client_action_id固定,gift一回,place/pickup:inventory,consume:consume_locationのみ。presence locks writes。client_request_id冪等、有料再送禁止。
owner_only POST avatar/apply-olivie（本文なし） 対象ルームへ同梱の表情・瞬き・深度・タッチ設定・外観を上書き。所有者が独自UIで対象を確認して実行。アトリエアプリからは使用不可。
owner_only POST avatar-touch-events{event_id,part,gesture,count,duration_ms,started_at,ended_at,contact?,speed?,region_id?,region_name?,wording?}:ユーザーのタッチをルームに保存。同一内容は受領済み、異内容409。通常会話で当日の過去タッチを参照。
owner_only POST heartbeat/finale{round_id:UUIDv4,a,b,lie,choice,replays,practice,use_core_memory?:bool,memory?:string} は展示の一局とペルソナ設定・表情候補を応答モデルに送り、答え合わせの前に表示する感想・表情と、答え合わせの後で手を差し出すための誘い文を求める。感想は正誤や嘘の側を明かすこともある。採点は呼び出し側で行い、来場者が嘘を選べば正解。`memory` は今回のお題に付けた公開用の背景1行（240文字以内）。`practice=true` の架空問題では無視する。ルームのコアメモリとは独立。`reaction.offer_hand` は旧端末との互換性のため真偽値を保持する。現行の展示ではPCが毎回手を差し出し、`reaction.invitation` がなければ固定の台詞で誘う。`use_core_memory` が true かつルームの送信設定が有効な場合だけ、同じルームのコアメモリ全文も送信する。省略時は送信しない。Gemini Developer APIで無料キーのローテーションが有効な場合、429時は同じ一局を別の無料キーで再試行する（初回込み最大3回）。アトリエアプリからは操作不可。
owner_only POST avatar/hand-offers{operation_id:UUIDv4,region_id:hand}:所有者が手を差し出す操作。設定時だけGoogleへ短い同室文脈を送る。同IDは再送信なし。GET avatar/hand-offers/{operation_id}:結果とイベントIDを照合。アトリエアプリからは操作不可。 独自UIの次の通常応答には同じルームの直近手タッチが自動で添付される。
owner_only POST avatar/cheek-strokes（標準の頬、stroke、タッチevent_id）: まとまった撫でを保存し、設定時に同じIDで一度だけDecisionsによる反応を判断する。GET avatar/cheek-strokes/{event_id}: 同じルームの結果照合。いずれも所有者限定。
owner_only GET/PUT avatar/touch-settings/{image_sha256}:ルーム・画像別の範囲、部位名、専用反応（hand・cheek・heartbeat・none）、表現・助詞と2本指割当を読み書き。保存には取得済みのbase_revisionが必要。アトリエアプリからは操作不可。
owner_only chat/thoughts/translate {text}:masked/cost、変更/再試行なし。有料profile/imageもowner。401/403 config再取得1回;5xx/422 response案内。
persistent_emotions_available/persistent_emotions申告/日時、未申告≠0。arousal_sample_count:0=無記録,null=不明。AI/manual保存(taste_profile空可)。
owner response-settings GET版、PUT{key_name,model_name,enable_api_key_rotation,base_revision}、DELETE{base_revision}、stale409。chat/history?include_thoughts=true:owner。
owner_only PUT model-settings {scope:internal,revision,changes:{decision:{model}}}: 空文字で解除。gemini-decision-2 / gemini-decision-1 は握手・頬撫で・対象チャットの記憶検索に共通。利用時に Google への追加送信と課金の可能性あり。
owner_only POST model-settings/conversation-models {scope,revision,provider,connection}: 登録済み接続で一覧だけ取得。scopeはcommon（検索も共用）/room/internal（委任・自動レビューも共用）/embedding（google・openai、connectionはnull）。選択モデルの保存は各設定の既存PUT。
temporary-location: GETのrevisionをPUTのbase_revisionで照合(古ければ409)。active:falseはtext/photo/name保持、clear明示。saved GET/POST、重複409。画像不正text保持。generate有料{image_path,client_request_id}冪等。
GET chat/history/page(read_chat):before_cursor/after_cursor排他,entry_id統合,stale409再取得。
owner_only chat/messages/{entry_id}:PUT（通常テキスト本文の編集）/DELETE edit_token/action_id/confirmed:true/content? CAS、GET mutation。画像付き発言の削除ではhistory/pageのdelete_tokenをedit_tokenに渡す。GET regeneration/preview(edit_token):元発言・添付・置換範囲。GET/POST regeneration(preview_revision?:確認版){operation:generate/apply/discard}、既存添付と保存済みアイテム使用時データを参照、toolsなし、復帰GET。独自UIの未応答USERの削除で取り置きを解除する。
owner_only notes/notepad PUT{content,base_hash}:409、records/* GET:伏字/結果未確認。notes/*(read_notes) strict_read=true:失敗≠空。appearance*発言背景色・透明度、images:sha256。

独自UIの外観GET/PUT（owner_only）では、アバター下地に avatar_background_use_panel（真偽値）、light_avatar_background / dark_avatar_background（6桁HEX）、avatar_background_transparency（整数0〜100）を指定できる。

独自UIのモデル設定は Gemini Developer API の rotation（on/off、ルームはinherit可）と適用元を返す。desktop-travel GET/POST は所有者専用。アトリエの認証範囲は従来どおり。


### 独自UIのStopWatch画像割り当て

`/api/v1/rooms/{room_id}/avatar/animation` と配下の画像取得は所有者専用です。アトリエアプリ用トークンの利用対象から外れます。画像登録はNexus Ark内のルーム設定として保存します。

画像割り当ての応答と保存には、待機・握り返し画像で共用する `framing` を含められます。所有者認証およびrevisionによる照合は画像割り当てと同じです。

本体用の `/api/v1/rooms/{room_id}/avatar/expressions` とその配下の版指定画像取得は所有者限定です。独自UI用の静止画・構図・呼吸設定を保存します。所有者は配下の `/mode` で表示モードを保存し、`/video/{slot}` で旧本体と同じ表情動画を取得・差し替えできます。動画取得は版指定、差し替えは `If-Match` が必要です。基本画像を差し替える場合は保存済みのタッチ範囲を引き継げます。StopWatch割り当ては別です。

所有者限定の `POST /api/v1/rooms/{room_id}/avatar/expressions/names` は action（add/remove）・name・revision（表情取得の names_revision）で表情リストを更新し、素材を保持します。`POST /api/v1/rooms/{room_id}/avatar/transfer` はコピー先をURLに指定し、source_room と sections（names、images、blink、layout、stopwatch）で差分を確認します。同じ指定に確認結果の confirmation を加えたときだけ反映します。アトリエアプリからの操作は対象外です。

`POST /api/v1/rooms/{room_id}/avatar/expressions/background-preview` は所有者限定で、選択した画像の透過結果を保存せず返します。既定の `engine=local` は本体内で処理します。`engine=ai` は画像全体をGeminiへ送り有料でマスクを生成します。モデルは任意の `model` で指定できます。保存済み画像から処理する場合は表情名と版、新規画像の場合は表情名と元画像bytesを指定します。アトリエアプリ用トークンでは利用できません。

所有者限定の `avatar/expressions/depth/{slot}` はGET（version指定）でAI保存分またはローカル深度PNGを返す。任意のblur（-1は自動、0〜20px）・edge_extend（既定true）は本体内で再計算し、追加課金なし。表情設定のbreathing.depth_blur・depth_edge_extendに保存できる。POST `/generate`（version、任意のmodel）は静止画全体をGeminiに送信して有料生成、DELETE `/ai`（version指定）はAI深度を削除する。所有者限定のGET `/api/v1/desktop/avatar-models` は導入状態確認、POST `/api/v1/desktop/avatar-models/download`（model_idはcutoutまたはdepth、confirmedはtrue）はモデル取得と検証・保存。いずれもアトリエアプリからは実行できない。

本体とStopWatchの瞬きは所有者専用の `/api/v1/rooms/{room_id}/avatar/blink` を使います。本体は各操作に `slot` で表情を指定します。省略時は従来の待機画像を使います。StopWatch用は全操作で `target=stopwatch` とし、待機画像は `slot=idle` または省略、握り返し画像は `slot=grip` を指定します。両方の保存版を別々に扱い、`assignment_revision` が画像割り当ての版と一致することを確認します。握り返し画像では視線を動かしません。

- GETで元画像、保存版、目元の範囲、半目の開き具合（`aperture`）、視線（`gaze`）、送信先を確認します。`POST /detect` は `source_sha256` を照合してPC内で目元を検出します。判断できない場合は `eyes: null` を返します。
- `POST /preview` は指定された目元周辺を表示済みのGemini画像モデルへ送信し、1回につき1枚を生成します。費用が発生します。半目は既定で閉じ目寄りです。未保存の閉じ目を参照する場合は `closed_image` にPNGのBase64と、別項目に保存版 `revision` を指定します。
- PUTは閉じ目の `image` と半目の `half_image` を一括保存できます。各PNGは8 MiBまでで、元画像との寸法・透明度・目元以外の一致が必要です。保存済みの画像と範囲が一致している場合、`source_sha256`、`revision`、`eyes`、`gaze` だけで視線設定を更新できます。GET、検出、保存時は画像モデルを呼び出しません。
- 本体とStopWatchの待機画像では `gaze_settings` に `amount`（移動量1〜10）、`softness`（なじませ方0〜100）、`frequency`（頻度5〜100）、`irises`（`eyes` と同順の楕円2件）を指定できます。各楕円は目元枠に対する中心 `x, y` と直径 `width`（10〜90）、`height`（10〜96）を枠に収まるように設定します。数値はすべて整数の百分率です。同じ画像・目元で省略すれば既存の調整を保持します。GETで `null` なら標準値を使います。

保存済みの閉じ目から中割りを作る場合は `frame=half` を指定し、同じ保存版・目元の範囲で生成と保存を行います。生成時は開き目と閉じ目の目元周辺を送信します。

独自UIの送信コンテキスト設定（`/api/v1/rooms/{room_id}/memory-context`）は所有者限定。設定値と選択肢を扱い、記憶本文は返さない。

独自UIのグループ会話送信（`/api/v1/rooms/{room_id}/chat/group`）は所有者限定。招待したルームとの共有履歴と外部モデル呼び出しを伴うため、アトリエからは操作できない。

会話プロバイダーの接続管理（`/api/v1/desktop/provider-connections`）は所有者限定。キー値の取得やアトリエからの保存はできない。

独自UIのGemini Developer APIキー管理（`/api/v1/desktop/gemini-keys`）は所有者限定。登録名・登録状態・有料指定のみを一覧で返し、アトリエの権限からは操作できない。

独自UIのルーム作成・プロフィール管理・会話ログ取り込み（/api/v1/desktop/rooms 配下）は所有者限定。アトリエ実行権限からの操作は不可。

独自UIの情景描写（`GET /rooms/{room_id}/scenery`）は所有者専用。適用中の現在地の保存済み描写を読むだけで、生成は行わない。
独自UIのアラーム（`/api/v1/desktop/alarms`）とクローゼット（`/api/v1/rooms/{room_id}/closet`）は所有者専用。アラーム登録後は本体のスケジューラと既存の通知設定が使われる。
独自UIの所持品管理（`/api/v1/rooms/{room_id}/closet/inventory`）とクローゼット素材管理（`/api/v1/rooms/{room_id}/closet/assets`）も所有者専用です。

owner_only POST user-image-gen/templates は共通画像指示の保存・削除。GET user-image-gen/options の template_revision を revision に指定し、action（save／delete）、name、保存時の instruction を渡す。競合409。アトリエアプリからは利用不可。
owner_only GET/PUT avatar/contact-options: ユーザーが触れるときに使う部位をルーム単位で共有。保存はbase_revision必須で、削除後も最低1件が必要。タッチイベントのcontact_nameは操作時点の名前を保持する。

owner_only scenery/image-controls: GETは仮想現在地・登録候補。POSTのpromptとgenerateは明示操作でAIを使用し、customは画像登録のみ。表示は既存のappearance/images/scenery。

独自UIの `desktop-twitter` と `desktop-discord-bot`（ルーム別）、`/api/v1/desktop/line-bot`（共通）は所有者限定です。設定取得は認証情報の登録状態のみを返します。Twitter 下書きの添付追加は multipart の `file`、承認は X への投稿を伴います。Bot の `/start` と `/stop` は稼働と有効化を変更します。既存のアトリエ向け Twitter 下書き承認範囲は従来のカタログに従います。

拡張ツール設定は所有者専用の `/api/v1/desktop/external-tools` 配下。MCP の認証項目は登録状況だけを返し、アトリエアプリの権限でサーバー登録や試験接続はできません。外部イベントテスターは従来のルーム別 `POST /events` を使います。

`POST /api/v1/desktop/lite-setup/cloud` は所有者専用です。クラウド準備・公開・選んだ保存済みキーの転送を個別に確認します。アトリエアプリやペルソナからは実行できません。

同一Wi-FiのURL候補を含む診断は所有者専用です。独自UIの `/api/v1/desktop/lite-setup` とルーム別 `desktop-travel` の外部AI持ち出し・帰宅は所有者専用。独自UI経由の Gateway 停止・認証無効化と所有者の失効は拒否されます。

独自UIのルーム別 `desktop-diary`、`desktop-identity`、`desktop-entities` は所有者専用。既存の記録読み取り範囲とは別に日記の編集・アーカイブ、永続記憶と Purpose Profile の編集提案レビュー、エンティティの状態変更と統合を行います。

独自UIのルーム別 `desktop-memory-search`、`desktop-dreaming`、`desktop-memory-operations` は所有者専用。索引・圧縮・初期化は既存のメンテナンス処理を呼び、圧縮には候補件数を添えた確認が必要です。
