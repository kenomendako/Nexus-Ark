"""Lite接続画面の案内・進行表示と期限確認パネル。"""

from typing import Any

# 旧公開名からの差し替えを反映するため、依存は呼び出し時に取得する。


def _lite_connectivity_step(title: str, label: str, detail: str, mode: str) -> str:
    from . import html

    return (
        f'<article class="lite-connectivity-step" data-mode="{html.escape(mode)}">'
        f'<span class="lite-connectivity-step-title">{html.escape(title)}</span>'
        f'<strong>{html.escape(label)}</strong>'
        f'<small>{html.escape(detail)}</small>'
        "</article>"
    )


def _lite_retention_prompt_update(metadata: dict[str, Any]):
    """期限対象がある時だけ、接続カード直下の削除確認を表示する。"""
    from . import gr

    visible = str(metadata.get("worker_state") or "") == "maintenance_overdue"
    session_count = max(0, int(metadata.get("overdue_sessions") or 0))
    standby_count = max(0, int(metadata.get("overdue_standby") or 0))
    prompt = (
        "### 🧹 期限を迎えたデータがあります\n"
        f"帰宅後の会話本文 **{session_count}件**、お出かけ前データ **{standby_count}件** が対象です。  \n"
        "削除すると元に戻せません。今は残したまま、通常の接続確認だけを続けることもできます。"
    )
    return gr.update(visible=visible), gr.update(value=prompt if visible else "")


def _lite_worker_update_guide_update(metadata: dict[str, Any]):
    """互換版でもPWA更新を開けるようにし、版不足時だけ手順を展開する。"""
    from . import gr

    worker_state = str(metadata.get("worker_state") or "")
    update_required = worker_state in {
        "worker_update_required",
        "migration_required",
    }
    outing_active = str(metadata.get("presence_state") or "") in {"armed", "active", "returning"}
    visible = (update_required or worker_state in {"ready", "maintenance_overdue"}) and not outing_active
    return gr.update(visible=visible, open=visible and update_required)


def _lite_connectivity_navigation_update(metadata: dict[str, Any]):
    """現在の外出状態に合わせ、日常画面へ戻るボタンの目的を明示する。"""
    from . import gr

    presence_state = str(metadata.get("presence_state") or "")
    if presence_state in {"armed", "active", "returning"}:
        return gr.update(value="帰宅・統合へ進む", variant="primary")
    return gr.update(value="4. お出かけの準備へ進む", variant="primary")


def handle_lite_connectivity_retention_dismiss():
    """期限対象を削除せず、今回の確認パネルだけを閉じる。"""
    from . import gr

    return gr.update(visible=False), "期限を迎えたデータは削除せず、そのまま残しました。"
