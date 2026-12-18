# Nexus Ark ユーザーガイド

Nexus Arkを使い始めるためのガイドです。
初めての方は「はじめに」と「最初の設定ガイド」からお読みください。

## 目次

1. [はじめに](00_getting_started.md)
2. [最初の設定ガイド](01_initial_settings.md)
3. [画面構成と基本操作](02_ui_overview.md)
4. [チャットとログ管理](03_chat_and_logs.md)
5. [記憶・ノート・知識](04_memory_notes_knowledge.md)
6. [自律行動・ウォッチリスト・委任](05_autonomy_delegation_atelier.md)
7. [クローゼット・アイテム](06_closet_items.md)
8. [外部接続とNexus Ark Lite](07_external_connections_lite.md)
9. [PCを止めてLiteを使うための準備ガイド](07a_lite_cloud_setup.md)
10. [取得できる情報から探すAPIガイド](07b_api_data_reference.md)
11. [AIモデル・APIキー・コスト管理](08_models_api_costs.md)
12. [通知・時間管理・カレンダー・天気](09_notifications_time_calendar_weather.md)
13. [お出かけ・インポート・エクスポート](10_outing_import_export.md)
14. [トラブルシューティング](11_troubleshooting.md)

## 配布版オリヴェの外見を今のルームに適用する

独自UIで更新したいルームを開き、「アバター・表情管理」から「配布版オリヴェの最新外見・設定を適用」を押します。確認画面のルーム名を確かめ、「適用する」を押してください。「キャンセル」で変更せずに戻れます。今のアプリに同梱された外見を使うので、別のZIPは必要ありません。

- 待機・思考・喜び・不安・悲しみ・怒りの画像と瞬き、構図・呼吸・視差、6表情すべての2.5D深度マップ、待機画像のタッチ範囲と鼓動の反応、背景や吹き出しの透明度などを更新します。動画を優先していた場合も静止画に切り替わります。
- 同名の画像や設定は上書きされます。独自に調整した外見を残したい場合は、先にルームをバックアップしてください。別名で追加した表情は残ります。
- 会話、記憶、プロンプト、APIキー、モデル設定、他のルームと共通設定は変わりません。所有者だけが実行できます。

## 開発用の画面

- [独自UIを通常APIから開く](07_external_connections_lite.md#開発候補独自uiを通常apiから開く)

- [明示context付きテキスト送信と受領記録API](development/chat_execution_receipts.md)（開発候補。既存本体への反映は別工程）
