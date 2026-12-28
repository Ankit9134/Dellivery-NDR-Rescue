"""
PostgreSQL persistence for conversations.
Set DATABASE_URL in .env — Render provides this automatically.
Falls back to in-memory (dict) if DATABASE_URL not set.
"""
import json
import os

_db_url = None

def _get_url():
    global _db_url
    if _db_url is None:
        _db_url = os.getenv("DATABASE_URL", "")
    return _db_url

# ── PostgreSQL ────────────────────────────────────────────────────────────────

def _get_conn():
    import psycopg2
    url = _get_url()
    if not url:
        return None
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)
    return psycopg2.connect(url)


def init_db():
    if not _get_url():
        return
    conn = _get_conn()
    with conn:
        conn.cursor().execute("""
            CREATE TABLE IF NOT EXISTS conversations (
                conv_id TEXT PRIMARY KEY,
                data    JSONB NOT NULL
            )
        """)
    conn.close()


def load_all() -> dict:
    if not _get_url():
        return {}
    conn = _get_conn()
    cur = conn.cursor()
    cur.execute("SELECT conv_id, data FROM conversations")
    rows = cur.fetchall()
    conn.close()
    return {row[0]: row[1] for row in rows}


def save(conv_id: str, data: dict):
    if not _get_url():
        return
    conn = _get_conn()
    with conn:
        conn.cursor().execute("""
            INSERT INTO conversations (conv_id, data) VALUES (%s, %s)
            ON CONFLICT (conv_id) DO UPDATE SET data = EXCLUDED.data
        """, (conv_id, json.dumps(data)))
    conn.close()


def delete(conv_id: str):
    if not _get_url():
        return
    conn = _get_conn()
    with conn:
        conn.cursor().execute("DELETE FROM conversations WHERE conv_id = %s", (conv_id,))
    conn.close()
