# claude_importer.py

import ijson
import os
import traceback
from typing import Optional, Any, List, Tuple

import zipfile
import tempfile
import room_manager

def resolve_conversations_file_path(file_path: str) -> str:
    """
    ファイルパスを受け取り、ZIPであれば解凍して conversations.json のパスを返す。
    ZIPでない場合はそのまま返す。
    """
    if not file_path.lower().endswith('.zip'):
        return file_path

    try:
        # 解凍先の一時ディレクトリを作成
        temp_dir = tempfile.mkdtemp()
        print(f"[Claude Importer] Extracting ZIP file to: {temp_dir}")
        
        with zipfile.ZipFile(file_path, 'r') as zip_ref:
            zip_ref.extractall(temp_dir)
            
        # conversations.json を探す
        json_path = os.path.join(temp_dir, 'conversations.json')
        if os.path.exists(json_path):
            print(f"[Claude Importer] Found conversations.json at: {json_path}")
            return json_path
            
        # 見つからない場合、ルートにある .json ファイルを探索してみる
        for root, dirs, files in os.walk(temp_dir):
            for file in files:
                if file.endswith('.json'):
                     potential_path = os.path.join(root, file)
                     print(f"[Claude Importer] conversations.json not found, using alternative JSON: {potential_path}")
                     return potential_path
        
        print(f"[Claude Importer] WARNING: No JSON file found in ZIP.")
        return file_path # 失敗したので元のパスを返す
        
    except zipfile.BadZipFile:
        print(f"[Claude Importer] Error: File is not a valid ZIP file.")
        return file_path
    except Exception as e:
        print(f"[Claude Importer] Error extracting ZIP: {e}")
        return file_path


def get_claude_thread_list(file_path: str) -> List[Tuple[str, str]]:
    """
    Claudeのconversations.jsonから、UI表示用の(スレッド名, UUID)のリストを取得する。
    """
    threads = []
    try:
        resolved_path = resolve_conversations_file_path(file_path)
        with open(resolved_path, 'rb') as f:
            for conversation in ijson.items(f, 'item'):
                uuid = conversation.get("uuid")
                name = conversation.get("name")
                if uuid and name:
                    threads.append((name, uuid))
    except Exception as e:
        print(f"[Claude Importer] Error reading or parsing JSON file: {e}")
        traceback.print_exc()
    # 名前でソートして返す
    return sorted(threads, key=lambda x: x[0])

def import_from_claude_export(file_path: str, conversation_uuids: Any, room_name: str, user_display_name: str, *, desktop: bool = False) -> Optional[str]:
    """
    Claudeのエクスポートファイルから指定された会話をインポートし、新しいルームを作成する。
    conversation_uuids: インポートする会話のUUID（単一文字列 または 文字列のリスト）
    """
    
    # UUIDをリスト形式に統一
    target_ids = []
    if isinstance(conversation_uuids, str):
        target_ids.append(conversation_uuids)
    elif isinstance(conversation_uuids, list):
        target_ids.extend(conversation_uuids)
    else:
         print(f"[Claude Importer] ERROR: Invalid conversation_uuids type: {type(conversation_uuids)}")
         return None

    print(f"--- [Claude Importer] Starting import for {len(target_ids)} conversations. ---")

    try:
        resolved_path = resolve_conversations_file_path(file_path)
        
        # 1. 指定された会話データをファイルから収集
        collected_conversations = {}
        original_name = "N/A"
        
        with open(resolved_path, 'rb') as f:
            for conversation in ijson.items(f, 'item'):
                uuid = conversation.get("uuid")
                if uuid in target_ids:
                    collected_conversations[uuid] = conversation
                    if original_name == "N/A":
                        original_name = conversation.get("name", "N/A")
        
        if not collected_conversations:
             print(f"[Claude Importer] ERROR: None of the specified conversations found in '{file_path}'.")
             return None

        # 2. メッセージを収集 (ターゲットID順に結合)
        all_messages = []
        for uuid in target_ids:
            if uuid not in collected_conversations:
                print(f"[Claude Importer] WARNING: Conversation '{uuid}' not found. Skipping.")
                continue
                
            conv_data = collected_conversations[uuid]
            messages = conv_data.get("chat_messages", [])
            if messages:
                # 必要ならタイムスタンプでソートするが、Claudeのエクスポートは通常時系列順
                all_messages.extend(messages)
            
        if not all_messages:
            print(f"[Claude Importer] ERROR: No messages found in any of the specified conversations.")
            return None

        # 3. ログ形式への変換
        log_entries = []
        for message in all_messages:
            sender = message.get("sender")
            text_content = message.get("text", "").strip()
            if not text_content:
                continue

            # (必要であれば) created_at を見て日付行を入れることも検討できるが、
            # Claude JSONの created_at は "2023-10-27T10:00:00.000000Z" 形式など
            # 今回はシンプルに結合する
            
            if sender == "human":
                log_entries.append(("user", text_content))
            elif sender == "assistant":
                log_entries.append(("agent", text_content))

        description = f"Claudeからインポートされた会話ログです。\nOriginal Name: {original_name}"
        if len(target_ids) > 1:
            description += f" (+{len(target_ids)-1} threads)"
        return room_manager.save_imported_room(room_name, user_display_name, description, log_entries, desktop=desktop)

    except Exception as e:
        if desktop:
            raise
        print(f"[Claude Importer] An unexpected error occurred during import: {e}")
        traceback.print_exc()
        return None
