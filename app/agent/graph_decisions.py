"""承認・監査の表示と監督応答の判定。保存やノード遷移は呼び出し側で行う。"""
import json
import re


def _identity_approval_message(request: dict, created: bool) -> str:
    request_id = str(request.get("request_id") or "")
    lead = "【Identity編集提案を保存しました】" if created else "【Identity編集提案は既に承認待ちです】"
    return (
        f"{lead}\n"
        "identity memory（自己同一性・プロフィール基盤の永続記憶）の編集は、"
        "自律行動中はユーザー承認が必要です。\n"
        "提案はMemoryタブの「ペルソナからの編集提案」で承認待ちになりました。"
        "承認されるまでidentity memoryは変更しません。\n"
        f"request_id: {request_id or '未発行'}"
    )


def _identity_backup_fallback(identity_exists: bool) -> str:
    return "既存バックアップと同一内容のため新規バックアップなし" if identity_exists else ""


def _identity_audit_fields(intent: str, status: str, details: str, timeline_id: str) -> dict:
    return dict(
        category="identity_memory",
        action="plan_identity_memory_edit",
        intent=intent,
        status=status,
        details=details,
        related_timeline_id=timeline_id,
    )


def _supervisor_prompt(options, speakers_this_turn, remaining_speakers) -> str:
    options_str = ', '.join(f'"{o}"' for o in options)

    # --- [v19.1] 極限まで厳格化した進行ロジック・プロンプト ---
    return (
        "【最重要指示: あなたの役割】\n"
        "あなたはAIペルソナではなく、チャットシステムのプロトコル制御ロジックです。\n"
        "挨拶、相槌、感想、感情表現、キャラクターとしてのなりきりは一切禁止されています。\n"
        "出力は、次に発言するキャラクターを決定するJSON 1行のみに限定してください。\n\n"
        "【発言権の割り当てアルゴリズム】\n"
        "1. 指定された名前（キャラクター）の中から選ぶこと。\n"
        "2. ユーザー（人間）は絶対に選ばないこと。ユーザーの介入が必要な場合は \"FINISH\" を選ぶこと。\n"
        "3. 同じ人を連続で指名せず、可能な限り「未発言の候補者」から選ぶこと。\n"
        "4. 全員が発言済み（未発言リストが空）の場合は、必ず \"FINISH\" を選ぶこと。\n\n"
        "【現在の発言状況】\n"
        f"- 今ターン発言済み: {speakers_this_turn}\n"
        f"- 未発言の候補者: {remaining_speakers}\n\n"
        f"【指名可能なリスト】: [{options_str}]\n\n"
        '応答形式: {"next_speaker": "名前またはFINISH"}'
    )


def _parse_supervisor_choice(raw_content: str, options: list[str]) -> tuple[str | None, str | None]:
    # --- [v19.2] 超サニタイズ ＆ パース ---
    # 思考タグ除去
    cleaned_content = re.sub(r'\[THOUGHT\].*?\[/THOUGHT\]', '', raw_content, flags=re.DOTALL)
    # HTMLタグ除去
    cleaned_content = re.sub(r'<.*?>', '', cleaned_content, flags=re.DOTALL)

    parse_error = None
    next_speaker = None
    # JSONの波括弧を探す
    json_match = re.search(r"\{.*?\}", cleaned_content, re.DOTALL)
    if json_match:
        try:
            decision = json.loads(json_match.group(0))
            next_speaker = decision.get("next_speaker")
        except Exception as json_e:
            parse_error = str(json_e)

    # 保険：名称直接マッチ (JSONがない、または内容が不適切な場合)
    if next_speaker not in options:
        for opt in options:
            # 引用符付き、または単語として含まれているか
            if f'"{opt}"' in raw_content or f"'{opt}'" in raw_content or opt in cleaned_content:
                next_speaker = opt
                break
    return next_speaker, parse_error


def _should_remind_pending_capability(state: dict, *, ai_message_type) -> bool:
    pending = state.get("pending_capability_followup") or {}
    if not pending or pending.get("reminded"):
        return False
    if not str(pending.get("intent") or "").strip():
        return False
    messages = state.get("messages") or []
    if not messages:
        return False
    last_message = messages[-1]
    return isinstance(last_message, ai_message_type) and not bool(getattr(last_message, "tool_calls", None))
