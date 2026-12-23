"""Gradio起動時のプロキシ除外と固定ポートの選択。"""
import os

import psutil


def _ensure_localhost_no_proxy():
    """Gradioの起動時自己診断がlocalhostへ確実に直通できるようにする。"""
    local_hosts = ["localhost", "127.0.0.1", "0.0.0.0", "::1"]
    for key in ("NO_PROXY", "no_proxy"):
        existing = os.getenv(key, "")
        entries = [item.strip() for item in existing.split(",") if item.strip()]
        changed = False
        for host in local_hosts:
            if host not in entries:
                entries.append(host)
                changed = True
        if changed or not existing:
            os.environ[key] = ",".join(entries)


def _resolve_gradio_port(default_port: int = 7860, excluded_ports: set[int] | None = None, allow_fallback: bool = False) -> int | None:
    """
    Gradioのポートを決定する。
    スマホからの接続URLを固定しやすくするため、通常は設定ポートを優先する。
    `allow_fallback=True` の場合だけ、従来通り空きポート探索へフォールバックする。
    """
    env_port = os.getenv("GRADIO_SERVER_PORT") or os.getenv("NEXUS_ARK_PORT")
    excluded_ports = excluded_ports or set()
    occupied_ports = set()
    try:
        for conn in psutil.net_connections(kind="inet"):
            if conn.laddr:
                occupied_ports.add(conn.laddr.port)
    except Exception as e:
        print(f"--- [Port Warning] 既存ポートの確認に失敗しました: {e} ---")

    configured_port = default_port
    if env_port:
        try:
            configured_port = int(env_port)
        except ValueError:
            print(f"--- [Port Warning] 無効なポート指定を無視します: {env_port} ---")

    if configured_port in excluded_ports:
        print(f"--- [Port Warning] Gradio固定ポート {configured_port} は内部サービス用に予約されています ---")
        if not allow_fallback:
            return configured_port
    elif configured_port not in occupied_ports:
        return configured_port
    else:
        print(f"--- [Port Warning] Gradio固定ポート {configured_port} は既に使用中です ---")

    if not allow_fallback:
        return configured_port

    try:
        for port in range(configured_port + 1, configured_port + 100):
            if port not in occupied_ports and port not in excluded_ports:
                return port
        return None
    except Exception:
        return None
