import logging
import math
import os
import re
import sqlite3
from collections import Counter
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from openai import OpenAI
from qdrant_client import QdrantClient
from qdrant_client.http import models as qm

DATA_DIR = Path(os.getenv("AI_DATA_DIR", "data")).resolve()
RAG_DIR = DATA_DIR / "rag"
DB_PATH = RAG_DIR / "rag.db"
UPLOAD_DIR = RAG_DIR / "uploads"
QDRANT_LOCAL_PATH = str(RAG_DIR / "qdrant")
QDRANT_URL = (os.getenv("QDRANT_URL") or "").strip()
QDRANT_API_KEY = (os.getenv("QDRANT_API_KEY") or "").strip()
QDRANT_COLLECTION = os.getenv("QDRANT_COLLECTION", "rag_chunks").strip() or "rag_chunks"

# 注意：.env 里 RAG_EMBEDDING_* 可能是空字符串，空字符串要回退到 QWEN_* 配置
EMBED_BASE_URL = (
    os.getenv("RAG_EMBEDDING_BASE_URL") or os.getenv("QWEN_BASE_URL") or ""
).strip()
EMBED_API_KEY = (
    os.getenv("RAG_EMBEDDING_API_KEY") or os.getenv("QWEN_API_KEY") or ""
).strip()
EMBED_MODEL = os.getenv("RAG_EMBEDDING_MODEL", "text-embedding-v3").strip()

# 切片与检索参数
CHUNK_MAX_CHARS = int(os.getenv("RAG_CHUNK_MAX_CHARS", "600"))
CHUNK_OVERLAP_CHARS = int(os.getenv("RAG_CHUNK_OVERLAP_CHARS", "80"))
RAG_MIN_VECTOR_SCORE = float(os.getenv("RAG_MIN_VECTOR_SCORE", "0.25"))
RAG_VECTOR_CANDIDATES = int(os.getenv("RAG_VECTOR_CANDIDATES", "20"))
RAG_BM25_CANDIDATES = int(os.getenv("RAG_BM25_CANDIDATES", "20"))
RAG_EMBEDDING_BATCH_SIZE = max(1, int(os.getenv("RAG_EMBEDDING_BATCH_SIZE", "10")))

logger = logging.getLogger(__name__)
RagDoc = dict[str, str | None]
RagHit = dict[str, str | float]

_EMBED_UNAVAILABLE = False

_HEADING_RE = re.compile(
    r"^(#{1,6}\s+\S|第\s*[一二三四五六七八九十百0-9]+\s*[章节部分]|[一二三四五六七八九十]+\s*[、.．])"
)
_SENTENCE_RE = re.compile(r"[^。！？!?；;\n]+[。！？!?；;]?")


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _normalize_point_id(value: object) -> str:
    """Qdrant 会把 32 位 hex UUID 规范化成带连字符的 UUID，比较前统一成无连字符小写 hex。"""
    return str(value).replace("-", "").lower()


def _get_conn() -> sqlite3.Connection:
    RAG_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def _get_embed_client() -> OpenAI:
    if not EMBED_BASE_URL:
        raise RuntimeError("RAG_EMBEDDING_BASE_URL/QWEN_BASE_URL 未配置")
    if not EMBED_API_KEY:
        raise RuntimeError("RAG_EMBEDDING_API_KEY/QWEN_API_KEY 未配置")
    return OpenAI(base_url=EMBED_BASE_URL, api_key=EMBED_API_KEY)


def _get_qdrant_client() -> QdrantClient:
    if QDRANT_URL:
        return QdrantClient(url=QDRANT_URL, api_key=QDRANT_API_KEY or None)
    Path(QDRANT_LOCAL_PATH).mkdir(parents=True, exist_ok=True)
    return QdrantClient(path=QDRANT_LOCAL_PATH)


