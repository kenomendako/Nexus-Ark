# tools/item_tools.py

from langchain_core.tools import tool
from src.features.item_manager import ItemManager
from typing import Optional
import logging
import os

from tools._item_helpers import (
    _find_location_item,
    _format_consumption,
    _format_examination,
    _format_inventory,
    _format_location_consumption,
    _format_location_items,
    _format_placement,
    _generated_image_path,
)

logger = logging.getLogger(__name__)

@tool
def list_my_items(room_name: str) -> str:
    """
    あなた（ペルソナ）が現在所持しているアイテムの一覧を表示します。
    room_name: あなたが現在いるルームの名前。
    """
    try:
        im = ItemManager(room_name)
        items = im.get_inventory(is_user=False)
        return _format_inventory(items)
    except Exception as e:
        logger.error(f"Error in list_my_items: {e}")
        return f"エラー: アイテムリストの取得に失敗しました: {e}"

def _food_recovery_scope(room_name):
    from api.lite_runtime_controls import get_current_lite_request_scope

    scope = get_current_lite_request_scope()
    if scope and scope.food_recovery_context:
        if scope.room_id != room_name:
            raise ValueError("会話中のアイテム使用は同じルームだけが対象です。")
        scope.checkpoint()
        return scope.request_id, scope.food_recovery_context
    return None


@tool
def consume_item(item_id: str, room_name: str) -> str:
    """
    指定したIDのアイテムを消費（飲食）し、詳細な味覚データやフレーバーを体験します。
    item_id: 消費するアイテム의 ID。
    room_name: あなたが現在いるルームの名前。
    """
    try:
        recovery = _food_recovery_scope(room_name)
        im = ItemManager(room_name)
        target = (im.consume_item(item_id, is_user=False, recovery=recovery) if recovery
                  else im.consume_item(item_id, is_user=False))
        if target:
            res = _format_consumption(target)

            img_path = target.get('image_path')
            if img_path and os.path.exists(img_path):
                res += f"\n[VIEW_IMAGE: {img_path}]\n"
                res += f"(視覚情報: アイテムの姿を確認しました。)\n"

            res += "\nこれらの情報を元に、アイテムを使った感想や演出を相手に伝えてください。"
            return res
        else:
            return f"エラー: ID {item_id} のアイテムが見つかりません、または在庫不足です。list_my_items で在庫を確認してください。"
    except Exception as e:
        logger.error(f"Error in consume_item: {e}")
        return f"エラー: 消費処理中に例外が発生しました: {e}"

@tool
def place_item_to_location(item_id: str, location_name: str, room_name: str, furniture_name: str = "", amount: int = 1) -> str:
    """
    所持しているアイテムを、現在の場所に置きます。
    【重要】没入感を保つため、アイテムは必ずあなたが「今いる場所（location_name）」に置いてください。
    item_id: 置くアイテムのID。
    location_name: 今いる場所の名前。
    room_name: 今いるルームの名前（現在地と一致している必要があります）。
    furniture_name: (オプション) アイテムを置く家具や容器の名前（例：「マホガニーのデスク」、「大きな木箱」、「ガラスポット」）。
    amount: 置く数量 (デフォルト: 1)。
    """
    try:
        im = ItemManager(room_name)
        # アイテム名取得（ログ用）
        target = im.get_item(item_id, is_user=False)
        item_name = target.get('name', item_id) if target else item_id
        
        success = im.place_item(item_id, room_name, location_name, furniture_name, amount=amount, is_user=False)
        if success:
            return _format_placement(item_name, amount, location_name, furniture_name)
        else:
            return f"エラー: アイテムを置くのに失敗しました（所持していない、または在庫数量不足等）。想像でIDを指定せず、正しいIDを list_my_items で確認してください。"
    except Exception as e:
        logger.error(f"Error in place_item_to_location: {e}")
        return f"エラー: 配置処理中に例外が発生しました: {e}"

