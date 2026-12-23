"""委任リクエストと成果物の検証・整形。"""

from __future__ import annotations

import re


def _extract_report_sources(text: str) -> str:
    """レポート本文の末尾にある出典/参考リンクの節を抜き出す（無ければ空文字）。"""
    if not text:
        return ""
    lines = text.splitlines()
    markers = ("出典", "参考", "ソース", "sources", "references", "reference")
    start = None
    for idx, line in enumerate(lines):
        stripped = line.strip().lstrip("#").strip().lower()
        if stripped.startswith(markers):
            start = idx
            break
    if start is None:
        return ""
    section = "\n".join(lines[start:]).strip()
    if len(section) > 2000:
        section = section[:2000] + "\n…（出典一覧は省略）"
    return section


def _build_research_note_entry(task: dict, gist: str, sources: str, report_path: str | None,
                               full_text: str | None) -> str:
    """研究ノートへ追記する 1 エントリのテキストを組み立てる。"""
    task_kind = str(task.get("task_kind") or "delegation").strip() or "delegation"
    parts = [
        f"## 📥 リサーチ取り込み（委任 `{task.get('id')}` / 種別: {task_kind}）",
        f"- 取り込み元: 委任タスク `{task.get('id')}`",
    ]
    if report_path:
        parts.append(f"- 全文: `{report_path}`")
    parts.append("\n### 要点")
    parts.append(gist or "(要点の記載なし)")
    if sources:
        parts.append("\n### 出典")
        parts.append(sources)
    if full_text:
        parts.append("\n### 取り込んだレポート全文")
        parts.append(full_text)
    return "\n".join(parts)


def _research_note_shared_message(task: dict) -> str:
    already = ((task.get("metadata") or {}).get("shared_results") or {}).get("research_notes")
    if not already:
        return ""
    return (
        f"【すでに共有済みです】このタスクの結果は {already} に研究ノートへ取り込み済みです。"
        "重複を避けるため再取り込みはしません。全文は `read_agent_task_report` で読めます。"
    )


def _extract_path(value: str) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    match = re.search(r"\[(?:VIEW_IMAGE|Generated Image):\s*(.+?)\]", text)
    return match.group(1).strip() if match else text


def _format_playbooks(catalog):
    if not catalog:
        return (
            "【委任エージェントの playbook 目次】\n"
            "現在登録されている playbook はありません（汎用の進め方で委任されます）。"
        )
    lines = [
        "【委任エージェントの playbook 目次】",
        "実行役エージェントは、依頼の種類に応じて下記の確立した進め方を自動で踏まえます。",
        "依頼内容がどれかに当てはまるなら、その種類で委任すると型に乗れます。\n",
    ]
    for item in catalog:
        summary = item.get("summary") or ""
        applies = item.get("applies_when") or ""
        lines.append(f"■ {item.get('title')}（{item.get('id')}）")
        if summary:
            lines.append(f"  - {summary}")
        if applies:
            lines.append(f"  - 役立つ場面: {applies}")
    return "\n".join(lines)


def _format_roles(catalog):
    if not catalog:
        return (
            "【委任エージェントの役割（ロール）目次】\n"
            "現在登録されている役割はありません（役割なしの汎用で委任されます）。"
        )
    lines = [
        "【委任エージェントの役割（ロール）目次】",
        "委任ツールの role 引数にIDを渡すと、その役割の装備一式が自動で乗ります（明示引数が優先）。\n",
    ]
    for item in catalog:
        summary = item.get("summary") or ""
        equipment = item.get("equipment") or ""
        lines.append(f"■ {item.get('title')}（{item.get('id')}）")
        if summary:
            lines.append(f"  - {summary}")
        if equipment:
            lines.append(f"  - 装備: {equipment}")
    return "\n".join(lines)


