# rag_manager.py (v6: Incremental Save / Checkpoint System)

import gc
import ctypes
import os
import pickle
import shutil
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Any, List, Dict, Optional, Set, Tuple, Union
import traceback
import logging
import json
import hashlib

import chat_latency
import knowledge_files
import math
import re
from collections import Counter
from datetime import date, datetime

from langchain_core.embeddings import Embeddings
from langchain_community.vectorstores import FAISS
from langchain_community.docstore.document import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from google.api_core import exceptions as google_exceptions

import constants
from rag_status import classify_index_message
import config_manager
from chat_log_compat import RESTORE_INDEX_MARKER
from file_lock_utils import locked_file, safe_json_write
import utils
import psutil

# ロギング設定
logger = logging.getLogger(__name__)


def local_embedding_model_id(model: str) -> str:
    """索引とエンティティ重複検出で同じローカルモデルを使う。"""
    if model in {"multilingual-e5-small", "multilingual-e5-base", "multilingual-e5-large"}:
        return f"intfloat/{model}"
    if model == "paraphrase-multilingual-MiniLM-L12-v2":
        return f"sentence-transformers/{model}"
    return model


class GeminiEmbedding2Embeddings(Embeddings):
    """Gemini Embedding 2の非集約text embeddingをLangChainへ接続する。"""

    MODEL_NAME = "gemini-embedding-2"
    OUTPUT_DIMENSIONALITY = 3072

    def __init__(self, api_key: str, *, client: Any = None):
        if client is None:
            from google import genai

            client = genai.Client(api_key=api_key)
        self.client = client

    @staticmethod
    def _document_text(text: str) -> str:
        return f"title: none | text: {text}"

    @staticmethod
    def _query_text(text: str) -> str:
        return f"task: search result | query: {text}"

    def _embed_separately(self, texts: List[str]) -> List[List[float]]:
        from google.genai import types

        contents = [
            types.Content(parts=[types.Part.from_text(text=text)])
            for text in texts
        ]
        result = self.client.models.embed_content(
            model=self.MODEL_NAME,
            contents=contents,
            config=types.EmbedContentConfig(
                output_dimensionality=self.OUTPUT_DIMENSIONALITY,
            ),
        )
        embeddings = [list(item.values) for item in (result.embeddings or [])]
        if len(embeddings) != len(texts):
            raise RuntimeError(
                "Gemini Embedding 2 returned an unexpected number of vectors: "
                f"inputs={len(texts)}, vectors={len(embeddings)}"
            )
        return embeddings

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []
        return self._embed_separately([self._document_text(text) for text in texts])

    def embed_query(self, text: str) -> List[float]:
        return self._embed_separately([self._query_text(text)])[0]


def _parse_episodic_date_range(metadata: Dict) -> Optional[Tuple[date, date]]:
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
            parsed_date = datetime.strptime(parts[0], "%Y-%m-%d").date()
            return parsed_date, parsed_date

        start_date = datetime.strptime(parts[0], "%Y-%m-%d").date()
        end_date = datetime.strptime(parts[1], "%Y-%m-%d").date()
    except ValueError:
        return None

    if start_date > end_date:
        return None

    return start_date, end_date


def _episodic_summary_fingerprint(summary: object) -> str:
    """エピソード本文の変更を検出するための安定したfingerprintを返す。"""
    text = "" if summary is None else str(summary)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _episodic_record_id(episode: Dict) -> str:
    """エピソードIDと本文fingerprintを含む差分更新用record IDを作る。"""
    date_str = str(episode.get("date") or "unknown").strip() or "unknown"
    episode_type = str(episode.get("type") or "episodic_memory").strip() or "episodic_memory"
    episode_id = str(episode.get("id") or "").strip()
    logical_id = episode_id or f"{episode_type}:{date_str}"
    fingerprint = _episodic_summary_fingerprint(episode.get("summary", ""))
    return f"episodic:{episode_type}:{logical_id}:{fingerprint}"


def _collect_episodic_documents(
    episodic_files: List[Path],
    processed_records: Set[str],
    existing_documents: Optional[List[Document]] = None,
) -> List[Tuple[str, Document]]:
    """月次／旧形式のエピソードを、通常dailyと補足を区別して収集する。"""
    pending_items: List[Tuple[str, Document]] = []
    for episodic_path in episodic_files:
        try:
            with open(episodic_path, "r", encoding="utf-8") as f:
                episodes = json.load(f)
        except Exception:
            continue
        if not isinstance(episodes, list):
            continue

        for episode in episodes:
            if not isinstance(episode, dict):
                continue
            summary = episode.get("summary", "")
            if not summary:
                continue

            date_str = str(episode.get("date", "unknown") or "unknown")
            episode_type = str(episode.get("type") or "episodic_memory")
            fingerprint = _episodic_summary_fingerprint(summary)
            record_id = _episodic_record_id(episode)
            if record_id in processed_records:
                continue
            legacy_record_id = f"episodic:{date_str}"
            if (
                episode_type != "lite_return_addendum"
                and legacy_record_id in processed_records
                and _legacy_episode_content_matches(episode, existing_documents or [])
            ):
                continue

            metadata = {
                "source": episodic_path.name,
                "type": episode_type,
                "date": date_str,
                "episode_fingerprint": fingerprint,
            }
            episode_id = str(episode.get("id") or "").strip()
            if episode_id:
                metadata["episode_id"] = episode_id
            for key in ("arousal", "created_at", "compressed", "monthly_compressed"):
                if key in episode:
                    metadata[key] = episode[key]

            content = f"日付: {date_str}\n内容: {summary}"
            pending_items.append((record_id, Document(page_content=content, metadata=metadata)))

    return pending_items


def _index_documents(index: object) -> List[Document]:
    """FAISS docstoreからDocumentを読み取る。索引を変更せずstubにも対応する。"""
    docstore = getattr(index, "docstore", None)
    documents = getattr(docstore, "_dict", None)
    if not isinstance(documents, dict):
        return []
    return [doc for doc in documents.values() if isinstance(doc, Document)]


def _legacy_episode_content_matches(
    episode: Dict,
    existing_documents: List[Document],
) -> bool:
    """旧形式の同日ベクトル本文が現行episode本文と一致するか確認する。

    旧collectorはspecial typeもepisodic_memoryとして保存していたため、
    帰宅補足を除く既存typeは本文一致時に旧ベクトルを再利用する。
    """
    if not existing_documents:
        return False
    episode_type = str(episode.get("type") or "episodic_memory")
    if episode_type == "lite_return_addendum":
        return False
    date_str = str(episode.get("date") or "").strip()
    summary = str(episode.get("summary") or "")
    if not date_str or not summary:
        return False

    expected = f"日付: {date_str}\n内容: {summary}"
    chunks = [
        str(doc.page_content)
        for doc in existing_documents
        if (doc.metadata or {}).get("type") == "episodic_memory"
        and str((doc.metadata or {}).get("date") or "").strip() == date_str
    ]
    if not chunks:
        return False
    if len(chunks) == 1 and chunks[0] == expected:
        return True

    def normalize_chunk(text: str) -> str:
        return re.sub(r"\s+", " ", text).strip()

    expected_chunk_sets = []
    splitter = RecursiveCharacterTextSplitter(chunk_size=300, chunk_overlap=50)
    for source_text in (expected, normalize_chunk(expected)):
        expected_chunk_sets.append(
            Counter(
                normalize_chunk(chunk)
                for chunk in splitter.split_text(source_text)
                if len(chunk.strip()) >= 10
                and chunk.strip() not in {"*", "-", "#", "**", "***", "---", "##", "###", "####"}
            )
        )
    actual_chunks = Counter(normalize_chunk(chunk) for chunk in chunks if len(chunk.strip()) >= 10)
    if any(actual_chunks == expected_chunks for expected_chunks in expected_chunk_sets):
        return True

    # 部分一致やchunk区間の被覆では改訂を同一本文と誤認するため、
    # 旧形式の互換判定は期待チャンク集合の完全一致までで終了する。
    return False


def _collect_current_episode_fingerprints(episodic_files: List[Path]) -> Dict[str, str]:
    """現行JSONにあるIDごとの本文fingerprintを返す。"""
    current: Dict[str, str] = {}
    for episodic_path in episodic_files:
        try:
            with open(episodic_path, "r", encoding="utf-8") as f:
                episodes = json.load(f)
        except Exception:
            continue
        if not isinstance(episodes, list):
            continue
        for episode in episodes:
            if not isinstance(episode, dict):
                continue
            episode_id = str(episode.get("id") or "").strip()
            if not episode_id:
                continue
            episode_type = str(episode.get("type") or "episodic_memory")
            current.setdefault(
                f"{episode_type}:{episode_id}",
                _episodic_summary_fingerprint(episode.get("summary", "")),
            )
    return current


def _date_ranges_overlap(left: Tuple[date, date], right: Tuple[date, date]) -> bool:
    return left[0] <= right[1] and right[0] <= left[1]


ScoredRAGResult = Tuple[Document, float, float, float, float]


def _collect_dream_insight_documents(memory_dir: Path, processed_records: Set[str]) -> List[Tuple[str, Document]]:
    """
    夢日記をRAG用Documentへ変換する。
    現行の月次保存先 memory/dreaming/*.json を優先し、レガシー insights.json も存在時のみ読む。
    """
    pending_items: List[Tuple[str, Document]] = []
    dream_files: List[Tuple[Path, str]] = []
    seen_record_ids = set(processed_records)

    dreaming_dir = memory_dir / "dreaming"
    if dreaming_dir.exists():
        dream_files.extend((path, f"dreaming/{path.name}") for path in sorted(dreaming_dir.glob("*.json")))

    legacy_insights_path = memory_dir / "insights.json"
    if legacy_insights_path.exists():
        dream_files.append((legacy_insights_path, "insights.json"))

    for dream_path, source_label in dream_files:
        try:
            with open(dream_path, 'r', encoding='utf-8') as f:
                insights = json.load(f)
            if not isinstance(insights, list):
                continue
            for item in insights:
                date_str = item.get('created_at', '').split(' ')[0]
                record_id = f"dream:{date_str}"
                if record_id not in seen_record_ids:
                    insight_content = item.get('insight', '')
                    strategy = item.get('strategy', '')
                    if insight_content:
                        content = f"【過去の夢・深層心理の記録 ({date_str})】\nトリガー: {item.get('trigger_topic','')}\n気づき: {insight_content}\n指針: {strategy}"
                        doc = Document(page_content=content, metadata={"source": source_label, "type": "dream_insight", "date": date_str})
                        pending_items.append((record_id, doc))
                        seen_record_ids.add(record_id)
        except Exception:
            pass

    return pending_items


def _collect_diary_documents(memory_dir: Path, processed_records: Set[str]) -> List[Tuple[str, Document]]:
    """日記ファイルをRAG用Documentへ変換する。memory_identity.txt は専用identity索引へ分離する。"""
    pending_items: List[Tuple[str, Document]] = []
    if not memory_dir.exists():
        return pending_items

    for f in memory_dir.glob("memory*.txt"):
        if f.name == "memory_identity.txt":
            continue
        if f.name.startswith("memory") and f.name.endswith(".txt"):
            try:
                content = f.read_text(encoding="utf-8")
                if content.strip():
                    content_hash = hashlib.md5(content.encode()).hexdigest()[:8]
                    record_id = f"diary:{f.name}:{content_hash}"
                    if record_id not in processed_records:
                        doc = Document(
                            page_content=content,
                            metadata={"source": f.name, "type": "diary", "path": str(f)}
                        )
                        pending_items.append((record_id, doc))
            except Exception as e:
                print(f"  - 日記ファイル読み込みエラー ({f.name}): {e}")

    return pending_items


def _collect_identity_documents(memory_dir: Path, processed_records: Set[str]) -> Tuple[List[Tuple[str, Document]], Dict[str, str]]:
    """memory_identity.txt を専用identity型としてRAG用Documentへ変換し、現行ハッシュを返す。"""
    pending_items: List[Tuple[str, Document]] = []
    current_hashes: Dict[str, str] = {}
    identity_path = memory_dir / "memory_identity.txt"
    if not identity_path.exists():
        return pending_items, current_hashes

    try:
        content = identity_path.read_text(encoding="utf-8")
        if not content.strip():
            return pending_items, current_hashes

        content_hash = hashlib.md5(content.encode()).hexdigest()[:8]
        current_hashes[identity_path.name] = content_hash
        record_id = f"identity:{identity_path.name}:{content_hash}"
        if record_id not in processed_records:
            doc = Document(
                page_content=content,
                metadata={
                    "source": identity_path.name,
                    "type": "identity",
                    "path": str(identity_path),
                    "identity_hash": content_hash,
                }
            )
            pending_items.append((record_id, doc))
    except Exception as e:
        print(f"  - 永続記憶ファイル読み込みエラー ({identity_path.name}): {e}")

    return pending_items, current_hashes


_NOTE_TIMESTAMP_RE = re.compile(
    r"(?m)^\s*📝\s*(\d{4}-\d{2}-\d{2})(?:\s+(\d{2}:\d{2}))?\s*$"
)


def _split_timestamped_note_entries(content: str) -> List[Tuple[str, str]]:
    """タイムスタンプ付きノートを、日時の出典を失わないエントリ単位へ分割する。"""
    text = str(content or "")
    matches = list(_NOTE_TIMESTAMP_RE.finditer(text))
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


def _collect_current_note_documents(
    notes_dir: Path,
    processed_records: Set[str],
) -> List[Tuple[str, Document]]:
    """現行ノートを収集し、創作ノートだけは日時単位・創作区分で索引化する。"""
    pending_items: List[Tuple[str, Document]] = []
    for filename in [constants.RESEARCH_NOTES_FILENAME, constants.CREATIVE_NOTES_FILENAME]:
        note_path = notes_dir / filename
        if not note_path.exists():
            continue
        try:
            content = note_path.read_text(encoding="utf-8")
            if not content.strip():
                continue

            if filename == constants.CREATIVE_NOTES_FILENAME:
                entries = _split_timestamped_note_entries(content)
                if entries:
                    for recorded_at, body in entries:
                        content_hash = hashlib.md5(body.encode()).hexdigest()[:12]
                        record_id = f"creative_note:{recorded_at}:{content_hash}"
                        if record_id in processed_records:
                            continue
                        dated_content = (
                            "【創作ノートの過去記録】\n"
                            f"記録日時: {recorded_at}\n"
                            "注意: 創作表現であり、現在の事実や予定を示す根拠ではありません。\n"
                            f"{body}"
                        )
                        pending_items.append((
                            record_id,
                            Document(
                                page_content=dated_content,
                                metadata={
                                    "source": filename,
                                    "type": "creative_note",
                                    "path": str(note_path),
                                    "date": recorded_at.split()[0],
                                    "created_at": recorded_at,
                                    "epistemic_status": "creative",
                                },
                            ),
                        ))
                    continue

                # 旧形式で日時がない場合も、創作物であることを明示する。
                content_hash = hashlib.md5(content.encode()).hexdigest()[:8]
                record_id = f"creative_note:{filename}:{content_hash}"
                if record_id not in processed_records:
                    pending_items.append((
                        record_id,
                        Document(
                            page_content=(
                                "【創作ノートの記録】\n"
                                "注意: 記録日時不明の創作表現であり、現在の事実や予定を示す根拠ではありません。\n"
                                f"{content}"
                            ),
                            metadata={
                                "source": filename,
                                "type": "creative_note",
                                "path": str(note_path),
                                "epistemic_status": "creative",
                            },
                        ),
                    ))
                continue

            content_hash = hashlib.md5(content.encode()).hexdigest()[:8]
            record_id = f"note:{filename}:{content_hash}"
            if record_id not in processed_records:
                pending_items.append((
                    record_id,
                    Document(
                        page_content=content,
                        metadata={
                            "source": filename,
                            "type": "research_notes",
                            "path": str(note_path),
                        },
                    ),
                ))
        except Exception as e:
            print(f"  - ノート読み込みエラー ({filename}): {e}")
    return pending_items


