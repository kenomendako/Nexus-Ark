"""天気の地点選択、設定保存とステータス表示。"""

from typing import Tuple

import gradio as gr

# パッケージ側で差し替えられる依存は、初期化後の呼び出し時に取得する。


def handle_weather_search(city_name: str) -> gr.update:
    """都市名をGeocoding APIで検索し、選択肢ドロップダウンを更新する"""
    from . import WeatherService, gr

    if not city_name or not city_name.strip():
        gr.Warning("検索する都市名を入力してください。")
        return gr.update()

    service = WeatherService()
    results = service.search_city(city_name)
    if not results:
        gr.Warning(f"「{city_name}」に一致する場所が見つかりませんでした。英語名でもお試しください。")
        return gr.update(choices=[])

    choices = []
    for item in results:
        admin_part = f", {item['admin1']}" if item.get("admin1") else ""
        label = f"{item['name']}{admin_part} ({item['country']}) - 緯度:{item['latitude']:.2f}, 経度:{item['longitude']:.2f}"
        val = f"{item['latitude']},{item['longitude']}|{item['name']}"
        choices.append((label, val))

    gr.Info(f"{len(results)}件の候補が見つかりました。")
    return gr.update(choices=choices, value=choices[0][1] if choices else None)


def handle_weather_candidate_change(candidate_val: str) -> Tuple[gr.update, gr.update]:
    """ドロップダウン候補選択時に、経緯度表示用数値を更新する"""
    from . import gr

    if not candidate_val or "|" not in candidate_val:
        return gr.update(value=None), gr.update(value=None)

    coords_part, _ = candidate_val.split("|")
    try:
        lat_str, lon_str = coords_part.split(",")
        return gr.update(value=float(lat_str)), gr.update(value=float(lon_str))
    except Exception:
        return gr.update(value=None), gr.update(value=None)


def handle_save_weather_settings(city_name: str, candidate_val: str, enable_context: bool, enable_scenery: bool) -> Tuple[gr.update, gr.update]:
    """天気設定をconfig.jsonにアトミックに保存し、現在の天気プレビューとステータスメッセージを更新する"""
    from . import WeatherService, config_manager, datetime, gr

    if not candidate_val or "|" not in candidate_val:
        gr.Warning("検索結果リストから場所を選択してください。")
        return gr.update(), "⚠️ 保存に失敗しました。場所が選択されていません。"

    coords_part, resolved_city_name = candidate_val.split("|")
    try:
        lat_str, lon_str = coords_part.split(",")
        lat = float(lat_str)
        lon = float(lon_str)
    except Exception:
        gr.Warning("緯度経度のパースに失敗しました。再度検索してください。")
        return gr.update(), "⚠️ 保存に失敗しました。経緯度データが破損しています。"

    # 新しい設定マップの作成
    weather_settings = {
        "city_name": resolved_city_name,
        "latitude": lat,
        "longitude": lon,
        "enable_persona_context": enable_context,
        "enable_scenery_reflection": enable_scenery
    }

    # アトミック保存
    if config_manager.save_config_if_changed("weather_settings", weather_settings):
        gr.Info("天気・環境連携設定を保存しました。")
    else:
        gr.Info("設定に変更はありませんでした。")

    # グローバル設定の再ロード
    config_manager.load_config()

    # プレビュー生成 (即時API叩いて現在の天気を確認)
    service = WeatherService()
    weather_data = service.fetch_weather(lat, lon)

    if weather_data:
        service.set_cached_weather(weather_data)
        # 日出・日没ベースの時間帯と、気温ベースの季節を計算してみる
        now_time = datetime.datetime.now().time()
        now_month = datetime.datetime.now().month

        season_ja, _ = service.get_enhanced_season(weather_data.temperature, now_month)
        time_ja, _ = service.get_enhanced_time_of_day(now_time, weather_data.sunrise, weather_data.sunset)

        status_md = (
            f"### 🌤️ 現在の環境ステータス (取得成功)\n"
            f"- **設定地域**: {resolved_city_name} (緯度: {lat:.4f}, 経度: {lon:.4f})\n"
            f"- **現在の天気**: {weather_data.weather_description} (気温: {weather_data.temperature:.1f}℃ / 体感: {weather_data.apparent_temperature:.1f}℃)\n"
            f"- **湿度 / 降水量**: {weather_data.humidity}% / {weather_data.precipitation}mm\n"
            f"- **日出 / 日没**: {weather_data.sunrise} / {weather_data.sunset}\n"
            f"- **動的季節判定**: **{season_ja}**\n"
            f"- **動的時間帯判定**: **{time_ja}**\n"
            f"\n*※ 30分間はキャッシュが利用され、APIリクエストを削減します。*\n"
            f"*※ 会話への反映は会話のたびに自動更新されます（最大30分間隔）。このパネルは「🔄 最新の天気に更新」または共通タブを開くと再評価します。*"
        )
    else:
        status_md = (
            f"### 🌤️ 現在の環境ステータス\n"
            f"- **設定地域**: {resolved_city_name} (緯度: {lat:.4f}, 経度: {lon:.4f})\n"
            f"- **天気情報**: ⚠️ API取得エラー。ネットワーク接続を確認してください。\n"
        )

    return gr.update(value=status_md), "共通設定: 最新状態を保存済み"


