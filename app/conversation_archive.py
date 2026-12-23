"""ChatGPT・Claude エクスポートの ZIP 展開と JSON 探索。"""

import os
import tempfile
import zipfile


def resolve_export_path(file_path: str, log_prefix: str) -> str:
    """呼び出し元が後で読めるように展開先を残し、失敗時は元のパスを返す。"""
    if not file_path.lower().endswith(".zip"):
        return file_path

    try:
        temp_dir = tempfile.mkdtemp()
        print(f"{log_prefix} Extracting ZIP file to: {temp_dir}")
        with zipfile.ZipFile(file_path, "r") as archive:
            archive.extractall(temp_dir)

        json_path = os.path.join(temp_dir, "conversations.json")
        if os.path.exists(json_path):
            print(f"{log_prefix} Found conversations.json at: {json_path}")
            return json_path

        for root, _, files in os.walk(temp_dir):
            for filename in files:
                if filename.endswith(".json"):
                    path = os.path.join(root, filename)
                    print(f"{log_prefix} conversations.json not found, using alternative JSON: {path}")
                    return path
        print(f"{log_prefix} WARNING: No JSON file found in ZIP.")
    except zipfile.BadZipFile:
        print(f"{log_prefix} Error: File is not a valid ZIP file.")
    except Exception as exc:
        print(f"{log_prefix} Error extracting ZIP: {exc}")
    return file_path
