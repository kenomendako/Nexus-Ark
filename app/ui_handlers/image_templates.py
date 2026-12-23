"""ユーザー画像生成の指示テンプレート選択・保存・削除。"""

# 旧公開名からの差し替えを反映するため、依存は呼び出し時に取得する。


def handle_user_gen_instruction_select(selected_name):
    """テンプレート選択時の処理。"""
    from . import config_manager, gr

    templates = config_manager.CONFIG_GLOBAL.get("user_image_gen_instruction_templates", [])
    for i, t in enumerate(templates):
        if t["name"] == selected_name:
            # 選択中のインデックスを保存
            config_manager.save_config_if_changed("user_image_gen_selected_template_index", i)
            return t["instruction"], t["name"]
    return gr.update(), gr.update()


def handle_user_gen_instruction_save(target_name, instruction):
    """テンプレートの保存処理。"""
    from . import config_manager, gr

    if not target_name:
        return gr.update(), gr.update(), "⚠️ 名前を入力してください。"

    templates = config_manager.CONFIG_GLOBAL.get("user_image_gen_instruction_templates", [])
    new_templates = [t.copy() for t in templates]

    found = False
    for i, t in enumerate(new_templates):
        if t["name"] == target_name:
            new_templates[i]["instruction"] = instruction
            found = True
            break

    if not found:
        new_templates.append({"name": target_name, "instruction": instruction})
        gr.Info(f"テンプレート「{target_name}」を新規作成しました。")
    else:
        gr.Info(f"テンプレート「{target_name}」を更新しました。")

    config_manager.save_config_if_changed("user_image_gen_instruction_templates", new_templates)
    choices = [t["name"] for t in new_templates]
    return gr.update(choices=choices, value=target_name), target_name, ""


def handle_user_gen_instruction_delete(selected_name):
    """テンプレートの削除処理。"""
    from . import config_manager, gr

    templates = config_manager.CONFIG_GLOBAL.get("user_image_gen_instruction_templates", [])
    new_templates = [t for t in templates if t["name"] != selected_name]

    if len(new_templates) == len(templates):
        return gr.update(), gr.update(), gr.update(), "⚠️ 削除対象が見つかりません。"

    config_manager.save_config_if_changed("user_image_gen_instruction_templates", new_templates)
    gr.Info(f"テンプレート「{selected_name}」を削除しました。")

    choices = [t["name"] for t in new_templates]
    new_val = choices[0] if choices else None
    new_instr = new_templates[0]["instruction"] if new_templates else ""
    return gr.update(choices=choices, value=new_val), new_val or "", new_instr, ""
