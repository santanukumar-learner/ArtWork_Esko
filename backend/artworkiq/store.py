from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class ProjectNotFound(LookupError):
    pass


class Store:
    def __init__(self, path: Path):
        self.root = path
        self.blobs = path / "files"
        self.blobs.mkdir(parents=True, exist_ok=True)
        with self.db() as database:
            database.execute("PRAGMA journal_mode=WAL")
            database.execute("CREATE TABLE IF NOT EXISTS projects (id TEXT PRIMARY KEY, body TEXT NOT NULL)")
            database.execute("""CREATE TABLE IF NOT EXISTS project_messages (
                sequence INTEGER PRIMARY KEY AUTOINCREMENT, project_id TEXT NOT NULL, id TEXT NOT NULL,
                team TEXT NOT NULL, username TEXT NOT NULL, text TEXT NOT NULL, created_at TEXT NOT NULL,
                UNIQUE(project_id, id)
            )""")
            database.execute("CREATE INDEX IF NOT EXISTS project_message_order ON project_messages (project_id, sequence)")
            database.commit()

    @contextmanager
    def db(self):
        database = sqlite3.connect(self.root / "review.sqlite3", timeout=20)
        try:
            yield database
        finally:
            database.close()

    def path(self, digest: str) -> Path:
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("Invalid file identifier")
        return self.blobs / digest

    def save_file(self, data: bytes) -> str:
        digest = sha256(data).hexdigest()
        path = self.path(digest)
        if not path.exists():
            with tempfile.NamedTemporaryFile(dir=self.blobs, delete=False) as staging:
                staging.write(data)
            try:
                os.replace(staging.name, path)
            except PermissionError:
                if not path.exists():
                    raise
            finally:
                Path(staging.name).unlink(missing_ok=True)
        return digest

    def create(self, project: dict):
        with self.db() as database, database:
            database.execute("INSERT INTO projects VALUES (?, ?)", (project["id"], json.dumps(project)))

    def get(self, project_id: str) -> dict:
        with self.db() as database:
            result = database.execute("SELECT body FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not result:
            raise ProjectNotFound(project_id)
        return json.loads(result[0])

    def all(self) -> list[dict]:
        with self.db() as database:
            return [json.loads(row[0]) for row in database.execute("SELECT body FROM projects ORDER BY rowid DESC")]

    def chat_threads(self) -> list[dict]:
        with self.db() as database:
            database.row_factory = sqlite3.Row
            rows = database.execute("""SELECT project.id, json_extract(project.body, '$.name') AS name,
                json_extract(project.body, '$.original.filename') AS filename,
                json_extract(project.body, '$.created_at') AS created_at,
                CASE WHEN json_extract(project.body, '$.submitted_by') = 'product'
                     THEN 'product' ELSE 'design' END AS audience,
                message.sequence, message.team AS sender, substr(message.text, 1, 180) AS preview, message.created_at AS sent_at
                FROM projects AS project
                LEFT JOIN project_messages AS message ON message.sequence = (
                    SELECT max(sequence) FROM project_messages WHERE project_id = project.id
                )
                ORDER BY coalesce(message.created_at, json_extract(project.body, '$.created_at')) DESC,
                         message.sequence DESC, project.rowid DESC""")
            return [{
                "id": row["id"], "name": row["name"], "filename": row["filename"], "audience": row["audience"],
                "created_at": row["created_at"],
                "latest_message": {"team": row["sender"], "text": row["preview"], "created_at": row["sent_at"],
                                   "sequence": row["sequence"]}
                if row["sent_at"] is not None else None,
            } for row in rows]

    def messages(self, project_id: str, after: int) -> list[dict]:
        with self.db() as database:
            database.row_factory = sqlite3.Row
            return [dict(row) for row in database.execute(
                "SELECT sequence, id, team, username, text, created_at FROM project_messages "
                "WHERE project_id = ? AND sequence > ? ORDER BY sequence", (project_id, after),
            )]

    def add_message(self, project_id: str, message_id: str, team: str, username: str, text: str) -> dict:
        with self.db() as database, database:
            database.row_factory = sqlite3.Row
            database.execute("""INSERT INTO project_messages (project_id, id, team, username, text, created_at)
                VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(project_id, id) DO NOTHING""",
                             (project_id, message_id, team, username, text, now()))
            return dict(database.execute(
                "SELECT sequence, id, team, username, text, created_at FROM project_messages WHERE project_id = ? AND id = ?",
                (project_id, message_id),
            ).fetchone())

    @contextmanager
    def change(self, project_id: str):
        with self.db() as database, database:
            database.execute("BEGIN IMMEDIATE")
            row = database.execute("SELECT body FROM projects WHERE id = ?", (project_id,)).fetchone()
            if not row:
                raise ProjectNotFound(project_id)
            project = json.loads(row[0])
            yield project
            database.execute("UPDATE projects SET body = ? WHERE id = ?", (json.dumps(project), project_id))


def review_cases(store: Store, query: str, limit: int = 5) -> list[dict]:
    """Rank confirmed cases with local TF-IDF cosine similarity."""
    from collections import Counter
    from math import log, sqrt

    def tokens(value):
        return Counter(re.findall(r"[a-z0-9]+", value.casefold()))

    cases = []
    for project in store.all():
        for event in project.get("history", []):
            case = event.get("case")
            if case and case.get("decision") in {"accept", "edit", "reject"}:
                cases.append(dict(case, project=project["name"], project_id=project["id"], at=event["at"]))
    if not query.strip():
        return sorted(reversed(cases), key=lambda case: case["at"], reverse=True)[:limit]
    query_terms = tokens(query)
    documents = [tokens(" ".join(str(case.get(key) or "") for key in ("element", "field", "detail", "target"))) for case in cases]
    df = Counter(token for document in documents for token in document)
    weighted = {key: value * (1 + log((1 + len(cases)) / (1 + df[key]))) for key, value in query_terms.items()}
    query_norm = sqrt(sum(value ** 2 for value in weighted.values()))
    scored = []
    for case, document in zip(cases, documents):
        vector = {key: value * (1 + log((1 + len(cases)) / (1 + df[key]))) for key, value in document.items()}
        norm = sqrt(sum(value ** 2 for value in vector.values()))
        if norm and query_norm:
            similarity = sum(value * vector.get(key, 0) for key, value in weighted.items()) / (norm * query_norm)
            if similarity > 0:
                scored.append(dict(case, similarity=round(similarity, 3)))
    return sorted(scored, key=lambda case: case["similarity"], reverse=True)[:limit]

