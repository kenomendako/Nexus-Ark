"""投稿前の表示情報と既読・返信済み判定。"""

import re
import unicodedata


def calculate_twitter_length(text: str) -> int:
    """
    Twitterの文字数カウント方式に近い計算を行う。
    - 半角英数・基本ASCII: 1文字
    - 全角文字（日本語、絵文字等）: 2文字
    - URL: 23文字固定（t.co短縮）
    """
    # まずURLを抽出して一旦除去し、各URLを23文字としてカウント
    url_pattern = re.compile(r'https?://\S+')
    urls = url_pattern.findall(text)
    text_without_urls = url_pattern.sub('', text)
    url_weight = len(urls) * 23

    char_count = 0
    for char in text_without_urls:
        # East Asian Width: W (Wide), F (Fullwidth), A (Ambiguous) は2文字扱いとする（アンダーカウントによるエラー防止のため）
        ea = unicodedata.east_asian_width(char)
        if ea in ('W', 'F', 'A'):
            char_count += 2
        else:
            char_count += 1

    return char_count + url_weight


def privacy_warnings(modified_text: str) -> list[str]:
    warnings = []
    # 2. パターン検知 (URL, 電話番号, 住所などの簡易チェック)
    # URL (簡易)
    if re.search(r'https?://[^\s一-龠ぁ-んァ-ヶ]+', modified_text):
        warnings.append("URLが含まれています。誤ってプライベートなリンクを共有していないか確認してください。")

    # 電話番号 (簡易)
    if re.search(r'\d{2,4}-\d{2,4}-\d{4}', modified_text):
        warnings.append("電話番号のようなパターンが検出されました。")
    return warnings


def post_preview(original_text, modified_text, tw_length, limit, warnings):
    warnings = list(warnings)
    warn_limit = 24900 if limit > 280 else 260

    if tw_length > limit:
        warnings.append(f"⚠️ 文字数制限超過: Twitter換算 {tw_length}/{limit}文字です。投稿前に短縮してください。")
    elif tw_length > warn_limit:
        warnings.append(f"文字数が制限に近づいています ({tw_length}/{limit}文字)。")

    return {
        "original": original_text,
        "filtered": modified_text,
        "is_modified": original_text != modified_text,
        "warnings": warnings,
        "twitter_length": tw_length
    }


def replied_urls(history) -> set:
    urls = set()
    for tweet in history:
        reply_url = tweet.get("reply_to_url")
        if reply_url and tweet.get("status") in ("posted", "approved"):
            urls.add(reply_url)
    return urls


def select_new_tweets(tweets, last_id: int):
    new_tweets = []
    max_id = last_id

    for tweet in tweets:
        tid_str = tweet.get("id")
        if not tid_str or not str(tid_str).isdigit():
            # IDがない、または数値でない場合はそのまま返す
            new_tweets.append(tweet)
            continue

        tid = int(tid_str)
        if tid > last_id:
            new_tweets.append(tweet)
        if tid > max_id:
            max_id = tid
    return new_tweets, max_id
