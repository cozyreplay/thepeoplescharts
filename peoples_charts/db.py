"""SQLite schema and connection helper."""

import sqlite3

# An *item* is one real-world thing. An *alias* is one way of writing it.
# Entries on lists point at aliases, so merging and splitting never rewrites a list.
SCHEMA = """
CREATE TABLE IF NOT EXISTS charts (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    scoring TEXT NOT NULL DEFAULT 'balanced',
    size INTEGER NOT NULL DEFAULT 100,
    pictures TEXT NOT NULL DEFAULT 'none',
    created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS editions (
    id INTEGER PRIMARY KEY,
    chart_id INTEGER NOT NULL REFERENCES charts ON DELETE CASCADE,
    label TEXT NOT NULL,
    position INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS lists (
    id INTEGER PRIMARY KEY,
    edition_id INTEGER NOT NULL REFERENCES editions ON DELETE CASCADE,
    name TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY,
    chart_id INTEGER NOT NULL REFERENCES charts ON DELETE CASCADE,
    title TEXT,          -- chosen by the user; NULL means use the most common spelling
    creator TEXT,
    image TEXT           -- NULL: never looked up; '': looked up, nothing found
);
CREATE TABLE IF NOT EXISTS aliases (
    id INTEGER PRIMARY KEY,
    chart_id INTEGER NOT NULL REFERENCES charts ON DELETE CASCADE,
    item_id INTEGER NOT NULL REFERENCES items ON DELETE CASCADE,
    key_title TEXT NOT NULL,
    key_creator TEXT NOT NULL,
    title TEXT NOT NULL,
    creator TEXT NOT NULL,
    UNIQUE (chart_id, key_title, key_creator)
);
CREATE TABLE IF NOT EXISTS entries (
    id INTEGER PRIMARY KEY,
    list_id INTEGER NOT NULL REFERENCES lists ON DELETE CASCADE,
    alias_id INTEGER NOT NULL REFERENCES aliases ON DELETE CASCADE,
    position INTEGER NOT NULL,
    title TEXT NOT NULL,
    creator TEXT NOT NULL,
    code TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS distinct_pairs (
    chart_id INTEGER NOT NULL REFERENCES charts ON DELETE CASCADE,
    alias_a INTEGER NOT NULL REFERENCES aliases ON DELETE CASCADE,
    alias_b INTEGER NOT NULL REFERENCES aliases ON DELETE CASCADE,
    PRIMARY KEY (alias_a, alias_b)
);
CREATE TABLE IF NOT EXISTS merge_log (
    id INTEGER PRIMARY KEY,
    chart_id INTEGER NOT NULL REFERENCES charts ON DELETE CASCADE,
    summary TEXT NOT NULL,
    moved TEXT NOT NULL,  -- JSON: what each absorbed item was, for undo
    created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS entries_list ON entries (list_id);
CREATE INDEX IF NOT EXISTS entries_alias ON entries (alias_id);
CREATE INDEX IF NOT EXISTS aliases_item ON aliases (item_id);
"""


def connect(path):
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def init(path):
    db = connect(path)
    with db:
        db.executescript(SCHEMA)
    db.close()
