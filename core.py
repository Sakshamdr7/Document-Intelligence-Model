import json
import math
import re
import sqlite3
from datetime import datetime
from pathlib import Path

STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "could",
    "did", "do", "does", "for", "from", "how", "i", "in", "is", "it",
    "me", "my", "of", "on", "or", "please", "the", "this", "to", "was",
    "what", "when", "where", "which", "who", "why", "with", "would",
    "you", "your"
}

PII_PATTERNS = {
    "Aadhaar-like number": re.compile(r"\b(?:\d{4}[\s-]?){2}\d{4}\b"),
    "PAN-like number": re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b", re.IGNORECASE),
    "Email address": re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE),
    "Phone-like number": re.compile(r"\b(?:\+?91[\s-]?)?[6-9]\d{9}\b")
}


def init_db(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS documents (
            id INTEGER PRIMARY KEY, original_name TEXT NOT NULL, stored_path TEXT NOT NULL,
            file_type TEXT NOT NULL, uploaded_at TEXT NOT NULL, page_count INTEGER NOT NULL,
            pii_types TEXT NOT NULL DEFAULT '', content_hash TEXT NOT NULL DEFAULT ''
        );
        CREATE VIRTUAL TABLE IF NOT EXISTS page_fts USING fts5(
            doc_id UNINDEXED, filename UNINDEXED, page UNINDEXED, content
        );
        CREATE TABLE IF NOT EXISTS page_embeddings (
            doc_id INTEGER NOT NULL, page INTEGER NOT NULL, model TEXT NOT NULL,
            vector_json TEXT NOT NULL, PRIMARY KEY (doc_id, page)
        );
    """)
    cols = {row["name"] for row in conn.execute("PRAGMA table_info(documents)")}
    if "content_hash" not in cols:
        conn.execute("ALTER TABLE documents ADD COLUMN content_hash TEXT NOT NULL DEFAULT ''")
    conn.commit()
    return conn


def find_pii_types(text: str) -> list[str]:
    return [name for name, pattern in PII_PATTERNS.items() if pattern.search(text)]


def redact_sensitive_text(text: str) -> str:
    for label, pattern in PII_PATTERNS.items():
        text = pattern.sub(f"[REDACTED: {label}]", text)
    return text


def index_document(conn, original_name, stored_path, file_type, page_texts,
                   pii_types, content_hash="", embeddings=None, embedding_model=""):
    if not page_texts or not any(text.strip() for text in page_texts):
        raise ValueError("No readable text was found in this file.")
    with conn:
        cur = conn.execute(
            """INSERT INTO documents
            (original_name, stored_path, file_type, uploaded_at, page_count, pii_types, content_hash)
            VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (original_name, stored_path, file_type,
             datetime.now().isoformat(timespec="seconds"), len(page_texts),
             ", ".join(pii_types), content_hash)
        )
        doc_id = cur.lastrowid
        for page, text in enumerate(page_texts, 1):
            if not text.strip():
                continue
            conn.execute(
                "INSERT INTO page_fts(doc_id, filename, page, content) VALUES (?, ?, ?, ?)",
                (doc_id, original_name, page, text)
            )
            if embeddings and page <= len(embeddings) and embeddings[page - 1]:
                conn.execute(
                    "INSERT INTO page_embeddings(doc_id,page,model,vector_json) VALUES(?,?,?,?)",
                    (doc_id, page, embedding_model,
                     json.dumps(embeddings[page - 1], separators=(",", ":")))
                )
    return int(doc_id)


def store_page_embeddings(conn, model, items):
    """Save (document ID, page number, vector) tuples; safe to run again."""
    with conn:
        conn.executemany(
            """INSERT OR REPLACE INTO page_embeddings(doc_id,page,model,vector_json)
            VALUES(?,?,?,?)""",
            [(doc_id, page, model, json.dumps(vector, separators=(",", ":")))
             for doc_id, page, vector in items]
        )


def _cosine(left, right):
    if len(left) != len(right):
        return -1.0
    dot = sum(float(a) * float(b) for a, b in zip(left, right))
    norms = math.sqrt(sum(float(a) ** 2 for a in left) * sum(float(b) ** 2 for b in right))
    return dot / norms if norms else -1.0


def search_pages(conn, query, limit=5, query_embedding=None, embedding_model=None):
    words = [w.lower() for w in re.findall(r"[A-Za-z0-9]+", query)]
    terms = list(dict.fromkeys(w for w in words if w not in STOP_WORDS))[:12]
    lexical = []
    if terms:
        match = " OR ".join(f'"{term}"' for term in terms)
        lexical = conn.execute(
            """SELECT doc_id, filename, CAST(page AS INTEGER) page, content
            FROM page_fts WHERE page_fts MATCH ? ORDER BY rank LIMIT ?""",
            (match, max(limit * 5, 20))
        ).fetchall()
    ranked = {}
    for rank, row in enumerate(lexical, 1):
        key = (int(row["doc_id"]), int(row["page"]))
        ranked[key] = dict(doc_id=key[0], filename=row["filename"], page=key[1],
            content=row["content"], lexical_rank=rank, semantic_score=None,
            _score=1 / (60 + rank), method="Keyword")

    if query_embedding:
        sql = """SELECT e.doc_id,e.page,e.vector_json,f.filename,f.content
            FROM page_embeddings e JOIN page_fts f
            ON CAST(f.doc_id AS INTEGER)=e.doc_id AND CAST(f.page AS INTEGER)=e.page"""
        params = ()
        if embedding_model:
            sql += " WHERE e.model=?"
            params = (embedding_model,)
        rows = conn.execute(sql, params).fetchall()
        semantic = []
        for row in rows:
            try:
                score = _cosine(query_embedding, json.loads(row["vector_json"]))
            except (ValueError, TypeError, json.JSONDecodeError):
                continue
            if score > 0:
                semantic.append((score, row))
        semantic.sort(key=lambda pair: pair[0], reverse=True)
        for rank, (score, row) in enumerate(semantic[:max(limit * 5, 20)], 1):
            key = (int(row["doc_id"]), int(row["page"]))
            item = ranked.setdefault(key, dict(doc_id=key[0], filename=row["filename"],
                page=key[1], content=row["content"], lexical_rank=None,
                semantic_score=score, _score=0.0, method="Semantic"))
            item["semantic_score"] = score
            item["_score"] += 1 / (60 + rank)
            if item["lexical_rank"]:
                item["method"] = "Hybrid"
    results = sorted(ranked.values(), key=lambda item: item["_score"], reverse=True)[:limit]
    for item in results:
        item.pop("_score", None)
    return results


def list_documents(conn):
    return conn.execute(
        """SELECT id, original_name, file_type, uploaded_at, page_count, pii_types
        FROM documents ORDER BY id DESC"""
    ).fetchall()


def has_document_hash(conn, content_hash):
    return bool(content_hash) and conn.execute(
        "SELECT 1 FROM documents WHERE content_hash = ? LIMIT 1", (content_hash,)
    ).fetchone() is not None


def delete_document(conn, doc_id):
    row = conn.execute("SELECT stored_path FROM documents WHERE id = ?", (doc_id,)).fetchone()
    if row is None:
        return None
    stored_path = row["stored_path"]
    try:
        Path(stored_path).unlink(missing_ok=True)
    except OSError as exc:
        raise OSError(f"Could not remove the stored file: {exc}") from exc
    with conn:
        conn.execute("DELETE FROM page_embeddings WHERE doc_id = ?", (doc_id,))
        conn.execute("DELETE FROM page_fts WHERE doc_id = ?", (doc_id,))
        conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
    return stored_path
