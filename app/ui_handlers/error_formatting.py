"""LLMエラーの表示文面。"""

# 旧公開名からの差し替えを反映するため、依存は呼び出し時に取得する。


def _parse_llm_error_to_readable(e: Exception) -> str:
    """
    LLMからの多様なエラー（ResourceExhausted 等）を、
    ユーザーに分かりやすい短い日本語メッセージに変換する。
    """
    from . import re

    err_str = str(e)

    # API 429
    if "429" in err_str or "RESOURCE_EXHAUSTED" in err_str:
        return "APIの利用制限(429)に達しました。しばらく待つか、別のAPIキーを試してください。"

    # API 500 / 503
    if "500" in err_str or "503" in err_str or "Service Unavailable" in err_str:
        return "サーバーが一時的に混み合っているか、停止しています(503)。時間をおいて再試行してください。"

    # 認証エラー
    if "API_KEY_INVALID" in err_str or "401" in err_str:
        return "APIキーが無効です。設定を確認してください。"

    # それ以外は元のメッセージを最大限簡略化して返す
    # (JSON的な中身があれば、最初の100文字程度を抽出)
    if "{" in err_str and "message" in err_str:
        try:
            # 簡易的な抽出
            match = re.search(r'"message":\s*"(.*?)"', err_str)
            if match:
                return match.group(1)
        except:
            pass

    return err_str[:150] + "..." if len(err_str) > 150 else err_str