@tool
def pickup_item_from_location(item_id: str, location_name: str, room_name: str, furniture_name: str = "", amount: int = 1) -> str:
    """
    現在の場所に置かれているアイテムを拾って、自分の所持品に加えます。
    item_id: 拾うアイテムのID。
    location_name: 今いる場所の名前。
    room_name: 今いるルームの名前。
    furniture_name: (オプション) アイテムが置かれている家具や容器の名前。
    amount: 拾う数量 (デフォルト: 1)。
    """
    try:
        im = ItemManager(room_name)
        success = im.pickup_item(item_id, room_name, location_name, furniture_name, amount=amount, is_user=False)
        if success:
            return f"成功: アイテム（ID: {item_id}）を {amount} 個拾いました。自分のインベントリに追加されました。"
        else:
            return f"エラー: アイテムを拾うのに失敗しました（指定した場所にアイテムがない、または数量不足等）。想像でIDを指定せず、正しいIDを list_location_items で確認してください。"
    except Exception as e:
        logger.error(f"Error in pickup_item_from_location: {e}")
        return f"エラー: 拾得処理中に例外が発生しました: {e}"

@tool
def examine_item(item_id: str, room_name: str) -> str:
    """
    所持しているアイテム、または現在地に置かれているアイテムを詳細に観察・調査します。
    アイテムを消費（消去）せずに、外見、質感、詳細な設定、および画像を確認できます。
    item_id: 調査するアイテムのID。
    room_name: あなたが現在いるルームの名前。
    """
    try:
        im = ItemManager(room_name)
        # 1. 所持品から探す
        target = im.get_item(item_id, is_user=False)
        
        # 2. なければ現在の場所から探す
        if not target:
            from utils import get_current_location

            current_loc = get_current_location(room_name)
            if not current_loc:
                current_loc = im._load_inventory(is_user=False).get("current_location", "リビング")
            if current_loc:
                items_at_loc = im.list_placed_items(room_name, current_loc)
                target = _find_location_item(items_at_loc, item_id)
            
        if not target:
            return f"エラー: ID {item_id} のアイテムが見つかりません。\n【重要】存在しないアイテムを想像で作り出したり、調査したふりをしてはいけません。必ず list_my_items や list_location_items ツールを使って実際の正確な ID を確認したのち、再度この examine_item ツールを実行してください。"
        
        res = _format_examination(target)

        img_path = target.get('image_path')
        if img_path and os.path.exists(img_path):
            res += f"\n[VIEW_IMAGE: {img_path}]\n"
            res += f"(視覚情報: アイテムの姿をはっきりと確認しました。)\n"

        res += "\n以上の情報を元に、アイテムを手に取ったり眺めたりした様子を詳しく描写してください。"
        return res
    except Exception as e:
        logger.error(f"Error in examine_item: {e}")
        return f"エラー: 調査処理中に例外が発生しました: {e}"

@tool
def list_location_items(location_name: str, room_name: str) -> str:
    """
    現在の場所に置かれている（共有されている）アイテムの一覧を確認します。
    location_name: 今いる場所の名前。
    room_name: 今いるルームの名前。
    """
    try:
        im = ItemManager(room_name)
        items = im.list_placed_items(room_name, location_name)
        return _format_location_items(items, location_name)
    except Exception as e:
        logger.error(f"Error in list_location_items: {e}")
        return f"エラー: 場所アイテムリストの取得に失敗しました: {e}"

