from functools import wraps
from copy import deepcopy
from pathlib import Path
import hashlib
import json
import math
import os
import uuid
import logging
from typing import Dict, List, Optional

import constants
from file_lock_utils import _atomic_json_write, locked_file

# ロガーの設定
logger = logging.getLogger(__name__)


def build_consumed_item_chat_input(item: Dict, amount: int = 1, *, include_amount: bool = False) -> str:
    """本体とLiteで共用する、アイテム消費後のチャット入力を生成する。"""
    taste = item.get("taste_profile", {}) or {}
    physical = item.get("physical_sensation", {}) or item.get("physical", {}) or {}
    synesthesia = item.get("synesthesia", {}) or {}
    item_name = item.get("name") or "アイテム"
    amount_text = f" を {max(1, int(amount or 1))} 個" if include_amount else " を"

    return (
        f"*{item_name}{amount_text}口に含んだ...*\n"
        f"{item.get('flavor_text', '') or item.get('description', '')}\n\n"
        f"(味覚データ: 甘味{taste.get('sweetness')}, 塩味{taste.get('saltiness')}, "
        f"酸味{taste.get('sourness')}, 苦味{taste.get('bitterness')}, 旨味{taste.get('umami')})\n"
        f"(物理感覚: 温度{physical.get('temperature')}, 渋み{physical.get('astringency')}, "
        f"とろみ{physical.get('viscosity')}, 重み{physical.get('weight')})\n"
        f"(イメージ: 色 {synesthesia.get('color')} / 感情 {synesthesia.get('emotion')} / "
        f"情景 {synesthesia.get('landscape')})"
    )

_FOOD_RECEIPTS = "confirmed_food_uses"
_FOOD_RESERVATIONS = "food_use_reservations"
_MAX_FOOD_RECEIPTS = 2048
_MAX_FOOD_PER_SEND = 8
_RESERVATION_STATES = {"reserved", "confirmed", "cancelled"}
_FOOD_FIELDS = {
    "taste_profile": ("sweetness", "saltiness", "sourness", "bitterness", "umami", "description"),
    "physical_sensation": ("temperature", "astringency", "viscosity", "weight", "texture"),
    "synesthesia": ("color", "emotion", "landscape"),
}


def _item_lock(method):
    @wraps(method)
    def locked(self, *args, **kwargs):
        with locked_file(Path(self.items_dir).resolve() / "inventory"):
            return method(self, *args, **kwargs)
    return locked


def _safe_food_value(value):
    if type(value) is int or (type(value) is float and math.isfinite(value)):
        return value
    if isinstance(value, str):
        # 履歴制御マーカーを模倣できない記号に変え、食材の表現は保持する。
        return " ".join(value.translate(str.maketrans("[]<>", "［］＜＞")).split())[:640]
    return ""


def _food_snapshot(item):
    snapshot = {key: _safe_food_value(item.get(key)) for key in ("name", "flavor_text", "description", "category")}
    for group, keys in {
        "appearance": ("description", "color", "design_detail"),
        "physical": ("texture", "weight", "temperature"),
    }.items():
        source = item.get(group)
        if isinstance(source, dict):
            snapshot[group] = {key: _safe_food_value(source.get(key)) for key in keys if source.get(key) is not None}
    for group, keys in _FOOD_FIELDS.items():
        source = item.get(group) or (item.get("physical") if group == "physical_sensation" else None)
        if isinstance(source, dict):
            snapshot[group] = {key: _safe_food_value(source.get(key)) for key in keys if source.get(key) is not None}
    return snapshot


def _food_receipts(data):
    receipts = data.get(_FOOD_RECEIPTS, {})
    if not isinstance(receipts, dict) or any(not isinstance(row, dict) or "request_id" not in row
                                             or "context" not in row for row in receipts.values()):
        raise ValueError("飲食結果の保存状態を確認できません。")
    return receipts