def handle_weather_manual_refresh() -> str:
    """設定を変更せず、天気を強制再取得してパネルを最新化する。"""
    from . import WeatherService, config_manager, get_weather_status_preview_html, gr

    config = config_manager.load_config_file()
    weather_settings = config.get("weather_settings", {})
    if (
        not weather_settings.get("city_name")
        or weather_settings.get("latitude") is None
        or weather_settings.get("longitude") is None
    ):
        gr.Warning("先に地域を検索して保存してください。")
        return get_weather_status_preview_html()

    service = WeatherService()
    weather_data = service.get_cached_weather(force_refresh=True)
    if weather_data is None:
        gr.Warning("天気の取得に失敗しました。ネットワーク接続を確認してください。")
    else:
        gr.Info("最新の天気に更新しました。")
    return get_weather_status_preview_html()


def get_weather_status_preview_html() -> str:
    """起動時またはルーム切替時の天気プレビュー表示用Markdownテキストを返す"""
    from . import WeatherService, config_manager, datetime

    config = config_manager.load_config_file()
    weather_settings = config.get("weather_settings", {})
    city_name = weather_settings.get("city_name")
    lat = weather_settings.get("latitude")
    lon = weather_settings.get("longitude")

    if not city_name or lat is None or lon is None:
        return "*環境連携は未設定です。都市名を入力して検索し、保存してください。*"

    # キャッシュ経由で天気情報表示 (フリーズ防止)
    service = WeatherService()
    weather_data = service.get_cached_weather(cache_only=True)

    if weather_data:
        now_time = datetime.datetime.now().time()
        now_month = datetime.datetime.now().month
        season_ja, _ = service.get_enhanced_season(weather_data.temperature, now_month)
        time_ja, _ = service.get_enhanced_time_of_day(now_time, weather_data.sunrise, weather_data.sunset)

        # 取得時刻（fetched_at は ISO8601）。いつの天気かが分かるよう "YYYY-MM-DD HH:MM" で表示。
        fetched_display = str(weather_data.fetched_at or "")
        try:
            fetched_display = datetime.datetime.fromisoformat(weather_data.fetched_at).strftime("%Y-%m-%d %H:%M")
        except (ValueError, TypeError):
            pass

        return (
            f"### 🌤️ 現在の環境ステータス (キャッシュ接続)\n"
            f"- **設定地域**: {city_name} (緯度: {lat:.4f}, 経度: {lon:.4f})\n"
            f"- **現在の天気**: {weather_data.weather_description} (気温: {weather_data.temperature:.1f}℃ / 体感: {weather_data.apparent_temperature:.1f}℃)\n"
            f"- **湿度 / 降水量**: {weather_data.humidity}% / {weather_data.precipitation}mm\n"
            f"- **日出 / 日没**: {weather_data.sunrise} / {weather_data.sunset}\n"
            f"- **動的季節判定**: **{season_ja}**\n"
            f"- **動的時間帯判定**: **{time_ja}**\n"
            f"- **取得時刻**: {fetched_display}\n"
            f"\n*※ 会話への反映は会話のたびに自動更新されます（最大30分間隔）。このパネルは「🔄 最新の天気に更新」または共通タブを開くと再評価します。*"
        )
    else:
        return (
            f"### 🌤️ 現在の環境ステータス (未取得)\n"
            f"- **設定地域**: {city_name} (緯度: {lat:.4f}, 経度: {lon:.4f})\n"
            f"- **天気情報**: まだ取得されていません（「🔄 最新の天気に更新」で取得できます）。"
        )
