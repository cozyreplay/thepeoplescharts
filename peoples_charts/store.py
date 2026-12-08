"""Creating and changing charts, editions and lists; backups."""

import re
import sqlite3

from . import dedupe
from .ranking import SCORING, editions_of
from .textparse import clean, entry

PICTURE_SOURCES = ("none", "music", "albums", "books", "wikipedia")


def create_chart(db, name, first_edition="Edition 1"):
    chart_id = db.execute("INSERT INTO charts (name) VALUES (?)", (clean(name)[:120] or "My chart",)).lastrowid
    add_edition(db, chart_id, first_edition)
    return chart_id


def add_edition(db, chart_id, label=""):
    count, top = db.execute(
        "SELECT COUNT(*), COALESCE(MAX(position), 0) FROM editions WHERE chart_id = ?", (chart_id,)).fetchone()
    label = clean(label)[:80] or f"Edition {count + 1}"
    return db.execute(
        "INSERT INTO editions (chart_id, label, position) VALUES (?, ?, ?)", (chart_id, label, top + 1)).lastrowid


def write_list(db, chart_id, edition_id, name, entries, list_id=None):
    """Create a list, or replace the contents of list_id. Returns match statistics."""
    if list_id is None:
        list_id = db.execute("INSERT INTO lists (edition_id, name) VALUES (?, ?)", (edition_id, name)).lastrowid
    else:
        db.execute("UPDATE lists SET name = ? WHERE id = ?", (name, list_id))
        db.execute("DELETE FROM entries WHERE list_id = ?", (list_id,))
    stats = {"entries": 0, "known": 0, "matched": 0, "new": 0}
    for position, item in enumerate(entries, 1):
        alias_id, how = dedupe.resolve(db, chart_id, item["title"], item["creator"], item.get("code", ""))
        db.execute(
            "INSERT INTO entries (list_id, alias_id, position, title, creator, code) VALUES (?, ?, ?, ?, ?, ?)",
            (list_id, alias_id, position, item["title"], item["creator"], item.get("code", "")))
        stats["entries"] += 1
        stats[how] += 1
    return stats


def import_parsed(db, chart_id, parsed, edition_id):
    """
    Add parsed lists. Lists naming an edition go to that edition (created if needed),
    the others to edition_id. A list with the same name in the same edition is replaced,
    so importing a file twice does not count it twice.
    """
    existing = {e["label"]: e["id"] for e in editions_of(db, chart_id)}
    named = sorted({p["edition"] for p in parsed if p["edition"]},
                   key=lambda s: [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)])
    empty = db.execute(
        "SELECT COUNT(*) FROM lists l JOIN editions e ON e.id = l.edition_id WHERE e.chart_id = ?",
        (chart_id,)).fetchone()[0] == 0
    for index, label in enumerate(named):
        if label in existing:
            continue
        if index == 0 and empty and len(existing) == 1:
            only_label, only_id = next(iter(existing.items()))
            db.execute("UPDATE editions SET label = ? WHERE id = ?", (label, only_id))
            del existing[only_label]
            existing[label] = only_id
        else:
            existing[label] = add_edition(db, chart_id, label)

    total = {"lists": 0, "replaced": 0, "entries": 0, "known": 0, "matched": 0, "new": 0, "edition_id": edition_id}
    for group in parsed:
        target = existing[group["edition"]] if group["edition"] else edition_id
        old = db.execute("SELECT id FROM lists WHERE edition_id = ? AND name = ?", (target, group["name"])).fetchone()
        stats = write_list(db, chart_id, target, group["name"], group["entries"], old["id"] if old else None)
        total["lists"] += 1
        total["replaced"] += bool(old)
        for key, value in stats.items():
            total[key] += value
        if group["edition"]:
            total["edition_id"] = existing[named[-1]]
    return total


def update_settings(db, chart_id, name, scoring, size, pictures):
    chart = db.execute("SELECT * FROM charts WHERE id = ?", (chart_id,)).fetchone()
    scoring = scoring if scoring in SCORING else chart["scoring"]
    pictures = pictures if pictures in PICTURE_SOURCES else chart["pictures"]
    try:
        size = min(max(int(size), 1), 10000)
    except (TypeError, ValueError):
        size = chart["size"]
    db.execute("UPDATE charts SET name = ?, scoring = ?, size = ?, pictures = ? WHERE id = ?",
               (clean(name)[:120] or chart["name"], scoring, size, pictures, chart_id))
    if pictures != chart["pictures"]:
        db.execute("UPDATE items SET image = NULL WHERE chart_id = ?", (chart_id,))


