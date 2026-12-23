"""プレイブックと提案の一覧・フォーム表示。"""

import pandas as pd

# 旧公開名からの差し替えを反映するため、依存は呼び出し時に取得する。


def _empty_playbook_df() -> "pd.DataFrame":
    from . import PLAYBOOK_COLUMNS, pd

    return pd.DataFrame(columns=PLAYBOOK_COLUMNS)


def _playbook_layer_label(layer: str) -> str:
    from agent_delegation import skill_pack
    return "ユーザー" if layer == skill_pack.USER_LAYER else "運営"


def _playbook_state_label(row: dict) -> str:
    if row.get("overridden"):
        return "上書き中"
    if row.get("editable"):
        return "編集可"
    return "閲覧のみ"


def _build_playbook_dataframe_and_choices():
    """detailed 一覧から (DataFrame, dropdown choices) を作る。"""
    from . import (
        PLAYBOOK_COLUMNS,
        _empty_playbook_df,
        _playbook_layer_label,
        _playbook_state_label,
        pd,
    )

    from agent_delegation import skill_pack
    rows = skill_pack.list_playbooks_detailed()
    records = []
    choices = []
    for r in rows:
        records.append([
            _playbook_layer_label(r["layer"]),
            r["id"],
            r.get("title") or "",
            r.get("applies_when") or "",
            _playbook_state_label(r),
        ])
        label = f"[{_playbook_layer_label(r['layer'])}] {r['id']}｜{r.get('title') or ''}"
        choices.append((label, r["id"]))
    df = pd.DataFrame(records, columns=PLAYBOOK_COLUMNS) if records else _empty_playbook_df()
    return df, choices


def refresh_playbook_list():
    """🔄『一覧を読み込む』で呼ぶ。(df, dropdown_update, status)。"""
    from . import _build_playbook_dataframe_and_choices, _empty_playbook_df, gr, logger

    try:
        df, choices = _build_playbook_dataframe_and_choices()
        status = f"📚 プレイブック {len(choices)} 件を読み込みました。編集するものを下のリストから選んでください。"
        return df, gr.update(choices=choices, value=None), status
    except Exception as e:
        logger.error(f"プレイブック一覧の読み込みに失敗: {e}", exc_info=True)
        return _empty_playbook_df(), gr.update(choices=[], value=None), f"❌ 読み込みに失敗しました: {e}"


def _playbook_form_update(
    *,
    skill_id="",
    title="",
    summary="",
    apply_kind="keyword",
    keywords="",
    priority=50,
    body="",
    id_editable=True,
    editable=True,
    is_operator=False,
    selected_id="",
    selected_layer="",
    status="",
    hide_confirm=True,
):
    """フォーム一式の更新タプルを返す（順序は配線と厳密に一致させること）。"""
    from . import gr

    updates = (
        gr.update(value=skill_id, interactive=id_editable),                 # 1 id
        gr.update(value=title, interactive=editable),                       # 2 title
        gr.update(value=summary, interactive=editable),                     # 3 summary
        gr.update(value=apply_kind, interactive=editable),                  # 4 apply radio
        gr.update(value=keywords, interactive=editable),                    # 5 keywords
        gr.update(value=priority, interactive=editable),                    # 6 priority
        gr.update(value=body, interactive=editable),                        # 7 body
        gr.update(interactive=editable),                                    # 8 save button
        gr.update(visible=is_operator),                                     # 9 copy button
        gr.update(visible=True),                                            # 10 delete button（常時表示・押下時にガード）
        gr.update(visible=False) if hide_confirm else gr.update(),          # 11 confirm row
        selected_id,                                                        # 12 selected_id state
        selected_layer,                                                     # 13 selected_layer state
        status,                                                             # 14 status
    )
    return updates


