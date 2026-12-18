# 明示context付き送信と受領記録API


この開発候補では、保存世代`recovery_context`を明示した送信だけが厳密保存と永続台帳の対象です。
既存Liteやアプリのcontextなし送信は従来の契約を維持します。稼働本体へ反映済みという意味ではありません。

1. `GET .../chat/recovery-context`で対象roomの保存世代を取得します。
2. 一度作った`client_message_id`と取得したcontextを本文と一緒に保存し、同じ値で送信します。
3. 通信が切れたら`GET .../chat/requests/{id}?recovery_context=...`で照合します。
   最新50件の履歴から消えていても、保存済み応答を再生成せず確認できます。

```json
{"message":"合成テキスト","client_message_id":"app-unique-id","recovery_context":"取得した保存世代"}
```

`completed`は本文の保存と既存local更新関数の成功を確認した状態です。local更新ごとの個別commit記録は後続です。
`response_ready`は応答準備済み、
`response_saved:true`でも`postprocessing`や`outcome_unknown`なら状態更新まで完了したとは限りません。
同じIDで本文・source・user_id・認証principal等が違えば409です。本文やIDを変えて自動再送しないでください。

保存先の世代違い、旧形式のID、破損・削除されたログは結果不明として止めます。
初回claim前にAPI processが再起動した場合も、旧pendingに新しいcontextを自動付与しません。
会話の添付は同じroomに保存した最大10件、各20 MiB以下、合計50 MiB以下です。静止画専用の `static_image=true` は従来の上限を維持します。
`POST .../uploads?chat_attachment=true` へmultipartの `file` を渡し、応答の
`attachments: ["アップロード応答のattachment_id"]` を本文と一緒に指定してください。
このuploadは実体検証後に保存し、同じbytesの再試行では同じ参照を返します。queryなしの既存upload契約は維持します。
台帳とUSERログへルーム相対参照・SHA-256・MIME・サイズを保存します。本文・画像・IDは固定し、画像の差替えを同じ送信として扱いません。
再接続では状態照合だけを行い、生成／toolの途中再開は行いません。

`resume_kind:"project_response"`のときだけ、所有者が
`POST .../chat/requests/{id}/resume`へ`recovery_context`・`expected_revision`・安定した`resume_action_id`を渡し、
保存準備済み応答をログへ投影できます。生成・tool・状態更新は実行しません。
アトリエアプリに所有者Tokenの入力を求めたり、この操作を代行させたりしないでください。
投影後の状態更新が未確認なら、その未確認状態を残します。

[独自UIの接続手順](../07_external_connections_lite.md#開発候補独自uiを通常apiから開く)と[復旧仕様](../../specs/CHAT_REQUEST_RECOVERY_SPECIFICATION.md)も参照してください。

準備済み応答の本文・ID・保存先・metadataが一致しない場合は、復旧可能と案内しません。
`prepared_response_invalid`で停止し、台帳やログを消して再送しないでください。
既存のLite帰宅ログが後から追記されても、取込注記だけを本文外として照合します。

## 未解決の保持と限定再開（開発候補）

`GET /api/v1/rooms/{room_id}/chat/recovery?recovery_context=...`で、端末にpendingがない場合も
roomの保留要求と、記録を残して会話を続けた件数を確認できます。GETは台帳を変更せず、生成もしません。

所有者だけが、次の2操作を明示確認して実行できます。アトリエアプリへ所有者Tokenを渡さないでください。

| 操作 | endpoint末尾 | 実行する内容 |
|---|---|---|
| 未開始の処理を再開 | `/chat/requests/{id}/restart` | 元の保存済み入力から生成を開始する。通常の接続では費用や外部処理が発生し得る |
| 未解決の記録を残して会話を続ける | `/chat/requests/{id}/continue` | 結果不明を保持した同意を記録し、新しい入力を許可する。旧要求は再実行しない |

両方とも`POST /api/v1/rooms/{room_id}`に表の末尾を連結し、次の本文を渡します。

```json
{"recovery_context":"取得した保存世代","expected_revision":3,"action_id":"利用者の操作ごとに固定するID","confirmed":true}
```

同じ操作の通信再試行では同じ`action_id`を使います。過去の操作IDを別要求や別操作へ流用できません。
別画面の競合ではrevisionや実行権を再照合し、一方だけが実行権を得ます。途中で止まった操作も、
同じactionの再送では再実行しません。新たな再開が必要なら、再照合後に改めて明示確認します。

生成再開は、新しい`opaque-agent-v2-prestart`で未開始を記録した本文・静止画1枚の要求について、
元入力・USER保存先とdigest・保存世代・現行権限・旧executor停止を確認できる場合だけです。
添付があれば元の参照・内容digest・MIME・サイズも照合します。開始後、旧形式、証拠不足、画像が変更・消失した場合、owner停止を照合できない場合は保留です。
USER追記意図を記録した後にログが見つからない場合も、削除との区別がつかないため再作成しません。

継続操作は旧要求を成功へ変えず、ログや台帳を削除しません。旧executorの停止は、外部サービスの
処理完了・取消の証明ではありません。新しい本文の送信は別の意図として扱います。
再読込・再接続・前景復帰は読取照合だけで、この2操作を自動で実行しません。
保存済み返答の表示／`resume`による本文投影は、上記の生成開始と別の操作です。
全ツール個別記録・一般的な途中再開は別工程です。
