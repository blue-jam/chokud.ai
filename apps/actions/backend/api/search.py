"""SQLite keyword index and local sentence embeddings."""

import hashlib
import os
import sqlite3
import threading
from pathlib import Path

import numpy as np

from backend.catalog import PUBLIC_FIELDS, read_catalog

MODEL_ID = os.getenv("EMBEDDING_MODEL", "intfloat/multilingual-e5-small")
MODEL_REVISION = os.getenv("EMBEDDING_REVISION", "614241f622f53c4eeff9890bdc4f31cfecc418b3")
INDEX_VERSION = "2"
MODEL_KEY = f"{MODEL_ID}@{MODEL_REVISION}"


class SearchIndex:
    def __init__(self, path: Path):
        self.path = path
        self.lock = threading.RLock()
        self._model = None
        self.source_sha = None
        if self.path.exists():
            try:
                with self.connect() as db:
                    meta = dict(db.execute("SELECT key, value FROM meta"))
                    if meta.get("index_version") == INDEX_VERSION and meta.get("model_id") == MODEL_KEY:
                        self.source_sha = meta.get("source_sha256")
            except sqlite3.DatabaseError:
                pass

    def model(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer
            self._model = SentenceTransformer(MODEL_ID, revision=MODEL_REVISION)
        return self._model

    def embed(self, text: str, kind: str) -> bytes:
        vector = self.model().encode([f"{kind}: {text}"], normalize_embeddings=True)[0]
        return np.asarray(vector, dtype=np.float32).tobytes()

    def connect(self):
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        return connection

    def build(self, data: bytes) -> bool:
        digest = hashlib.sha256(data).hexdigest()
        with self.lock:
            if digest == self.source_sha:
                return False
            rows = read_catalog(data)
            old_vectors = {}
            if self.path.exists():
                with self.connect() as old:
                    try:
                        old_vectors = {(r["task_id"], r["summary"], r["model_id"]): r["vector"]
                                       for r in old.execute("SELECT task_id, summary, model_id, vector FROM actions")}
                    except sqlite3.OperationalError:
                        pass
            temp = self.path.with_suffix(".new")
            temp.unlink(missing_ok=True)
            try:
                with sqlite3.connect(temp) as db:
                    db.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
                    db.executemany("INSERT INTO meta VALUES (?, ?)",
                                   [("source_sha256", digest), ("model_id", MODEL_KEY), ("index_version", INDEX_VERSION)])
                    db.execute("""CREATE TABLE actions (
                        task_id TEXT PRIMARY KEY, title TEXT NOT NULL, summary TEXT NOT NULL,
                        short_summary TEXT NOT NULL, url TEXT NOT NULL, contest TEXT NOT NULL,
                        contest_date TEXT NOT NULL, rarity TEXT NOT NULL, image_url TEXT NOT NULL,
                        model_id TEXT NOT NULL, vector BLOB NOT NULL
                    )""")
                    db.execute("CREATE VIRTUAL TABLE action_fts USING fts5(task_id UNINDEXED, title, summary, tokenize='trigram')")
                    for row in rows:
                        key = (row["task_id"], row["summary"], MODEL_KEY)
                        vector = old_vectors.get(key) or self.embed(row["summary"], "passage")
                        db.execute("INSERT INTO actions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                   (row["task_id"], row["title"], row["summary"], row["short_summary"],
                                    row["url"], row["contest"], row["contest_date"], row["rarity"],
                                    row["image_url"], MODEL_KEY, vector))
                        db.execute("INSERT INTO action_fts VALUES (?, ?, ?)",
                                   (row["task_id"], row["title"], row["summary"]))
                temp.replace(self.path)
            finally:
                temp.unlink(missing_ok=True)
            self.source_sha = digest
            return True

    def search(self, query: str, mode: str, page: int, limit: int = 20, rarity: str = "all"):
        with self.lock:
            if self.source_sha is None:
                return {"items": [], "total": 0, "page": page}
            with self.connect() as db:
                if rarity == "all":
                    rows = list(db.execute("SELECT * FROM actions ORDER BY task_id"))
                else:
                    rows = list(db.execute("SELECT * FROM actions WHERE rarity = ? ORDER BY task_id", (rarity,)))
                if not query:
                    ranked = sorted(rows, key=lambda x: (x["contest_date"], x["task_id"]), reverse=True)
                else:
                    keyword = []
                    semantic = []
                    if mode in ("keyword", "hybrid"):
                        if len(query) >= 3:
                            # LIKE is optimized by the trigram index for three or more characters.
                            pattern = "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
                            ids = {r[0] for r in db.execute("SELECT task_id FROM action_fts WHERE title LIKE ? ESCAPE '\\' OR summary LIKE ? ESCAPE '\\'", (pattern, pattern))}
                        else:
                            ids = {r["task_id"] for r in rows if query.casefold() in (r["title"] + " " + r["summary"]).casefold()}
                        keyword = sorted((r for r in rows if r["task_id"] in ids
                                          or query.casefold() in r["task_id"].casefold()),
                                         key=lambda r: r["contest_date"], reverse=True)
                        keyword.sort(key=lambda r: query.casefold() not in r["title"].casefold())
                    if mode in ("semantic", "hybrid") and rows:
                        q = np.frombuffer(self.embed(query, "query"), dtype=np.float32)
                        semantic = sorted(rows, key=lambda r: float(np.dot(q, np.frombuffer(r["vector"], dtype=np.float32))), reverse=True)
                    if mode == "keyword":
                        ranked = keyword
                    elif mode == "semantic":
                        ranked = semantic
                    else:
                        scores = {}
                        for found in (keyword, semantic):
                            for rank, row in enumerate(found):
                                scores[row["task_id"]] = scores.get(row["task_id"], 0) + 1 / (60 + rank + 1)
                        ranked = sorted(rows, key=lambda r: scores.get(r["task_id"], 0), reverse=True)
                total = len(ranked)
                items = [{k: r[k] for k in (*PUBLIC_FIELDS, "summary")}
                         for r in ranked[(page - 1) * limit:page * limit]]
                return {"items": items, "total": total, "page": page}


    def cards(self, task_id: str | None = None) -> list[dict]:
        fields = ", ".join(PUBLIC_FIELDS)
        with self.lock:
            if self.source_sha is None:
                return []
            with self.connect() as db:
                if task_id is None:
                    rows = db.execute(f"SELECT {fields} FROM actions ORDER BY contest_date, task_id")
                else:
                    rows = db.execute(f"SELECT {fields} FROM actions WHERE task_id = ?", (task_id,))
                return [dict(row) for row in rows]