def _research_request(topic, depth, expected_output):
    depth_norm = str(depth or "standard").strip().lower()
    source_guidance = {
        "quick": "少なくとも2〜3個の信頼できるソースに当たってください。",
        "standard": "少なくとも3〜5個の信頼できるソースに当たり、相互に裏取りしてください。",
        "deep": "できるだけ多角的に、5個以上の信頼できるソースに当たり、相互に裏取りしてください。",
    }.get(depth_norm, "少なくとも3〜5個の信頼できるソースに当たり、相互に裏取りしてください。")

    task_description = (
        f"次のテーマについてディープリサーチを行ってください：\n{topic}\n\n"
        "進め方：\n"
        "1. テーマを複数の観点・サブ問いに分解する。\n"
        "2. WebSearch で複数の検索クエリを使い、WebFetch で各ソースの本文を読む。"
        f"{source_guidance}\n"
        "3. 情報が食い違う場合は明示し、確度の高い結論と未確定の点を分けて整理する。\n"
        "4. 結果を出典つきの構造化レポート（要点サマリ → 詳細 → 出典リンク一覧）にまとめ、"
        "ワークスペース直下に `research_report.md` として保存する。\n"
        "5. 推測と事実を区別し、出典のない断定は避ける。"
    )
    expected = expected_output.strip() or (
        "research_report.md に保存した出典つきレポートと、その要点の3〜5行の要約。"
    )
    return depth_norm, task_description, expected


def _format_task_status(task: dict) -> str:
    lines = [
        "【エージェント委任ステータス】",
        f"- task_id: `{task.get('id')}`",
        f"- status: {task.get('status')}",
        f"- permission_tier: {task.get('permission_tier')}",
        f"- workspace: {task.get('workspace')}",
        f"- created_at: {task.get('created_at')}",
        f"- updated_at: {task.get('updated_at')}",
        f"- log_path: {task.get('log_path')}",
    ]
    if task.get("status") == "needs_clarification":
        lines.append("\n## 確認が必要\n依頼範囲がワークスペース外を含む可能性があります。ユーザーに範囲の限定、ワークスペース変更、または中止を確認してください。")
    if task.get("summary"):
        lines.append(
            "\n## 作業要約\n"
            + str(task.get("summary"))
        )
    if task.get("error"):
        lines.append("\n## エラー\n" + str(task.get("error")))
    if task.get("triggered_by") == "atelier" and task.get("status") in ("done", "partial"):
        lines.append(
            "\n## 次のおすすめ\n"
            "アトリエ制作タスクです。アプリを作成・修正した場合は `preview_atelier_app`"
            "（app_name は workspace/apps/ のフォルダ名）で実際にブラウザで開き、"
            "スクリーンショットとコンソールエラーを自分の目で確認しましょう。"
        )
    metadata = task.get("metadata") or {}
    if metadata.get("total_cost_usd") is not None:
        lines.append(f"\n- total_cost_usd: {metadata.get('total_cost_usd')}")
    if metadata.get("num_turns") is not None:
        lines.append(f"- num_turns: {metadata.get('num_turns')}")
    return "\n".join(lines)


def _format_task_report(task, path, text):
    if not text:
        return (
            "【成果物が見つかりません】このタスクにはまだ読み出せるレポート本文がありません"
            f"（status: {task.get('status')}）。"
            "未完了なら `check_agent_task_status`（ID不要）で進捗を確認してください。"
        )
    return (
        "【委任タスクの成果（本文）】\n"
        f"- task_id: `{task.get('id')}`\n"
        f"- ファイル: `{path}`\n\n"
        f"{text}"
    )


def _format_started_task(task):
    return (
        "【エージェント委任を開始しました】\n"
        f"- task_id: `{task['id']}`\n"
        f"- status: {task['status']}\n"
        f"- workspace: {task['workspace']}\n"
        "会話はブロックされません。進捗は `check_agent_task_status`（ID不要）で確認できます。"
    )


def _task_room_error(task, room_name):
    if task.get("room_name") and task.get("room_name") != room_name:
        return "【エラー】このタスクIDは現在のルームの委任タスクではありません。"
    return None
