"""自動想起の検索計画。ルーム、プロバイダ、履歴の読み込みは呼び出し側に限定。"""
from dataclasses import dataclass, replace
import os
import re

from api.lite_runtime_controls import LiteRequestStopped
from agent.decision_client import MODEL_IDS, INTENTS, Scores


@dataclass(frozen=True)
class Plan:
    search: bool
    query: str = ""
    keywords: str = ""
    intent: str = "factual"
    enriched: bool = False
    failed: bool = False


@dataclass(frozen=True)
class Thresholds:
    skip: float
    need: float
    sufficient: float
    intent: float


# 合成試験用の初期値。実データで較正済みの値ではない。
_DEFAULTS = {
    "gemini-decision-1": Thresholds(.04, .80, .85, .70),
    "gemini-decision-2": Thresholds(.03, .82, .88, .75),
}


def thresholds_for(model):
    base = _DEFAULTS[model]
    prefix = f"NEXUS_DECISION_{model[-1]}_"
    values = Thresholds(**{
        name: float(os.getenv(prefix + name.upper(), value))
        for name, value in vars(base).items()
    })
    low, high = (.01, .99) if model == "gemini-decision-1" else (0., 1.)
    if not (low <= values.skip < .5 < values.need <= high
            and .5 < values.sufficient <= high and .5 < values.intent <= 1):
        raise ValueError("invalid decision thresholds")
    return values


def prompts(query_source):
    system_prompt = """あなたは、情報の抽出と検索クエリ生成の専門家です。
ユーザーの発言から、指定されたフォーマットに従って「検索キーワード」と「意図(INTENT)」のみを抽出してください。
解説、前置き、思考プロセスは絶対に含めないでください。出力は、指定された3行の形式、または「NONE」のみである必要があります。"""

    human_prompt = f"""以下のユーザーの発言を分析し、検索クエリを生成してください。

【ユーザーの発言】
{query_source}

【出力形式】
RAG: [意味検索用キーワード]
KEYWORD: [完全一致検索用キーワード（または NONE）]
INTENT: [emotional/factual/technical/temporal/relational]

【検索要否の判定ルール】
1. 以下の場合は積極的に検索を行い、上記の【出力形式】（3行）で出力してください：
   - 人名、施設名、地名、システム名、特定のイベントなどの固有名詞が含まれる場合
   - ユーザーの体験談、近況報告、出来事の共有（「〜に行った」「〜があった」「〜した」など）
   - 過去の文脈、思い出、以前の会話に言及している場合（「前に話した」「以前〜だった」「〜だっけ？」など）
   - 感情の吐露や悩み（「〜で落ち込んでいる」「〜が楽しい」など）
   - 技術的な質問、仕様、設定、手順について尋ねる場合

2. 以下の「極めて軽微なやり取り」の場合にのみ 'NONE' とのみ出力してください：
   - 単純な挨拶のみ（「こんにちは」「ただいま」「おはよ」など）
   - 短い相槌や同意、返答のみ（「なるほど」「そうだね」「はい」「わかった」など）

【ルール】
- 解説は一切不要。
- 文字列 'RAG:', 'KEYWORD:', 'INTENT:' で始まる3行のみ、または 'NONE' のみを出力せよ。
"""

    return system_prompt, human_prompt


_AFFECT = ("好き", "嬉しい", "寂しい", "眠い", "疲れた", "安心", "怖い")


def skip_locally(query_source: str) -> bool:
    """
    LLMに検索要否判断を投げる前の保守的な早期スキップ。

    明確に過去記憶・知識・事実確認を求めていそうな発話はスキップしない。
    短い相槌や感情表現だけを即時スキップ対象にする。
    固有名詞（カタカナ3文字以上）が含まれる場合はスキップしない。
    """
    text = (query_source or "").strip()
    if not text:
        return True

    retrieval_markers = [
        "覚えて", "覚えてる", "思い出", "記憶", "過去", "前に", "以前",
        "日記", "ログ", "資料", "仕様", "マニュアル", "知識", "検索",
        "調べ", "探し", "いつ", "誰", "どこ", "どれ", "なぜ", "理由",
        "比較", "まとめ", "教えて", "確認", "url", "http://", "https://",
    ]
    lower_text = text.lower()
    if any(marker in lower_text for marker in retrieval_markers):
        return False

    # カタカナ3文字以上の固有名詞が含まれていたらスキップしない（人名・地名等）
    if re.search(r'[ァ-ヴー]{3,}', text):
        return False

    # 鉤括弧で囲まれた語句があればスキップしない（引用・固有名）
    if re.search(r'「.+?」', text):
        return False

    normalized = re.sub(r"[\s　、。,.!！?？…ー〜~]+", "", lower_text)
    conversational_phrases = {
        "うん", "うんうん", "そう", "そうだね", "そうですね", "そっか", "なるほど",
        "うんそうだね", "うんそうですね",
        "ありがとう", "ありがと", "助かった", "了解", "りょうかい", "わかった",
        "かわいい", "すごい", "いいね", "大丈夫", "大丈夫だよ", "おはよう",
        "こんにちは", "こんばんは", "おやすみ", "ただいま", "おかえり",
    }
    if normalized in conversational_phrases:
        return True

    # ごく短い感情だけの返答は検索判断LLMを挟まない。
    return len(normalized) <= 12 and any(marker in normalized for marker in _AFFECT)