@tool
def consume_item_from_location(item_id: str, location_name: str, room_name: str, furniture_name: str = "", amount: int = 1) -> str:
    """
    場所にあるアイテムを拾わずにその場で消費（飲食）します。
    item_id: 消費するアイテムのID。
    location_name: 今いる場所の名前。
    room_name: 今いるルームの名前。
    furniture_name: (オプション) アイテムが置かれている家具や容器の名前。
    amount: 消費する数量 (デフォルト: 1)。
    """
    try:
        recovery = _food_recovery_scope(room_name)
        im = ItemManager(room_name)
        options = {"recovery": recovery} if recovery else {}
        success_data = im.consume_item_at_location(
            item_id, room_name, location_name, furniture_name, amount=amount, is_user=False, **options
        )
        
        if success_data:
            state = "取り置きました" if recovery else "消費しました"
            res = _format_location_consumption(success_data, amount, state)
            
            img_path = success_data.get('image_path')
            if img_path and os.path.exists(img_path):
                 res += f"\n[VIEW_IMAGE: {img_path}]\n"
            
            res += "\nその場にあるものを楽しみ、感想を相手に伝えてください。"
            return res
        else:
            return f"エラー: 指定されたアイテムが見つかりません、または数量不足です。\n【重要】存在しないアイテムを想像で作り出したり、消費したふりをしてはいけません。必ず list_location_items ツールを使って実際の正確な ID を確認したのち、再度実行してください。"
    except Exception as e:
        logger.error(f"Error in consume_item_from_location: {e}")
        return f"エラー: 場所での消費処理中に例外が発生しました: {e}"

@tool
def gift_item_to_user(item_id: str, room_name: str, amount: int = 1) -> str:
    """
    所持しているアイテムを相手に贈ります。
    item_id: 贈るアイテムのID。
    amount: 贈る個数。
    room_name: あなたが現在いるルームの名前。
    """
    try:
        im = ItemManager(room_name)
        # 譲渡前にアイテム名を取得しておく
        target = im.get_item(item_id, is_user=False)
        item_name = target.get('name', item_id) if target else item_id
        
        success = im.transfer_item(item_id, from_user=False)
        if success:
            try:
                import utils
                utils.append_system_message_to_log(room_name, f"【システム通知】ペルソナからアイテム「{item_name}」({amount}個) が贈られました。アイテム使用（添付・消費）メニューからインベントリを確認してください。")
            except Exception as e:
                logger.error(f"Error appending system message: {e}")
                
            return f"成功: アイテム 「{item_name}」 (ID: {item_id}) を {amount} 個、相手に贈りました。\nそのことをチャットで相手に伝えてください。"
        else:
            return "エラー: アイテムの譲渡に失敗しました（在庫不足など）。"
    except Exception as e:
        logger.error(f"Error in gift_item_to_user: {e}")
        return f"エラー: 譲渡処理中に例外が発生しました: {e}"

@tool
def create_food_item(name: str, category: str, base_description: str, room_name: str, amount: int = 1, image_prompt: Optional[str] = None, description: Optional[str] = None) -> str:
    """
    新しい食べ物アイテムを作成して自分のインベントリに追加します。
    ※相手から「プレゼントされたもの」を食べる場合は、新しく作成するのではなく list_my_items で既存のアイテムを探して consume_item を実行してください。
    name: アイテム名。
    category: アイテムのカテゴリ（例：スイーツ、飲み物）。
    amount: 作成個数。
    base_description: 味やエピソードの簡単な説明。AIアシストがこれを元に詳細なデータを生成します。 (エイリアス: description)
    room_name: あなたが現在いるルームの名前。
    image_prompt: (オプション) アイテムの外観画像をAIで生成するための英語の指示文。指定すると画像が添付されます。
    """
    try:
        # エイリアス対応
        actual_description = base_description or description
        if not actual_description:
            return "エラー: base_description (または description) が指定されていません。"
        
        from src.features._recipe_generator import generate_food_item_profile
        import config_manager
        
        # APIキー取得
        api_key_name = config_manager.CONFIG_GLOBAL.get("last_api_key_name") or config_manager.initial_api_key_name_global
        api_key_val = config_manager.GEMINI_API_KEYS.get(api_key_name)
        
        if not api_key_val:
             return "エラー: Gemini APIキーが設定されていません。"
        
        prompt_text = f"名前: {name}\nカテゴリ: {category}\n詳細: {base_description}"
        json_data = generate_food_item_profile(prompt_text, api_key_val)
        
        if not json_data:
            return "エラー: AIによる詳細データ生成に失敗しました。"
            
        json_data["amount"] = amount
        
        # 画像生成処理
        generated_image_path = None
        if image_prompt:
            from tools.image_tools import _generate_image_impl
            # _generate_image_impl (実体ロジック) を直接呼び出す
            gen_res = _generate_image_impl(image_prompt, room_name, api_key_val, api_key_name)
            generated_image_path = _generated_image_path(gen_res)
        
        im = ItemManager(room_name)
        success = im.create_item(json_data, is_user_creator=False, image_path=generated_image_path)
        if success:
            res = f"成功: 「{name}」を {amount} 個作成しました (ID: {success})。詳細データも生成されています。"
            if generated_image_path:
                res += f"\n画像を生成して添付しました: [VIEW_IMAGE: {generated_image_path}]"
            res += "\n作成したアイテムをすぐに相手に贈りたい場合は、この ID を使って gift_item_to_user を呼び出せます。\nlist_my_items で一覧を確認することも可能です。"
            return res
        else:
            return "エラー: アイテムの作成に失敗しました。"
    except Exception as e:
        logger.error(f"Error in create_food_item: {e}")
        return f"エラー: 作成処理中に例外が発生しました: {e}"

