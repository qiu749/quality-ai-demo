"""本地中文向量索引。BGE-small-zh ONNX + SQLite 持久化，不调用外部嵌入接口。"""

from __future__ import annotations

import hashlib
import logging
import sqlite3
import threading
from pathlib import Path
from typing import Any, Iterable

import numpy as np

logger = logging.getLogger(__name__)

QUERY_PREFIX = "为这个句子生成表示以用于检索："
MAX_LENGTH = 256
MODEL_REL = Path("models") / "kb-embed" / "bge-small-zh-v1.5"
INDEX_NAME = "knowledge_vectors.sqlite"

_LOCK = threading.Lock()
_SESSION = None
_TOKENIZER = None
_DIM: int | None = None
_READY_ERROR: str | None = None
_INIT_DONE = False
_MODEL_ROOT: Path | None = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS knowledge_vectors (
    chunk_id TEXT PRIMARY KEY,
    doc_id TEXT NOT NULL,
    scenario TEXT,
    text_hash TEXT NOT NULL,
    dim INTEGER NOT NULL,
    embedding BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_kv_doc ON knowledge_vectors(doc_id);
CREATE INDEX IF NOT EXISTS idx_kv_scene ON knowledge_vectors(scenario);
"""


def _settings():
    from app.config import get_settings

    return get_settings()


def model_dir() -> Path:
    return Path(_settings().data_dir) / MODEL_REL


def index_path() -> Path:
    return Path(_settings().data_dir) / INDEX_NAME


def vector_index_ready() -> bool:
    _ensure_model()
    return _SESSION is not None and _TOKENIZER is not None


def vector_index_error() -> str | None:
    _ensure_model()
    return _READY_ERROR


def embedding_dim() -> int:
    _ensure_model()
    return int(_DIM or 0)


def _ensure_model() -> None:
    global _SESSION, _TOKENIZER, _DIM, _READY_ERROR, _INIT_DONE, _MODEL_ROOT
    target_root = model_dir()
    if _INIT_DONE and _MODEL_ROOT == target_root:
        return
    with _LOCK:
        target_root = model_dir()
        if _INIT_DONE and _MODEL_ROOT == target_root:
            return
        _SESSION = None
        _TOKENIZER = None
        _DIM = None
        _READY_ERROR = None
        _MODEL_ROOT = target_root
        root = target_root
        tok_path = root / "tokenizer.json"
        onnx_path = _pick_onnx(root)
        if not tok_path.is_file() or onnx_path is None:
            _READY_ERROR = f"本地嵌入模型不存在：{root}"
            _INIT_DONE = True
            logger.warning(_READY_ERROR)
            return
        try:
            import onnxruntime as ort
            from tokenizers import Tokenizer

            tokenizer = Tokenizer.from_file(str(tok_path))
            pad_id = tokenizer.token_to_id("[PAD]")
            if pad_id is None:
                pad_id = 0
            tokenizer.enable_padding(direction="right", pad_id=pad_id, pad_token="[PAD]")
            tokenizer.enable_truncation(max_length=MAX_LENGTH)
            session = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
            _TOKENIZER = tokenizer
            _SESSION = session
            # 探测维度
            vecs = _embed_locked(["探针"], is_query=False)
            _DIM = int(vecs.shape[1]) if vecs.size else 512
            _READY_ERROR = None
        except Exception as exc:
            _SESSION = None
            _TOKENIZER = None
            _READY_ERROR = str(exc)
            logger.warning("加载本地嵌入模型失败：%s", exc)
        _INIT_DONE = True


def _pick_onnx(root: Path) -> Path | None:
    for rel in ("onnx/model_int8.onnx", "onnx/model_quantized.onnx", "onnx/model.onnx", "model_int8.onnx", "model.onnx"):
        path = root / rel
        if path.is_file():
            return path
    found = list(root.rglob("*.onnx"))
    return found[0] if found else None


def _embed_locked(texts: list[str], *, is_query: bool) -> np.ndarray:
    assert _SESSION is not None and _TOKENIZER is not None
    if not texts:
        return np.zeros((0, _DIM or 512), dtype=np.float32)
    payload = [(QUERY_PREFIX + t) if is_query else t for t in texts]
    encoded = _TOKENIZER.encode_batch(payload)
    ids = np.array([e.ids for e in encoded], dtype=np.int64)
    mask = np.array([e.attention_mask for e in encoded], dtype=np.int64)
    types = np.zeros_like(ids)
    feeds: dict[str, np.ndarray] = {}
    for inp in _SESSION.get_inputs():
        if inp.name == "input_ids":
            feeds[inp.name] = ids
        elif inp.name == "attention_mask":
            feeds[inp.name] = mask
        elif inp.name == "token_type_ids":
            feeds[inp.name] = types
    out = _SESSION.run(None, feeds)[0]
    if out.ndim == 3:
        vec = out[:, 0, :]
    else:
        vec = out
    vec = np.asarray(vec, dtype=np.float32)
    norms = np.linalg.norm(vec, axis=1, keepdims=True)
    vec = vec / np.clip(norms, 1e-12, None)
    return vec


def embed_texts(texts: list[str], *, is_query: bool = False) -> np.ndarray:
    _ensure_model()
    if not vector_index_ready():
        raise RuntimeError(_READY_ERROR or "本地嵌入模型不可用")
    with _LOCK:
        return _embed_locked(texts, is_query=is_query)


def _connect() -> sqlite3.Connection:
    path = index_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def _hash_text(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def _blob(vec: np.ndarray) -> bytes:
    return np.asarray(vec, dtype=np.float32).tobytes()


def _from_blob(data: bytes, dim: int) -> np.ndarray:
    arr = np.frombuffer(data, dtype=np.float32)
    if dim and arr.size >= dim:
        return arr[:dim]
    return arr


def upsert_chunks(chunks: Iterable[dict[str, Any] | Any]) -> int:
    """按 chunk_id 写入或更新向量。文本未变则跳过。返回新编码条数。"""
    items: list[dict[str, Any]] = []
    for chunk in chunks:
        data = chunk.as_dict() if hasattr(chunk, "as_dict") else dict(chunk)
        text = " ".join(
            str(data.get(k) or "")
            for k in ("title", "text", "table_summary", "figure_caption")
        ).strip()
        if not text:
            continue
        items.append(data | {"_index_text": text, "_hash": _hash_text(text)})
    if not items:
        return 0
    if not vector_index_ready():
        logger.warning("跳过向量写入：%s", _READY_ERROR)
        return 0
    conn = _connect()
    try:
        existing = {
            row["chunk_id"]: row["text_hash"]
            for row in conn.execute("SELECT chunk_id, text_hash FROM knowledge_vectors")
        }
        pending = [it for it in items if existing.get(it["chunk_id"]) != it["_hash"]]
        if not pending:
            return 0
        vectors = embed_texts([it["_index_text"] for it in pending], is_query=False)
        dim = int(vectors.shape[1])
        for it, vec in zip(pending, vectors):
            conn.execute(
                """INSERT INTO knowledge_vectors(chunk_id, doc_id, scenario, text_hash, dim, embedding)
                   VALUES (?,?,?,?,?,?)
                   ON CONFLICT(chunk_id) DO UPDATE SET
                     doc_id=excluded.doc_id,
                     scenario=excluded.scenario,
                     text_hash=excluded.text_hash,
                     dim=excluded.dim,
                     embedding=excluded.embedding
                """,
                (it["chunk_id"], it.get("doc_id") or "", it.get("scenario") or "", it["_hash"], dim, _blob(vec)),
            )
        conn.commit()
        return len(pending)
    finally:
        conn.close()


def delete_doc_vectors(doc_id: str) -> int:
    if not doc_id:
        return 0
    conn = _connect()
    try:
        cur = conn.execute("DELETE FROM knowledge_vectors WHERE doc_id = ?", (doc_id,))
        conn.commit()
        return int(cur.rowcount or 0)
    finally:
        conn.close()


def drop_missing(live_chunk_ids: Iterable[str]) -> int:
    live = set(live_chunk_ids)
    conn = _connect()
    try:
        rows = list(conn.execute("SELECT chunk_id FROM knowledge_vectors"))
        stale = [r["chunk_id"] for r in rows if r["chunk_id"] not in live]
        if stale:
            conn.executemany("DELETE FROM knowledge_vectors WHERE chunk_id = ?", [(c,) for c in stale])
            conn.commit()
        return len(stale)
    finally:
        conn.close()


def score_query(query: str, chunk_ids: Iterable[str] | None = None) -> dict[str, float]:
    """返回 chunk_id -> 余弦相似度。可限定在给定 chunk 集合内。"""
    q = (query or "").strip()
    if not q or not vector_index_ready():
        return {}
    allowed = set(chunk_ids) if chunk_ids is not None else None
    conn = _connect()
    try:
        rows = list(conn.execute("SELECT chunk_id, dim, embedding FROM knowledge_vectors"))
    finally:
        conn.close()
    if not rows:
        return {}
    ids: list[str] = []
    mats: list[np.ndarray] = []
    dim = 0
    for row in rows:
        cid = row["chunk_id"]
        if allowed is not None and cid not in allowed:
            continue
        dim = dim or int(row["dim"] or 0)
        ids.append(cid)
        mats.append(_from_blob(row["embedding"], dim))
    if not ids:
        return {}
    mat = np.stack(mats, axis=0)
    qv = embed_texts([q], is_query=True)[0]
    if qv.shape[0] != mat.shape[1]:
        logger.warning("向量维度不一致：query=%s index=%s", qv.shape, mat.shape)
        return {}
    sims = mat @ qv
    return {cid: float(sim) for cid, sim in zip(ids, sims)}


def ensure_vector_index() -> dict[str, Any]:
    """为当前知识库全部切片建立或刷新向量索引（含内置 DEMO）。"""
    from app.core.knowledge.search import iter_all_chunks

    chunks = iter_all_chunks()
    written = upsert_chunks(chunks)
    dropped = drop_missing(c.chunk_id for c in chunks)
    return {
        "ready": vector_index_ready(),
        "error": vector_index_error(),
        "chunks": len(chunks),
        "upserted": written,
        "dropped": dropped,
        "dim": embedding_dim() if vector_index_ready() else 0,
        "path": str(index_path()),
        "model": str(model_dir()),
    }
