"""検索結果と取得済みページの解析・表示。"""


def _format_tavily_results(results):
    if not results:
        return "[情報: Tavily検索で結果が見つかりませんでした]"

    # 結果を整形
    formatted_parts = []
    citations = []

    # Tavilyの回答がある場合は最初に表示
    if isinstance(results, dict):
        if results.get("answer"):
            formatted_parts.append(f"**AI要約:**\n{results['answer']}\n")

        for result in results.get("results", []):
            title = result.get("title", "No Title")
            url = result.get("url", "#")
            content = result.get("content", "")

            # コンテンツを適度な長さに切り詰め
            if len(content) > 500:
                content = content[:500] + "..."

            formatted_parts.append(f"### {title}\n{content}")
            citations.append(f"- [{title}]({url})")
    elif isinstance(results, list):
        # リスト形式の場合
        for result in results:
            title = result.get("title", "No Title")
            url = result.get("url", "#")
            content = result.get("content", "")

            if len(content) > 500:
                content = content[:500] + "..."

            formatted_parts.append(f"### {title}\n{content}")
            citations.append(f"- [{title}]({url})")

    final_response = "\n\n".join(formatted_parts)
    if citations:
        final_response += "\n\n**引用元 (Tavily):**\n" + "\n".join(citations)

    return final_response


def _format_ddg_results(results):
    if not results:
        return "[情報: DuckDuckGo検索で結果が見つかりませんでした]"

    formatted_results = []
    citations = []
    for res in results:
        title = res.get("title", "No Title")
        href = res.get("href", "#")
        body = res.get("body", "")
        formatted_results.append(f"### {title}\n{body}")
        citations.append(f"- [{title}]({href})")

    final_response = "\n\n".join(formatted_results)
    if citations:
        final_response += "\n\n**引用元 (DuckDuckGo):**\n" + "\n".join(citations)
    return final_response


def _format_google_results(response):
    grounding_attributions = []
    text_parts = []
    if response and response.candidates and response.candidates[0].content.parts:
        for part in response.candidates[0].content.parts:
            if part.text:
                text_parts.append(part.text)
    if response and response.candidates and hasattr(response.candidates[0], 'grounding_attributions'):
        for attribution in response.candidates[0].grounding_attributions:
            if attribution.web:
                title = attribution.web.title or "無題のページ"
                grounding_attributions.append(f"- [{title}]({attribution.web.uri})")

    if not text_parts and not grounding_attributions:
        return "[情報：Web検索で結果が見つかりませんでした]"

    final_response = "".join(text_parts)
    if grounding_attributions:
        final_response += "\n\n**引用元:**\n" + "\n".join(grounding_attributions)
    return final_response.strip()


def _is_pdf_url(url):
    return url.lower().split('?')[0].endswith('.pdf')


def _extract_html_text(html, parser):
    soup = parser(html, 'html.parser')
    for script in soup(["script", "style"]):
        script.decompose()

    text = soup.get_text(separator='\n', strip=True)
    return text


def _truncate_page_text(text):
    if len(text) > 3000:
        text = text[:3000] + "\n...(省略)..."
    return text


def _format_url_results(formatted_parts):
    if not formatted_parts:
        return "[情報: コンテンツを取得できませんでした]"

    final_response = "\n\n---\n\n".join(formatted_parts)
    num_ok = sum(1 for p in formatted_parts if "[取得失敗" not in p)

    return f"**取得完了 ({num_ok}/{len(formatted_parts)}件)**\n\n{final_response}\n\n**読み取った情報を元に、ペルソナとして適切な回答を行ってください。**"