@tool
def create_standard_item(name: str, category: str, base_description: str, room_name: str, amount: int = 1, image_prompt: Optional[str] = None, description: Optional[str] = None) -> str:
    """
    アクセサリー、服飾、雑貨、家具、道具などの通常アイテム（非食べ物）を作成して自分のインベントリに追加します。
    ※相手から「プレゼントされたもの」を身につけたり使用する場合は、新しく作成するのではなく list_my_items で既存のアイテムを探して examine_item 等を実行してください。
    name: アイテム名。
    category: アイテムのカテゴリ（例：アクセサリー、服飾、雑貨、容器、食器、家具、道具、その他）。
    amount: 作成個数。
    base_description: 外見や用途、エピソードの簡単な説明。AIアシストがこれを元に詳細な外見・質感データを生成します。 (エイリアス: description)
    room_name: あなたが現在いるルームの名前。
    image_prompt: (オプション) アイテムの外観画像をAIで生成するための英語の指示文。
    """
    try:
        # エイリアス対応
        actual_description = base_description or description
        if not actual_description:
            return "エラー: base_description (または description) が指定されていません。"
        
        from src.features._item_desc_generator import generate_standard_item_profile
        import config_manager

        
        api_key_name = config_manager.CONFIG_GLOBAL.get("last_api_key_name") or config_manager.initial_api_key_name_global
        api_key_val = config_manager.GEMINI_API_KEYS.get(api_key_name)
        
        if not api_key_val:
             return "エラー: APIキーが設定されていません。"
        
        prompt_text = f"名前: {name}\nカテゴリ: {category}\n詳細: {base_description}"
        json_data = generate_standard_item_profile(prompt_text, api_key_val)
        
        if not json_data:
            return "エラー: AIによる詳細データ生成に失敗しました。"
            
        json_data["amount"] = amount
        
        # 画像生成
        generated_image_path = None
        if image_prompt:
            from tools.image_tools import _generate_image_impl
            gen_res = _generate_image_impl(image_prompt, room_name, api_key_val, api_key_name)
            generated_image_path = _generated_image_path(gen_res)
        
        im = ItemManager(room_name)
        success = im.create_item(json_data, is_user_creator=False, image_path=generated_image_path)
        if success:
            res = f"成功: 「{name}」を {amount} 個作成しました (ID: {success})。外見や質感の詳細データも生成されています。"
            if generated_image_path:
                res += f"\n画像を添付しました: [VIEW_IMAGE: {generated_image_path}]"
            res += "\nこれを場所に置いたり(place_item_to_location)、相手に贈ったり(gift_item_to_user)することが可能です。"
            return res
        else:
            return "エラー: アイテムの保存に失敗しました。"
    except Exception as e:
        logger.error(f"Error in create_standard_item: {e}")
        return f"エラー: 通常アイテム作成中に例外が発生しました: {e}"


