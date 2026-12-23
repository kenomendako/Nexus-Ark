"""ウォッチリストの照合、巡回頻度の判定と表示。"""


def _extract_watch_content(results):
    if results and isinstance(results, dict) and "results" in results:
        for result in results["results"]:
            content = result.get("raw_content", result.get("content", ""))
            if content:
                return True, content[:10000]  # 10000文字に制限
    elif results and isinstance(results, list):
        for result in results:
            content = result.get("raw_content", result.get("content", ""))
            if content:
                return True, content[:10000]

    return False, "コンテンツを抽出できませんでした"


def _normalize_interval(check_interval, options):
    return check_interval if check_interval in options else "manual"


def _find_watch_entry(entries, url_or_name):
    for entry in entries:
        if entry["url"] == url_or_name or entry["name"] == url_or_name:
            return entry
    return None


def _format_watchlist(entries):
    if not entries:
        return "ウォッチリストは空です。`add_to_watchlist`ツールでURLを追加できます。"

    lines = ["📋 **ウォッチリスト**\n"]
    for i, entry in enumerate(entries, 1):
        status = "✅" if entry.get("enabled", True) else "⏸️"
        lines.append(f"{i}. {status} **{entry['name']}**")
        lines.append(f"   - URL: {entry['url']}")
        lines.append(f"   - 頻度: {entry.get('interval_display', '手動')}")
        lines.append(f"   - 最終確認: {entry.get('last_checked_display', '未チェック')}")
        lines.append("")

    return "\n".join(lines)


def _group_interval_error(check_interval, options):
    base_interval = check_interval.split("_")[0] if "_" in check_interval else check_interval
    if base_interval not in ["manual", "hourly", "daily"]:
        if check_interval not in options:
            valid_options = ", ".join(options.keys())
            return f"[エラー] 無効な巡回頻度です。有効なオプション: {valid_options}"
    return None


def _format_group_schedule(group_name, check_interval, updated_count, options):
    interval_display = check_interval
    if check_interval in options:
        interval_display = options[check_interval]
    elif check_interval.startswith("daily_"):
        time_part = check_interval.split("_")[1]
        interval_display = f"毎日 {time_part}"

    return f"✅ グループ「{group_name}」の巡回時刻を変更しました:\n- 新しい頻度: {interval_display}\n- 更新されたエントリー: {updated_count}件"


def _filter_watch_entries(entries, url_filter):
    return [e for e in entries if url_filter in e["url"] or url_filter in e["name"]]
