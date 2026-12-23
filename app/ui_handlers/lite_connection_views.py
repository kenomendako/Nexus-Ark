"""Lite接続先の案内とQR表示。"""

from typing import Any, Dict

# 旧公開名からの差し替えを反映するため、依存は呼び出し時に取得する。


def _build_lite_connection_urls(
    port: int,
    lan_ip: str,
    tailscale_ip: str,
    dns_name: str,
) -> Dict[str, str]:
    """Liteの画面URLと、本体APIへ渡すbase URLを用途別に分けて作る。

    `/lite` はスマホで画面を開くためのパスであり、PWAの「本体への接続」へ
    入れるAPI baseには含めない。接続案内とテストが同じ規則を使えるよう、
    ネットワークへアクセスせずURLだけを組み立てる。
    """
    local_base = f"http://127.0.0.1:{port}"
    lan_base = f"http://{lan_ip}:{port}" if lan_ip else "自動検出できませんでした"
    tailscale_http_base = (
        f"http://{tailscale_ip}:{port}" if tailscale_ip else f"http://<Tailscale IP>:{port}"
    )
    tailscale_https_base = (
        f"https://{dns_name}" if dns_name else "https://<PCのTailscale DNS名>.ts.net"
    )
    return {
        "local_base": local_base,
        "local_screen_url": f"{local_base}/lite",
        "lan_base": lan_base,
        "lan_screen_url": f"{lan_base}/lite" if lan_ip else "自動検出できませんでした",
        "tailscale_http_base": tailscale_http_base,
        "tailscale_http_screen_url": f"{tailscale_http_base}/lite",
        "tailscale_https_base": tailscale_https_base,
        "tailscale_https_screen_url": f"{tailscale_https_base}/lite",
    }


def _escape_lite_connection_markdown(value: Any) -> str:
    """接続診断の動的値をMarkdown内で安全に表示する。"""
    from . import html

    text = str(value or "").replace("\r", " ").replace("\n", " ")
    # URLやTailscale CLI出力をコードスパンへ入れるため、HTMLとbacktickを
    # 文字として表示する。秘密値を取り込む関数ではなく、表示値専用の境界。
    return html.escape(text, quote=True).replace("`", "&#96;")


