"""表情カードと選択肢の表示。"""

import gradio as gr

# 旧公開名からの差し替えを反映するため、依存は呼び出し時に取得する。


def refresh_expressions_ui(room_name: str) -> str:
    """
    表情リストをカード形式のHTMLとして生成する。
    """
    from . import base64, config_manager, constants, os, room_manager

    if not room_name:
        return '<div style="padding:20px; text-align:center; color:var(--text-color-secondary);">ルームを選択してください。</div>'

    # ルーム設定から現在のモードを取得
    effective_settings = config_manager.get_effective_settings(room_name)
    avatar_mode = effective_settings.get("avatar_mode", "static")
    avatar_dir = os.path.join(constants.ROOMS_DIR, room_name, constants.AVATAR_DIR)

    image_exts = [".png", ".jpg", ".jpeg", ".webp"]
    video_exts = [".mp4", ".webm", ".gif"]

    expressions_config = room_manager.get_expressions_config(room_name)

    html = '<div style="display: grid; grid-template-columns: repeat(auto-fill, minmax(180px, 1fr)); gap: 12px; margin-top: 10px;">'

    # 順序の定義
    fixed_at_top = ["idle", "thinking"]
    standard_emotions = constants.DEFAULT_EXPRESSIONS # neutral, joy, anxious, sadness, anger

    # 重複を除去しつつ全ての表情をリスト化
    all_registered = expressions_config.get("expressions", [])
    custom_exprs = [e for e in all_registered if e not in fixed_at_top and e not in standard_emotions]

    all_to_show = fixed_at_top + standard_emotions + sorted(custom_exprs)

    for expr in all_to_show:
        # モードに応じて優先的にファイルを探す
        file_path = None
        if avatar_mode == "static":
            # 静止画優先
            for ext in image_exts:
                p = os.path.join(avatar_dir, f"{expr}{ext}")
                if os.path.exists(p):
                    file_path = p
                    break
            if not file_path: # フォールバック
                for ext in video_exts:
                    p = os.path.join(avatar_dir, f"{expr}{ext}")
                    if os.path.exists(p):
                        file_path = p
                        break
        else:
            # 動画優先
            for ext in video_exts:
                p = os.path.join(avatar_dir, f"{expr}{ext}")
                if os.path.exists(p):
                    file_path = p
                    break
            if not file_path: # フォールバック
                for ext in image_exts:
                    p = os.path.join(avatar_dir, f"{expr}{ext}")
                    if os.path.exists(p):
                        file_path = p
                        break

        preview_html = ""

        if file_path and os.path.exists(file_path):
            try:
                # Base64で埋め込み（get_avatar_htmlと同様）
                with open(file_path, "rb") as f:
                    encoded = base64.b64encode(f.read()).decode("utf-8")

                ext = os.path.splitext(file_path)[1].lower()
                if ext in [".mp4", ".webm"]:
                    mime = f"video/{ext[1:]}"
                    preview_html = f'<video src="data:{mime};base64,{encoded}" style="width:100%; height:110px; object-fit:cover; border-radius:6px; background:#000;" muted loop autoplay playsinline></video>'
                elif ext == ".gif":
                    preview_html = f'<img src="data:image/gif;base64,{encoded}" style="width:100%; height:110px; object-fit:cover; border-radius:6px; background:#000;" />'
                else:
                    mime = "image/png" if ext == ".png" else "image/jpeg"
                    preview_html = f'<img src="data:{mime};base64,{encoded}" style="width:100%; height:110px; object-fit:cover; border-radius:6px; background:#000;" />'
            except Exception as e:
                preview_html = f'<div style="width:100%; height:110px; background:#333; border-radius:6px; display:flex; align-items:center; justify-content:center; color:#f66; font-size:10px;">エラー: {str(e)[:20]}</div>'
        else:
            preview_html = '<div style="width:100%; height:110px; background:var(--background-fill-primary); border-radius:6px; display:flex; align-items:center; justify-content:center; color:var(--text-color-secondary); font-size:12px; border:1px dashed var(--border-color-primary);">未登録</div>'

        # ラベルとスタイルの決定
        is_fixed = expr in fixed_at_top
        is_standard = expr in standard_emotions

        jp_name = constants.EXPRESSION_NAMES_JP.get(expr, "")
        display_label = f"{expr} ({jp_name})" if jp_name else expr

        if is_fixed:
            tag_text = "固定"
            tag_style = "background:var(--secondary-500); color:white;"
        elif is_standard:
            tag_text = "感情"
            tag_style = "background:var(--primary-500); color:white;"
        else:
            tag_text = "カスタム"
            tag_style = "background:var(--neutral-500); color:white;"

        html += f'''
        <div style="background: var(--background-fill-secondary); padding: 10px; border-radius:10px; border: 1px solid var(--border-color-primary); box-shadow: var(--shadow-sm);">
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
                <span style="font-size: 13px; font-weight: bold; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;">{display_label}</span>
                <span style="font-size: 10px; padding: 2px 6px; border-radius: 4px; {tag_style}">{tag_text}</span>
            </div>
            {preview_html}
        </div>
        '''

    html += '</div>'
    return html


def refresh_expressions_list(room_name: str) -> gr.update:
    """[DEPRECATED] 表情リストをカードHTMLとして返すように更新"""
    from . import gr, refresh_expressions_ui

    return gr.update(value=refresh_expressions_ui(room_name))


def get_all_expression_choices(room_name: str) -> list:
    """
    ドロップダウン用の統合表情リストを返す。
    idle, thinking + expressions.json + DEFAULT_EXPRESSIONS（重複除去）
    """
    from . import constants, room_manager

    base = ["idle", "thinking"]
    config_expressions = room_manager.get_expressions_config(room_name).get("expressions", []) if room_name else []

    result = base.copy()
    for e in config_expressions + constants.DEFAULT_EXPRESSIONS:
        if e not in result:
            result.append(e)
    return result
