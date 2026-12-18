# tools/developer_tools.py
import os
from langchain_core.tools import tool
from pathlib import Path
from project_read_policy import authorize, open_verified, visible_path

@tool
def list_project_files(room_name: str, depth: int = 2) -> str:
    """
    指定されたプロジェクトフォルダ（root_path）内のファイルとディレクトリをリストアップします。
    設定された除外リストに従ってフィルタリングされます。
    room_name: 実行中のルーム名（設定取得用）
    depth: 探索する階層の深さ（デフォルト2）
    """
    try:
        root_path, explorer, _ = authorize(room_name, "list_project_files")
    except (ValueError, OSError, RuntimeError) as exc:
        return f"【エラー】{exc}"

    result = [f"【プロジェクトファイル一覧: {root_path} (深さ: {depth})】"]
    
    try:
        for root, dirs, files in os.walk(root_path):
            # 現在の深さを計算
            rel_dir = os.path.relpath(root, root_path)
            current_depth = 0 if rel_dir == "." else len(rel_dir.split(os.sep))
            
            if current_depth >= depth:
                del dirs[:] # これ以上深く探索しない
                continue

            # 除外ディレクトリをフィルタリング
            dirs[:] = [d for d in dirs if visible_path(root_path, explorer, Path(root) / d)]
            
            indent = "  " * current_depth
            if rel_dir != ".":
                result.append(f"{indent}📁 {os.path.basename(root)}/")
            
            for file in files:
                file_path = os.path.join(root, file)
                if visible_path(root_path, explorer, Path(file_path)):
                    result.append(f"{indent}  📄 {file}")
                    
        return "\n".join(result)
    except Exception as e:
        return f"【エラー】ファイル一覧の取得中にエラーが発生しました: {e}"

@tool
def read_project_file(room_name: str, relative_path: str, start_line: int = 1, end_line: int = None) -> str:
    """
    指定されたファイルの内容を読み取ります。
    start_line: 読み取り開始行（1始まり、デフォルト1）
    end_line: 読み取り終了行（デフォルト最後まで）
    ※大きなファイルは Antigravity のように数回に分けて読むのが賢明です。
    """
    try:
        root_path, explorer, full_path = authorize(room_name, "read_project_file", relative_path)
        with open_verified(root_path, explorer, full_path) as f:
            all_lines = f.readlines()
            
        total_lines = len(all_lines)
        start = max(1, start_line)
        end = end_line if end_line is not None else total_lines
        end = min(end, total_lines)
        
        if start > total_lines:
            return f"【エラー】開始行({start})がファイルの合計行数({total_lines})を超えています。"
            
        if start > end:
            return f"【エラー】開始行({start})は終了行({end})以下である必要があります。"

        selected_lines = all_lines[start-1:end]
        
        # 行番号を付与
        output_lines = []
        for i, line in enumerate(selected_lines):
            line_num = start + i
            output_lines.append(f"{line_num:4}: {line.rstrip()}")
            
        content = "\n".join(output_lines)
        
        header = f"【ファイル内容: {relative_path} (L{start}-L{end} / 全{total_lines}行)】\n"
        footer = ""
        if end < total_lines:
            footer = f"\n\n... (L{end+1}以降も続きがあります。続きが必要な場合は read_project_file で start_line={end+1} を指定してください)"
            
        # あまりに巨大な場合の最終防衛（基本は行数指定でコントロールさせる）
        if len(content) > 15000:
            content = content[:15000] + "\n... (一度に読み取る文字数が上限を超えたため、切り詰められました。より狭い行範囲を指定してください)"

        return f"{header}\n{content}{footer}"
    except Exception as e:
        return f"【エラー】ファイルの読み取り中にエラーが発生しました: {e}"