def select_playbook(evt=None):
    """Dropdown選択時（.select の SelectData か、テスト用の生 id を受ける）。
    フォームへ読み込み、層に応じて編集可否を切り替える。"""
    from . import _playbook_form_update, logger

    from agent_delegation import skill_pack
    skill_id = getattr(evt, "value", evt) if evt is not None else ""
    if not skill_id:
        return _playbook_form_update(status="プレイブックを選択してください。")
    try:
        rows = {r["id"]: r for r in skill_pack.list_playbooks_detailed()}
        row = rows.get(skill_id)
        if not row:
            return _playbook_form_update(status="選択したプレイブックが見つかりません。一覧を再読み込みしてください。")
        layer = row["layer"]
        source = skill_pack.read_playbook_source(skill_id, layer)
        fields = skill_pack.parse_playbook(source)
        editable = (layer == skill_pack.USER_LAYER)
        is_operator = (layer == skill_pack.OPERATOR_LAYER)
        note = (
            "✏️ ユーザープレイブックです。編集・削除できます。"
            if editable else
            "🔒 運営プレイブックです（閲覧のみ）。変えたい場合は『運営版を複製して編集』を押すと、同じIDのユーザー版を作って編集できます。"
        )
        return _playbook_form_update(
            skill_id=skill_id,
            title=fields["title"],
            summary=fields["summary"],
            apply_kind=fields["apply_kind"],
            keywords="、".join(fields["keywords"]),
            priority=fields["priority"],
            body=fields["body"],
            id_editable=False,  # 既存編集中はID固定
            editable=editable,
            is_operator=is_operator,
            selected_id=skill_id,
            selected_layer=layer,
            status=note,
        )
    except Exception as e:
        logger.error(f"プレイブック選択に失敗: {e}", exc_info=True)
        return _playbook_form_update(status=f"❌ 読み込みに失敗しました: {e}")


def new_playbook():
    """➕新規作成。空フォームを編集可能状態で出す。"""
    from . import _playbook_form_update

    return _playbook_form_update(
        skill_id="",
        title="",
        summary="",
        apply_kind="keyword",
        keywords="",
        priority=50,
        body="",
        id_editable=True,
        editable=True,
        is_operator=False,
        selected_id="",
        selected_layer="user",
        status="📝 新しいプレイブックを作成します。ID（半角英数・ハイフン）と本文を入力して『保存』を押してください。",
    )


def _empty_playbook_proposal_df() -> "pd.DataFrame":
    from . import PLAYBOOK_PROPOSAL_COLUMNS, pd

    return pd.DataFrame(columns=PLAYBOOK_PROPOSAL_COLUMNS)


def _build_playbook_proposal_dataframe_and_choices():
    from . import (
        PLAYBOOK_PROPOSAL_COLUMNS,
        _PLAYBOOK_APPLY_LABELS,
        _empty_playbook_proposal_df,
        pd,
    )

    from agent_delegation import skill_pack
    rows = skill_pack.list_proposals()
    records = []
    choices = []
    for r in rows:
        records.append([
            r.get("proposal_id") or "",
            r.get("target_id") or "",
            r.get("title") or "",
            _PLAYBOOK_APPLY_LABELS.get(r.get("apply_kind") or "", r.get("apply_kind") or ""),
            r.get("reason") or "",
            r.get("source_task") or "",
            (r.get("created_at") or "")[:19],
        ])
        label = f"{r.get('target_id') or ''}｜{r.get('title') or ''}（{(r.get('created_at') or '')[:16]}）"
        choices.append((label, r.get("proposal_id") or ""))
    df = pd.DataFrame(records, columns=PLAYBOOK_PROPOSAL_COLUMNS) if records else _empty_playbook_proposal_df()
    return df, choices


def refresh_playbook_proposals():
    """🌱『提案を読み込む』で呼ぶ。(df, dropdown_update, status, preview)。"""
    from . import (
        _build_playbook_proposal_dataframe_and_choices,
        _empty_playbook_proposal_df,
        gr,
        logger,
    )

    try:
        df, choices = _build_playbook_proposal_dataframe_and_choices()
        if choices:
            status = f"🌱 プレイブック改善案 {len(choices)} 件。採用すると委任に反映されます（採用は人が判断）。"
        else:
            status = "🌱 レビュー待ちの改善案はありません。"
        return df, gr.update(choices=choices, value=None), status, gr.update(value="")
    except Exception as e:
        logger.error(f"プレイブック提案の読み込みに失敗: {e}", exc_info=True)
        return _empty_playbook_proposal_df(), gr.update(choices=[], value=None), f"❌ 読み込みに失敗しました: {e}", gr.update()


def select_playbook_proposal(proposal_id):
    """提案ドロップダウン選択時。提案 .md 本文をプレビューに表示する。"""
    from . import gr

    from agent_delegation import skill_pack
    pid = str(getattr(proposal_id, "value", proposal_id) or "").strip()
    if not pid:
        return gr.update(value="")
    try:
        return gr.update(value=skill_pack.read_proposal(pid))
    except Exception as e:
        return gr.update(value=f"プレビューを表示できませんでした: {e}")
