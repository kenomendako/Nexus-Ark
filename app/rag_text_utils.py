"""RAGの本文・日付・検索結果の変換。索引やストレージにはアクセスしない。"""
from datetime import date, datetime
import math
import re
from typing import Dict, List, Optional, Tuple

from langchain_core.documents import Document


ScoredRAGResult = Tuple[Document, float, float, float, float]


def _parse_episodic_date_range(metadata: Dict, *, datetime_type=datetime) -> Optional[Tuple[date, date]]:
    """
    episodic_memory の date メタデータからカバー日付範囲を取り出す。
    単日 YYYY-MM-DD とレンジ YYYY-MM-DD~YYYY-MM-DD のみを対象にする。
    """
    if metadata.get("type") != "episodic_memory":
        return None

    raw_date = metadata.get("date")
    if not isinstance(raw_date, str) or not raw_date.strip():
        return None

    parts = [part.strip() for part in raw_date.split("~", 1)]
    try:
        if len(parts) == 1:
            parsed_date = datetime_type.strptime(parts[0], "%Y-%m-%d").date()
            return parsed_date, parsed_date

        start_date = datetime_type.strptime(parts[0], "%Y-%m-%d").date()
        end_date = datetime_type.strptime(parts[1], "%Y-%m-%d").date()
    except ValueError:
        return None

    if start_date > end_date:
        return None

    return start_date, end_date


def _date_ranges_overlap(left: Tuple[date, date], right: Tuple[date, date]) -> bool:
    return left[0] <= right[1] and right[0] <= left[1]


_NOTE_TIMESTAMP_RE = re.compile(
    r"(?m)^\s*📝\s*(\d{4}-\d{2}-\d{2})(?:\s+(\d{2}:\d{2}))?\s*$"
)


def _split_timestamped_note_entries(content: str, *, pattern=_NOTE_TIMESTAMP_RE) -> List[Tuple[str, str]]:
    """タイムスタンプ付きノートを、日時の出典を失わないエントリ単位へ分割する。"""
    text = str(content or "")
    matches = list(pattern.finditer(text))
    if not matches:
        return []

    entries: List[Tuple[str, str]] = []
    for index, match in enumerate(matches):
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        body = text[start:end].strip()
        body = re.sub(r"^(?:\s*---\s*)+", "", body).strip()
        body = re.sub(r"(?:\s*---\s*)+$", "", body).strip()
        if not body:
            continue
        recorded_at = match.group(1)
        if match.group(2):
            recorded_at += f" {match.group(2)}"
        entries.append((recorded_at, body))
    return entries


def _dedupe_scored_rag_results(
    scored_results: List[ScoredRAGResult],
    current_identity_hashes: Optional[Dict[str, str]] = None,
    current_episode_fingerprints: Optional[Dict[str, str]] = None,
    *, parse_range=_parse_episodic_date_range, overlaps=_date_ranges_overlap,
) -> Tuple[List[ScoredRAGResult], int, int, int]:
    """
    RAG検索結果をスコア順のまま先勝ちで重複除去する。
    既存の先頭100文字content dedupに加え、episodic_memoryは日付レンジが重なるものを除外する。
    現行JSONとfingerprintが一致しないepisode revisionも検索時だけ除外する。
    identity は現行ハッシュ以外、および旧diary型で残った memory_identity.txt を検索結果から除外する。
    """
    seen_contents = set()
    seen_episodic_ranges: List[Tuple[date, date]] = []
    unique_results = []
    content_duplicate_count = 0
    episodic_duplicate_count = 0
    identity_stale_count = 0
    identity_hashes = current_identity_hashes or {}
    episode_fingerprints = current_episode_fingerprints or {}
    current_episode_result_keys = set()
    for candidate_doc, *_ in scored_results:
        candidate_metadata = getattr(candidate_doc, "metadata", {}) or {}
        candidate_type = str(candidate_metadata.get("type") or "episodic_memory")
        candidate_id = str(candidate_metadata.get("episode_id") or "").strip()
        candidate_fingerprint = str(candidate_metadata.get("episode_fingerprint") or "").strip()
        candidate_key = f"{candidate_type}:{candidate_id}"
        if (
            candidate_id
            and candidate_fingerprint
            and episode_fingerprints.get(candidate_key) == candidate_fingerprint
        ):
            current_episode_result_keys.add(
                (candidate_type, str(candidate_metadata.get("date") or "").strip())
            )

    for doc, sim_score, arousal, decay, comp_score in scored_results:
        source = doc.metadata.get("source")
        doc_type = doc.metadata.get("type")
        current_identity_hash = identity_hashes.get(source)
        if current_identity_hash:
            if doc_type != "identity" or doc.metadata.get("identity_hash") != current_identity_hash:
                identity_stale_count += 1
                continue

        episode_id = str(doc.metadata.get("episode_id") or "").strip()
        episode_fingerprint = str(doc.metadata.get("episode_fingerprint") or "").strip()
        if episode_id and episode_fingerprint:
            episode_key = f"{doc_type or 'episodic_memory'}:{episode_id}"
            current_fingerprint = episode_fingerprints.get(episode_key)
            if current_fingerprint and current_fingerprint != episode_fingerprint:
                # 旧revisionは既存索引から削除せず、検索時だけ現行JSONと照合して隠す。
                # 返却tupleの互換性を維持するため、content重複件数へ合算する。
                content_duplicate_count += 1
                continue
        elif episode_id:
            episode_key = f"{doc_type or 'episodic_memory'}:{episode_id}"
            if episode_key in episode_fingerprints and (
                str(doc.metadata.get("type") or "episodic_memory"),
                str(doc.metadata.get("date") or "").strip(),
            ) in current_episode_result_keys:
                content_duplicate_count += 1
                continue
        elif doc_type == "episodic_memory":
            legacy_date_key = ("episodic_memory", str(doc.metadata.get("date") or "").strip())
            if legacy_date_key in current_episode_result_keys:
                # 移行前のIDなしdailyは、現行revisionが同じ検索候補にある時だけ隠す。
                content_duplicate_count += 1
                continue

        content_key = doc.page_content[:100].strip()
        if content_key in seen_contents:
            content_duplicate_count += 1
            continue

        episodic_range = parse_range(doc.metadata)
        if episodic_range is not None and any(
            overlaps(episodic_range, seen_range)
            for seen_range in seen_episodic_ranges
        ):
            episodic_duplicate_count += 1
            continue

        seen_contents.add(content_key)
        if episodic_range is not None:
            seen_episodic_ranges.append(episodic_range)
        unique_results.append((doc, sim_score, arousal, decay, comp_score))

    return unique_results, content_duplicate_count, episodic_duplicate_count, identity_stale_count


