"""ロール管理の一覧と編集フォーム。"""

import pandas as pd

# 旧公開名からの差し替えを反映するため、依存は呼び出し時に取得する。


def _empty_role_df() -> "pd.DataFrame":
    from . import ROLE_COLUMNS, pd

    return pd.DataFrame(columns=ROLE_COLUMNS)


def _role_layer_label(layer: str) -> str:
    from agent_delegation import roles
    return "ユーザー" if layer == roles.USER_LAYER else "運営"


def _role_state_label(row: dict) -> str:
    if row.get("overridden"):
        return "上書き中"
    if row.get("editable"):
        return "編集可"
    return "閲覧のみ"


def _build_role_dataframe_and_choices():
    from . import ROLE_COLUMNS, _empty_role_df, _role_layer_label, _role_state_label, pd

    from agent_delegation import roles
    rows = roles.list_roles_detailed()
    records = []
    choices = []
    for r in rows:
        records.append([
            _role_layer_label(r["layer"]),
            r["id"],
            r.get("title") or "",
            r.get("equipment") or "",
            _role_state_label(r),
        ])
        label = f"[{_role_layer_label(r['layer'])}] {r['id']}｜{r.get('title') or ''}"
        choices.append((label, r["id"]))
    df = pd.DataFrame(records, columns=ROLE_COLUMNS) if records else _empty_role_df()
    return df, choices


def refresh_role_list():
    """🔄『一覧を読み込む』で呼ぶ。(df, dropdown_update, status)。"""
    from . import _build_role_dataframe_and_choices, _empty_role_df, gr, logger

    try:
        df, choices = _build_role_dataframe_and_choices()
        status = f"🎭 ロール {len(choices)} 件を読み込みました。編集するものを下のリストから選んでください。"
        return df, gr.update(choices=choices, value=None), status
    except Exception as e:
        logger.error(f"ロール一覧の読み込みに失敗: {e}", exc_info=True)
        return _empty_role_df(), gr.update(choices=[], value=None), f"❌ 読み込みに失敗しました: {e}"


def _role_form_update(
    *,
    role_id="",
    title="",
    summary="",
    workspace_kind="",
    permission_tier="",
    allow_web_tools=False,
    task_kind="",
    model_hint="",
    expected_output="",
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
    """フォーム一式の更新タプル（18要素）を返す（順序は配線と厳密に一致させること）。"""
    from . import gr

    return (
        gr.update(value=role_id, interactive=id_editable),       # 1 id
        gr.update(value=title, interactive=editable),            # 2 title
        gr.update(value=summary, interactive=editable),          # 3 summary
        gr.update(value=workspace_kind, interactive=editable),   # 4 workspace radio
        gr.update(value=permission_tier, interactive=editable),  # 5 tier radio
        gr.update(value=bool(allow_web_tools), interactive=editable),  # 6 web checkbox
        gr.update(value=task_kind, interactive=editable),        # 7 task_kind
        gr.update(value=model_hint, interactive=editable),       # 8 model_hint
        gr.update(value=expected_output, interactive=editable),  # 9 expected_output
        gr.update(value=priority, interactive=editable),         # 10 priority
        gr.update(value=body, interactive=editable),             # 11 body
        gr.update(interactive=editable),                         # 12 save button
        gr.update(visible=is_operator),                          # 13 copy button
        gr.update(visible=True),                                 # 14 delete button（常時表示・押下時ガード）
        gr.update(visible=False) if hide_confirm else gr.update(),  # 15 confirm row
        selected_id,                                             # 16 selected_id state
        selected_layer,                                          # 17 selected_layer state
        status,                                                  # 18 status
    )


def select_role(evt=None):
    """Dropdown選択時（.input の値か生 id）。フォームへ読み込み、層に応じて編集可否を切り替える。"""
    from . import _role_form_update, logger

    from agent_delegation import roles
    role_id = getattr(evt, "value", evt) if evt is not None else ""
    if not role_id:
        return _role_form_update(status="ロールを選択してください。")
    try:
        rows = {r["id"]: r for r in roles.list_roles_detailed()}
        row = rows.get(role_id)
        if not row:
            return _role_form_update(status="選択したロールが見つかりません。一覧を再読み込みしてください。")
        layer = row["layer"]
        source = roles.read_role_source(role_id, layer)
        fields = roles.parse_role(source)
        editable = (layer == roles.USER_LAYER)
        is_operator = (layer == roles.OPERATOR_LAYER)
        note = (
            "✏️ ユーザーロールです。編集・削除できます。"
            if editable else
            "🔒 運営ロールです（閲覧のみ）。変えたい場合は『運営版を複製して編集』を押すと、同じIDのユーザー版を作って編集できます。"
        )
        return _role_form_update(
            role_id=role_id,
            title=fields["title"],
            summary=fields["summary"],
            workspace_kind=fields["workspace_kind"],
            permission_tier=fields["permission_tier"],
            allow_web_tools=fields["allow_web_tools"],
            task_kind=fields["task_kind"],
            model_hint=fields["model_hint"],
            expected_output=fields["expected_output"],
            priority=fields["priority"],
            body=fields["body"],
            id_editable=False,
            editable=editable,
            is_operator=is_operator,
            selected_id=role_id,
            selected_layer=layer,
            status=note,
        )
    except Exception as e:
        logger.error(f"ロール選択に失敗: {e}", exc_info=True)
        return _role_form_update(status=f"❌ 読み込みに失敗しました: {e}")


def new_role():
    """➕新規作成。空フォームを編集可能状態で出す。"""
    from . import _role_form_update

    return _role_form_update(
        role_id="", title="", summary="", workspace_kind="", permission_tier="",
        allow_web_tools=False, task_kind="", model_hint="", expected_output="", priority=50, body="",
        id_editable=True, editable=True, is_operator=False,
        selected_id="", selected_layer="user",
        status="📝 新しいロールを作成します。ID（半角英数・ハイフン）と本文（進め方）を入力して『保存』を押してください。",
    )