def build_api_gateway_lite_connection_help() -> str:
    """Nexus Ark Liteの画面URLと本体API URLを分けて表示するMarkdownを生成する。"""
    from . import (
        _build_lite_connection_urls,
        _escape_lite_connection_markdown,
        _get_lan_ipv4,
        _get_tailscale_dns_name,
        _get_tailscale_ipv4,
        _get_tailscale_serve_status,
        _get_tailscale_serve_status_json,
        _summarize_tailscale_serve_json,
        _tailscale_serve_points_to_port,
        config_manager,
        shutil,
    )

    settings = config_manager.CONFIG_GLOBAL.get("api_gateway_settings", {}) or {}
    port = int(settings.get("port", 8000) or 8000)
    api_enabled = bool(settings.get("enabled"))
    dns_name = _get_tailscale_dns_name()
    tailscale_ip = _get_tailscale_ipv4()
    serve_status = _get_tailscale_serve_status()
    serve_status_json = _get_tailscale_serve_status_json()
    lan_ip = _get_lan_ipv4()
    urls = _build_lite_connection_urls(port, lan_ip, tailscale_ip, dns_name)
    local_url = urls["local_screen_url"]
    lan_url = urls["lan_screen_url"]
    tailnet_http_url = urls["tailscale_http_screen_url"]
    https_url = urls["tailscale_https_screen_url"]
    serve_command = f"tailscale serve --bg --https=443 http://127.0.0.1:{port}"
    serve_configured = _tailscale_serve_points_to_port(serve_status, serve_status_json, port)
    serve_diagnostic = _summarize_tailscale_serve_json(serve_status_json, port)

    api_state = "有効" if api_enabled else "無効"
    dns_line = (
        f"- Tailscale DNS名: `{_escape_lite_connection_markdown(dns_name)}`"
        if dns_name
        else "- Tailscale DNS名: 未検出（MagicDNS/HTTPS有効化後に再確認）"
    )
    ip_line = (
        f"- Tailscale IP: `{_escape_lite_connection_markdown(tailscale_ip)}`"
        if tailscale_ip
        else "- Tailscale IP: 未検出"
    )
    if not shutil.which("tailscale"):
        serve_line = "- Tailscale Serve: 未確認（Tailscale CLIが見つかりません）"
        next_action = "次にやること: Tailscaleをインストールしてログイン後、接続情報を更新してください。"
    elif serve_configured:
        serve_line = f"- Tailscale Serve: **設定済み**（API Gateway port `{port}` へ転送）"
        next_action = (
            "次にやること: スマホで "
            f"`{_escape_lite_connection_markdown(https_url)}` を開いてください。録音も使えます。"
        )
    elif serve_status or serve_status_json:
        serve_line = "- Tailscale Serve: 未設定または別ポート向けに設定済み"
        next_action = "次にやること: 「Tailscale HTTPS設定を実行」を押すか、下のコマンドをPC側で実行してください。"
    else:
        serve_line = "- Tailscale Serve: 未確認（Tailscale未ログイン、権限待ち、またはHTTPS/MagicDNS未設定の可能性）"
        next_action = "次にやること: Tailscaleのログイン状態とMagicDNS/HTTPS設定を確認し、必要なら「Tailscale HTTPS設定を実行」を押してください。"

    serve_diagnostic_block = (
        f"{_escape_lite_connection_markdown(serve_diagnostic)}\n" if serve_diagnostic else ""
    )

    local_base = _escape_lite_connection_markdown(urls["local_base"])
    local_screen_url = _escape_lite_connection_markdown(local_url)
    lan_base = _escape_lite_connection_markdown(urls["lan_base"])
    lan_screen_url = _escape_lite_connection_markdown(lan_url)
    tailscale_http_base = _escape_lite_connection_markdown(urls["tailscale_http_base"])
    tailscale_http_screen_url = _escape_lite_connection_markdown(tailnet_http_url)
    tailscale_https_base = _escape_lite_connection_markdown(urls["tailscale_https_base"])
    tailscale_https_screen_url = _escape_lite_connection_markdown(https_url)

    return (
        "#### Nexus Ark Lite 接続情報\n"
        f"- API Gateway: **{api_state}** / Port `{port}`\n"
        "\n"
        "#### 1. スマホでLiteの画面を開くURL（`/lite` あり）\n"
        "ブラウザで開く住所です。ホーム画面へ追加する時も、まずこのURLを開きます。\n"
        f"- Tailscale HTTPS（推奨）: `{tailscale_https_screen_url}`\n"
        f"- 同一Wi-Fi（HTTP）: `{lan_screen_url}`\n"
        f"- Tailscale HTTP（テキスト・画像用）: `{tailscale_http_screen_url}`\n"
        "\n"
        "#### 2. ホーム画面のLiteで「本体への接続→API URL」に入れるURL（`/lite` なし）\n"
        "Liteの「設定」→「本体への接続」→「API URL」へ入れる本体APIのベースURLです。"
        "上の画面URLをそのまま貼らず、同じ接続方法の行から `/lite` を外したURLを入力してください。\n"
        f"- Tailscale（HTTPS・推奨）: `{tailscale_https_base}`\n"
        f"- 同一Wi-Fi（HTTP）: `{lan_base}`\n"
        f"- Tailscale（HTTP）: `{tailscale_http_base}`\n"
        "\n上のAPI URLをコピーして使えます。画面用の末尾 `/lite` は不要です。Lite側で画面URLを貼り付けた場合も、接続時にAPI URLへ補正します。\n"
        "\n"
        "#### PC側の接続状態・診断\n"
        f"- PC内確認（スマホでは使いません）: `{local_screen_url}`\n"
        f"- PC内API（スマホでは使いません）: `{local_base}`\n"
        f"{dns_line}\n"
        f"{ip_line}\n"
        f"{serve_line}\n\n"
        f"{serve_diagnostic_block}"
        f"**{next_action}**\n\n"
        "#### スマホ側での最終確認（ブラウザだけでは完了ではありません）\n"
        "1. 実際に使うホーム画面のNexus Ark Liteを開き、下部の「設定」→「本体への接続」を開きます。\n"
        "2. 上のAPI URL（`/lite` なし）と、本体で保存済みの既存の接続用Tokenを入力・確認して「接続」を押します。Tokenはこの案内には表示しません。\n"
        "3. 本体のルーム一覧や会話が表示されることを確認してください。**🏠 本体接続** は「設定」→「独立モードの接続・準備状況」、**接続済み** は接続メニューで確認できます。ブラウザで画面を開けただけでは、ホーム画面PWAの本体接続確認とはしません。\n\n"
        "同一Wi-FiのURLをスマホで開けない場合は、PCとスマホが同じWi-Fiか確認し、Windowsの確認画面で"
        "Nexus ArkまたはPythonの**プライベートネットワーク**通信を許可してください。公共ネットワークへは許可しないでください。\n\n"
        "スマホの音声入力はブラウザ制約によりHTTPSが必要です。Tailscale接続では、PC側で一度だけ以下を実行してHTTPS URLを使います。\n\n"
        f"```bash\n{serve_command}\n```\n\n"
        "#### HTTPS初回承認の手順\n"
        "初回のTailscale承認が必要な場合や、「Tailscale HTTPS設定を実行」が30秒で終わった場合は、"
        "PCの**Windowsターミナル**で上の固定コマンドを本人が実行し、表示されたTailscaleの承認を許可してください。"
        "この案内はコマンドを実行しません。Tailscale Funnelやインターネットへの公開は不要です。\n\n"
        "設定済みか確認する場合:\n\n"
        "```bash\n"
        "tailscale serve status\n"
        "tailscale serve status --json\n"
        "```\n"
    )


def build_api_gateway_lite_qr_html() -> str:
    """Nexus Ark LiteのTailscale HTTPS URLをQRコードとして返す。"""
    from . import _get_tailscale_dns_name, base64, io

    dns_name = _get_tailscale_dns_name()
    if not dns_name:
        return ""

    url = f"https://{dns_name}/lite/"
    try:
        import segno

        buffer = io.BytesIO()
        segno.make(url, error="m").save(buffer, kind="png", scale=6, border=4)
        data = base64.b64encode(buffer.getvalue()).decode("ascii")
    except Exception:
        return ""

    return (
        '<div style="text-align:center;margin:8px 0">'
        '<div style="font-size:0.85em;color:#9aa3ab;margin-bottom:6px">'
        "Nexus Ark Lite スマホ用QR（Tailscale HTTPS）</div>"
        f'<img alt="Nexus Ark Lite スマホ用QRコード" src="data:image/png;base64,{data}" '
        'style="width:240px;height:240px;max-width:100%;background:#fff;padding:8px;'
        'border-radius:8px;display:inline-block" />'
        '<div style="font-size:0.8em;color:#9aa3ab;margin-top:6px">'
        "QRにはURLだけが含まれます。接続用TokenはLiteで別途入力してください。</div>"
        "</div>"
    )