def candidates(query_source: str, index=None) -> dict:
    """
    ユーザー発言からRAGクエリ、キーワード、意図を
    ルールベースで瞬時に抽出する。LLM不要・タイムアウトなし。
    LLMタイムアウト時のフォールバックとして使用し、
    記憶想起スキップを防止する。

    Returns:
        {
            "rag_query": str,       # 意味検索用クエリ
            "keyword_query": str,   # 完全一致検索用キーワード（スペース区切り）
            "intent": str,          # emotional/factual/temporal/relational
        }
    """
    text = (query_source or "").strip()
    if not text:
        return {"rag_query": "", "keyword_query": "", "intent": "factual"}

    # --- RAGクエリ: ユーザー発言をそのまま使用（末尾記号除去、長すぎる場合は切り詰め） ---
    rag_query = re.sub(r'[。、！？!?…~〜]+$', '', text).strip()
    if len(rag_query) > 300:
        rag_query = rag_query[:300]

    # --- キーワード抽出 ---
    keywords = set()

    # 1. カタカナ連続3文字以上（人名・地名・作品名等の固有名詞）
    katakana_matches = re.findall(r'[ァ-ヴー]{3,}', text)
    for match in katakana_matches:
        # 一般的なカタカナ語を除外（検索ノイズ軽減）
        common_katakana = {
            "テスト", "メッセージ", "コメント", "データ", "ファイル",
            "システム", "エラー", "チェック", "スタート", "ストップ",
            "パスワード", "サーバー", "クリア", "キャンセル", "リセット",
        }
        if match not in common_katakana:
            keywords.add(match)

    # 2. 鉤括弧内の語句
    bracket_matches = re.findall(r'「(.+?)」', text)
    for match in bracket_matches:
        # 15文字以下の単語/フレーズのみ、かつ句読点や改行・スペースを含まないものを対象とする
        if 2 <= len(match) <= 15 and not any(c in match for c in ["、", "。", "\n", " "]):
            keywords.add(match)

    # 3. 英字連続2文字以上（英語の固有名詞等）
    alpha_matches = re.findall(r'[A-Za-z]{2,}', text)
    for match in alpha_matches:
        # 一般的な英単語を除外
        common_english = {
            "ok", "no", "yes", "hi", "the", "is", "it", "to", "in",
            "of", "and", "or", "for", "on", "at", "by", "an",
        }
        if match.lower() not in common_english:
            keywords.add(match)

    # 4. エンティティ記憶 _index.json のエントリ名・別名と照合
    if isinstance(index, dict) and isinstance(index.get("entities"), dict):
        for meta in index["entities"].values():
            if not isinstance(meta, dict) or meta.get("status") == "archived":
                continue
            names_to_check = [meta.get("canonical_name", "")]
            if isinstance(meta.get("aliases"), (tuple, list)):
                names_to_check.extend(meta["aliases"])
            for name in names_to_check:
                # 15文字以下の固有名詞・キーワードのみを抽出対象とするガード
                if isinstance(name, str) and 2 <= len(name) <= 15 and name in text:
                    # 句読点やスペース、改行を含むものはキーワードとして不適切なので除外
                    if not any(c in name for c in ["、", "。", "\n", " "]):
                        keywords.add(name)

    keyword_query = " ".join(sorted(keywords)) if keywords else ""

    # --- 意図分類 ---
    intent = "factual"
    temporal_markers = ["いつ", "前に", "以前", "去年", "昨日", "先月", "先週", "この前", "あの時", "昔"]
    factual_markers = ["教えて", "何", "調べ", "確認", "どう", "仕組み", "方法", "理由"]
    emotional_markers = ["好き", "嬉しい", "寂しい", "悲しい", "怖い", "楽しい", "辛い", "嫌"]

    lower_text = text.lower()

    # エンティティ記憶の人名・固有名がキーワードに含まれていれば relational
    if keywords:
        intent = "relational"
    if any(m in lower_text for m in temporal_markers):
        intent = "temporal"
    elif any(m in lower_text for m in factual_markers):
        intent = "factual"
    elif any(m in lower_text for m in emotional_markers):
        intent = "emotional"

    # INTENT_WEIGHTS に存在しない場合はデフォルトにフォールバック
    if intent not in INTENTS:
        intent = "factual"

    return {"rag_query": rag_query, "keyword_query": keyword_query, "intent": intent}


