"""通常APIの独自UI。公開shellからは固定assetだけを配信し、秘密を渡さない。"""
from pathlib import Path

from fastapi import HTTPException
from fastapi.responses import FileResponse

ROOT = Path(__file__).resolve().parents[1] / "desktop_ui"
PWA_TYPES = {
    "favicon.png": "image/png",
    "apple-touch-icon.png": "image/png",
    "icon-192.png": "image/png",
    "icon-512.png": "image/png",
    "icon-maskable.png": "image/png",
    "manifest.webmanifest": "application/manifest+json",
    "service-worker.js": "text/javascript",
}
ASSETS = frozenset({
    "chat_attachments.js",
    "chat_pending.js",
    "avatar_motion_math.js",
    "avatar_expression_logic.js",
    "avatar_blink_timing.js",
    "adapter_http.js",
    "recent_avatar_touches.js",
    "world_snapshot.js",
    "temporary_location_state.js",
    "message_timestamps.js",
    "room_context.js",
    "settings_activation.js",
    "crypto_compat.js",
    *PWA_TYPES,
    "stopwatch_breath.js",
    "stopwatch_transfer.js", "stopwatch_face.js", "stopwatch_hand.js",
    "device_connection.js", "stopwatch_serial.js", "device_settings.js",
    "heartbeat_chat.js", "heartbeat_game.js", "heartbeat_serial.js", "heartbeat_chat.css",
    "desktop_memory_maintenance.js", "desktop_diary.js", "desktop_identity.js", "desktop_entities.js",
    "desktop_lite_setup.js", "lite_cloud_setup.js", "desktop_external_tools.js", "desktop_event_tester.js",
    "external_sns_controls.js", "external_sns.css", "desktop_twitter.js", "desktop_bots.js",
    "atelier_permissions.js", "atelier_view.js", "delegation_settings.js", "delegation_tasks.js", "delegation_catalog.js", "research_topics.js", "skills.js", "knowledge_files.js", "user_guide.js", "user_guide.css", "world_builder.js", "world_builder.css", "room_management.js", "persona_settings.js", "room_management.css",
    "system_settings.js", "system_extras.js", "integrations_settings.js", "lite_update_settings.js", "chat_backup_settings.js", "app.js", "adapter.js", "chat_mask.js", "chat_markdown.js", "avatar_motion.js", "avatar_heartbeat.js", "avatar_touch_journal.js", "management.js", "autonomy_extras.js", "message_mutations.js", "message_regeneration.js",
    "desktop_travel.js", "avatar_animation.js", "avatar_transfer.js", "avatar_blink.js", "avatar_expressions.js", "avatar_breathing.js", "avatar_webgl.js", "avatar_cutout_brush.js",
    "records_monthly_log.js", "records_research_working.js", "records_emotions.js", "desktop_chess.js", "desktop_chess.css",
    "records.js", "model_settings.js", "model_extras.js", "memory_context.js", "conversation_voice.js", "conversation_extras.js", "voice_io.js", "gemini_keys.js", "provider_connections.js", "provider_extras.js", "appearance.js", "room_background.js", "background_drafts.js",
    "room_controls.js", "reading_panel.js", "items.js", "alarms.js", "closet.js", "item_creation.js", "desktop.css", "styles.css", "settings.css", "features.css", "design_system.css",
})


def asset_response(name: str):
    if name != "index.html" and name not in ASSETS:
        raise HTTPException(404, "Not found")
    return FileResponse(ROOT / name, media_type=PWA_TYPES.get(name), headers={
        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
    })