def _read_item_document(path, *, placed):
    if path.is_symlink() or not path.resolve().is_relative_to(path.parent.parent.resolve()):
        raise ValueError("アイテム記録がルーム外を指しています。")
    key, kind = ("locations", dict) if placed else ("items", list)
    try:
        document = json.loads(path.read_bytes())
    except FileNotFoundError:
        return {key: kind()}
    if not isinstance(document, dict) or not isinstance(document.get(key), kind):
        raise ValueError("アイテムの保存状態を確認できません。")
    return document


def _inventory_directory(root):
    items = root / "items"
    if items.is_symlink():
        raise ValueError("アイテム記録がルーム外を指しています。")
    return items


def _reservation_documents(root):
    items = _inventory_directory(root)
    for name, placed in (("persona_inventory.json", False), ("placed_items.json", True)):
        path = items / name
        yield path, placed, _read_item_document(path, placed=placed)


def _reservations(document):
    records = document.get(_FOOD_RESERVATIONS, {})
    if not isinstance(records, dict):
        raise ValueError("アイテムの取り置き状態を確認できません。")
    for row in records.values():
        if (not isinstance(row, dict) or row.get("state") not in _RESERVATION_STATES
                or not isinstance(row.get("request_id"), str) or not isinstance(row.get("context"), str)
                or type(row.get("count")) is not int or row["count"] < 1):
            raise ValueError("アイテムの取り置き記録を確認できません。")
    return records


def _turn_rows(records, request_id, context):
    return [row for row in records.values() if row["request_id"] == request_id and row["context"] == context]


def _read_uses(root, request_id, context):
    results = []
    for _, placed, document in _reservation_documents(root):
        for row in _turn_rows(_reservations(document), request_id, context):
            if row["state"] == "cancelled":
                continue
            snapshot = row.get("snapshot")
            if not isinstance(snapshot, dict):
                raise ValueError("取り置き時のアイテムを確認できません。")
            results.append({**_food_snapshot(snapshot), "state": row["state"], "count": row["count"]})
        if not placed:
            for row in _turn_rows(_food_receipts(document), request_id, context):
                snapshot = row.get("snapshot")
                if not isinstance(snapshot, dict) or not isinstance(snapshot.get("taste_profile"), dict):
                    raise ValueError("以前の飲食結果を確認できません。")
                results.append({**_food_snapshot(snapshot), "state": "confirmed", "count": 1})
    return results


def read_food_uses(root: Path, request_id: str, context: str) -> list[Dict]:
    """両方の使用元から取り置き・消費済みの使用時データを読む。"""
    items = _inventory_directory(root)
    if not items.exists():
        return []
    with locked_file(items / "inventory"):
        return _read_uses(root, request_id, context)


def read_confirmed_food_uses(root: Path, request_id: str, context: str) -> list[Dict]:
    return [{key: value for key, value in row.items() if key not in {"state", "count"}}
            for row in read_food_uses(root, request_id, context) if row["state"] == "confirmed"]


def pending_food_turns(root: Path, context: str) -> set[str]:
    items = _inventory_directory(root)
    if not items.exists():
        return set()
    with locked_file(items / "inventory"):
        return {row["request_id"] for _, _, document in _reservation_documents(root)
                for row in _reservations(document).values()
                if row["context"] == context and row["state"] == "reserved"}


def _restore_reservation(document, placed, row):
    item = row.get("original")
    if not isinstance(item, dict) or not item.get("id"):
        raise ValueError("取り置き元のアイテムを確認できません。")
    location = row.get("location")
    if placed:
        if not isinstance(location, str) or not isinstance(item.get("placed_at_furniture"), str):
            raise ValueError("取り置き元の配置先を確認できません。")
        stack = document["locations"].setdefault(location, [])
    else:
        stack = document["items"]
    existing = _find_stack(stack, item["id"], item.get("placed_at_furniture") if placed else None)
    if existing is None:
        stack.append({**item, "amount": row["count"]})
    else:
        existing["amount"] += row["count"]


