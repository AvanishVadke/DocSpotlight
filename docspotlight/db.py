"""SQLite schema and connections."""
from __future__ import annotations
import os
import sqlite3

SCHEMA_VERSION = 1

# content_state: 0 waiting, 1 searchable, 2 no readable text (scanned/empty),
#                3 name-only file type, 4 being read right now, 5 could not be read
WAITING, DONE, NO_TEXT, NAME_ONLY, BUSY, FAILED = 0, 1, 2, 3, 4, 5

SCHEMA = """
CREATE TABLE IF NOT EXISTS files(
  id INTEGER PRIMARY KEY,
  path TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  folder TEXT NOT NULL,
  ext TEXT NOT NULL,
  size INTEGER NOT NULL,
  mtime REAL NOT NULL,
  priority INTEGER NOT NULL DEFAULT 2,
  content_state INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS files_pending ON files(content_state, priority, mtime);
CREATE INDEX IF NOT EXISTS files_ext ON files(ext);

CREATE VIRTUAL TABLE IF NOT EXISTS names_fts USING fts5(
  name, folder, content='files', content_rowid='id', tokenize='trigram');
CREATE TRIGGER IF NOT EXISTS files_ai AFTER INSERT ON files BEGIN
  INSERT INTO names_fts(rowid, name, folder) VALUES (new.id, new.name, new.folder);
END;
CREATE TRIGGER IF NOT EXISTS files_ad AFTER DELETE ON files BEGIN
  INSERT INTO names_fts(names_fts, rowid, name, folder) VALUES ('delete', old.id, old.name, old.folder);
END;

CREATE TABLE IF NOT EXISTS pages(
  id INTEGER PRIMARY KEY,
  file_id INTEGER NOT NULL,
  page INTEGER,
  text TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS pages_file ON pages(file_id);

CREATE VIRTUAL TABLE IF NOT EXISTS pages_fts USING fts5(
  text, content='pages', content_rowid='id',
  tokenize='porter unicode61 remove_diacritics 2', prefix='2 3');
CREATE TRIGGER IF NOT EXISTS pages_ai AFTER INSERT ON pages BEGIN
  INSERT INTO pages_fts(rowid, text) VALUES (new.id, new.text);
END;
CREATE TRIGGER IF NOT EXISTS pages_ad AFTER DELETE ON pages BEGIN
  INSERT INTO pages_fts(pages_fts, rowid, text) VALUES ('delete', old.id, old.text);
END;
CREATE VIRTUAL TABLE IF NOT EXISTS pages_vocab USING fts5vocab(pages_fts, 'row');
"""


def db_path(data_dir: str) -> str:
    return os.path.join(data_dir, "index.db")


def connect(data_dir: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path(data_dir), timeout=60, isolation_level=None)  # we manage transactions
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA busy_timeout=60000")
    conn.execute("PRAGMA temp_store=MEMORY")
    conn.execute("PRAGMA cache_size=-65536")
    return conn


def init(data_dir: str) -> None:
    conn = connect(data_dir)
    try:
        conn.executescript(SCHEMA)
        conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
        # Anything left "being read" by a previous run that was closed mid-way goes back in the queue.
        conn.execute("UPDATE files SET content_state=0 WHERE content_state=4")
    finally:
        conn.close()


def wipe(data_dir: str) -> None:
    for suffix in ("", "-wal", "-shm"):
        try:
            os.remove(db_path(data_dir) + suffix)
        except OSError:
            pass
    init(data_dir)