def _is_legacy_unprovenanced_creative_document(doc: Document) -> bool:
    """旧索引に残る、日時・創作区分なしのcreative_notes全文チャンクを識別する。"""
    metadata = getattr(doc, "metadata", {}) or {}
    return (
        str(metadata.get("source") or "").casefold()
        == constants.CREATIVE_NOTES_FILENAME.casefold()
        and metadata.get("type") == "note"
    )


def _dedupe_scored_rag_results(
    scored_results: List[ScoredRAGResult],
    current_identity_hashes: Optional[Dict[str, str]] = None,
    current_episode_fingerprints: Optional[Dict[str, str]] = None,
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

        episodic_range = _parse_episodic_date_range(doc.metadata)
        if episodic_range is not None and any(
            _date_ranges_overlap(episodic_range, seen_range)
            for seen_range in seen_episodic_ranges
        ):
            episodic_duplicate_count += 1
            continue

        seen_contents.add(content_key)
        if episodic_range is not None:
            seen_episodic_ranges.append(episodic_range)
        unique_results.append((doc, sim_score, arousal, decay, comp_score))

    return unique_results, content_duplicate_count, episodic_duplicate_count, identity_stale_count


def _current_knowledge_results(results, room_dir):
    """古い索引を読む場合も、削除済み・差し替え済みの資料を返さない。"""
    knowledge_dir = room_dir / "knowledge"
    if knowledge_dir.is_symlink():
        return []
    revisions = {}
    current = []
    for doc, score in results:
        source = str(doc.metadata.get("source") or "").replace("\\", "/").rsplit("/", 1)[-1]
        file = knowledge_dir / source
        if file.suffix.lower() not in knowledge_files.SUFFIXES or file.is_symlink() or not file.is_file():
            continue
        expected = doc.metadata.get("knowledge_sha256")
        key = (source, bool(expected))
        if key not in revisions:
            try:
                revisions[key] = (
                    knowledge_files.source_digest(file) if expected else file.read_text(encoding="utf-8")
                )
            except (OSError, UnicodeError):
                revisions[key] = None
        value = revisions[key]
        if value is None or (value != expected if expected else doc.page_content.strip() not in value):
            continue
        current.append((doc, score))
    return current


class RotatingEmbeddings(Embeddings):
    """
    APIキーローテーションに対応したエンベディングラッパー。
    FAISSオブジェクト等に渡された後でも、RAGManagerの最新のAPIキーに基づく
    エンベディングモデルを動的に使用する。
    """
    def __init__(self, manager: 'RAGManager', *, reject_missing=False):
        self.manager = manager
        self.reject_missing = reject_missing
    
    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        # [2026-04-28 安定化] 検索時と索引作成時のベクトル不一致を防ぐため task_type を統一
        actual = self.manager._get_actual_embeddings(task_type="retrieval_document")
        try:
            embeddings = actual.embed_documents(texts)
            if len(embeddings) == len(texts):
                return embeddings
            
            # 長さが一致しない場合（API側で一部がフィルタリングされた可能性など）
            print(f"      [RAG Warning] ベクトル化結果の数が一致しません (Docs:{len(texts)}, Embs:{len(embeddings)})。個別処理に切り替えます。")
        except Exception as e:
            # ネットワークエラー等は上位（_create_index_in_batches）のリトライに任せるが、
            # 明らかな引数/形式エラーや長さ不一致エラーの場合は個別処理を試みる
            err_msg = str(e)
            if "equal length" in err_msg or "400" in err_msg:
                print(f"      [RAG Warning] 一括ベクトル化でエラーが発生しました。個別処理を試みます: {e}")
            else:
                raise e

        # 個別処理によるフォールバック
        results = []
        for i, t in enumerate(texts):
            try:
                # 1件ずつ処理することで、問題のあるチャンクを特定・スキップ可能にする
                emb = actual.embed_query(t)
                results.append(emb)
            except Exception as ee:
                print(f"      ! チャンク [{i}] のベクトル化に失敗しました (スキップ): {ee}")
                if self.reject_missing:
                    raise
                # 失敗したチャンクには0ベクトルを詰め、インデックス全体の崩壊を防ぐ
                # 次元数は既存の結果から取得するか、取得できなければ再度試行
                dim = 768 # Gemini Embedding のデフォルト
                if results and len(results[0]) > 0:
                    dim = len(results[0])
                results.append([0.0] * dim)
        
        return results
    
    def embed_query(self, text: str) -> List[float]:
        return self.query_vector(text, dimension=None)

    def query_vector(self, text: str, *, dimension: Optional[int]) -> List[float]:
        # 索引作成時と同じ task_type を保つ。入力の整形は各実装の embed_query に任せる。
        task = "retrieval_document"
        with chat_latency.span("embedding_setup"):
            actual = self.manager._get_actual_embeddings(task_type=task)
        provider, contract = getattr(self.manager, "_query_contracts", {}).get(task, ("unknown", None))
        cache = chat_latency.embedding_cache() if dimension else None
        key = None
        if cache is not None and contract is not None:
            key = (self.manager.room_dir, contract, task, dimension, text)
            try:
                hash(key)
            except TypeError:
                # SDK が複合設定を返しても通常検索は続ける。
                key = None
            if key is not None and key in cache:
                with chat_latency.span("embedding_hit", model=provider):
                    return list(cache[key])

        with chat_latency.span("embedding", model=provider):
            vector = actual.embed_query(text)
            if key is not None and (
                len(vector) != dimension or not all(math.isfinite(x) for x in vector)
            ):
                raise ValueError("Invalid query embedding")
        if key is not None:
            cache[key] = tuple(vector)
        return vector


class RAGManager:
    # インデックスをメモリ上に保持するキャッシュ {str(path): (FAISS_db, timestamp)}
    _index_cache: Dict[str, Tuple[FAISS, float]] = {}
    _index_cache_lock = threading.RLock()
    _legacy_document_cache: Dict[str, Tuple[float, List[Document]]] = {}
    _model_mismatch_notices: Set[str] = set()
    INDEX_LABELS = {
        "faiss_index_static": "記憶索引",
        "faiss_index_dynamic": "ナレッジ索引",
        "current_log_index": "現行ログ索引",
        "faiss_index": "旧形式の記憶索引",
    }
    INDEX_DATA_FILENAMES = ("index.faiss", "index.pkl", "docstore.json")

    @classmethod
    def clear_cache(cls):
        """
        メモリ上のインデックスキャッシュをクリアする。
        OSレベルのファイルロックを解除するために、マイグレーション前などに呼び出す。
        """
        from api.chat_execution_log import clear_history_mutation_cache

        clear_history_mutation_cache()
        with cls._index_cache_lock:
            if cls._index_cache:
                print(f"[RAGManager] Clearing {len(cls._index_cache)} cached indices from memory.")
                cls._index_cache.clear()
            cls._legacy_document_cache.clear()
        gc.collect() # メモリ解放とファイルハンドル解放を促す
        if os.name == "posix":
            try:
                ctypes.CDLL("libc.so.6").malloc_trim(0)
            except Exception:
                pass

    def __init__(self, room_name: str, api_key: str, *, pin_api_key: bool = False):
        self.room_name = room_name
        self.api_key = api_key
        self.pin_api_key = bool(pin_api_key)
        
        # --- [API Key Rotation Limit] ---
        # このセッションで試行したキーとその回数を記録
        self.tried_keys: Dict[str, int] = {}
        self.rotation_session_revivals = 0
        self.room_dir = Path(constants.ROOMS_DIR) / room_name
        self.rag_data_dir = self.room_dir / "rag_data"
        
        # [v0.2.0-fix] Legacy path support: "faiss_index" -> "faiss_index_static"
        # 配布パッケージなどで古いフォルダ名のままになっている場合、互換性を維持して読み込む
        legacy_index_path = self.rag_data_dir / "faiss_index"
        self.static_index_path = self.rag_data_dir / "faiss_index_static"
        
        if legacy_index_path.exists() and not self.static_index_path.exists():
            print(f"[RAGManager] Legacy index detected ('faiss_index'). Using as static index.")
            # 読み取り専用で運用されることが多いため、リネームせず参照先を変更するか、
            # あるいは次回保存時に static に移行されるようにパスだけセットする。
            # ここではシンプルに「存在すればそちらを読む」ようにパス変数を上書きする手もあるが、
            # 保存時に混乱するため、起動時にリネームを試みるのが最善。
            try:
                legacy_index_path.rename(self.static_index_path)
                print(f"  -> Renamed to 'faiss_index_static' for consistency.")
            except Exception as e:
                print(f"  -> Rename failed ({e}). Using legacy path for read-only access.")
                self.static_index_path = legacy_index_path

        self.dynamic_index_path = self.rag_data_dir / "faiss_index_dynamic"
        self.processed_files_record = self.rag_data_dir / "processed_static_files.json"
        self.identity_current_record = self.rag_data_dir / "identity_current.json"
        self.last_rebuild_result: Dict[str, Any] = {
            "success": False,
            "message": "完全再構築はまだ実行されていません。",
            "errors": [],
        }
        
        self.rag_data_dir.mkdir(parents=True, exist_ok=True)

        # [v0.2.6-fix] Windowsの日本語パス問題を事前検出して警告
        # FAISSのネイティブC++コードは非ASCII文字を含むパスを開けない場合がある
        if os.name == 'nt':
            try:
                # [2026-04-29 FIX] ルーム名（キャラクター名）のみが日本語の場合は回避策があるため警告しない
                # Nexus Ark本体の設置パス（charactersフォルダの親以上）が日本語を含む場合のみ警告する
                rooms_parent_path = Path(constants.ROOMS_DIR).resolve()
                if any(ord(c) > 127 for c in str(rooms_parent_path)):
                    utils.add_system_notice(
                        "RAG警告: インデックスの保存先パスに日本語等の非ASCII文字が含まれています。"
                        "FAISSが正常に動作しない可能性があります。"
                        "【対処法】もしエラーが出る場合は、Nexus Arkを英数字のみのパス（例: C:\\nexus_ark）に移動することをお勧めします。",
                        level="warning"
                    )
                    print(f"[RAGManager] ⚠️ 非ASCIIパス検出 (Base): {rooms_parent_path}")
            except Exception:
                pass

        # エンベディングモードを設定から取得
        effective_settings = config_manager.get_effective_settings(room_name)
        embedding_mode = effective_settings.get("embedding_mode", "api")
        self.embedding_mode = embedding_mode if embedding_mode in ("local", "api") else "api"

        # [2026-06-23 FIX] エンベディングは内部処理。共通設定のキー/ローテーションに従い、
        # ルーム個別の有料キー等を波及させない（最終応答のみ個別設定に従う方針と一貫）。
        # Gemini API エンベディング時のみ対象（local/OpenAIは自前の設定を使う）。
        if self.embedding_mode == "api" and not self.pin_api_key:
            try:
                common_key = config_manager.get_active_gemini_api_key(None)
                if common_key:
                    self.api_key = common_key
            except Exception:
                pass

        # エンベディングの初期化
        self.actual_embeddings = {}  # 実際のGoogle/Localインスタンス
        self._query_contracts = {}
        self.wrapper_embeddings = RotatingEmbeddings(self) # FAISS等に渡す永続ラッパー
        print(f"[RAGManager] エンベディングモード: {self.embedding_mode} (遅延初期化待ち)")

    def _reset_rotation_session(self) -> None:
        """RAG内のキー試行セッション状態を初期化する。"""
        self.tried_keys.clear()
        self.rotation_session_revivals = 0

    def _get_embedding_model_id(self) -> str:
        """現在のエンベディング設定を識別するユニークなIDを返す"""
        settings = config_manager.get_internal_model_settings()
        provider = settings.get("embedding_provider", "google")
        # [2026-04-29 FIX] "gemini" は旧形式の値。内部的には "google" として処理する
        if provider == "gemini":
            provider = "google"
        if provider != "openai":
            provider = "google"
        
        if self.embedding_mode == "local":
            model_name = settings.get("embedding_model", "unknown-local")
            return f"local:{model_name}"
        else:
            model_name = settings.get("embedding_model", constants.EMBEDDING_MODEL)
            # モデル名からカッコ書きなどを除去
            model_name = utils.sanitize_model_name(model_name)
            return f"{provider}:{model_name}"

    def _index_label(self, target_path: Path) -> str:
        """索引パスをユーザー向けの名称へ変換する。"""
        return self.INDEX_LABELS.get(Path(target_path).name, Path(target_path).name)

    def inspect_index_compatibility(self, target_path: Path) -> Dict[str, Any]:
        """索引実体とmodel_info.jsonを確認し、現在設定との互換性を返す。"""
        target_path = Path(target_path)
        current_model_id = self._get_embedding_model_id()
        result: Dict[str, Any] = {
            "path": str(target_path),
            "label": self._index_label(target_path),
            "path_exists": target_path.exists(),
            "exists": False,
            "compatible": True,
            "saved_model_id": None,
            "current_model_id": current_model_id,
            "reason": "missing",
        }
        if not target_path.exists():
            return result

        has_index_data = any(
            (target_path / filename).exists()
            for filename in self.INDEX_DATA_FILENAMES
        )
        if not has_index_data:
            # 空ディレクトリや model_info.json だけの準備状態は「索引未作成」。
            # 記憶システムを使っていないルームへ不一致警告を出さない。
            result["reason"] = "index_not_created"
            return result

        result["exists"] = True

        model_info_path = target_path / "model_info.json"
        if not model_info_path.exists():
            result.update(compatible=False, reason="model_info_missing")
            return result

        try:
            with open(model_info_path, "r", encoding="utf-8") as f:
                info = json.load(f)
        except (OSError, json.JSONDecodeError):
            result.update(compatible=False, reason="model_info_invalid")
            return result

        saved_model_id = info.get("model_id") if isinstance(info, dict) else None
        result["saved_model_id"] = saved_model_id
        if not saved_model_id:
            result.update(compatible=False, reason="model_id_missing")
        elif saved_model_id != current_model_id:
            result.update(compatible=False, reason="model_mismatch")
        else:
            result["reason"] = "compatible"
        return result

    @staticmethod
    def _is_retired_preview_index(inspection: Dict[str, Any]) -> bool:
        return (
            inspection.get("exists")
            and inspection.get("reason") == "model_mismatch"
            and inspection.get("saved_model_id") == "google:gemini-embedding-2-preview"
            and inspection.get("current_model_id") == "google:gemini-embedding-2"
        )

    def _legacy_keyword_results(self, target_path: Path, query: str, k: int) -> List[Tuple[Document, float]]:
        """旧previewの文書だけをキーワード検索する。ベクトル比較・API呼出し・索引変更はしない。"""
        inspection = self.inspect_index_compatibility(target_path)
        if not self._is_retired_preview_index(inspection):
            return []
        record = Path(target_path) / "index.pkl"
        if not record.is_file() or record.is_symlink():
            return []
        try:
            cache_key = str(record.resolve())
            mtime = record.stat().st_mtime_ns
            with RAGManager._index_cache_lock:
                cached = RAGManager._legacy_document_cache.get(cache_key)
            if cached is not None and cached[0] == mtime:
                documents = cached[1]
            else:
                # Nexus Ark自身が保存したFAISS docstoreを既存のload_localと同じ信頼境界で読む。
                with record.open("rb") as stream:
                    docstore, id_map = pickle.load(stream)
                documents = [
                    docstore.search(doc_id)
                    for _, doc_id in sorted(id_map.items())
                ]
                documents = [doc for doc in documents if isinstance(doc, Document)]
                with RAGManager._index_cache_lock:
                    RAGManager._legacy_document_cache[cache_key] = (mtime, documents)
        except (OSError, ValueError, TypeError, AttributeError, KeyError, pickle.UnpicklingError) as exc:
            print(f"--- [RAG Legacy Search] 旧索引文書を読めません: {type(exc).__name__} ---")
            return []

        parts = re.findall(r"[a-z0-9_]{2,}|[぀-ヿ㐀-鿿]{2,}|[㐀-鿿]", query.casefold())
        terms = []
        for part in parts:
            terms.append((part, 3 if len(part) > 2 else 2))
            if len(part) >= 4 and not part.isascii():
                terms.extend((part[i:i + 2], 1) for i in range(len(part) - 1))
        if not terms:
            return []
        total_weight = sum(weight for _, weight in terms)
        matches = []
        for doc in documents:
            body = doc.page_content.casefold()
            coverage = sum(weight for term, weight in terms if term in body) / total_weight
            if coverage <= 0:
                continue
            # 通常のRAG閾値内の距離へ写像するが、意味検索との同等性は主張しない。
            matches.append((doc, 1.1 - min(coverage, 1.0)))
        matches.sort(key=lambda pair: pair[1])
        return matches[:max(0, k)]

    def _notify_incompatible_index(self, inspection: Dict[str, Any]) -> None:
        """同じ不一致をプロセス中1回だけ、索引名付きで通知する。"""
        if inspection.get("compatible") or not inspection.get("exists"):
            return

        label = inspection.get("label", "RAG索引")
        saved_model_id = inspection.get("saved_model_id") or "不明（モデル情報なし）"
        current_model_id = inspection.get("current_model_id") or "不明"
        reason = inspection.get("reason", "unknown")
        signature = "|".join(
            [
                self.room_name,
                str(Path(inspection.get("path", "")).resolve()),
                str(saved_model_id),
                str(current_model_id),
                str(reason),
            ]
        )
        if signature in self._model_mismatch_notices:
            return
        self._model_mismatch_notices.add(signature)

        if (
            saved_model_id == "google:gemini-embedding-2-preview"
            and current_model_id == "google:gemini-embedding-2"
        ):
            msg = (
                f"RAG警告: {label}はGoogleのGemini Embedding 2プレビュー版（{saved_model_id}）で作成されています。"
                f"現在の設定は安定版（{current_model_id}）です。Nexus Arkの更新で設定が自動的に切り替わった場合も、この警告が表示されます。"
                "異なるモデルのベクトルを混ぜないため、旧索引への追記と意味検索を停止しました。"
                "旧索引内の文書はローカルのキーワード検索で参照します。"
                "意味検索と索引更新を使いたい場合のみ、中央「記憶・ノート」→「記憶」→"
                "「🛠️ 記憶のメンテナンス (手動実行)」→「🔍 記憶索引 (RAG) の再構築」にある"
                "「🗑️ 索引を初期化して再構築」を実行してください。"
                "再構築にはEmbedding APIの利用料金と時間がかかる場合があります。"
            )
        else:
            msg = (
                f"RAG警告: {label}のモデル（{saved_model_id}）と現在の設定（{current_model_id}）が一致しません。"
                "旧索引への追記と検索を停止しました。記憶・ノートの「🗑️ 索引を初期化して再構築」を実行してください。"
            )
        utils.add_system_notice(msg, level="warning")
        print(f"--- [RAG Model Guard] {msg} ---")

    def _incremental_update_block_message(self, target_path: Path) -> Optional[str]:
        """既存索引が現在モデルと非互換なら差分更新を拒否する。"""
        inspection = self.inspect_index_compatibility(target_path)
        if not inspection.get("exists") or inspection.get("compatible"):
            return None
        self._notify_incompatible_index(inspection)
        if self._is_retired_preview_index(inspection):
            return (
                f"⚠️ {inspection['label']}: 旧preview索引を保護するため更新を中止しました。"
                "旧文書はローカルのキーワード検索で参照できます。"
                "意味検索と索引更新が必要な場合のみ、料金と時間を確認して完全再構築を選んでください。"
            )
        return (
            f"⚠️ {inspection['label']}: 既存索引のモデルが現在設定と一致しないため更新を中止しました。"
            "「🗑️ 索引を初期化して再構築」を実行してください。"
        )

    def validate_existing_index_models(self) -> List[str]:
        """存在する全索引が現在モデルで読める状態か検証し、問題一覧を返す。"""
        errors: List[str] = []
        paths = [
            self.rag_data_dir / "faiss_index_static",
            self.rag_data_dir / "faiss_index_dynamic",
            self.rag_data_dir / "current_log_index",
            self.rag_data_dir / "faiss_index",
        ]
        for path in paths:
            inspection = self.inspect_index_compatibility(path)
            if inspection.get("exists") and not inspection.get("compatible"):
                saved = inspection.get("saved_model_id") or "不明"
                errors.append(
                    f"{inspection['label']}: 保存モデル={saved}, "
                    f"現在モデル={inspection['current_model_id']}, 状態={inspection['reason']}"
                )
        return errors

    def _get_embeddings(self):
        """FAISS等に渡すための、キー回転に追従するラッパーを取得する"""
        return self.wrapper_embeddings

    def _resolve_tried_key_ref(self, key_ref: str) -> tuple[str, str] | None:
        """tried_keys 内のキー名/キー値混在を吸収して (key_name, key_value) にする。"""
        if key_ref in config_manager.GEMINI_API_KEYS:
            key_value = config_manager.GEMINI_API_KEYS.get(key_ref)
            return (key_ref, key_value) if key_value else None

        key_name = config_manager.get_key_name_by_value(key_ref)
        if not key_name or key_name == "Unknown":
            return None
        return key_name, key_ref

    def _sleep_for_rotation_revival(self, total_seconds: int = 60) -> None:
        """RPM窓の回復待ち。テストで monkeypatch しやすいよう分離する。"""
        remaining = total_seconds
        while remaining > 0:
            step = min(10, remaining)
            time.sleep(step)
            remaining -= step

    def _try_revive_rotation_session(self, model_name: str) -> Union[str, bool]:
        """試行済みラチェットから、回復済みキーを最大2回だけ復活させる。"""
        if self.rotation_session_revivals >= 2:
            print("      [RAG Rotation] Session revival limit reached. Giving up this cycle.")
            return False

        paid_keys = set(config_manager.CONFIG_GLOBAL.get("paid_api_key_names", []) or [])
        candidates = []
        for key_ref in list(self.tried_keys.keys()):
            resolved = self._resolve_tried_key_ref(key_ref)
            if not resolved:
                continue
            key_name, key_value = resolved
            if config_manager.is_key_exhausted(key_name, model_name=model_name):
                continue
            candidates.append((0 if key_name in paid_keys else 1, key_name, key_value))

        if not candidates:
            return False

        _, revived_key_name, revived_key_value = sorted(candidates, key=lambda item: (item[0], item[1]))[0]
        self.rotation_session_revivals += 1
        print(
            f"      [RAG Rotation] Reviving tried key '{revived_key_name}' "
            f"after RPM cooldown ({self.rotation_session_revivals}/2)."
        )
        self._sleep_for_rotation_revival(60)
        self.tried_keys.pop(revived_key_name, None)
        self.tried_keys.pop(revived_key_value, None)
        self.api_key = revived_key_value
        self.actual_embeddings = {}
        return "switched"

    def _get_actual_embeddings(self, task_type="retrieval_document"):
        """実際のエンベディングインスタンスを取得（必要に応じて初期化/再生成）"""
        
        if task_type in self.actual_embeddings:
            return self.actual_embeddings[task_type]
        
        if self.embedding_mode == "local":
            try:
                # 非常に重いライブラリをここで初めて呼ぶ
                from langchain_community.embeddings import HuggingFaceEmbeddings
                
                settings = config_manager.get_internal_model_settings()
                raw_model_name = settings.get("embedding_model", "multilingual-e5-small")
                
                hf_model_id = local_embedding_model_id(raw_model_name)

                self.actual_embeddings[task_type] = HuggingFaceEmbeddings(model_name=hf_model_id)
                provider, model_name = "local", hf_model_id
                self._local_query_model = raw_model_name
            except Exception as e:
                # 警告を強調
                print(f"\n" + "!"*60)
                print(f"[RAGManager] 警告: ローカルエンベディングの初期化に失敗しました。")
                print(f"  - 原因: {e}")
                
                # システム通知を追加
                utils.add_system_notice(
                    f"RAG警告: ローカルエンベディングの初期化に失敗し、Google APIにフォールバックしました (原因: {e})",
                    level="warning"
                )
                settings = config_manager.get_internal_model_settings()
                model_name = settings.get("embedding_model", constants.EMBEDDING_MODEL)
                model_name = utils.sanitize_model_name(model_name)
                provider = "google"
                print(f"  - 処置: Google API ({model_name}) にフォールバックします。")
                print(f"!"*60 + "\n")
                
                if model_name == GeminiEmbedding2Embeddings.MODEL_NAME:
                    self.actual_embeddings[task_type] = GeminiEmbedding2Embeddings(
                        self.api_key
                    )
                else:
                    from langchain_google_genai import GoogleGenerativeAIEmbeddings
                    self.actual_embeddings[task_type] = GoogleGenerativeAIEmbeddings(
                        model=model_name,
                        google_api_key=self.api_key,
                        task_type=task_type
                    )
        else:
            # API エンベディングを使用 (Google または OpenAI)
            settings = config_manager.get_internal_model_settings()
            provider = settings.get("embedding_provider", "google")
            # [2026-04-29 FIX] "gemini" は旧形式の値。内部的には "google" として処理する
            if provider == "gemini":
                provider = "google"
            if provider != "openai":
                provider = "google"
            model_name = settings.get("embedding_model", constants.EMBEDDING_MODEL)
            model_name = utils.sanitize_model_name(model_name)

            if provider == "openai":
                try:
                    from langchain_openai import OpenAIEmbeddings
                    # アクティブなOpenAIプロファイルからAPIキーとBaseURLを取得
                    openai_setting = config_manager.get_active_openai_setting()
                    if openai_setting:
                        self.actual_embeddings[task_type] = OpenAIEmbeddings(
                            model=model_name,
                            openai_api_key=openai_setting.get("api_key"),
                            openai_api_base=openai_setting.get("base_url")
                        )
                    else:
                        raise ValueError("有効なOpenAIプロファイルが見つかりません。")
                except Exception:
                    # フォールバック: Google
                    provider = "google"

            if provider == "google":
                # Gemini API エンベディングを使用
                if model_name == GeminiEmbedding2Embeddings.MODEL_NAME:
                    self.actual_embeddings[task_type] = GeminiEmbedding2Embeddings(
                        self.api_key
                    )
                else:
                    from langchain_google_genai import GoogleGenerativeAIEmbeddings
                    self.actual_embeddings[task_type] = GoogleGenerativeAIEmbeddings(
                        model=model_name,
                        google_api_key=self.api_key,
                        task_type=task_type
                    )
            
        if task_type not in self.actual_embeddings:
            raise RuntimeError(
                f"RAGエンベディングの初期化に失敗しました。"
                f"task_type={task_type}, embedding_mode={self.embedding_mode}"
            )
        # 初期化後の実効値を固定する。フォールバック先やプロファイル変更を
        # 後から設定ファイルの値だけで推定しない。接続情報を計測に渡さない。
        actual = self.actual_embeddings[task_type]
        if provider == "openai":
            secret = openai_setting.get("api_key")
            endpoint = (openai_setting.get("name"), openai_setting.get("base_url"),
                        getattr(actual, "openai_api_base", None))
        elif provider == "google":
            secret = self.api_key
            client = getattr(actual, "client", None)
            endpoint = (
                getattr(client, "vertexai", None), getattr(actual, "base_url", None),
                getattr(actual, "project", None), getattr(actual, "location", None),
                os.getenv("GOOGLE_GEMINI_BASE_URL"), os.getenv("GOOGLE_VERTEX_BASE_URL"),
            )
            # ADC の資格情報はキーだけで同一性を証明できない。
            if getattr(client, "vertexai", False) or getattr(actual, "credentials", None) is not None:
                secret = None
        else:
            secret, endpoint = None, None
        contract = None
        if provider == "local" or (isinstance(secret, str) and secret):
            credential = hashlib.sha256(secret.encode()).digest() if secret else None
            # クラスでクエリの前処理（Gemini 2 の prefix 等）を区別する。
            contract = (
                provider, type(actual), model_name, credential, endpoint,
                getattr(actual, "model", None), getattr(actual, "model_name", None),
                getattr(actual, "task_type", None), getattr(actual, "dimensions", None),
                getattr(actual, "OUTPUT_DIMENSIONALITY", None),
                getattr(actual, "output_dimensionality", None),
            )
        self._query_contracts[task_type] = (provider, contract)
        return actual

    def _rotate_api_key(self, error_str: str) -> Union[str, bool]:
        """
        429エラー時にAPIキーをローテーションする。
        制限の種類（PerMinute vs PerDay）を判別し、適切に処理する。
        
        Returns:
            "waited":   待機完了（同じキーでリトライ可能）
            "switched": キー切替済み（新しいキーでリトライ可能）
            False:      リトライ不可（全キー枯渇、または日次上限でローテーションOFF）
        """
        if self.pin_api_key:
            return False

        if not ("429" in error_str or "ResourceExhausted" in error_str):
            return False

        if self.embedding_mode == "local":
            return False

        # --- [核心]制限種類の判定 ---
        import re
        is_daily_limit = "PerDay" in error_str or "Daily" in error_str
        is_per_minute = "PerMinute" in error_str
        
        # APIが提案するリトライ待機時間を抽出
        retry_delay = None
        match = re.search(r'retryDelay.*?(\d+(?:\.\d+)?)s', error_str)
        if match:
            retry_delay = float(match.group(1))

        # 現在のキー名を特定
        key_name = config_manager.get_key_name_by_value(self.api_key)

        # --- Case A: 1分あたりの制限 (PerMinute) ---
        # [2026-04-28 fix] retry_delay がある場合はRPM制限とみなし、十分な待機を行う。
        # RPMは60秒でリセットされるため、3回までは同じキーでリトライする。
        if (is_per_minute or retry_delay) and not is_daily_limit:
            wait_count = self.tried_keys.get(self.api_key, 0)
            if wait_count >= 3:
                print(f"      [RAG Rotation] RPM limit persisted after {wait_count} waits on '{key_name}'. Forcing key switch...")
                is_daily_limit = True # Case B へ落として切り替えさせる
            else:
                wait = min(retry_delay + 5, 75) if retry_delay else 60
                print(f"      [RAG Rotation] PerMinute limit on '{key_name}' (wait {wait_count+1}/3). Waiting {wait:.1f}s...")
                time.sleep(wait)
                self.tried_keys[self.api_key] = wait_count + 1
                return "waited"

        # --- Case B: 1日あたりの制限 (PerDay) または判別不能な制限 ---
        if key_name != "Unknown":
            # [2026-04-26 強化] モデル名を明示して、Text(Chat)等への影響を回避
            model_id = self._get_embedding_model_id()
            clean_model_name = model_id.split(":")[-1] if ":" in model_id else model_id
            config_manager.mark_key_as_exhausted(key_name, model_name=clean_model_name)
            
            # 有料キーは mark_key_as_exhausted 内でスキップされるが、ここでのtried_keys追加は続行
            print(f"      [RAG Rotation] Key '{key_name}' marked as exhausted for model '{clean_model_name}'.")
        
        # ローテーション設定確認
        # [2026-03-20 FIX] RAG操作はシステム全体の設定を優先すべきため、グローバル設定を第一参照とする
        rotation_enabled = config_manager.CONFIG_GLOBAL.get("enable_api_key_rotation")
        
        # もしグローバル設定が明示的に設定されていない場合のみ、ルーム設定やデフォルト(True)を参照
        if rotation_enabled is None:
            effective_settings = config_manager.get_effective_settings(self.room_name)
            rotation_enabled = effective_settings.get("enable_api_key_rotation", True)
            
        if rotation_enabled:
            # [2026-04-28 fix] model_name を渡し、このEmbeddingモデルでの枚渇のみをチェックさせる
            next_key_name = config_manager.get_next_available_gemini_key(
                current_exhausted_key=key_name,
                excluded_keys=set(self.tried_keys.keys()),
                model_name=clean_model_name
            )
            if next_key_name and next_key_name not in self.tried_keys:
                next_key_val = config_manager.GEMINI_API_KEYS.get(next_key_name)
                if next_key_val:
                    print(f"      [RAG Rotation] Switching key: {key_name} -> {next_key_name} (Daily Limit Support)")
                    self.api_key = next_key_val
                    self.tried_keys[next_key_name] = 0  # [2026-04-28 fix] .add() -> dict 代入
                    self.actual_embeddings = {} # 次の _get_actual_embeddings() で新キーで再生成
                    return "switched"
        
        # [2026-02-11 FIX] 有料キーの救済措置: 代替が見つからないが、現在のキーが有料なら待機して再試行
        # [2026-06-23 FIX] 無限リトライ防止のため待機回数に上限を設ける。
        # 従来は tried_keys から削除して "waited" を返し続けるため、有料キーが
        # 制限され続けると attempt を増やさない呼び出し側ループと相まって無限ループしていた。
        paid_keys = config_manager.CONFIG_GLOBAL.get("paid_api_key_names", [])
        if key_name in paid_keys:
            wait_count = self.tried_keys.get(self.api_key, 0)
            if wait_count >= 3:
                print(f"      [RAG Rotation] Paid key '{key_name}' still throttled after {wait_count} waits. Giving up this cycle.")
                revived = self._try_revive_rotation_session(clean_model_name)
                if revived:
                    return revived
                return False
            print(f"      [RAG Rotation] Paid key '{key_name}' throttled. Waiting 5s for backoff (wait {wait_count+1}/3)...")
            time.sleep(5)
            self.tried_keys[self.api_key] = wait_count + 1  # 上限カウント（削除しない＝無限化させない）
            self.actual_embeddings = {}  # [2026-04-28 fix] None -> {} (NoneだとTypeError)
            return "waited"

        revived = self._try_revive_rotation_session(clean_model_name)
        if revived:
            return revived

        print(f"      [RAG Rotation] No more keys available to try in this session.")
        return False

    def _load_processed_record(self) -> Set[str]:
        if self.processed_files_record.exists():
            try:
                with open(self.processed_files_record, 'r', encoding='utf-8') as f:
                    return set(json.load(f))
            except Exception:
                return set()
        return set()

    def _save_processed_record(self, processed_files: Set[str]):
        with open(self.processed_files_record, 'w', encoding='utf-8') as f:
            json.dump(list(processed_files), f, indent=2, ensure_ascii=False)

    def _load_current_identity_hashes(self) -> Dict[str, str]:
        if self.identity_current_record.exists():
            try:
                with open(self.identity_current_record, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    return {str(k): str(v) for k, v in data.items()}
            except Exception:
                return {}
        return {}

    def _load_current_episode_fingerprints(self) -> Dict[str, str]:
        """検索時に旧revisionを除外するため、現行エピソード本文のhashを読む。"""
        room_dir = getattr(self, "room_dir", None)
        if room_dir is None:
            return {}
        episodic_dir = room_dir / "memory" / "episodic"
        legacy_episodic_path = room_dir / "memory" / "episodic_memory.json"
        episodic_files: List[Path] = []
        if legacy_episodic_path.exists():
            episodic_files.append(legacy_episodic_path)
        if episodic_dir.exists():
            episodic_files.extend(sorted(episodic_dir.glob("*.json")))
        return _collect_current_episode_fingerprints(episodic_files)

    def _save_current_identity_hashes(self, current_hashes: Dict[str, str]) -> None:
        try:
            with open(self.identity_current_record, 'w', encoding='utf-8') as f:
                json.dump(current_hashes, f, indent=2, ensure_ascii=False, sort_keys=True)
        except Exception as e:
            print(f"  - identity_current.json 保存エラー: {e}")

    def _filter_meaningful_chunks(self, splits: List[Document]) -> List[Document]:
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
        
        if filtered_count > 0:
            print(f"    [FILTER] 無意味なチャンク {filtered_count}件を除外")
        
        return filtered

    @chat_latency.timed("intent")
    def classify_query_intent(self, query: str) -> dict:
        """
        クエリの意図を分類し、Intent-Aware Retrievalの重みを返す。
        
        Returns:
            {
                "intent": "emotional" | "factual" | "technical" | "temporal" | "relational",
                "weights": {"alpha": float, "beta": float, "gamma": float}
            }
        """
        # クエリが空の場合は即座にデフォルトを返す
        if not query or not str(query).strip():
            return {
                "intent": constants.DEFAULT_INTENT,
                "weights": constants.INTENT_WEIGHTS[constants.DEFAULT_INTENT]
            }

        # [2026-02-11 FIX] 試行済みキーをリセットして全キーを試行可能にする
        self._reset_rotation_session()
        
        max_retries = 3
        attempt = 0
        while attempt < max_retries:
            try:
                from llm_factory import LLMFactory

                # [2026-06-23 FIX] 内部処理は共通設定のキーに従う（個別キーは使わない）。
                # api_key=None で create_chat_model が共通設定のキー/ローテーションを解決する。
                llm = LLMFactory.create_chat_model(
                    internal_role="processing",
                    api_key=None,
                    generation_config={}
                )
                
                prompt = """あなたはクエリ分類の専門家です。以下のクエリを5つのカテゴリのいずれか1つに分類してください。

カテゴリ:
- emotional: 感情・体験・思い出を問う（例：「あの時どう思った？」「嬉しかったこと」「初めて会った日」）
- factual: 事実・属性を問う（例：「猫の名前は？」「誕生日いつ？」「好きな食べ物」）
- technical: 技術・手順・設定を問う（例：「設定方法は？」「どうやって動かす？」「バージョン」）
- temporal: 時間軸で問う（例：「最近何した？」「昨日の話」「今週の予定」）
- relational: 関係性を問う（例：「〇〇との関係は？」「誰と仲良い？」「どんな人？」）

クエリ: {query}

カテゴリ名のみを1単語で回答してください（emotional/factual/technical/temporal/relational）:"""

                raw_response = llm.invoke(prompt.format(query=query)).content
                import utils
                response = utils.extract_text_from_llm_content(raw_response).lower()
                
                # 応答からIntentを抽出
                intent = constants.DEFAULT_INTENT
                for valid_intent in constants.INTENT_WEIGHTS.keys():
                    if valid_intent in response:
                        intent = valid_intent
                        break
                
                weights = constants.INTENT_WEIGHTS.get(intent, constants.INTENT_WEIGHTS[constants.DEFAULT_INTENT])
                
                return {"intent": intent, "weights": weights}
                
            except Exception as e:
                error_str = str(e)
                if "429" in error_str or "ResourceExhausted" in error_str:
                    print(f"  - [Intent] API制限検知 (試行 {attempt+1}/{max_retries}): {e}")
                    res = self._rotate_api_key(error_str)
                    if res == "waited":
                        print(f"    -> 待機してリトライ中...")
                        continue
                    elif res == "switched":
                        print(f"    -> キーを切り替えました。リトライ中...")
                        attempt = 0
                        continue
                
                if attempt >= max_retries - 1:
                    print(f"  - [Intent] 分類エラー、デフォルト使用: {e}")
                    return {
                        "intent": constants.DEFAULT_INTENT,
                        "weights": constants.INTENT_WEIGHTS[constants.DEFAULT_INTENT]
                    }
                time.sleep(2)
                attempt += 1

    def calculate_time_decay(self, metadata: dict) -> float:
        """
        メタデータの日付から時間減衰スコアを計算する。
        
        Args:
            metadata: {"date": "2026-01-15", ...} または {"created_at": "2026-01-15 10:00:00", ...}
        
        Returns:
            0.0（非常に古い）～ 1.0（今日）
        """
        import math
        from datetime import datetime, timedelta
        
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
            today = datetime.now()
            days_ago = (today - record_date).days
            
            if days_ago < 0:
                return 1.0  # 未来の日付は最新扱い
            
            # 指数減衰: decay = e^(-rate × days)
            decay_score = math.exp(-constants.TIME_DECAY_RATE * days_ago)
            return decay_score
            
        except Exception as e:
            # パースエラー時は中立
            return 0.5

    def _safe_save_index(self, db: FAISS, target_path: Path):
        """インデックスを安全に保存する（リネーム退避方式、同一ディレクトリ内一時保存）"""
        target_path = Path(target_path)
        parent_dir = target_path.parent
        
        # 0. ファイルシステムの書き込みチェック
        check_file = parent_dir / f".write_test_{int(time.time())}"
        try:
            check_file.touch()
            check_file.unlink()
        except OSError as e:
            if e.errno == 30: # Read-only file system
                print(f"  - [RAG Error] ファイルシステムが読み取り専用です。WSLの再起動やディスク修復が必要です。")
                raise
            else:
                print(f"  - [RAG Warning] 書き込みテスト失敗: {e}")

        # 1. 保存の一時ディレクトリ選定（転送の儀式）
        # Windowsかつ日本語パスの場合、直接保存しようとするとFAISSが失敗するため、
        # まずはシステムの一時ディレクトリ（通常は英数字）に書き出し、後で移動させる。
        is_windows_non_ascii = (os.name == 'nt' and any(ord(c) > 127 for c in str(target_path.resolve())))
        
        # Windows日本語環境ならシステム標準(%TEMP%)、そうでなければアプリ内の.tmpを使用
        tmp_base_dir = None if is_windows_non_ascii else (self.rag_data_dir / ".tmp")
        if tmp_base_dir:
            tmp_base_dir.mkdir(parents=True, exist_ok=True)

        with tempfile.TemporaryDirectory(prefix=".tmp_index_", dir=(str(tmp_base_dir) if tmp_base_dir else None)) as temp_dir:
            temp_path = Path(temp_dir)
            db.save_local(str(temp_path))

            # 索引本体とモデル情報を同じ一時ディレクトリ内で完成させてから置換する。
            # 配置後の model_info.json 書き込み失敗で、モデル不明の索引が残ることを防ぐ。
            model_info = {
                "model_id": self._get_embedding_model_id(),
                "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            }
            with open(temp_path / "model_info.json", 'w', encoding='utf-8') as f:
                json.dump(model_info, f, indent=2)
            
            # Windows/WSLでのファイルロック・競合に対応するためのリトライループ
            max_retries = 3
            for attempt in range(max_retries):
                # 退避用のパス（ハッシュ付きで衝突回避）
                old_path = parent_dir / (target_path.name + f".old_{hashlib.md5(str(time.time()).encode()).hexdigest()[:8]}")
                
                try:
                    if target_path.exists():
                        # まずリネームによる退避を試みる
                        try:
                            target_path.rename(old_path)
                        except Exception:
                            # リネーム失敗時は GC を呼んでから削除（従来方式）
                            gc.collect()
                            time.sleep(0.5)
                            if target_path.exists():
                                shutil.rmtree(str(target_path))
                    
                    # 新しいインデックスを rename で配置
                    shutil.move(str(temp_path), str(target_path))

                    # キャッシュをクリア
                    cache_key = str(target_path.absolute())
                    with RAGManager._index_cache_lock:
                        RAGManager._index_cache.pop(cache_key, None)

                    # 成功
                    self._cleanup_old_indices(parent_dir, target_path.name)
                    return 
                    
                except (PermissionError, OSError) as e:
                    if attempt < max_retries - 1:
                        time.sleep(1)
                        continue
                    
                    # Windows特有の不備（非ASCII文字パスでの FileIOWriter 失敗など）へのアドバイス
                    error_msg = str(e)
                    if any(ord(c) > 127 for c in str(target_path)):
                        print(f"  - [RAG Error] パスに日本語（非ASCII文字）が含まれているため、保存に失敗した可能性があります: {target_path}")
                        print(f"  - 推奨: Nexus Arkを日本語を含まないパス (例: C:\\nexus_ark) に移動することを検討してください。")
                    
                    raise e

    def _cleanup_old_indices(self, parent_dir: Path, base_name: str):
        """退避された古い .old フォルダをクリーンアップする"""
        try:
            for old_dir in parent_dir.glob(f"{base_name}.old_*"):
                if old_dir.is_dir():
                    try:
                        shutil.rmtree(str(old_dir))
                    except Exception:
                        pass # 削除できない場合は諦める（次回以降に期待）
        except Exception:
            pass

    def _is_current_log_index_path(self, target_path: Path) -> bool:
        """対象pathが、このroomの現行ログ索引かを判定する。"""
        try:
            return Path(target_path).resolve() == (self.rag_data_dir / "current_log_index").resolve()
        except (OSError, RuntimeError, TypeError):
            # 解決できないpathは現行ログ索引と断定せず、既存の通常ロードへ委ねる。
            return False

    def _restore_index_marker(self) -> Path:
        return self.rag_data_dir / RESTORE_INDEX_MARKER

    def _history_revision(self, *, use_cache: bool = True) -> str | None:
        from api.chat_execution_log import history_mutation_revision

        return history_mutation_revision(self.room_dir, use_cache=use_cache)

    def _has_history_mutations_for_current_log(self) -> bool:
        """完全再構築で確認した改訂と異なる場合だけ現行索引を止める。"""
        try:
            if self._restore_index_marker().exists():
                return True
            revision = self._history_revision()
            path = self.rag_data_dir / "current_log_meta.json"
            meta = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
            return bool(meta.get("mutation_pending")) or revision != meta.get("mutation_revision")
        except Exception:
            logger.exception("現行ログ索引のmutation判定に失敗したため保留します (%s)", self.room_name)
            return True

    def _exclude_log_archives(self) -> bool:
        """旧コピーは現行ログの再構築後も改訂・復元に追従しない。"""
        try:
            from api.chat_execution_log import has_history_mutations

            return (self._restore_index_marker().exists()
                    or (self.rag_data_dir / "exclude_restored_log_archives").exists()
                    or has_history_mutations(self.room_dir))
        except Exception:
            logger.exception("旧会話アーカイブの状態確認に失敗しました (%s)", self.room_name)
            return True

    def _should_hold_current_log_index(self, target_path: Path) -> bool:
        """current_log_indexだけを、ログ改変検出時にロード対象から外す。"""
        return (
            self._is_current_log_index_path(target_path)
            and self._has_history_mutations_for_current_log()
        )

    def _safe_load_index(self, target_path: Path) -> Optional[FAISS]:
        """インデックスを安全に読み込む（キャッシュ対応）"""
        if not target_path or not target_path.exists():
            return None

        # current_log_indexは、編集／削除後に追記型FAISSへ残った旧本文を
        # キャッシュ経由でも返さない。既存索引の移動・削除・再構築は行わず、
        # 完全再構築が別工程で完了するまで検索側から保守的に保留する。
        if self._should_hold_current_log_index(target_path):
            print(
                f"--- [RAG Guard] {Path(target_path).name} は会話ログ改変検出のため保留します ---"
            )
            return None

        # キャッシュ済みでも設定変更後の旧モデル索引は使用しない。
        inspection = self.inspect_index_compatibility(target_path)
        if not inspection.get("exists"):
            return None
        if not inspection.get("compatible"):
            self._notify_incompatible_index(inspection)
            return None
        
        # パスを絶対パスかつ文字列として正規化（キャッシュキー用）
        target_abs_path = str(target_path.resolve())
        mtime = target_path.stat().st_mtime
        
        # キャッシュの有効性チェック
        with RAGManager._index_cache_lock:
            cached = RAGManager._index_cache.get(target_abs_path)
        if cached is not None:
            cache_db, cache_mtime = cached
            if cache_mtime == mtime:
                print(f"--- [Cache Hit] RAGManager._safe_load_index: {target_path.name} ---")
                return cache_db
        
        print(f"--- [Cache Miss] RAGManager._safe_load_index: Loading from disk: {target_path.name} ---")
        
        # FAISS.load_local を直接実行
        try:
            # 埋め込みモデルを取得（遅延初期化対応）
            embeddings = self._get_embeddings()
            
            # 2. ロード実行 (転送の儀式)
            # Windowsかつ日本語パスの場合、FAISS(C++)が直接ファイルを開けないため、
            # 英数字のみで構成された一時的な聖域にコピーしてからロードさせる。
            is_windows_non_ascii = (os.name == 'nt' and any(ord(c) > 127 for c in str(target_path.resolve())))
            
            if is_windows_non_ascii:
                # 聖域の儀式: システム管理下の安全な場所へ一時コピー
                with tempfile.TemporaryDirectory(prefix="faiss_sacred_") as temp_dir:
                    temp_path = Path(temp_dir)
                    # インデックスフォルダの中身を一時フォルダに複製
                    shutil.copytree(str(target_path), str(temp_path), dirs_exist_ok=True)
                    
                    # 聖域からロード
                    db = FAISS.load_local(
                        str(temp_path),
                        embeddings,
                        allow_dangerous_deserialization=True
                    )
            else:
                # 崇高なる直接ロード (Linux/Mac または英数字パスのWindows)
                db = FAISS.load_local(
                    str(target_path),
                    embeddings,
                    allow_dangerous_deserialization=True
                )
            
            # キャッシュに保存（この時点で db はメモリ上に展開されている）
            with RAGManager._index_cache_lock:
                RAGManager._index_cache[target_abs_path] = (db, mtime)
            return db
                
        except Exception as e:
            error_str = str(e)
            print(f"  - [RAG Error] インデックス読み込み失敗 ({target_path.name}): {e}")
            # traceback.print_exc()
            
            # [v0.2.6-fix] 非ASCIIパスが原因の可能性を診断してUI通知
            try:
                full_path_str = str(target_path.resolve())
                has_non_ascii = any(ord(c) > 127 for c in full_path_str)
                is_faiss_io_error = any(kw in error_str for kw in ["io.cpp", "could not open", "No such file", "FileIOWriter", "FileIOReader"])
                if has_non_ascii and is_faiss_io_error:
                    utils.add_system_notice(
                        f"RAGエラー: インデックスの読み込みに失敗しました。"
                        f"パスに日本語等の非ASCII文字が含まれているため、FAISSが動作できない可能性があります。"
                        f"【対処法】Nexus Arkを英数字のみのパス（例: C:\\\\nexus_ark）に移動し、"
                        f"移動後に『索引を初期化して再構築』を実行してください。",
                        level="error"
                    )
                elif not has_non_ascii:
                    # パス問題ではない場合もエラーをUIに通知
                    utils.add_system_notice(
                        f"RAGエラー: インデックス({target_path.name})の読み込みに失敗しました。"
                        f"RAG管理から『索引を初期化して再構築』を実行してください。（詳細: {error_str[:100]}）",
                        level="error"
                    )
            except Exception:
                pass
            
            return None

    def _create_index_in_batches(self, splits: List[Document], existing_db: Optional[FAISS] = None, 
                                   progress_callback=None, save_callback=None, status_callback=None, *, embeddings=None) -> FAISS:
        """
        大量のドキュメントをバッチ分割し、レート制限を回避しながらインデックスを作成/追記する。
        progress_callback: 進捗を報告するコールバック関数 (batch_num, total_batches) -> None
        save_callback: 途中保存用コールバック関数 (db) -> None（定期的に呼び出される）
        status_callback: UIへ進捗メッセージを送信するコールバック関数 (message) -> None
        """
        # [2026-04-28] Free Tierの100 RPM制限を考慮し、バッチサイズを縮小 (20->10)
        BATCH_SIZE = 10
        SAVE_INTERVAL_BATCHES = 20  # 20バッチごと（約200チャンクごと）に途中保存
        db = existing_db
        total_splits = len(splits)
        total_batches = (total_splits + BATCH_SIZE - 1) // BATCH_SIZE
        
        print(f"    [BATCH] 開始: {total_splits} チャンク, {total_batches} バッチ (途中保存: {SAVE_INTERVAL_BATCHES}バッチごと)")
        if status_callback:
            status_callback(f"索引処理開始: {total_splits}チャンク, {total_batches}バッチ")
        if progress_callback:
            progress_callback(0, total_batches)

        for i in range(0, total_splits, BATCH_SIZE):
            # --- [MEMORY MONITORING] ---
            # 512MB以下の空きメモリしかない場合は中断検討
            available_mem_mb = psutil.virtual_memory().available / (1024 * 1024)
            if available_mem_mb < 512:
                print(f"    [WARNING] 低メモリ状態検知 ({available_mem_mb:.1f}MB)。GC実行...")
                gc.collect()
                time.sleep(2)
                available_mem_mb = psutil.virtual_memory().available / (1024 * 1024)
                if available_mem_mb < 300:
                    print(f"    [CRITICAL] メモリ不足のためインデックス作成を中断します。")
                    if status_callback: status_callback("メモリ不足のため中断")
                    return db

            batch = splits[i : i + BATCH_SIZE]
            batch_num = (i // BATCH_SIZE) + 1
            
            # リトライループ
            max_retries = 3
            attempt = 0
            while attempt < max_retries:
                try:
                    if db is None:
                        db = FAISS.from_documents(batch, embeddings or self._get_embeddings())
                    else:
                        db.add_documents(batch)
                    
                    # 進捗を報告
                    if progress_callback:
                        progress_callback(batch_num, total_batches)
                    
                    if self.embedding_mode == "api":
                        # [2026-04-28] 待機時間を延長 (2s->5s) してRPMを抑制
                        time.sleep(5) 
                    break 
                
                except Exception as e:
                    if self.pin_api_key:
                        raise
                    error_str = str(e)
                    print(f"      ! ベクトル化エラー (試行 {attempt+1}/{max_retries}): {e}")
                    if "429" in error_str or "ResourceExhausted" in error_str:
                        # --- [API Key Rotation] ---
                        res = self._rotate_api_key(error_str)
                        if res == "waited":
                            if status_callback:
                                status_callback(f"API制限(分間) - 待機して同じキーでリトライ...")
                            continue # attempt は増やさずリトライ
                        elif res == "switched":
                            if status_callback:
                                status_callback(f"API制限(日間) - キーを切り替えてリトライします...")
                            attempt = 0 # リセット
                            continue

                        # ローテーション不可の場合
                        is_daily = "PerDay" in error_str or "Daily" in error_str
                        if is_daily:
                            print(f"      ! 日次上限到達（ローテーション不可）。処理を中断します。")
                            if status_callback:
                                status_callback("APIの日次上限に達したため処理を中断しました")
                            return db  # 現在までのdbを返して中断
                        
                        wait_time = 10 * (attempt + 1)
                        print(f"      ! API制限検知（ローテーション不可）。{wait_time}秒待機してリトライ...")
                        if status_callback:
                            status_callback(f"API制限 - {wait_time}秒待機中...")
                        time.sleep(wait_time)
                    else:
                        if attempt >= max_retries - 1:
                            print(f"      ! このバッチをスキップします。最終エラー: {e}")
                            traceback.print_exc()
                        if self.embedding_mode == "api":
                            time.sleep(5)
                        break
                    
                    attempt += 1            
            # 定期進捗報告と途中保存（100バッチごと）
            if batch_num % SAVE_INTERVAL_BATCHES == 0:
                progress_pct = int((batch_num / total_batches) * 100)
                print(f"    [PROGRESS] {batch_num}/{total_batches} バッチ完了 ({progress_pct}%)")
                if status_callback:
                    status_callback(f"索引処理中: {batch_num}/{total_batches} ({progress_pct}%)")
                # 途中保存
                if save_callback and db:
                    print(f"    [SAVE] 途中保存実行...")
                    save_callback(db)
                
                # 20バッチごとにGC
                gc.collect()
        
        print(f"    [BATCH] 全バッチ処理完了")
        return db


    def update_memory_index(self, status_callback=None) -> str:
        """
        記憶用インデックスを更新する（過去ログ、エピソード記憶、夢日記、日記ファイル）
        """
        # [2026-02-11 FIX] 試行済みキーをリセット
        self._reset_rotation_session()

        blocked_message = self._incremental_update_block_message(self.static_index_path)
        if blocked_message:
            if status_callback:
                status_callback(blocked_message)
            print(f"--- [RAG Memory] {blocked_message} ---")
            return blocked_message
        
        def report(message):
            print(f"--- [RAG Memory] {message}")
            if status_callback: status_callback(message)

        # メモリチェック
        available_mem_mb = psutil.virtual_memory().available / (1024 * 1024)
        if available_mem_mb < 300:
            report(f"致命的な低メモリ状態です ({available_mem_mb:.1f}MB)。更新を延期します。")
            return "メモリ不足のため延期"

        report("記憶索引を更新中: 過去ログ、エピソード記憶、夢日記、日記ファイルの差分を確認...")
        
        processed_records = self._load_processed_record()
        static_db = self._safe_load_index(self.static_index_path)
        existing_documents = _index_documents(static_db)
        
        # 処理対象のキュー: (record_id, document) のタプルリスト
        pending_items: List[Tuple[str, Document]] = []
        
        # 1. 過去ログ収集
        archives_dir = self.room_dir / "log_archives"
        if archives_dir.exists() and not self._exclude_log_archives():
            for f in list(archives_dir.glob("*.txt")):
                record_id = f"archive:{f.name}"
                if record_id not in processed_records:
                    try:
                        content = f.read_text(encoding="utf-8")
                        if content.strip():
                            doc = Document(page_content=content, metadata={"source": f.name, "type": "log_archive", "path": str(f)})
                            pending_items.append((record_id, doc))
                    except Exception: pass

        # 2. エピソード記憶収集（月次ファイル + レガシーファイル）
        episodic_dir = self.room_dir / "memory" / "episodic"
        legacy_episodic_path = self.room_dir / "memory" / "episodic_memory.json"
        
        # エピソードファイルのリストを収集
        episodic_files = []
        if legacy_episodic_path.exists():
            episodic_files.append(legacy_episodic_path)
        if episodic_dir.exists():
            episodic_files.extend(sorted(episodic_dir.glob("*.json")))
        
        pending_items.extend(
            _collect_episodic_documents(
                episodic_files,
                processed_records,
                existing_documents=existing_documents,
            )
        )


        # 3. 夢日記収集
        memory_dir = self.room_dir / "memory"
        pending_items.extend(_collect_dream_insight_documents(memory_dir, processed_records))

        # 4. 日記ファイル収集（memory_identity.txt は専用identity型へ分離）
        pending_items.extend(_collect_diary_documents(memory_dir, processed_records))
        identity_items, current_identity_hashes = _collect_identity_documents(memory_dir, processed_records)
        pending_items.extend(identity_items)
        self._save_current_identity_hashes(current_identity_hashes)

        # ノート類収集。創作ノートは日時・創作区分を保持したエントリ単位で収集する。
        notes_dir = self.room_dir / constants.NOTES_DIR_NAME
        if notes_dir.exists():
            pending_items.extend(_collect_current_note_documents(notes_dir, processed_records))

            # 2. アーカイブされたノート (notes/archives/*.md)
            archives_dir = notes_dir / "archives"
            if archives_dir.exists():
                for arch_f in list(archives_dir.glob("*.md")):
                    try:
                        record_id = f"note_archive:{arch_f.name}"
                        if record_id not in processed_records:
                            content = arch_f.read_text(encoding="utf-8")
                            if content.strip():
                                doc = Document(
                                    page_content=content,
                                    metadata={
                                        "source": arch_f.name,
                                        "type": "note_archive",
                                        "path": str(arch_f)
                                    }
                                )
                                pending_items.append((record_id, doc))
                    except Exception as e:
                        print(f"  - アーカイブノート読み込みエラー ({arch_f.name}): {e}")

        # 5. 現行ログ (log.txt) - 動的インデックスで処理するため、ここでは除外
        # 現行ログは頻繁に変更されるため、毎回再構築する動的インデックス側で処理する方が効率的

        # --- 実行: 小分けにして保存しながら進む ---
        if pending_items:
            total_pending = len(pending_items)
            report(f"新規追加アイテム: {total_pending}件。処理中...")
            
            SAVE_INTERVAL = 5 
            text_splitter = RecursiveCharacterTextSplitter(chunk_size=300, chunk_overlap=50)
            processed_count = 0
            
            # 途中保存用コールバック
            def interim_save(db):
                self._safe_save_index(db, self.static_index_path)
            
            for i in range(0, total_pending, SAVE_INTERVAL):
                batch_items = pending_items[i : i + SAVE_INTERVAL]
                batch_docs = [item[1] for item in batch_items]
                batch_ids = [item[0] for item in batch_items]
                
                print(f"  - グループ処理中 ({i+1}〜{min(i+SAVE_INTERVAL, total_pending)} / {total_pending})...")
                splits = text_splitter.split_documents(batch_docs)
                splits = self._filter_meaningful_chunks(splits)  # [2026-01-09] 無意味なチャンクを除外
                static_db = self._create_index_in_batches(
                    splits, 
                    existing_db=static_db,
                    save_callback=interim_save,
                    status_callback=status_callback
                )
                
                if static_db:
                    self._safe_save_index(static_db, self.static_index_path)
                    processed_records.update(batch_ids)
                    self._save_processed_record(processed_records)
                    processed_count += len(batch_items)
                else:
                    print(f"    ! グループ処理失敗。")

            result_msg = f"記憶索引: {processed_count}件を追加保存"
        else:
            result_msg = "記憶索引: 差分なし"
        
        print(f"--- [RAG Memory] 完了: {result_msg} ---")
        return result_msg

    def update_memory_index_with_progress(self):
        """
        記憶用インデックスを更新する（進捗をyieldするジェネレーター版）
        yields: (current_step, total_steps, status_message)
        """
        # [2026-02-11 FIX] 試行済みキーをリセット
        self._reset_rotation_session()

        blocked_message = self._incremental_update_block_message(self.static_index_path)
        if blocked_message:
            yield (0, 0, blocked_message)
            return
        
        yield (0, 0, "記憶索引を更新中: 差分を確認...")
        
        processed_records = self._load_processed_record()
        static_db = self._safe_load_index(self.static_index_path)
        existing_documents = _index_documents(static_db)
        pending_items: List[Tuple[str, Document]] = []
        
        # 1. 過去ログ収集
        archives_dir = self.room_dir / "log_archives"
        if archives_dir.exists() and not self._exclude_log_archives():
            for f in list(archives_dir.glob("*.txt")):
                record_id = f"archive:{f.name}"
                if record_id not in processed_records:
                    try:
                        content = f.read_text(encoding="utf-8")
                        if content.strip():
                            doc = Document(page_content=content, metadata={"source": f.name, "type": "log_archive", "path": str(f)})
                            pending_items.append((record_id, doc))
                    except Exception: pass

        # 2. エピソード記憶収集（月次ファイル + レガシーファイル）
        episodic_dir = self.room_dir / "memory" / "episodic"
        legacy_episodic_path = self.room_dir / "memory" / "episodic_memory.json"
        
        # エピソードファイルのリストを収集
        episodic_files = []
        if legacy_episodic_path.exists():
            episodic_files.append(legacy_episodic_path)
        if episodic_dir.exists():
            episodic_files.extend(sorted(episodic_dir.glob("*.json")))
        
        pending_items.extend(
            _collect_episodic_documents(
                episodic_files,
                processed_records,
                existing_documents=existing_documents,
            )
        )


        # 3. 夢日記収集
        memory_dir = self.room_dir / "memory"
        pending_items.extend(_collect_dream_insight_documents(memory_dir, processed_records))

        # 4. 日記ファイル収集
        pending_items.extend(_collect_diary_documents(memory_dir, processed_records))
        identity_items, current_identity_hashes = _collect_identity_documents(memory_dir, processed_records)
        pending_items.extend(identity_items)
        self._save_current_identity_hashes(current_identity_hashes)

        # ノート類収集。創作ノートは日時・創作区分を保持したエントリ単位で収集する。
        notes_dir = self.room_dir / constants.NOTES_DIR_NAME
        if notes_dir.exists():
            pending_items.extend(_collect_current_note_documents(notes_dir, processed_records))

            # 2. アーカイブされたノート (notes/archives/*.md)
            archives_dir = notes_dir / "archives"
            if archives_dir.exists():
                for arch_f in list(archives_dir.glob("*.md")):
                    try:
                        record_id = f"note_archive:{arch_f.name}"
                        if record_id not in processed_records:
                            content = arch_f.read_text(encoding="utf-8")
                            if content.strip():
                                doc = Document(
                                    page_content=content,
                                    metadata={
                                        "source": arch_f.name,
                                        "type": "note_archive",
                                        "path": str(arch_f)
                                    }
                                )
                                pending_items.append((record_id, doc))
                    except Exception as e:
                        print(f"  - アーカイブノート読み込みエラー ({arch_f.name}): {e}")

        if not pending_items:
            yield (0, 0, "記憶索引: 差分なし")
            return

        total_pending = len(pending_items)
        yield (0, total_pending, f"新規追加アイテム: {total_pending}件。処理中...")
        
        SAVE_INTERVAL = 5
        text_splitter = RecursiveCharacterTextSplitter(chunk_size=300, chunk_overlap=50)
        processed_count = 0
        
        for i in range(0, total_pending, SAVE_INTERVAL):
            batch_items = pending_items[i : i + SAVE_INTERVAL]
            batch_docs = [item[1] for item in batch_items]
            batch_ids = [item[0] for item in batch_items]
            
            group_num = (i // SAVE_INTERVAL) + 1
            total_groups = (total_pending + SAVE_INTERVAL - 1) // SAVE_INTERVAL
            
            yield (group_num, total_groups, f"グループ {group_num}/{total_groups} 処理中...")
            
            splits = text_splitter.split_documents(batch_docs)
            splits = self._filter_meaningful_chunks(splits)
            
            # バッチ処理（途中保存付き）
            BATCH_SIZE = 20
            total_batches = (len(splits) + BATCH_SIZE - 1) // BATCH_SIZE
            
            for j in range(0, len(splits), BATCH_SIZE):
                batch = splits[j : j + BATCH_SIZE]
                batch_num = (j // BATCH_SIZE) + 1
                
                max_retries = 5
                attempt = 0
                while attempt < max_retries:
                    try:
                        if static_db is None:
                            static_db = FAISS.from_documents(batch, self._get_embeddings())
                        else:
                            static_db.add_documents(batch)
                        
                        if self.embedding_mode == "api":
                            time.sleep(2)
                        break
                    except Exception as e:
                        error_str = str(e)
                        print(f"      ! ベクトル化エラー (試行 {attempt+1}/{max_retries}): {e}")

                        if "429" in error_str or "ResourceExhausted" in error_str:
                            # --- [API Key Rotation] ---
                            res = self._rotate_api_key(error_str)
                            if res == "waited":
                                yield (group_num, total_groups, f"API制限(分間) - 待機して同じキーでリトライ...")
                                continue # attempt は増やさずリトライ
                            elif res == "switched":
                                yield (group_num, total_groups, "API制限(日間) - キーを切り替えてリトライ...")
                                attempt = 0 # リセットしてリトライ
                                continue
                            elif res is False:
                                # ローテーション不可で日次上限なら中断
                                is_daily = "PerDay" in error_str or "Daily" in error_str
                                if is_daily:
                                    print(f"      ! 日次上限到達（ローテーション不可）。処理を中断します。")
                                    yield (group_num, total_groups, "APIの日次上限に達したため処理を中断しました")
                                    if static_db:
                                        self._safe_save_index(static_db, self.static_index_path)
                                        # 失敗した現在の batch_ids は追加せず、これまでの成功分だけを保存
                                        self._save_processed_record(processed_records)
                                        yield (group_num, total_groups, f"⚠️ 日次上限のため途中保存 (グループ{group_num}/{total_groups})")
                                    return

                        is_retryable = any(code in error_str for code in ["429", "ResourceExhausted", "503", "504", "502", "UNAVAILABLE", "ConnectError", "name resolution"])
                        wait_time = (2 ** attempt) * 10 + (5 * (attempt + 1))
                        
                        if is_retryable and attempt < max_retries - 1:
                            print(f"      ! 待機してリトライします（{wait_time}秒）...")
                            if "429" in error_str or "ResourceExhausted" in error_str:
                                yield (group_num, total_groups, f"API制限 - {wait_time}秒待機中...")
                            elif "ConnectError" in error_str or "name resolution" in error_str:
                                yield (group_num, total_groups, f"接続エラー - {wait_time}秒待機中...")
                            else:
                                yield (group_num, total_groups, f"サーバーエラー - {wait_time}秒待機中...")
                            time.sleep(wait_time)
                            attempt += 1
                        else:
                            if attempt >= max_retries - 1:
                                print(f"      ! このバッチをスキップします。最終エラー: {e}")
                                traceback.print_exc()
                            if self.embedding_mode == "api":
                                time.sleep(5)
                            break
                
                # 20バッチごとに途中保存と進捗報告
                if static_db and batch_num % 20 == 0:
                    progress_pct = int((batch_num / total_batches) * 100)
                    yield (group_num, total_groups, f"グループ {group_num}/{total_groups}: {batch_num}/{total_batches} バッチ ({progress_pct}%)")
                    if static_db:
                        self._safe_save_index(static_db, self.static_index_path)
            
            # グループ完了時に保存
            if static_db:
                self._safe_save_index(static_db, self.static_index_path)
                # 完了したレコードのみ記録を更新
                processed_records.update(batch_ids)
                self._save_processed_record(processed_records)
                processed_count += len(batch_items)
                
                # 低頻度でGCを実行
                gc.collect()
        
        result_msg = f"記憶索引: {processed_count}件を追加保存"
        print(f"--- [RAG Memory] 完了: {result_msg} ---")
        yield (total_pending, total_pending, result_msg)

    def update_knowledge_index(self, status_callback=None) -> str:
        """
        知識用インデックスを更新する（knowledgeフォルダ内のドキュメントのみ）
        """
        with knowledge_files.write_guard(self.room_name):
            return self._update_knowledge_index(status_callback)

    def _update_knowledge_index(self, status_callback):
        # [2026-02-11 FIX] 試行済みキーをリセット
        self._reset_rotation_session()

        blocked_message = self._incremental_update_block_message(self.dynamic_index_path)
        if blocked_message:
            if status_callback:
                status_callback(blocked_message)
            return blocked_message

        def report(message):
            print(f"--- [RAG Knowledge] {message}")
            if status_callback: status_callback(message)

        report("知識索引を再構築中...")
        dynamic_docs = []
        unreadable = 0
        knowledge_dir = knowledge_files.directory(self.room_name)
        for row in knowledge_files.list_files(self.room_name):
            file = knowledge_dir / row["name"]
            try:
                raw = file.read_bytes()
                dynamic_docs.append(Document(page_content=raw.decode("utf-8"), metadata={
                    "source": file.name, "type": "knowledge",
                    "knowledge_sha256": hashlib.sha256(raw).hexdigest(),
                }))
            except (OSError, UnicodeError):
                unreadable += 1

        splitter = RecursiveCharacterTextSplitter(chunk_size=300, chunk_overlap=50)
        splits = self._filter_meaningful_chunks(splitter.split_documents(dynamic_docs))
        if not splits:
            if unreadable:
                return f"知識索引: 作成失敗（読めないファイル {unreadable}件）"
            if self.dynamic_index_path.exists():
                shutil.rmtree(self.dynamic_index_path)
            return "知識索引: 対象なし"

        dynamic_db = self._create_index_in_batches(
            splits, status_callback=status_callback, embeddings=RotatingEmbeddings(self, reject_missing=True),
        )
        if dynamic_db is None:
            return "知識索引: 作成失敗（ベクトル化できたチャンクがありません）"
        self._safe_save_index(dynamic_db, self.dynamic_index_path)
        indexed = dynamic_db.index.ntotal
        result_msg = f"知識索引: {indexed}/{len(splits)}チャンクを更新"
        if unreadable or indexed != len(splits):
            result_msg = f"知識索引: 部分完了（{indexed}/{len(splits)}チャンク、読めないファイル {unreadable}件）"

        print(f"--- [RAG Knowledge] 完了: {result_msg} ---")
        return result_msg

    def update_current_log_index_with_progress(self, *, full_rebuild=False):
        """
        現行ログ（log.txt）のみをインデックス化する（進捗をyieldするジェネレーター版）
        yields: (batch_num, total_batches, status_message)
        """
        if not full_rebuild and self._has_history_mutations_for_current_log():
            yield (0, 0, "現行ログ索引: 会話の編集・削除・再生成・復元、または改訂確認の失敗により保留中です。"
                         "ログの状態を確認して完全再構築を実行してください。")
            return

        # [2026-02-11 FIX] 試行済みキーをリセット
        self._reset_rotation_session()
        
        # [Modified] Use room_manager to get the correct current log path (monthly segmented)
        import room_manager
        log_file_str, _, _, _, _, _, _ = room_manager.get_room_files_paths(self.room_name)
        current_log_path = Path(log_file_str) if log_file_str else None
        
        if not current_log_path or not current_log_path.exists():
            yield (0, 0, "現行ログ: ファイルが存在しません")
            return
        
        # --- [NEW] 差分更新（チャンクハッシュ）の導入 ---
        meta_path = self.room_dir / "rag_data" / "current_log_meta.json"
        current_index_dir = self.room_dir / "rag_data" / "current_log_index"

        blocked_message = self._incremental_update_block_message(current_index_dir)
        if blocked_message:
            yield (0, 0, blocked_message)
            return
        
        meta = {"current_file": "", "processed_hashes": []}
        if meta_path.exists():
            try:
                with open(meta_path, "r", encoding="utf-8") as f:
                    meta = json.load(f)
            except Exception: pass
            
        if full_rebuild:
            meta["mutation_pending"] = True

        # 月が変わった（ファイル名が変わった）場合はインデックスをリセット
        current_file_str = str(current_log_path.name)
        if meta.get("current_file") != current_file_str:
            meta.update(current_file=current_file_str, processed_hashes=[])
            if current_index_dir.exists():
                shutil.rmtree(current_index_dir)
            yield (0, 0, "月が替わったため、現行インデックスをリセットして新規構築します")
            
        try:
            content = utils.load_chat_log_projection(current_log_path)
            if not content.strip():
                yield (0, 0, "現行ログ: 空のファイルです")
                return
            
            doc = Document(page_content=content, metadata={"source": current_file_str, "type": "current_log"})
            text_splitter = RecursiveCharacterTextSplitter(chunk_size=300, chunk_overlap=50)
            all_splits = text_splitter.split_documents([doc])
            all_splits = self._filter_meaningful_chunks(all_splits)
            
            # --- 差分（未処理チャンク）の抽出 ---
            processed_hashes = set(meta.get("processed_hashes", []))
            new_splits = []
            import hashlib
            for split in all_splits:
                chunk_hash = hashlib.md5(split.page_content.encode("utf-8")).hexdigest()
                if chunk_hash not in processed_hashes:
                    # 判別用にハッシュもメタデータに入れておく
                    split.metadata["chunk_hash"] = chunk_hash
                    new_splits.append(split)
            
            if not new_splits:
                yield (0, 0, "現行ログ: 新しい会話（差分）はありません")
                return

            splits = new_splits
            # [2026-04-28] CurrentLogもバッチサイズを縮小 (20->5) し、確実性を優先
            BATCH_SIZE = 5
            total_batches = (len(splits) + BATCH_SIZE - 1) // BATCH_SIZE
            yield (0, total_batches, f"開始: 新規 {len(splits)}チャンク, {total_batches}バッチ")
            
            # 既存のインデックスがあればロードして追記モードにする
            db = None
            if current_index_dir.exists():
                db = self._safe_load_index(current_index_dir)

            # バッチ単位で成功したチャンクだけを進捗として記録する。途中で
            # 失敗したバッチを最後にまとめて「完了」と扱うと、次回実行時に
            # そのチャンクが差分から消え、索引とメタデータの対応が壊れる。
            successful_hashes = []
            failed_batches = []
            saved_count = 0

            def save_successful_progress():
                """今回成功したチャンクだけを索引とメタデータへ保存する。"""
                nonlocal saved_count
                if len(successful_hashes) == saved_count:
                    return
                self._safe_save_index(db, current_index_dir)
                meta["processed_hashes"] = list(dict.fromkeys(
                    meta.get("processed_hashes", []) + successful_hashes[saved_count:]
                ))
                if not safe_json_write(str(meta_path), meta):
                    raise OSError("現行ログ索引の処理済み記録を保存できませんでした")
                saved_count = len(successful_hashes)
            
            for i in range(0, len(splits), BATCH_SIZE):
                batch = splits[i : i + BATCH_SIZE]
                batch_num = (i // BATCH_SIZE) + 1
                
                max_retries = 3
                attempt = 0
                batch_succeeded = False
                while attempt < max_retries:
                    try:
                        if db is None:
                            db = FAISS.from_documents(batch, self._get_embeddings())
                        else:
                            db.add_documents(batch)
                        
                        batch_succeeded = True
                        successful_hashes.extend(
                            split.metadata["chunk_hash"]
                            for split in batch
                            if split.metadata.get("chunk_hash")
                        )
                        yield (batch_num, total_batches, f"処理中: {batch_num}/{total_batches} バッチ完了")
                        if self.embedding_mode == "api":
                            # [2026-04-28] 待機時間を延長 (2s->5s)
                            time.sleep(5)
                        break
                    except Exception as e:
                        error_str = str(e)
                        print(f"      ! [CurrentLog] ベクトル化エラー (試行 {attempt+1}/{max_retries}): {e}")
                        if "429" in error_str or "ResourceExhausted" in error_str:
                            # --- [API Key Rotation] ---
                            res = self._rotate_api_key(error_str)
                            if res == "waited":
                                yield (batch_num, total_batches, f"API制限(分間) - 待機して同じキーでリトライ...")
                                continue # attempt は増やさずリトライ
                            elif res == "switched":
                                yield (batch_num, total_batches, "API制限(日間) - キーを切り替えてリトライします...")
                                attempt = 0 # リセット
                                continue

                            # ローテーション不可の場合
                            is_daily = "PerDay" in error_str or "Daily" in error_str
                            if is_daily:
                                print(f"      ! [CurrentLog] 日次上限到達（ローテーション不可）。処理を中断します。")
                                yield (batch_num, total_batches, "APIの日次上限に達したため処理を中断しました")
                                save_successful_progress()
                                if saved_count:
                                    yield (batch_num, total_batches, f"⚠️ 現行ログ: 日次上限のため途中保存（{saved_count}/{len(splits)}チャンク）")
                                else:
                                    yield (batch_num, total_batches, "❌ 現行ログ: 日次上限に達したため索引化失敗")
                                return

                            wait_time = 10 * (attempt + 1)
                            yield (batch_num, total_batches, f"API制限 - {wait_time}秒待機中...")
                            time.sleep(wait_time)
                        else:
                            is_network_error = any(code in error_str for code in ["ConnectError", "name resolution", "503", "504", "502", "UNAVAILABLE"])
                            if is_network_error and attempt < max_retries - 1:
                                wait_time = 15 * (attempt + 1)
                                yield (batch_num, total_batches, f"接続/サーバーエラー - {wait_time}秒待機中...")
                                print(f"      ! [CurrentLog] 接続/サーバーエラー検知。{wait_time}秒待機してリトライ...")
                                time.sleep(wait_time)
                                attempt += 1
                                continue

                            if attempt >= max_retries - 1:
                                yield (batch_num, total_batches, f"エラー: バッチ{batch_num}をスキップ")
                                print(f"      ! このバッチをスキップします。最終エラー: {e}")
                                traceback.print_exc()
                            if self.embedding_mode == "api":
                                time.sleep(5)
                            break
                        attempt += 1

                if not batch_succeeded:
                    failed_batches.append(batch_num)

                # 20バッチごとに途中保存
                if db is not None and batch_num % 20 == 0:
                    save_successful_progress()
                    gc.collect()
            
            # 失敗したバッチが一つでもあれば、成功分を保存したうえで完了扱い
            # にしない。呼出し側は「部分完了」と「全失敗」を区別して表示する。
            save_successful_progress()
            if failed_batches:
                failed_label = ", ".join(str(batch_num) for batch_num in failed_batches)
                if successful_hashes:
                    yield (
                        total_batches,
                        total_batches,
                        f"⚠️ 現行ログ: 部分完了（{len(successful_hashes)}/{len(splits)}チャンク、失敗バッチ: {failed_label}）",
                    )
                else:
                    yield (
                        total_batches,
                        total_batches,
                        f"❌ 現行ログ: 索引化失敗（失敗バッチ: {failed_label}）",
                    )
                return

            if successful_hashes:
                yield (total_batches, total_batches, f"✅ 現行ログ: {len(successful_hashes)}チャンクを索引化完了")
            else:
                yield (0, total_batches, "現行ログ: 索引化失敗")
                
        except Exception as e:
            traceback.print_exc()
            yield (0, 0, f"エラー: {e}")

    def create_or_update_index(self, status_callback=None) -> str:
        """
        後方互換用ラッパー: 記憶索引と知識索引の両方を更新する
        """
        memory_result = self.update_memory_index(status_callback)
        knowledge_result = self.update_knowledge_index(status_callback)
        
        final_msg = f"{memory_result} / {knowledge_result}"
        print(f"--- [RAG] 処理完了: {final_msg} ---")
        return final_msg

    @chat_latency.timed("similarity")
    def _search_index(self, db, query: str, k: int):
        # 共有するのは生ベクトルだけ。索引キャッシュや距離計算・正規化には触れない。
        if (chat_latency.embedding_cache() is None or type(db) is not FAISS
                or not isinstance(db.embedding_function, RotatingEmbeddings)):
            return db.similarity_search_with_score(query, k=k)

        # FAISS の embedding_function は以前の検索者を指し得る。今回の接続を使い、
        # 共有インスタンスを変更しない。接続を確認できた既存クライアントのみ再利用する。
        wrapper = self.wrapper_embeddings
        owner = db.embedding_function.manager
        # クラウド接続はクライアント作成時に解決するため、古い索引の接続を継承しない。
        # 重いローカルモデルだけは初期化済みで設定が一致する場合に限り再利用する。
        if (self.embedding_mode == "local" and owner.room_dir == self.room_dir
                and owner.embedding_mode == "local"
                and owner._query_contracts.get("retrieval_document", (None,))[0] == "local"
                and self._get_embedding_model_id() == f"local:{owner._local_query_model}"):
            wrapper = db.embedding_function
        vector = wrapper.query_vector(query, dimension=db.index.d)
        return db.similarity_search_with_score_by_vector(vector, k=k)

    def search(
        self,
        query: str,
        k: int = 10,
        score_threshold: float = 1.15,
        enable_intent_aware: bool = True,
        intent: str = None,
        scope: str = "all",
        *,
        include_scores: bool = False,
    ) -> List[Document]:
        """
        静的・動的インデックスの両方を検索し、複合スコアでリランキングして結果を統合する。
        
        [Phase 1.5+] Intent-Aware Retrieval対応:
        - クエリ意図を分類し、Intent別に重み付けを動的に調整
        - 高Arousal記憶は時間減衰を抑制（感情的記憶の保護）
        
        Args:
            intent: 外部から渡されたIntent（retrieval_nodeで事前分類済みの場合）。
                    指定時はLLM分類をスキップしてAPIコストを削減。
            scope: 検索対象。"all"（記憶＋ナレッジ）、"memory"（静的な記憶索引のみ）、
                   "knowledge"（動的なナレッジ索引のみ）のいずれか。
        """
        # [2026-02-11 FIX] 試行済みキーをリセット
        self._reset_rotation_session()
        
        # クエリが空の場合は即座に空リストを返す
        if not query or not str(query).strip():
            print("--- [RAG Search] クエリが空のため、検索をスキップします ---")
            return []

        normalized_scope = str(scope or "all").strip().lower()
        if normalized_scope not in {"all", "memory", "knowledge"}:
            raise ValueError(f"不正なRAG検索スコープです: {scope}")
         
        results_with_scores = []
        
        # [Intent-Aware] クエリ意図の決定
        # 1. intentが外部から渡された場合はそれを使用（APIコスト削減）
        # 2. それ以外はLLMで分類
        if intent and intent in constants.INTENT_WEIGHTS:
            weights = constants.INTENT_WEIGHTS[intent]
        elif enable_intent_aware and self.api_key:
            intent_info = self.classify_query_intent(query)
            intent = intent_info["intent"]
            weights = intent_info["weights"]
        else:
            intent = constants.DEFAULT_INTENT
            weights = constants.INTENT_WEIGHTS[constants.DEFAULT_INTENT]

        with chat_latency.span("index_load"):
            dynamic_db = (
                self._safe_load_index(self.dynamic_index_path)
                if normalized_scope in {"all", "knowledge"}
                else None
            )
            static_db = (
                self._safe_load_index(self.static_index_path)
                if normalized_scope in {"all", "memory"}
                else None
            )
        legacy_results = []
        if normalized_scope in {"all", "knowledge"} and dynamic_db is None:
            legacy_knowledge = _current_knowledge_results(
                self._legacy_keyword_results(self.dynamic_index_path, query, k), self.room_dir,
            )
            if intent in {"temporal", "relational", "emotional"}:
                system_specs = {
                    "memory_system_specification.md", "nexus_ark_specification.md",
                    "ai_development_guidelines.md", "gradio_notes.md",
                    "ui_implementation_patterns.md", "settings_persistence_guidelines.md",
                }
                legacy_knowledge = [
                    (doc, score) for doc, score in legacy_knowledge
                    if str(doc.metadata.get("source", "")).lower() not in system_specs
                ]
            legacy_results.extend(legacy_knowledge)
        if normalized_scope in {"all", "memory"} and static_db is None:
            legacy_results.extend(
                (doc, score)
                for doc, score in self._legacy_keyword_results(self.static_index_path, query, k)
                if not _is_legacy_unprovenanced_creative_document(doc)
            )
        # [2026-02-03 Fix] 429エラー時のリトライ & ローテーションロジック
        max_retries = 5
        attempt = 0
        while attempt < max_retries:
            results_with_scores = list(legacy_results)
            error_429_detected = False
            
            # 1. 動的インデックス検索
            if dynamic_db:
                try:
                    dynamic_results = _current_knowledge_results(
                        self._search_index(dynamic_db, query, k), self.room_dir,
                    )
                    
                    # [2026-06-10 改善] インテントが日常会話、時間軸、関係性、感情的な会話（temporal, relational, emotional）の場合、
                    # システム仕様書やマニュアルなどの開発ドキュメントが混入してコンテキストを汚染するのを防ぐため、
                    # メタデータの source（ファイル名）がシステム仕様書に合致するドキュメントを除外する。
                    # ユーザーが自作した思い出ファイルなどは日常会話でも除外されずに検索・想起されます。
                    if intent in ["temporal", "relational", "emotional"]:
                        system_spec_files = {
                            "memory_system_specification.md",
                            "nexus_ark_specification.md",
                            "ai_development_guidelines.md",
                            "gradio_notes.md",
                            "ui_implementation_patterns.md",
                            "settings_persistence_guidelines.md"
                        }
                        filtered_dynamic_results = []
                        for doc, score in dynamic_results:
                            source_file = doc.metadata.get("source", "").lower()
                            if source_file in system_spec_files:
                                print(f"  - [RAG Filter] Intent is '{intent}'. Filtered out system specification document: '{source_file}'")
                            else:
                                filtered_dynamic_results.append((doc, score))
                        results_with_scores.extend(filtered_dynamic_results)
                    else:
                        results_with_scores.extend(dynamic_results)
                except Exception as e:
                    err_str = str(e)
                    if "429" in err_str or "ResourceExhausted" in err_str:
                        res = self._rotate_api_key(err_str)
                        if res == "waited":
                            print(f"  - [RAG Rotation] Dynamic search hit 429. Waited and retrying (Same key)...")
                            error_429_detected = True
                        elif res == "switched":
                            print(f"  - [RAG Rotation] Dynamic search hit 429. Rotating and retrying (New key)...")
                            error_429_detected = True
                            attempt = 0
                        else:
                            print(f"  - [RAG Warning] Dynamic search hit 429 but rotation failed: {e}")
                            attempt += 1
                    else:
                        print(f"  - [RAG Warning] Dynamic index search failed: {e}")

            if error_429_detected:
                continue

            # 2. 静的インデックス検索
            if static_db:
                try:
                    static_results = self._search_index(static_db, query, k)
                    # 旧索引の創作ノート全文チャンクは日時を持たず、過去の創作を現在の事実・予定へ
                    # 誤変換させるため除外する。新形式creative_noteは日時と創作区分を保持する。
                    static_results = [
                        (doc, score)
                        for doc, score in static_results
                        if not _is_legacy_unprovenanced_creative_document(doc)
                    ]
                    results_with_scores.extend(static_results)
                except Exception as e:
                    err_str = str(e)
                    if "429" in err_str or "ResourceExhausted" in err_str:
                        res = self._rotate_api_key(err_str)
                        if res == "waited":
                            print(f"  - [RAG Rotation] Static search hit 429. Waited and retrying (Same key)...")
                            error_429_detected = True
                        elif res == "switched":
                            print(f"  - [RAG Rotation] Static search hit 429. Rotating and retrying (New key)...")
                            error_429_detected = True
                            attempt = 0
                        else:
                            print(f"  - [RAG Warning] Static search hit 429 but rotation failed: {e}")
                            attempt += 1
                    else:
                        print(f"  - [RAG Warning] Static index search failed: {e}")
            
            if error_429_detected:
                continue
                
            # エラーなく完了したらループを抜ける
            break

        # [Intent-Aware] 3項式複合スコアリング:
        # Score = α × similarity + β × (1 - arousal) + γ × (1 - decay) × (1 - arousal)
        # - α: 類似度の重み
        # - β: Arousalの重み（高Arousal = 重要な記憶）
        # - γ: 時間減衰の重み（高Arousalで抑制）
        alpha = weights["alpha"]
        beta = weights["beta"]
        gamma = weights["gamma"]
        
        # 静的索引の旧会話アーカイブにも改訂前の複製が残り得る。
        if (any(doc.metadata.get("type") == "log_archive" for doc, _ in results_with_scores)
                and self._exclude_log_archives()):
            results_with_scores = [(doc, score) for doc, score in results_with_scores
                                   if doc.metadata.get("type") != "log_archive"]

        scored_results = []
        for doc, similarity_score in results_with_scores:
            arousal = doc.metadata.get("arousal", 0.5)  # デフォルト0.5（中立）
            time_decay = self.calculate_time_decay(doc.metadata)  # 0.0~1.0（新しいほど高い）
            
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
        
        # [2026-01-10 追加] コンテンツベースの重複除去
        # [2026-07-04 追加] episodic_memory の同一日/日付レンジ重複除去
        # [2026-07-08 追加] identity の旧版チャンクと旧diary型チャンクを除去
        current_identity_hashes = self._load_current_identity_hashes()
        current_episode_fingerprints = (
            self._load_current_episode_fingerprints()
            if normalized_scope in {"all", "memory"}
            else {}
        )
        unique_results, content_duplicate_count, episodic_duplicate_count, identity_stale_count = _dedupe_scored_rag_results(
            scored_results,
            current_identity_hashes=current_identity_hashes,
            current_episode_fingerprints=current_episode_fingerprints,
        )
        duplicate_count = content_duplicate_count + episodic_duplicate_count + identity_stale_count

        if duplicate_count > 0:
            print(
                f"  - [RAG] 重複除去: {len(scored_results)}件 → {len(unique_results)}件 "
                f"({duplicate_count}件除去: content={content_duplicate_count}, "
                f"episodic_date={episodic_duplicate_count}, identity_stale={identity_stale_count})"
            )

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
        
        if arousal_boost_count > 0:
            print(
                f"  - [RAG] 高Arousal記憶: {arousal_boost_count}件がブースト対象",
                flush=True,
            )

        return filtered_docs[:k]

    def _set_rebuild_failure(self, errors: List[str], backup_dir: Optional[Path] = None) -> None:
        details = list(errors)
        if backup_dir is not None:
            details.append(f"旧索引はrag_data/backups/{backup_dir.name}に保持しました")
        message = "完全再構築に失敗しました: " + " / ".join(details)
        self.last_rebuild_result = {
            "success": False,
            "status": "failure",
            "message": message,
            "errors": details,
            "backup_path": str(backup_dir) if backup_dir is not None else None,
        }
        print(f"--- [RAG Rebuild] {message} ---")

    def _backup_indices_before_rebuild(self, paths: List[Path]) -> Optional[Path]:
        """旧索引を検証済みのローカルコピーに保護してから再構築を許可する。"""
        existing = [path for path in paths if path.exists() or path.is_symlink()]
        if not existing:
            return None

        backup_root = self.rag_data_dir / "backups"
        if backup_root.is_symlink():
            raise RuntimeError("索引バックアップ先がリンクのため停止しました")
        backup_root.mkdir(parents=True, exist_ok=True)
        backup_dir = backup_root / (
            f"embedding_rebuild_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}"
        )
        backup_dir.mkdir(exist_ok=False)

        def inventory(path: Path) -> Dict[str, str]:
            if path.is_symlink():
                raise RuntimeError(f"索引にリンクが含まれるため停止しました: {path.name}")
            if path.is_file():
                files = [(path.name, path)]
            elif path.is_dir():
                files = []
                for root, directories, names in os.walk(path, followlinks=False):
                    for name in directories + names:
                        item = Path(root) / name
                        if item.is_symlink():
                            raise RuntimeError(f"索引にリンクが含まれるため停止しました: {path.name}")
                    files.extend(
                        (str((Path(root) / name).relative_to(path)), Path(root) / name)
                        for name in names
                    )
            else:
                raise RuntimeError(f"索引を読み取れません: {path.name}")
            hashes = {}
            for relative, item in files:
                digest = hashlib.sha256()
                with item.open("rb") as stream:
                    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                        digest.update(chunk)
                hashes[relative] = digest.hexdigest()
            return hashes

        try:
            source_inventories = {path.name: inventory(path) for path in existing}
            for path in existing:
                destination = backup_dir / path.name
                if path.is_dir():
                    shutil.copytree(path, destination)
                else:
                    shutil.copy2(path, destination)
                if inventory(destination) != source_inventories[path.name]:
                    raise RuntimeError(f"旧索引のバックアップを検証できません: {path.name}")
            (backup_dir / "backup_manifest.json").write_text(
                json.dumps({"state": "complete", "files": source_inventories}, ensure_ascii=False),
                encoding="utf-8",
            )
            return backup_dir
        except Exception:
            # コピーが不完全なら元の索引は手つかず。今回作った部分コピーだけ片付ける。
            shutil.rmtree(backup_dir, ignore_errors=True)
            raise

    def _restore_rebuild_backup(self, backup_dir: Optional[Path], paths: List[Path]) -> List[str]:
        """再構築失敗時に試行結果を退避し、旧索引を検証して戻す。"""
        if backup_dir is None:
            return []
        errors: List[str] = []
        attempt_dir = backup_dir / "incomplete_attempt"
        try:
            manifest = json.loads((backup_dir / "backup_manifest.json").read_text(encoding="utf-8"))
            expected_files = manifest["files"]
        except (OSError, ValueError, KeyError, TypeError) as exc:
            return [f"旧索引の復元記録を読み取れません ({type(exc).__name__})"]

        RAGManager.clear_cache()
        for path in paths:
            source = backup_dir / path.name
            try:
                if path.exists() or path.is_symlink():
                    attempt_dir.mkdir(exist_ok=True)
                    path.rename(attempt_dir / path.name)
                if not source.exists():
                    continue
                if source.is_dir():
                    shutil.copytree(source, path)
                else:
                    shutil.copy2(source, path)
                for relative, expected in expected_files[path.name].items():
                    restored = path / relative if path.is_dir() else path
                    digest = hashlib.sha256()
                    with restored.open("rb") as stream:
                        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                            digest.update(chunk)
                    if digest.hexdigest() != expected:
                        raise RuntimeError("復元した索引のhashが一致しません")
            except Exception as exc:
                errors.append(f"{path.name}を自動復元できません ({type(exc).__name__})")
        return errors

    def rebuild_all_indices_with_progress(self):
        """全索引を削除・各1回再構築し、モデル整合性確認まで進捗を返す。"""
        self.last_rebuild_result = {
            "success": False,
            "status": "running",
            "message": "完全再構築を開始しました。",
            "errors": [],
        }
        # 復元と改訂の両方を、旧索引の退避前と検証後で照合する。
        restore_marker = self._restore_index_marker()
        restore_revision = None
        if restore_marker.exists():
            try:
                with locked_file(restore_marker):
                    restore_revision = restore_marker.read_bytes() if restore_marker.exists() else None
            except OSError:
                message = "復元された会話ログの状態を確認できないため、索引再構築を保留しています。"
                self.last_rebuild_result.update(status="held", message=message)
                yield (0, 4, message)
                return
        try:
            revision = self._history_revision(use_cache=False)
        except Exception:
            logger.exception("再構築前の会話改訂確認に失敗しました (%s)", self.room_name)
            message = "編集・削除・再生成の記録を確認できないため保留しました。ログを確認して完全再構築を再実行してください。"
            self.last_rebuild_result.update(status="held", message=message)
            yield (0, 4, message)
            return
        self._reset_rotation_session()
        yield (0, 4, "旧索引を保護中...")

        # FAISS参照を先に解放し、Windowsでも削除できる状態へ寄せる。
        RAGManager.clear_cache()
        legacy_index_path = self.rag_data_dir / "faiss_index"
        paths_to_delete = [
            self.rag_data_dir / "faiss_index_static",
            self.rag_data_dir / "faiss_index_dynamic",
            legacy_index_path,
            self.processed_files_record,
            self.identity_current_record,
            self.rag_data_dir / "current_log_index",
            self.rag_data_dir / "current_log_meta.json",
        ]

        try:
            backup_dir = self._backup_indices_before_rebuild(paths_to_delete)
        except Exception as exc:
            self._set_rebuild_failure([f"旧索引の保護に失敗したため、原本を変更せず停止しました ({type(exc).__name__})"])
            yield (0, 4, self.last_rebuild_result["message"])
            return
        if backup_dir is not None:
            yield (0, 4, "旧索引のバックアップを検証しました。既存索引を消去中...")
        else:
            yield (0, 4, "既存索引を消去中...")

        deletion_errors: List[str] = []
        for path in paths_to_delete:
            if not path.exists():
                continue
            try:
                if path.is_dir():
                    shutil.rmtree(str(path))
                else:
                    path.unlink()
            except Exception as exc:
                deletion_errors.append(f"{self._index_label(path)}の削除失敗 ({exc})")

        remaining_paths = [str(path) for path in paths_to_delete if path.exists()]
        if remaining_paths:
            deletion_errors.append("削除後も残っている索引: " + ", ".join(remaining_paths))
        if deletion_errors:
            restore_errors = self._restore_rebuild_backup(backup_dir, paths_to_delete)
            details = deletion_errors + restore_errors
            if backup_dir is not None and not restore_errors:
                details.append("旧索引を元の場所へ復元しました")
            self._set_rebuild_failure(details, backup_dir)
            yield (0, 4, self.last_rebuild_result["message"])
            return

        # __init__時に旧形式パスを参照していた場合も、再構築先は常に現行パスへ戻す。
        self.static_index_path = self.rag_data_dir / "faiss_index_static"
        self.dynamic_index_path = self.rag_data_dir / "faiss_index_dynamic"

        try:
            yield (1, 4, "記憶索引を再構築中...")
            memory_result = "記憶索引: 対象なし"
            for current, total, status_message in self.update_memory_index_with_progress():
                memory_result = status_message
                yield (1, 4, f"記憶索引: {status_message}")

            yield (2, 4, "ナレッジ索引を再構築中...")
            knowledge_result = self.update_knowledge_index()
            yield (2, 4, knowledge_result)

            yield (3, 4, "現行ログ索引を再構築中...")
            current_log_result = "現行ログ索引: 対象なし"
            current_progress = (self.update_current_log_index_with_progress(full_rebuild=True)
                                if restore_revision is not None or revision is not None
                                else self.update_current_log_index_with_progress())
            for current, total, status_message in current_progress:
                current_log_result = status_message
                yield (3, 4, f"現行ログ索引: {status_message}")

        except BaseException as exc:
            # 長い進捗表示を閉じた場合も、削除済みの旧索引を元へ戻す。
            restore_errors = self._restore_rebuild_backup(backup_dir, paths_to_delete)
            details = [f"再構築処理中に停止しました ({type(exc).__name__})"] + restore_errors
            if backup_dir is not None and not restore_errors:
                details.append("旧索引を元の場所へ復元しました")
            self._set_rebuild_failure(details, backup_dir)
            if not isinstance(exc, Exception):
                raise
            yield (4, 4, self.last_rebuild_result["message"])
            return

        verification_errors = self.validate_existing_index_models()
        results = {"memory": memory_result, "knowledge": knowledge_result, "current_log": current_log_result}
        for result_message in results.values():
            if classify_index_message(result_message) == "failure":
                verification_errors.append(result_message)

        expected_paths = []
        if "件を追加保存" in memory_result and not memory_result.startswith("記憶索引: 0件"):
            expected_paths.append(("記憶索引", self.static_index_path))
        if "ファイルを更新" in knowledge_result:
            expected_paths.append(("ナレッジ索引", self.dynamic_index_path))
        if "索引化完了" in current_log_result:
            expected_paths.append(("現行ログ索引", self.rag_data_dir / "current_log_index"))
        for label, path in expected_paths:
            if not path.exists():
                verification_errors.append(f"{label}: 作成完了の報告後に索引実体が見つかりません")

        if verification_errors:
            restore_errors = self._restore_rebuild_backup(backup_dir, paths_to_delete)
            details = verification_errors + restore_errors
            if backup_dir is not None and not restore_errors:
                details.append("旧索引を元の場所へ復元しました")
            self._set_rebuild_failure(details, backup_dir)
            yield (4, 4, self.last_rebuild_result["message"])
            return

        if any(classify_index_message(message) in {"held", "partial"} for message in results.values()):
            message = "完全再構築は部分完了です。保留・未完了の索引が残っています。" + " / ".join(results.values())
            if backup_dir is not None:
                message += f"。旧索引はrag_data/backups/{backup_dir.name}に保持しました。"
            self.last_rebuild_result = {
                "success": False, "status": "partial", "message": message,
                "errors": [], "results": results,
                "backup_path": str(backup_dir) if backup_dir is not None else None,
            }
            yield (4, 4, message)
            return

        try:
            if self._history_revision(use_cache=False) != revision:
                raise ValueError("再構築中に会話の改訂が変わりました。")
            # バッチ途中や部分完了では改訂を承認しない。全件削除・対象なしでも
            # 改訂を記録し、次の通常発言から差分更新できるようにする。
            if revision is not None or restore_revision is not None:
                meta_path = self.rag_data_dir / "current_log_meta.json"
                meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
                meta.pop("mutation_pending", None)
                meta["mutation_revision"] = revision
                if not safe_json_write(str(meta_path), meta):
                    raise OSError("改訂の保存に失敗しました。")
            if restore_revision is not None or restore_marker.exists():
                with locked_file(restore_marker):
                    if restore_revision is None or restore_marker.read_bytes() != restore_revision:
                        raise ValueError("再構築中に会話ログが再度復元されました。")
                    (self.rag_data_dir / "exclude_restored_log_archives").touch()
                    restore_marker.unlink()
        except Exception:
            logger.exception("再構築後の会話ログの照合に失敗しました (%s)", self.room_name)
            message = "編集・削除・再生成・復元の状態を確定できないため保留中です。完全再構築を再実行してください。"
            self.last_rebuild_result.update(status="held", message=message)
            yield (4, 4, message)
            return

        current_model_id = self._get_embedding_model_id()
        RAGManager._model_mismatch_notices = {
            signature
            for signature in RAGManager._model_mismatch_notices
            if not signature.startswith(f"{self.room_name}|")
        }
        message = f"完全再構築が完了しました（使用モデル: {current_model_id}）"
        if backup_dir is not None:
            message += f"。旧索引はrag_data/backups/{backup_dir.name}に保持しました。"
        self.last_rebuild_result = {
            "success": True,
            "status": "success",
            "message": message,
            "errors": [],
            "backup_path": str(backup_dir) if backup_dir is not None else None,
            "model_id": current_model_id,
            "results": {
                "memory": memory_result,
                "knowledge": knowledge_result,
                "current_log": current_log_result,
            },
        }
        yield (4, 4, message)

    def rebuild_all_indices(self, status_callback=None) -> str:
        """後方互換用ラッパー。失敗時は例外にして成功扱いを防ぐ。"""
        for _current, _total, message in self.rebuild_all_indices_with_progress():
            if status_callback:
                status_callback(message)
        if not self.last_rebuild_result.get("success"):
            raise RuntimeError(self.last_rebuild_result.get("message", "完全再構築に失敗しました。"))
        return self.last_rebuild_result["message"]