def settle_food_uses(root: Path, request_id: str, context: str, *, confirmed: bool):
    """元の在庫ファイル単位で取り置きを確定または解除する。両操作とも再照合可能。"""
    items = _inventory_directory(root)
    if not items.exists():
        return
    state = "confirmed" if confirmed else "cancelled"
    with locked_file(items / "inventory"):
        documents = [(path, placed, document, _turn_rows(_reservations(document), request_id, context))
                     for path, placed, document in _reservation_documents(root)]
        if any(row["state"] not in {"reserved", state} for _, _, _, rows in documents for row in rows):
            raise ValueError("取り置きの確定と取消が一致しないため保留します。")
        for path, placed, document, rows in documents:
            changed = False
            for row in rows:
                if row["state"] != "reserved":
                    continue
                if not confirmed:
                    _restore_reservation(document, placed, row)
                row["state"] = state
                row.pop("original", None)
                if not confirmed:
                    row.pop("snapshot", None)
                changed = True
            if changed:
                _atomic_json_write(str(path), document, durable=True)


def _find_stack(stack, item_id, furniture):
    return next((row for row in stack if row.get("id") == item_id
                 and (furniture is None or row.get("placed_at_furniture", "") == furniture)), None)


def _consume(document, stack, item_id, amount, *, furniture=None, location=None, recovery=None, root=None):
    if type(amount) is not int or amount < 1:
        return None, False
    if recovery is not None:
        request_id, context = recovery
        records = _reservations(document)
        key = hashlib.sha256(json.dumps([context, request_id, item_id, location, furniture]).encode()).hexdigest()
        previous = records.get(key)
        if previous is not None:
            if previous["count"] != amount or previous["state"] == "cancelled":
                return None, False
            return deepcopy(previous.get("original") or previous["snapshot"]), False
        if location is None:
            legacy_key = hashlib.sha256(json.dumps([context, request_id, item_id]).encode()).hexdigest()
            previous = _food_receipts(document).get(legacy_key)
            if previous is not None:
                return deepcopy(previous["snapshot"]), False

    item = _find_stack(stack, item_id, furniture)
    if item is None or item["amount"] < amount:
        return None, False
    if recovery is not None:
        if len(records) >= _MAX_FOOD_RECEIPTS or len(_read_uses(root, request_id, context)) >= _MAX_FOOD_PER_SEND:
            raise ValueError("このアイテムの取り置きを記録できません。")
        original = deepcopy(item)
        if location is not None:
            original["placed_at_furniture"] = furniture
        records[key] = {"request_id": request_id, "context": context, "location": location,
                        "count": amount, "state": "reserved", "original": original, "snapshot": _food_snapshot(item)}
        document[_FOOD_RESERVATIONS] = records

    item["amount"] -= amount
    if item["amount"] == 0:
        stack.remove(item)
    if location is None:
        if recovery is None:
            item["is_new"] = False
        return {**item, "is_new": False}, True
    result = {**item, "amount": amount, "is_new": False}
    result.pop("placed_at_furniture", None)
    return result, True