def _merge(base, decision_response, *, protect):
    rag_query, keyword_query, intent = base.query, base.keywords, base.intent
    if "NONE" in decision_response.upper() and len(decision_response) < 10:
        return replace(base, search=bool(keyword_query or protect), enriched=True)
    # 正規表現による柔軟なパース → ルールベース結果を上書き
    rag_match = re.search(r"RAG:\s*(.+)", decision_response, re.IGNORECASE)
    kw_match = re.search(r"KEYWORD:\s*(.+)", decision_response, re.IGNORECASE)
    intent_match = re.search(r"INTENT:\s*(\w+)", decision_response, re.IGNORECASE)

    if rag_match:
        rag_query = rag_match.group(1).strip()
    if kw_match:
        kw_part = kw_match.group(1).strip()
        if kw_part.upper() != "NONE":
            # LLMのキーワードとルールベースのキーワードをマージ
            llm_keywords = set(kw_part.split())
            baseline_keywords = set(keyword_query.split()) if keyword_query else set()
            merged = llm_keywords | baseline_keywords
            keyword_query = " ".join(sorted(merged)) if merged else ""
    if intent_match:
        intent_part = intent_match.group(1).strip().lower()
        if intent_part in INTENTS:
            intent = intent_part

    # 後方互換: RAG:がない場合は全体をRAGクエリとして扱う
    if not rag_query and decision_response.upper() != "NONE":
        rag_query = decision_response

    return Plan(True, rag_query, keyword_query, intent, enriched=True)


_PROTECT = re.compile(
    r'約束|覚え|記憶|思い出|前の|以前|前に|この前|だっけ|過去|日記|検索|資料|仕様|ログ|探し|調べ|マニュアル|'
    r'違う|訂正|じゃな|ではな|変更|取り消|いつ|何時|何日|何月|誰|どこ|昨日|先週|去年|来週|先月|'
    r'\d+[年月日時分]|[「『“"]|[ァ-ヴー]{3,}|[一-龥ぁ-ん]{1,6}(?:さん|ちゃん|くん)'
)


def _route(scores: Scores, limits: Thresholds, protected: bool) -> str:
    if scores.need <= limits.skip and not protected:
        return "skip"
    if scores.need < limits.need:
        return "local"
    if 1 - scores.sufficient >= limits.sufficient:
        return "enrich"
    if scores.sufficient >= limits.sufficient and scores.confidence >= limits.intent:
        return "classified"
    return "local"


def plan(text: str, *, mode: str, model: str, judge, enrich, checkpoint,
         thresholds=None, extract=candidates, observe=None) -> Plan:
    """現在の経路と比較試験が同じ順番で候補を作る。観測時は現行結果を先に確定する。"""
    checkpoint()
    text = text.strip()
    if not text:
        return Plan(False)
    skip = skip_locally(text)
    if skip and mode != "active":
        return Plan(False)
    # 短い感情表現に名前が含まれる場合も保護する。相槌には索引アクセス不要。
    if skip and not _PROTECT.search(text) and not any(word in text for word in _AFFECT):
        return Plan(False)
    data = extract(text)
    if skip and not data["keyword_query"] and not _PROTECT.search(text):
        return Plan(False)
    base = Plan(True, data["rag_query"], data["keyword_query"], data["intent"])
    protected = bool(base.keywords or _PROTECT.search(text))

    def generate(protect):
        checkpoint()
        try:
            response = enrich(text).strip()
            if not response:
                raise ValueError("empty enrichment")
            result = _merge(base, response, protect=protect)
        except LiteRequestStopped:
            raise
        except Exception:
            result = replace(base, failed=True, enriched=True)
        checkpoint()
        return result

    if mode == "local":
        return base
    if mode not in ("active", "shadow") or model not in MODEL_IDS or judge is None:
        return generate(False)

    current = generate(False) if mode == "shadow" else None
    checkpoint()
    scores = None
    try:
        limits = thresholds or thresholds_for(model)
        scores = judge(text, base.query, base.keywords)
        route = _route(scores, limits, protected)
    except LiteRequestStopped:
        raise
    except Exception:
        route = "failure"
    checkpoint()
    if observe is not None:
        observe(route, scores, current)
    if current is not None:
        return current
    if route == "skip":
        return Plan(False)
    if route == "classified":
        return replace(base, intent=scores.intent)
    if route == "enrich":
        # 判定で検索が必要とされた発話を、補強側の NONE で取り消さない。
        return generate(True)
    return replace(base, failed=route == "failure")
