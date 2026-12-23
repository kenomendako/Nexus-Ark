---
id: atelier-api-buttons
title: Atelier API buttons and Nexus Ark payloads
summary: アトリエアプリの権限・送信形式・再送制御と、所有者専用APIの境界を確認する。
applies_to:
  workspace_kinds: [persona, persona_project_read]
  keywords: [app, pwa, アプリ, webアプリ, api, nexus, capabilities, send_chat, write_event, read_items, write_items, payload, scope, token, 送信, ボタン, 権限, 記録, チャット, アイテム, エラー]
  require_keywords: true
priority: 99
max_chars: 1700
---

./_nexus/config をno-storeで取得。apiBase/roomId/token/grantedScopesを使い、Bearerで/api/v1/rooms/{roomId}/へ。nexus.jsonのrequested_scopesは最小限。get_atelier_app_capabilitiesでsafe/approval/owner_onlyを確認。所有者Tokenは要求しない。
ボタンはvisible feedbackとstatus areaを用意。401/403はconfig再取得1回、5xx/422 responseは原因を案内。有料処理を自動再送しない。

承認ごとの操作
- send_chat: GET chat/recovery-context後、chat {"message":"..."}にrecovery_context,client_message_idを固定。attachmentsはchat_attachment=trueで保存したattachment_id順、最大10件・各20MiB・計50MiB。異payload409、不明/旧ID/異世代は再送不可。
- read_chat: GET chat/requests/{id}?recovery_context=…で照合。chat/recovery、chat/history/page。before_cursor/after_cursor排他、entry_id統合、stale409は再取得。RAW非公開。
- write_event: events {"event_type":"..."}。type/content不可。
- read_itemsは参照。write_items: items/actionsはclient_action_id固定、gift一回、place/pickupはinventory、consumeはconsume_locationのみ。presence locks writes。
- read_lettersは既読化なし。notes/*(read_notes)はstrict_read=trueで失敗と空を区別。dream/episodic読取のみ。書込・音声・通知はwrite_notes,use_voice,manage_pushを確認。
- persistent_emotions_availableと申告日時を確認。未申告≠0。arousal_sample_countは0=無記録、null=不明。

owner_only（アトリエから使用不可）
- 思考取得include_thoughts、chat/thoughts/translate {text}（外部送信・有料・保存なし）、resume/restart/continueは所有者が判断。
- chat/messages/{entry_id}の編集・削除はedit_token/action_id/confirmed:true、画像削除はdelete_tokenを使用。regenerationはpreviewで置換範囲を確認しgenerate/apply/discard。tools再実行なし。
- response-settings更新はkey_name,model_name,enable_api_key_rotation,base_revision。temporary-locationはbase_revision照合、active:falseで内容保持、clear明示。savedは重複409、generateは有料でimage_path,client_request_id固定。
- notes/notepad PUTはcontent,base_hash。records/*、appearance*（発言背景色・透明度）、アバター設定・タッチ、接続・鍵管理、手紙の既読化・削除も所有者限定。