class ItemManager:
    """
    アイテムデータ（主に食べ物アイテムシステム）の管理を行うクラス。
    JSONファイルでの永続化、インベントリ操作（追加、消費、譲渡）を提供する。
    """
    def __init__(self, room_name: str):
        self.room_name = room_name
        # アイテム保存用ディレクトリ: characters/<room_name>/items/
        self.items_dir = os.path.join(constants.ROOMS_DIR, room_name, "items")
        self.images_dir = os.path.join(self.items_dir, "images")
        os.makedirs(self.items_dir, exist_ok=True)
        os.makedirs(self.images_dir, exist_ok=True)
        # ユーザー用インベントリファイル
        self.user_inventory_file = os.path.join(self.items_dir, "user_inventory.json")
        # ペルソナ用インベントリファイル
        self.persona_inventory_file = os.path.join(self.items_dir, "persona_inventory.json")
        
        # 初期化時にファイルがなければ空の構造を作成
        with locked_file(Path(self.items_dir).resolve() / "inventory"):
            self._init_inventory_file(self.user_inventory_file)
            self._init_inventory_file(self.persona_inventory_file)

    def _init_inventory_file(self, filepath: str):
        if not os.path.exists(filepath):
            _atomic_json_write(filepath, {"items": []})

    def _load_inventory(self, is_user: bool = True) -> Dict:
        filepath = self.user_inventory_file if is_user else self.persona_inventory_file
        with open(filepath, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        if not isinstance(data, dict) or not isinstance(data.get("items"), list):
            raise ValueError("インベントリの形式を確認できません。")
        return data

    def _save_inventory(self, data: Dict, is_user: bool = True):
        filepath = self.user_inventory_file if is_user else self.persona_inventory_file
        _atomic_json_write(filepath, data, durable=True)

    def has_reserved_item(self, item_id: str) -> bool:
        """Check whether cancelling a pending turn can restore this stack."""
        root = Path(self.items_dir).parent
        with locked_file(Path(self.items_dir).resolve() / "inventory"):
            return any(row["state"] == "reserved" and (row.get("original") or {}).get("id") == item_id
                       for _, _, document in _reservation_documents(root)
                       for row in _reservations(document).values())

    @_item_lock
    def create_item(self, item_data: Dict, is_user_creator: bool = True, image_path: Optional[str] = None, *, remove_image: bool = False, strict_image: bool = False) -> str:
        """
        新しいアイテムを作成、または既存のアイテムを更新し、作成者のインベントリに保存する。
        item_dataには必ず 'name', 'category', 'amount' が含まれていること。
        """
        inventory = self._load_inventory(is_user=is_user_creator)
        
        # IDの決定（既存があればそれを使う、なければ新規発行）
        item_id = item_data.get("id") or str(uuid.uuid4())
        item_data["id"] = item_id
        item_data["creator"] = item_data.get("creator") or ("User" if is_user_creator else "Persona")
        item_data["is_new"] = False # 自分で作った/編集したものは既知

        # 既存アイテムの確認
        existing_idx = next((idx for idx, i in enumerate(inventory.get("items", [])) if i.get("id") == item_id), None)
        
        # 画像の処理と保存
        if image_path and os.path.exists(image_path):
            try:
                import utils
                from PIL import Image
                
                # 画像を軽量化して保存
                with Image.open(image_path) as img:
                    if img.mode != 'RGB' and img.mode != 'RGBA':
                        img = img.convert('RGBA')
                        
                    resized_img = utils.resize_image_for_api(img, max_size=768, return_image=True)
                    if not resized_img: resized_img = img
                        
                    ext = ".png"
                    image_id = uuid.uuid4().hex if strict_image else item_id
                    save_filename = f"{image_id}{ext}"
                    save_path = os.path.join(self.images_dir, save_filename)
                    
                    resized_img.save(save_path, format="PNG", optimize=True)
                    item_data["image_path"] = save_path
            except Exception as e:
                if strict_image:
                    raise
                logger.error(f"アイテム画像保存エラー ({item_id}): {e}")
        elif remove_image:
            item_data.pop("image_path", None)
        elif existing_idx is not None:
             # 新しい画像が指定されていないが、既存アイテムがある場合は画像パスを維持
             old_item = inventory["items"][existing_idx]
             if "image_path" in old_item:
                 item_data["image_path"] = old_item["image_path"]
        
        # 重複チェックと置換（upsert）
        if existing_idx is not None:
            inventory["items"][existing_idx] = item_data
        else:
            inventory["items"].append(item_data)
            
        self._save_inventory(inventory, is_user=is_user_creator)
        return item_id

    def get_inventory(self, is_user: bool = True) -> List[Dict]:
        """指定された側（ユーザーまたはペルソナ）の所持アイテムリストを取得する"""
        try:
            return self._load_inventory(is_user)["items"]
        except (OSError, ValueError) as error:
            logger.error("インベントリ読み込みエラー: %s", error)
            return []

    def get_item(self, item_id: str, is_user: bool = True) -> Optional[Dict]:
        """指定されたIDのアイテムを取得する"""
        inventory = self.get_inventory(is_user)
        for item in inventory:
            if item.get("id") == item_id:
                return item
        return None

    @_item_lock
    def consume_item(self, item_id: str, is_user: bool = True, *, recovery: tuple[str, str] | None = None) -> Optional[Dict]:
        """会話内の使用は、利用可能数と取り置きを同一ファイルで書き換える。"""
        inventory = self._load_inventory(is_user)
        result, changed = _consume(
            inventory, inventory["items"], item_id, 1,
            recovery=recovery if not is_user else None, root=Path(self.items_dir).parent,
        )
        if changed:
            self._save_inventory(inventory, is_user)
        return result

    @_item_lock
    def transfer_item(self, item_id: str, from_user: bool = True) -> bool:
        """
        アイテムを相手に添付（譲渡）する。
        送り主の所持数を1減らし、受取人のインベントリに全データを追加する（最初は情報を秘匿する想定）。
        """
        sender_inventory = self._load_inventory(from_user)
        receiver_inventory = self._load_inventory(not from_user)
        
        target_item = None
        for item in sender_inventory.get("items", []):
            if item.get("id") == item_id:
                target_item = dict(item) # コピーを作成して送る
                
                # 送り主から減算
                item["amount"] -= 1
                if item["amount"] <= 0:
                    sender_inventory["items"].remove(item)
                break
                
        if not target_item:
            logger.warning(f"譲渡対象のアイテムが見つかりません: {item_id}")
            return False
            
        # 受取人側への追加準備
        # 受取人にとっては「貰い物」であり、最初は中身を知らない状態にする
        target_item["amount"] = 1
        target_item["is_new"] = True 
        
        # 既に同じアイテム（ID共通）を持っていればスタックを加算
        existing_item = next((i for i in receiver_inventory.get("items", []) if i.get("id") == target_item["id"]), None)
        if existing_item:
            existing_item["amount"] += 1
            existing_item["is_new"] = True # 新たに貰ったのでNEWフラグを立て直す
        else:
            receiver_inventory["items"].append(target_item)
            
        self._save_inventory(sender_inventory, from_user)
        self._save_inventory(receiver_inventory, not from_user)
        return True

    # --- 拡張機能: 場所への配置と管理 ---

    def _get_placed_items_path(self, room_name: str) -> str:
        """ルーム内の配置アイテム保存パスを取得する"""
        import constants
        # placed_items.jsonもitemsディレクトリ配下にまとめる
        return os.path.join(constants.ROOMS_DIR, room_name, "items", "placed_items.json")

    def _load_placed_items(self, room_name: str) -> Dict:
        """既存ファイルを読み、破損を空の配置と区別する。"""
        return _read_item_document(Path(self._get_placed_items_path(room_name)), placed=True)

    def _save_placed_items(self, room_name: str, data: Dict):
        _atomic_json_write(self._get_placed_items_path(room_name), data, durable=True)

    @_item_lock
    def place_item(self, item_id: str, room_name: str, location_name: str, furniture_name: str = "", amount: int = 1, is_user: bool = True) -> bool:
        """自分の持ち物を場所に置く"""
        inventory = self._load_inventory(is_user)
        placed_data = self._load_placed_items(room_name)
        
        target_item = None
        for item in inventory.get("items", []):
            if item.get("id") == item_id:
                if item["amount"] < amount:
                    return False # 在庫不足
                
                target_item = dict(item)
                item["amount"] -= amount
                if item["amount"] <= 0:
                    inventory["items"].remove(item)
                break
        
        if not target_item:
            return False
            
        target_item["amount"] = amount
        
        if location_name not in placed_data["locations"]:
            placed_data["locations"][location_name] = []
        
        # 家具（コンテナ）情報の付加
        target_item["placed_at_furniture"] = furniture_name
        
        # 既存スタック確認
        existing = next((i for i in placed_data["locations"][location_name] 
                         if i.get("id") == target_item["id"] and i.get("placed_at_furniture") == furniture_name), None)
        if existing:
            existing["amount"] += amount
        else:
            placed_data["locations"][location_name].append(target_item)
            
        self._save_inventory(inventory, is_user)
        self._save_placed_items(room_name, placed_data)
        return True

    @_item_lock
    def pickup_item(self, item_id: str, room_name: str, location_name: str, furniture_name: str = "", amount: int = 1, is_user: bool = True) -> bool:
        """場所にあるアイテムを拾う"""
        placed_data = self._load_placed_items(room_name)
        inventory = self._load_inventory(is_user)
        
        location_items = placed_data["locations"].get(location_name, [])
        target_item = None
        for item in location_items:
            if item.get("id") == item_id and item.get("placed_at_furniture") == furniture_name:
                if item["amount"] < amount:
                    return False # 設置数不足
                
                target_item = dict(item)
                item["amount"] -= amount
                if item["amount"] <= 0:
                    location_items.remove(item)
                break
                
        if not target_item:
            return False
            
        target_item["amount"] = amount
        target_item.pop("placed_at_furniture", None) # 所持品に戻る際は配置場所情報を消す
        
        # 在庫スタック
        existing = next((i for i in inventory.get("items", []) if i.get("id") == target_item["id"]), None)
        if existing:
            existing["amount"] += amount
        else:
            inventory["items"].append(target_item)
            
        self._save_inventory(inventory, is_user)
        self._save_placed_items(room_name, placed_data)
        return True

    def list_placed_items(self, room_name: str, location_name: str) -> List[Dict]:
        """特定の場所に置かれているアイテムのリストを返す"""
        placed_data = self._load_placed_items(room_name)
        return placed_data["locations"].get(location_name, [])

    @_item_lock
    def delete_item(self, item_id: str, is_user: bool = True) -> bool:
        """アイテムを完全に削除する"""
        inventory = self._load_inventory(is_user)
        original_len = len(inventory.get("items", []))
        inventory["items"] = [i for i in inventory.get("items", []) if i.get("id") != item_id]
        
        if len(inventory["items"]) < original_len:
            self._save_inventory(inventory, is_user)
            return True
        return False

    @_item_lock
    def copy_item(self, item_id: str, is_user: bool = True) -> Optional[str]:
        """アイテムをコピーして1つ増やす"""
        inventory = self._load_inventory(is_user)
        target = next((i for i in inventory.get("items", []) if i.get("id") == item_id), None)
        if target:
            new_item = dict(target)
            new_id = str(uuid.uuid4())
            new_item["id"] = new_id
            new_item["amount"] = 1
            new_item["name"] = f"{target['name']} (コピー)"
            inventory["items"].append(new_item)
            self._save_inventory(inventory, is_user)
            return new_id
        return None

    @_item_lock
    def consume_item_at_location(self, item_id: str, room_name: str, location_name: str, furniture_name: str = "",
                                 amount: int = 1, is_user: bool = True, *,
                                 recovery: tuple[str, str] | None = None) -> Optional[Dict]:
        """場所の使用は、取り置き時に元の場所・家具と個数を保持する。"""
        if recovery is not None and self.room_name != room_name:
            raise ValueError("別のルームにアイテムを取り置けません。")
        placed = self._load_placed_items(room_name)
        result, changed = _consume(
            placed, placed["locations"].get(location_name, []), item_id, amount,
            furniture=furniture_name, location=location_name,
            recovery=recovery if not is_user else None, root=Path(self.items_dir).parent,
        )
        if changed:
            self._save_placed_items(room_name, placed)
        return result