def filter_meaningful_chunks(splits: List[Document]) -> tuple[List[Document], int]:
    """
    チャンク分割後に無意味なチャンクを除外する。
    - 短すぎるチャンク（10文字未満）
    - マークダウン記号のみのチャンク（*, -, #, **等）
    """
    MIN_CONTENT_LENGTH = 10
    # 除外対象のパターン: マークダウン記号のみ
    MEANINGLESS_PATTERNS = {'*', '-', '#', '**', '***', '---', '##', '###', '####'}

    filtered = []
    filtered_count = 0
    for doc in splits:
        content = doc.page_content.strip()
        # 短すぎるチャンクを除外
        if len(content) < MIN_CONTENT_LENGTH:
            filtered_count += 1
            continue
        # マークダウン記号のみのチャンクを除外
        if content in MEANINGLESS_PATTERNS:
            filtered_count += 1
            continue
        filtered.append(doc)
    return filtered, filtered_count


def calculate_time_decay(metadata: dict, *, now, rate) -> float:
    """
    メタデータの日付から時間減衰スコアを計算する。

    Args:
        metadata: {"date": "2026-01-15", ...} または {"created_at": "2026-01-15 10:00:00", ...}

    Returns:
        0.0（非常に古い）～ 1.0（今日）
    """

    # 日付を抽出（複数のフォーマットに対応）
    date_str = metadata.get("date") or metadata.get("created_at", "")

    if not date_str:
        return 0.5  # 日付不明は中立

    try:
        # 日付部分のみを抽出（"2026-01-15" or "2026-01-15 10:00:00"）
        date_part = str(date_str).split()[0]

        # 日付範囲の場合（"2026-01-01~2026-01-07"）は最新日を使用
        if "~" in date_part:
            date_part = date_part.split("~")[-1]

        record_date = datetime.strptime(date_part, "%Y-%m-%d")
        today = now()
        days_ago = (today - record_date).days

        if days_ago < 0:
            return 1.0  # 未来の日付は最新扱い

        # 指数減衰: decay = e^(-rate × days)
        decay_score = math.exp(-rate * days_ago)
        return decay_score

    except Exception:
        # パースエラー時は中立
        return 0.5


def is_system_spec_file(source_file: str) -> bool:
    system_spec_files = {
        "memory_system_specification.md",
        "nexus_ark_specification.md",
        "ai_development_guidelines.md",
        "gradio_notes.md",
        "ui_implementation_patterns.md",
        "settings_persistence_guidelines.md"
    }
    return source_file in system_spec_files


def score_results(results_with_scores, *, alpha, beta, gamma, calculate_decay):
    scored_results = []
    for doc, similarity_score in results_with_scores:
        arousal = doc.metadata.get("arousal", 0.5)  # デフォルト0.5（中立）
        time_decay = calculate_decay(doc.metadata)  # 0.0~1.0（新しいほど高い）

        # 3項式複合スコア:
        # - 類似度は低いほど良い（L2距離）
        # - Arousalは高いほど良い → (1 - arousal) で反転
        # - 時間減衰は新しいほど良い → (1 - decay) で古いほどペナルティ
        # - ただし高Arousal記憶は (1 - arousal) で減衰ペナルティを軽減
        time_penalty = (1.0 - time_decay) * (1.0 - arousal)  # Arousal高いと減衰無効化
        composite_score = alpha * similarity_score + beta * (1.0 - arousal) + gamma * time_penalty

        scored_results.append((doc, similarity_score, arousal, time_decay, composite_score))

    # 複合スコアでソート（低いほど良い）
    scored_results.sort(key=lambda x: x[4])
    return scored_results


def select_results(unique_results, *, score_threshold, include_scores):
    filtered_docs = []
    arousal_boost_count = 0
    for doc, sim_score, arousal, decay, comp_score in unique_results:
        # 判定ロジックの緩和:
        # 基本は sim_score <= score_threshold だが、
        # comp_score（再ランキング後の総合スコア）が十分に良い場合は救済する（0.6以下なら採用など）
        # または sim_score が閾値を僅かに超えても(閾値+0.15以内)、重要度が高ければ採用
        is_relevant = (sim_score <= score_threshold) or (comp_score <= 0.6 and sim_score <= score_threshold + 0.15)
        if arousal > 0.6:
            arousal_boost_count += 1
        if is_relevant:
            if include_scores:
                doc = doc.model_copy(update={"metadata": {**doc.metadata, "score": float(comp_score)}})
            filtered_docs.append(doc)
    return filtered_docs, arousal_boost_count
