"""旧画面と独自UIで使う手動巡回。"""
import config_manager
from watchlist_manager import WatchlistManager


def check_all(room, api_key_name=None):
    from tools.watchlist_tools import _fetch_url_content
    from alarm_manager import _summarize_watchlist_content, trigger_research_analysis

    manager = WatchlistManager(room)
    checked = failed = 0
    changes = []
    for entry in manager.get_entries():
        if not entry.get("enabled", True):
            continue
        url, name = entry["url"], entry["name"]
        success, content = _fetch_url_content(url)
        if not success:
            failed += 1
            continue
        changed, diff = manager.check_and_update(entry["id"], content, expected_url=url)
        checked += 1
        if changed:
            changes.append({
                "name": name, "url": url, "diff_summary": diff,
                "content_summary": _summarize_watchlist_content(name, url, content, diff),
            })
    key = (api_key_name or config_manager.get_latest_api_key_name_from_config()) if changes else None
    if key:
        trigger_research_analysis(room, key, "watchlist", changes)
    return {
        "checked": checked, "failed": failed, "changed": len(changes),
        "analysis_requested": bool(key),
    }


def result_message(result):
    message = f"{result['checked']}件確認、更新{result['changed']}件、取得失敗{result['failed']}件。"
    if result["analysis_requested"]:
        message += "ペルソナに分析を依頼しました。"
    elif result["changed"]:
        message += "APIキー未設定のため分析を見送りました。"
    return message