def _split_long_line(line: str, max_len: int) -> list[str]:
    """把超过 max_len 的单行按句子拆开；单句仍然过长时硬切。"""
    pieces: list[str] = []
    for sentence in _SENTENCE_RE.findall(line):
        sentence = sentence.strip()
        if not sentence:
            continue
        while len(sentence) > max_len:
            pieces.append(sentence[:max_len])
            sentence = sentence[max_len:]
        if sentence:
            pieces.append(sentence)
    return pieces


def _tail_overlap(text: str, overlap: int) -> str:
    if overlap <= 0 or not text:
        return ""
    return text[-overlap:].strip()


def _chunk_text(
    text: str,
    max_len: int = CHUNK_MAX_CHARS,
    overlap: int = CHUNK_OVERLAP_CHARS,
) -> list[str]:
    """按段落/段落标题聚合切片，单块不超过约 max_len 字符，块间保留 overlap 字符重叠。"""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    raw_lines = [ln.strip() for ln in text.split("\n") if ln.strip()]

    units: list[tuple[str, bool]] = []
    for line in raw_lines:
        is_heading = len(line) <= 60 and bool(_HEADING_RE.match(line))
        if len(line) <= max_len:
            units.append((line, is_heading))
        else:
            units.extend((piece, False) for piece in _split_long_line(line, max_len))

    chunks: list[str] = []
    buf = ""

    def flush() -> None:
        nonlocal buf
        if buf.strip():
            chunks.append(buf.strip())
        buf = ""

    for unit, is_heading in units:
        buf_is_heading_only = (
            bool(buf) and "\n" not in buf and len(buf) <= 60 and bool(_HEADING_RE.match(buf))
        )
        if is_heading and buf and not buf_is_heading_only:
            flush()
            buf = unit
            continue

        candidate = f"{buf}\n{unit}" if buf else unit
        if len(candidate) <= max_len:
            buf = candidate
            continue

        previous = buf
        flush()
        prefix = _tail_overlap(previous, overlap)
        if prefix and len(prefix) + 1 + len(unit) <= max_len:
            buf = f"{prefix}\n{unit}"
        else:
            buf = unit

    flush()
    return chunks


def _is_embed_auth_error(exc: Exception) -> bool:
    status = getattr(exc, "status_code", None)
    text = str(exc).lower()
    return status in (401, 403) or "invalid_api_key" in text or "authentication" in text


def _embed_texts(texts: list[str]) -> list[list[float]]:
    global _EMBED_UNAVAILABLE
    if _EMBED_UNAVAILABLE:
        raise RuntimeError("embedding 服务不可用（本进程已跳过后续调用）")
    if not texts:
        return []
    client = _get_embed_client()
    vectors: list[list[float]] = []
    try:
        # DashScope 等 embedding 接口限制单批最多 10 条，超过会直接报 400；这里统一分批调用。
        for start in range(0, len(texts), RAG_EMBEDDING_BATCH_SIZE):
            batch = texts[start : start + RAG_EMBEDDING_BATCH_SIZE]
            resp = client.embeddings.create(
                model=EMBED_MODEL,
                input=batch,
            )
            ordered = sorted(resp.data, key=lambda item: getattr(item, "index", 0))
            vectors.extend(d.embedding for d in ordered)
    except Exception as exc:  # noqa: BLE001
        # 只有 Key 无效/无权限才永久降级，避免每次请求都等 401；临时网络或限流错误下次仍会重试。
        if _is_embed_auth_error(exc):
            _EMBED_UNAVAILABLE = True
            logger.warning("embedding 鉴权失败，后续检索退化为 BM25 关键词模式: %s", exc)
        else:
            logger.warning("embedding 调用失败，本次降级为 BM25 关键词检索: %s", exc)
        raise
    return vectors