def backup(db, chart):
    """A complete, readable copy of one chart, including dedupe decisions."""
    editions = []
    for edition in editions_of(db, chart["id"]):
        lists = []
        for row in db.execute("SELECT * FROM lists WHERE edition_id = ? ORDER BY id", (edition["id"],)):
            items = [dict(e) for e in db.execute(
                "SELECT title, creator, code FROM entries WHERE list_id = ? ORDER BY position", (row["id"],))]
            lists.append({"name": row["name"], "items": items})
        editions.append({"label": edition["label"], "lists": lists})

    keys = {a["id"]: [a["key_title"], a["key_creator"]] for a in db.execute(
        "SELECT * FROM aliases WHERE chart_id = ?", (chart["id"],))}
    groups = {}
    for alias in db.execute("SELECT id, item_id FROM aliases WHERE chart_id = ?", (chart["id"],)):
        groups.setdefault(alias["item_id"], []).append(keys[alias["id"]])
    chosen = {i["id"]: i for i in db.execute("SELECT * FROM items WHERE chart_id = ?", (chart["id"],))}
    return {
        "format": "peoples-charts/2",
        "name": chart["name"], "scoring": chart["scoring"], "size": chart["size"], "pictures": chart["pictures"],
        "editions": editions,
        "items": [
            {"aliases": aliases, "title": chosen[item_id]["title"], "creator": chosen[item_id]["creator"]}
            for item_id, aliases in groups.items()
        ],
        "distinct": [[keys[r["alias_a"]], keys[r["alias_b"]]] for r in db.execute(
            "SELECT * FROM distinct_pairs WHERE chart_id = ?", (chart["id"],))],
    }


def restore(db, data):
    """
    Create a chart from a backup: this app's, or one from the earlier browser version.
    Raises ValueError if it is not one.
    """
    if not isinstance(data, dict) or not isinstance(data.get("editions"), list):
        raise ValueError("This file is not a People's Charts backup.")
    try:
        chart_id = db.execute("INSERT INTO charts (name) VALUES (?)",
                              (clean(data.get("name"))[:120] or "Restored chart",)).lastrowid
        update_settings(db, chart_id, data.get("name"), data.get("scoring"), data.get("size", 100), data.get("pictures"))
        for number, edition in enumerate(data["editions"], 1):
            edition_id = add_edition(db, chart_id, edition.get("label") or f"Edition {number}")
            for row in edition.get("lists", []):
                entries = [entry(i.get("title"), i.get("creator") or i.get("by"), i.get("code"))
                           for i in row.get("items", [])]
                write_list(db, chart_id, edition_id, clean(row.get("name")) or "List",
                           [e for e in entries if e["title"]])
        _restore_decisions(db, chart_id, data)
        if not data["editions"]:
            add_edition(db, chart_id)  # every chart needs one
    except (AttributeError, TypeError, KeyError, sqlite3.Error) as error:
        raise ValueError("This backup file is damaged.") from error
    return chart_id


def _restore_decisions(db, chart_id, data):
    def alias(key):
        key_title, key_creator = key.split("|", 1) if isinstance(key, str) else key
        return db.execute(
            "SELECT * FROM aliases WHERE chart_id = ? AND key_title = ? AND key_creator = ?",
            (chart_id, str(key_title), str(key_creator))).fetchone()

    if data.get("format") == "peoples-charts/2":
        # Rebuild the exact grouping: one fresh item for each saved item.
        for record in data.get("items", []):
            found = [a for key in record.get("aliases", []) if (a := alias(key))]
            if not found:
                continue
            item_id = db.execute(
                "INSERT INTO items (chart_id, title, creator) VALUES (?, ?, ?)",
                (chart_id, record.get("title"), record.get("creator"))).lastrowid
            for row in found:
                db.execute("UPDATE aliases SET item_id = ? WHERE id = ?", (item_id, row["id"]))
    else:
        for a_key, b_key in data.get("merges", []):
            a, b = alias(a_key), alias(b_key)
            if a and b:
                # Look the items up again: an earlier merge may have moved them.
                dedupe.merge(db, chart_id, alias(a_key)["item_id"], [alias(b_key)["item_id"]])
        db.execute("DELETE FROM merge_log WHERE chart_id = ?", (chart_id,))

    for a_key, b_key in data.get("distinct", data.get("apart", [])):
        a, b = alias(a_key), alias(b_key)
        if a and b and a["id"] != b["id"]:
            dedupe.remember_distinct(db, chart_id, a["id"], b["id"])
    dedupe.prune(db, chart_id)
