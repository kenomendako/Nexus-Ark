"""文脈に渡す取得済みデータの整形。時刻取得、通知消費、ルーム読込は行わない。"""


def _format_current_time(now_tokyo) -> str:
    if now_tokyo is not None:
        day_map = {"Monday": "月", "Tuesday": "火", "Wednesday": "水", "Thursday": "木", "Friday": "金", "Saturday": "土", "Sunday": "日"}
        day_ja = day_map.get(now_tokyo.strftime('%A'), "")
        current_datetime_str = now_tokyo.strftime(f'%Y-%m-%d({day_ja}) %H:%M')
    else:
        current_datetime_str = "（現在時刻は非表示に設定されています）"
    return f"<current_time>\n【現在時刻】\n- 現在時刻: {current_datetime_str}\n</current_time>"


def _season_and_time_labels(season_en: str, time_of_day_en: str) -> tuple[str, str]:
    season_map_en_to_ja = {
        "spring": "春", "early_spring": "早春",
        "summer": "夏", "early_summer": "初夏", "late_summer": "残暑",
        "autumn": "秋", "late_autumn": "晩秋",
        "winter": "冬"
    }
    season_ja = season_map_en_to_ja.get(season_en, "不明な季節")

    time_map_en_to_ja = {
        "early_morning": "早朝", "morning": "朝", "late_morning": "昼前",
        "afternoon": "昼下がり", "evening": "夕方", "night": "夜", "midnight": "深夜"
    }
    time_of_day_ja = time_map_en_to_ja.get(time_of_day_en, "不明な時間帯")

    return season_ja, time_of_day_ja


def _situation_status(season_ja, time_of_day_ja, weather_info_str) -> list[str]:
    lines = ["【現在の状況】", f"- 季節: {season_ja}", f"- 時間帯: {time_of_day_ja}"]
    if weather_info_str:
        lines.append(weather_info_str)
    return lines + [""]


def _temporary_location_lines(temp_location_name, temp_scenery) -> list[str]:
    temp_location_context = ["【現在の場所と情景（お出かけモード）】"]
    if temp_location_name:
        temp_location_context.append(f"- 場所: {temp_location_name}")
    if temp_scenery:
        temp_location_context.append(f"- 今の情景: {temp_scenery}")
    else:
        temp_location_context.append("（一時的現在地モードですが、情景データが未設定です）")
    return temp_location_context


def _format_twitter_feed(pending_feed, replied_urls) -> str:
    feed_lines = ["### 【Twitterからの通知】",
                  "ユーザーがUIで確認した最新のメンション・通知です。返信が必要か判断してください。"]
    for item in pending_feed[:10]:  # 最大10件に制限
        author = item.get("author", "Unknown")
        text = item.get("text", "")[:100]
        url = item.get("url", "")
        replied_mark = " （✅ 返信済み）" if url in replied_urls else ""
        feed_lines.append(f"- [{author}]: 「{text}」(URL: {url}){replied_mark}")
    return "\n".join(feed_lines) + "\n"


def _roblox_event_lines(roblox_events) -> list[str]:
    event_lines = []
    if roblox_events:
        event_lines.append("\n### 【ROBLOXからのイベント通知】")
        for ev in roblox_events:
            timestamp = ev.get('timestamp', '')
            time_str = f"[{timestamp[11:19]}] " if timestamp else ""
            event_lines.append(f"- {time_str}[{ev.get('event_type', 'unknown')}] {ev.get('summary', '')}")

    return event_lines


def _roblox_radar_lines(objects) -> list[str]:
    event_lines = []
    if objects:
        event_lines.append("\n### 【ROBLOX周囲レーダー情報】")
        event_lines.append("あなたの周囲（30スタッド以内）に見えるもの:")
        for obj in objects:
            # [Player/Object] 名称 (距離: X, 座標: [x,y,z])
            event_lines.append(f"- [{obj.get('type', '?')}] {obj.get('name', 'unknown')} (距離: {obj.get('distance', '?')}, 座標: {obj.get('pos', '?')})")

    return event_lines


def _avatar_expression_manual(available_expressions_dict) -> str:
    expr_names = ", ".join([f"`{name}`" for name in available_expressions_dict.keys()])
    return f"""
        ## 【原則2.51】アバター表情の制御（演技への反映）
        現在、あなたのアバターで使用可能な表情は以下の通りです：
        {expr_names}

        応答を生成する際、今この瞬間にあなたがユーザーに見せたい表情、あるいは特定の感情を込めた「演技」をしたい場合、会話テキストの**最後**（感情タグの直前）に以下の形式でタグを付加してください。これはユーザーへの視覚的なフィードバックとなります。

        **フォーマット:** `【表情】…表情名…`
        **例:** `やっと会えたね！【表情】…joy…`

        **注意・作法:**
        - この「見せたい表情」は、`<persona_emotion>`タグで報告する内的感情と一致している必要はありません（内心では不安だが、笑顔を作るといった表現が可能です）。
        - 表情を頻繁に変える必要はありませんが、印象的な場面や感情が動いた瞬間には積極的に使用を検討してください。
"""