def _ensure_collection(vector_size: int) -> None:
    client = _get_qdrant_client()
    if client.collection_exists(QDRANT_COLLECTION):
        info = client.get_collection(QDRANT_COLLECTION)
        current_size = getattr(getattr(info.config.params, "vectors", None), "size", None)
        if current_size and current_size != vector_size:
            logger.warning(
                "Qdrant collection %s 向量维度 %s 与当前 embedding 维度 %s 不一致，重建集合",
                QDRANT_COLLECTION,
                current_size,
                vector_size,
            )
            client.delete_collection(QDRANT_COLLECTION)
        else:
            return
    client.create_collection(
        collection_name=QDRANT_COLLECTION,
        vectors_config=qm.VectorParams(
            size=vector_size,
            distance=qm.Distance.COSINE,
        ),
    )


def _reindex_from_sqlite() -> None:
    conn = _get_conn()
    try:
        rows = conn.execute(
            """
            SELECT rag_chunks.id, rag_chunks.doc_id, rag_chunks.content, rag_docs.filename
            FROM rag_chunks
            JOIN rag_docs ON rag_docs.id = rag_chunks.doc_id
            ORDER BY rag_docs.created_at ASC
            """
        ).fetchall()
    finally:
        conn.close()

    if not rows:
        return

    qdrant = _get_qdrant_client()
    batch_size = 64
    for i in range(0, len(rows), batch_size):
        batch = rows[i : i + batch_size]
        texts = [f"文档名：{r['filename']}\n{r['content']}" for r in batch]
        vectors = _embed_texts(texts)
        _ensure_collection(len(vectors[0]))
        points = [
            qm.PointStruct(
                id=str(batch[j]["id"]),
                vector=vectors[j],
                payload={
                    "doc_id": str(batch[j]["doc_id"]),
                    "filename": str(batch[j]["filename"]),
                    "content": str(batch[j]["content"]),
                },
            )
            for j in range(len(batch))
        ]
        qdrant.upsert(collection_name=QDRANT_COLLECTION, points=points, wait=True)


