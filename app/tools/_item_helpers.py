"""アイテムの検索、表示と生成結果の解析。"""

import re


def _format_inventory(items):
    if not items:
        return "所持しているアイテムはありません。"

    res = "現在の所持アイテム一覧:\n"
    for it in items:
        state = "(未開封/NEW)" if it.get("is_new") else ""
        res += f"- {it.get('name')} (ID: {it.get('id')}) x{it.get('amount')} {state}\n"
    return res


def _taste_details(target):
    taste = target.get('taste_profile', {})
    phys = target.get('physical_sensation', {}) or target.get('physical', {})
    syn = target.get('synesthesia', {})
    res = f"--- 味覚詳細 ---\n"
    res += f"甘味:{taste.get('sweetness')} 塩味:{taste.get('saltiness')} 酸味:{taste.get('sourness')} 苦味:{taste.get('bitterness')} 旨味:{taste.get('umami')}\n"
    res += f"説明: {taste.get('description', '')}\n\n"
    res += f"--- 物理・共感覚 ---\n"
    res += f"感触: 温度({phys.get('temperature')}), 渋み({phys.get('astringency')}), とろみ({phys.get('viscosity')}), 重み({phys.get('weight')}), 食感({phys.get('texture')})\n"
    res += f"共感覚: 色({syn.get('color')}), 感情({syn.get('emotion')}), 風景({syn.get('landscape')})\n"
    return res


def _format_consumption(target):
    res = f"【アイテム使用: {target.get('name')}】\n"
    res += f"フレーバー記述: {target.get('flavor_text', '')}\n\n"

    # 食べ物アイテム（味覚データあり）の場合
    if "taste_profile" in target:
        res += _taste_details(target)

    # 通常アイテム（外見・質感データあり）の場合
    else:
        app = target.get("appearance", {})
        phys = target.get("physical", {})
        res += f"--- 外見詳細 ---\n"
        res += f"特徴: {app.get('description', '')}\n"
        res += f"色調: {app.get('color', '')} / 意匠: {app.get('design_detail', '')}\n\n"
        res += f"--- 質感・重さ ---\n"
        res += f"手触り: {phys.get('texture', '')}\n"
        res += f"重量感: {phys.get('weight', '')} / 温度感: {phys.get('temperature', '')}\n"
    return res


def _format_placement(item_name, amount, location_name, furniture_name):
    place_str = f"「{location_name}」"
    if furniture_name:
        place_str += f"の「{furniture_name}」"
    return f"成功: アイテム「{item_name}」を {amount} 個、{place_str}に置きました。これは共有アイテムとなり、相手も拾ったり使ったりできます。"


def _find_location_item(items, item_id):
    return next((item for item in items if item["id"] == item_id), None)


def _format_examination(target):
    res = f"【アイテム調査: {target.get('name')}】\n"
    res += f"カテゴリ: {target.get('category')}\n"
    res += f"説明: {target.get('description', '')}\n"
    res += f"フレーバー: {target.get('flavor_text', '')}\n\n"

    # 食べ物・味覚データ
    if "taste_profile" in target:
        taste = target.get('taste_profile', {})
        phys = target.get('physical_sensation', {}) or target.get('physical', {})
        syn = target.get('synesthesia', {})
        res += f"--- 味覚・感覚詳細 ---\n"
        res += f"味覚: 甘({taste.get('sweetness')}) 塩({taste.get('saltiness')}) 酸({taste.get('sourness')}) 苦({taste.get('bitterness')}) 旨({taste.get('umami')})\n"
        res += f"物理感: 温度({phys.get('temperature')}), 質感({phys.get('texture', '')}), 刺激({phys.get('astringency', '')})\n"
        res += f"共感覚: 色({syn.get('color', '')}), 風景({syn.get('landscape', '')})\n\n"

    # 外見・質感データ
    app = target.get("appearance", {})
    phys = target.get("physical", {})
    res += f"--- 外見・質感詳細 ---\n"
    res += f"特徴: {app.get('description', '')}\n"
    res += f"色彩: {app.get('color', '')} / デザイン: {app.get('design_detail', '')}\n"
    res += f"手触り: {phys.get('texture', '')} / 重量: {phys.get('weight', '')}\n"
    return res


def _format_location_items(items, location_name):
    if not items:
        return f"「{location_name}」には置かれているアイテムはありません。"

    res = f"「{location_name}」に置かれているアイテム一覧:\n"
    for it in items:
        furniture = f" [{it.get('placed_at_furniture')}]" if it.get("placed_at_furniture") else ""
        res += f"- {it.get('name')} (ID: {it.get('id')}) x{it.get('amount')}{furniture}\n"
    return res


def _format_location_consumption(success_data, amount, state):
    res = f"【場所で使用: {success_data.get('name')}】を {amount} 個{state}。\n"
    res += f"フレーバー記述: {success_data.get('flavor_text', '')}\n\n"

    # 食べ物アイテムの場合
    if "taste_profile" in success_data:
        res += _taste_details(success_data)

    # 通常アイテムの場合
    else:
        app = success_data.get("appearance", {})
        phys = success_data.get("physical", {})
        res += f"--- 外見・質感 ---\n"
        res += f"特徴: {app.get('description', '')}\n"
        res += f"手触り: {phys.get('texture', '')} / 重量感: {phys.get('weight', '')}\n"
    return res


def _generated_image_path(gen_res):
    if "[Generated Image:" in gen_res:
        match = re.search(r"\[Generated Image: (.*?)\]", gen_res)
        if match:
            return match.group(1).strip()
    return None