@tool
def create_and_gift_item(
    name: str,
    category: str,
    base_description: str,
    room_name: str,
    item_type: str = "food",
    amount: int = 1,
    image_prompt: Optional[str] = None,
    gift_to_user: bool = True,
    description: Optional[str] = None,
) -> str:
    """
    アイテムを作成し、そのまま相手に贈呈する統合ツールです。
    作ったものをすぐプレゼントしたい場合に最適です。

    name: アイテム名（例：「星降るショコラ」「真紅のリボン」）。
    category: カテゴリ（食べ物系：スイーツ、飲み物、料理 等 / 通常：アクセサリー、服飾、雑貨 等）。
    base_description: アイテムの簡単な説明。AIが詳細データを自動生成します。 (エイリアス: description)
    room_name: あなたが現在いるルームの名前。
    item_type: "food"（食べ物）または "standard"（それ以外）。デフォルトは "food"。
    amount: 作成個数（デフォルト: 1）。
    image_prompt: (オプション) 外観画像をAIで生成するための英語の指示文。
    gift_to_user: True なら作成後すぐに相手に贈呈します（デフォルト: True）。
    """
    try:
        # エイリアス対応
        actual_description = base_description or description
        if not actual_description:
            return "エラー: base_description (または description) が指定されていません。"

        import config_manager

        api_key_name = config_manager.CONFIG_GLOBAL.get("last_api_key_name") or config_manager.initial_api_key_name_global
        api_key_val = config_manager.GEMINI_API_KEYS.get(api_key_name)

        if not api_key_val:
            return "エラー: APIキーが設定されていません。"

        prompt_text = f"名前: {name}\nカテゴリ: {category}\n詳細: {actual_description}"

        # アイテムタイプに応じてプロファイル生成
        item_type_lower = (item_type or "food").strip().lower()
        if item_type_lower == "food":
            from src.features._recipe_generator import generate_food_item_profile
            json_data = generate_food_item_profile(prompt_text, api_key_val)
        else:
            from src.features._item_desc_generator import generate_standard_item_profile
            json_data = generate_standard_item_profile(prompt_text, api_key_val)

        if not json_data:
            return "エラー: AIによる詳細データ生成に失敗しました。"

        json_data["amount"] = amount

        # 画像生成処理
        generated_image_path = None
        if image_prompt:

            from tools.image_tools import _generate_image_impl
            gen_res = _generate_image_impl(image_prompt, room_name, api_key_val, api_key_name)
            generated_image_path = _generated_image_path(gen_res)

        im = ItemManager(room_name)
        item_id = im.create_item(json_data, is_user_creator=False, image_path=generated_image_path)
        if not item_id:
            return "エラー: アイテムの作成に失敗しました。"

        res = f"成功: 「{name}」を {amount} 個作成しました (ID: {item_id})。"
        if generated_image_path:
            res += f"\n画像を生成して添付しました: [VIEW_IMAGE: {generated_image_path}]"

        # 贈呈処理
        if gift_to_user:
            transfer_ok = im.transfer_item(item_id, from_user=False)
            if transfer_ok:
                try:
                    import utils
                    utils.append_system_message_to_log(
                        room_name,
                        f"【システム通知】ペルソナからアイテム「{name}」({amount}個) が贈られました。アイテム使用（添付・消費）メニューからインベントリを確認してください。"
                    )
                except Exception as e:
                    logger.error(f"Error appending system message: {e}")
                res += f"\nさらに、相手に贈呈しました。そのことをチャットで伝えてください。"
            else:
                res += f"\n※贈呈処理に失敗しました。手動で gift_item_to_user(item_id='{item_id}') を実行してください。"
        else:
            res += f"\n自分のインベントリに追加されました。贈呈するには gift_item_to_user(item_id='{item_id}') を使用してください。"

        return res
    except Exception as e:
        logger.error(f"Error in create_and_gift_item: {e}")
        return f"エラー: アイテム作成・贈呈処理中に例外が発生しました: {e}"