def init_db() -> None:
    conn = _get_conn()
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS rag_docs (
              id TEXT PRIMARY KEY,
              filename TEXT NOT NULL,
              upload_path TEXT,
              created_at TEXT NOT NULL
            );
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS rag_chunks (
              id TEXT PRIMARY KEY,
              doc_id TEXT NOT NULL,
              content TEXT NOT NULL,
              created_at TEXT NOT NULL,
              FOREIGN KEY(doc_id) REFERENCES rag_docs(id) ON DELETE CASCADE
            );
            """
        )
        cols = conn.execute("PRAGMA table_info(rag_docs)").fetchall()
        col_names = {str(r[1]) for r in cols}
        if "upload_path" not in col_names:
            conn.execute("ALTER TABLE rag_docs ADD COLUMN upload_path TEXT")
        conn.commit()
    finally:
        conn.close()


def save_document(filename: str, content: str, upload_path: str | None = None) -> RagDoc:
    init_db()
    doc_id = uuid4().hex
    chunks = _chunk_text(content)
    if not chunks:
        return {"id": doc_id, "filename": filename}

    now = _now()
    vectors: list[list[float]] | None = None
    try:
        # 向量化时把文档名一并带上，方便按“某份文档里的内容”召回
        vectors = _embed_texts([f"文档名：{filename}\n{chunk}" for chunk in chunks])
    except Exception as exc:  # noqa: BLE001
        # embedding 不可用时先只写 SQLite，检索仍可用 BM25；等 embedding 恢复后可自动重建索引
        logger.warning("文档向量化失败，暂以纯关键词方式检索: %s", exc)

    point_ids = [uuid4().hex for _ in chunks]
    if vectors:
        _ensure_collection(len(vectors[0]))
        qdrant = _get_qdrant_client()
        points = [
            qm.PointStruct(
                id=point_ids[i],
                vector=vectors[i],
                payload={
                    "doc_id": doc_id,
                    "filename": filename,
                    "content": chunks[i],
                    "created_at": now,
                },
            )
            for i in range(len(chunks))
        ]
        qdrant.upsert(collection_name=QDRANT_COLLECTION, points=points, wait=True)

    conn = _get_conn()
    try:
        conn.execute(
            "INSERT INTO rag_docs (id, filename, upload_path, created_at) VALUES (?, ?, ?, ?)",
            (doc_id, filename, upload_path, now),
        )
        for i, chunk in enumerate(chunks):
            conn.execute(
                "INSERT INTO rag_chunks (id, doc_id, content, created_at) VALUES (?, ?, ?, ?)",
                (point_ids[i], doc_id, chunk, now),
            )
        conn.commit()
    finally:
        conn.close()
    return {"id": doc_id, "filename": filename}


def list_docs() -> list[RagDoc]:
    init_db()
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT id, filename, upload_path, created_at FROM rag_docs ORDER BY created_at DESC"
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def delete_doc(doc_id: str) -> None:
    init_db()
    qdrant = _get_qdrant_client()
    if qdrant.collection_exists(QDRANT_COLLECTION):
        qdrant.delete(
            collection_name=QDRANT_COLLECTION,
            points_selector=qm.FilterSelector(
                filter=qm.Filter(
                    must=[qm.FieldCondition(key="doc_id", match=qm.MatchValue(value=doc_id))]
                )
            ),
            wait=True,
        )

    conn = _get_conn()
    try:
        row = conn.execute(
            "SELECT upload_path FROM rag_docs WHERE id = ?",
            (doc_id,),
        ).fetchone()
        upload_path = str(row["upload_path"]) if row and row["upload_path"] else ""
        # 显式删除 chunks：SQLite 连接默认不一定开启 foreign_keys，不能依赖 ON DELETE CASCADE
        conn.execute("DELETE FROM rag_chunks WHERE doc_id = ?", (doc_id,))
        conn.execute("DELETE FROM rag_docs WHERE id = ?", (doc_id,))
        conn.commit()
    finally:
        conn.close()
    if upload_path:
        try:
            p = Path(upload_path)
            if p.exists() and p.is_file():
                p.unlink()
        except OSError:
            logger.warning("failed to delete uploaded file: %s", upload_path)


def _search_points(qdrant: QdrantClient, vector: list[float], limit: int):
    if hasattr(qdrant, "search"):
        return qdrant.search(
            collection_name=QDRANT_COLLECTION,
            query_vector=vector,
            limit=limit,
            with_payload=True,
        )
    resp = qdrant.query_points(
        collection_name=QDRANT_COLLECTION,
        query=vector,
        limit=limit,
        with_payload=True,
    )
    points = getattr(resp, "points", None)
    return points if points is not None else resp


def _tokenize(text: str) -> list[str]:
    """中文按字二元组切词，英文/数字按单词切，便于 BM25 做关键词匹配。"""
    lowered = (text or "").lower()
    words = re.findall(r"[a-z0-9]+(?:\.[0-9]+)?", lowered)
    cjk = "".join(re.findall(r"[\u4e00-\u9fff]", lowered))
    grams: list[str] = []
    if cjk:
        # 同时保留单字和二元组，兼顾“汉”“汉EV”这类混排短词的匹配
        grams = list(cjk)
        if len(cjk) >= 2:
            grams.extend(cjk[i : i + 2] for i in range(len(cjk) - 1))
    return words + grams


def _bm25_rank(query: str, docs: list[dict[str, str]], top_n: int) -> list[tuple[int, float]]:
    q_tokens = _tokenize(query)
    if not q_tokens or not docs:
        return []

    tokenized = [_tokenize(d["content"]) for d in docs]
    n_docs = len(docs)
    avgdl = sum(len(t) for t in tokenized) / n_docs or 1.0
    df: Counter[str] = Counter()
    for toks in tokenized:
        for token in set(toks):
            df[token] += 1

    k1, b = 1.5, 0.75
    scores: list[tuple[int, float]] = []
    for idx, toks in enumerate(tokenized):
        tf = Counter(toks)
        dl = len(toks) or 1
        score = 0.0
        for token in set(q_tokens):
            freq = tf.get(token, 0)
            if not freq:
                continue
            idf = math.log(1 + (n_docs - df[token] + 0.5) / (df[token] + 0.5))
            score += idf * (freq * (k1 + 1)) / (freq + k1 * (1 - b + b * dl / avgdl))
        if score > 0:
            scores.append((idx, score))
    scores.sort(key=lambda item: item[1], reverse=True)
    return scores[:top_n]


def retrieve(query: str, top_k: int = 5) -> list[RagHit]:
    """混合检索：向量召回 + BM25 关键词召回 → RRF 融合 → 按相似度阈值过滤。"""
    init_db()
    query = (query or "").strip()
    if not query:
        return []

    conn = _get_conn()
    try:
        rows = conn.execute(
            """
            SELECT rag_chunks.id, rag_chunks.doc_id, rag_chunks.content, rag_docs.filename
            FROM rag_chunks
            JOIN rag_docs ON rag_docs.id = rag_chunks.doc_id
            """
        ).fetchall()
    finally:
        conn.close()
    if not rows:
        return []

    docs = [
        {
            "id": str(r["id"]),
            "doc_id": str(r["doc_id"]),
            "content": str(r["content"]),
            "filename": str(r["filename"]),
        }
        for r in rows
    ]
    doc_map = {d["id"]: d for d in docs}

    vector_rank: dict[str, int] = {}
    vector_scores: dict[str, float] = {}
    try:
        q_vec = _embed_texts([query])[0]
        _ensure_collection(len(q_vec))
        qdrant = _get_qdrant_client()
        collection_info = qdrant.get_collection(QDRANT_COLLECTION)
        if (collection_info.points_count or 0) == 0:
            _reindex_from_sqlite()
        results = _search_points(
            qdrant, q_vec, max(RAG_VECTOR_CANDIDATES, top_k * 4)
        )
        for rank, item in enumerate(results, start=1):
            point_id = _normalize_point_id(item.id)
            if point_id not in doc_map:
                continue
            vector_rank[point_id] = rank
            vector_scores[point_id] = float(item.score)
    except Exception as exc:  # noqa: BLE001
        logger.warning("vector retrieve failed, fallback to bm25 only: %s", exc)

    bm25_hits = _bm25_rank(query, docs, max(RAG_BM25_CANDIDATES, top_k * 4))
    bm25_rank = {docs[idx]["id"]: rank for rank, (idx, _score) in enumerate(bm25_hits, start=1)}
    bm25_scores = {docs[idx]["id"]: score for idx, score in bm25_hits}

    candidate_ids = set(vector_rank) | set(bm25_rank)
    fused: list[tuple[float, str]] = []
    rrf_k = 60.0
    for cid in candidate_ids:
        v_score = vector_scores.get(cid, 0.0)
        in_bm25 = cid in bm25_rank
        # 只在向量里出现且相似度太低时丢弃，避免硬凑无关段落
        if not in_bm25 and v_score < RAG_MIN_VECTOR_SCORE:
            continue
        score = 0.0
        if cid in vector_rank:
            score += 1.0 / (rrf_k + vector_rank[cid])
        if in_bm25:
            score += 1.0 / (rrf_k + bm25_rank[cid])
        fused.append((score, cid))

    fused.sort(key=lambda item: item[0], reverse=True)
    hits: list[RagHit] = []
    for score, cid in fused[:top_k]:
        doc = doc_map[cid]
        hits.append(
            {
                "content": doc["content"],
                "filename": doc["filename"],
                "score": round(score, 4),
                "vector_score": round(vector_scores.get(cid, 0.0), 4),
                "bm25_score": round(bm25_scores.get(cid, 0.0), 4),
            }
        )
    return hits


def save_upload_file(filename: str, data: bytes) -> str:
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    path = UPLOAD_DIR / filename
    path.write_bytes(data)
    return str(path)