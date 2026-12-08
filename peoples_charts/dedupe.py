"""
The dedupe system.

1. On import every entry is resolved to an alias (a known spelling), and every alias to an item.
   Safe matches happen automatically: same normalised name, same ISRC/ISBN code, compatible credits.
2. Doubtful pairs are scored and queued for a person to review.
3. Decisions are permanent: merges apply to future imports, "different" is never asked again,
   merges can be undone and any spelling can be split off.
"""

import json
from collections import defaultdict

from . import matching


def _distinct_from(db, alias_id):
    rows = db.execute(
        "SELECT alias_a, alias_b FROM distinct_pairs WHERE alias_a = ? OR alias_b = ?", (alias_id, alias_id))
    return {a if a != alias_id else b for a, b in rows}


def _new_item(db, chart_id):
    return db.execute("INSERT INTO items (chart_id) VALUES (?)", (chart_id,)).lastrowid


def resolve(db, chart_id, title, creator, code=""):
    """Return (alias_id, how) where how is 'known', 'matched' or 'new'."""
    key_title = matching.normalize_title(title)
    key_creator = matching.normalize_creator(creator)
    found = db.execute(
        "SELECT id FROM aliases WHERE chart_id = ? AND key_title = ? AND key_creator = ?",
        (chart_id, key_title, key_creator)).fetchone()
    if found:
        return found["id"], "known"

    item_id = None
    if code:
        row = db.execute(
            "SELECT a.item_id FROM entries e JOIN aliases a ON a.id = e.alias_id "
            "WHERE a.chart_id = ? AND e.code = ? LIMIT 1", (chart_id, code)).fetchone()
        item_id = row["item_id"] if row else None

    if item_id is None:
        same_title = db.execute(
            "SELECT item_id, key_creator FROM aliases WHERE chart_id = ? AND key_title = ?",
            (chart_id, key_title)).fetchall()
        items = {
            row["item_id"] for row in same_title
            if not key_creator or not row["key_creator"] or matching.credits_match(key_creator, row["key_creator"])
        }
        # Join only when there is no doubt which item is meant.
        if len(items) == 1:
            item_id = items.pop()

    how = "new" if item_id is None else "matched"
    if item_id is None:
        item_id = _new_item(db, chart_id)
    alias_id = db.execute(
        "INSERT INTO aliases (chart_id, item_id, key_title, key_creator, title, creator) VALUES (?, ?, ?, ?, ?, ?)",
        (chart_id, item_id, key_title, key_creator, title, creator)).lastrowid
    return alias_id, how


def catalog(db, chart_id):
    """
    Every item that appears on at least one list:
    {item_id: {id, title, creator, image, aliases, lists, count}}
    """
    spellings = defaultdict(lambda: defaultdict(int))
    lists = defaultdict(set)
    aliases = defaultdict(dict)
    meta = {}
    rows = db.execute(
        "SELECT i.id AS item_id, i.title AS chosen_title, i.creator AS chosen_creator, i.image, "
        "a.id AS alias_id, a.key_title, a.key_creator, e.list_id, e.title, e.creator "
        "FROM entries e JOIN aliases a ON a.id = e.alias_id JOIN items i ON i.id = a.item_id "
        "WHERE i.chart_id = ? ORDER BY e.id", (chart_id,))
    for row in rows:
        item_id = row["item_id"]
        meta[item_id] = row
        spellings[item_id][(row["title"], row["creator"])] += 1
        lists[item_id].add(row["list_id"])
        aliases[item_id][row["alias_id"]] = {
            "id": row["alias_id"], "title": row["title"], "creator": row["creator"],
            "key_title": row["key_title"], "key_creator": row["key_creator"],
            "base": matching.base_title(row["title"]),
        }

    result = {}
    for item_id, row in meta.items():
        counts = spellings[item_id]
        titles, creators = defaultdict(int), defaultdict(int)
        for (title, creator), count in counts.items():
            titles[title] += count
            if creator:
                creators[creator] += count
        result[item_id] = {
            "id": item_id,
            "title": row["chosen_title"] or max(titles, key=titles.get),
            "creator": row["chosen_creator"] if row["chosen_creator"] is not None
            else (max(creators, key=creators.get) if creators else ""),
            "image": row["image"] or "",
            "looked_up": row["image"] is not None,
            "aliases": list(aliases[item_id].values()),
            "lists": lists[item_id],
            "count": sum(counts.values()),
        }
    return result


def _pairs_worth_comparing(items):
    """Only compare items that share a word or the start of a title, to stay fast."""
    buckets = defaultdict(set)
    for item_id, item in items.items():
        for alias in item["aliases"]:
            title = alias["key_title"]
            for word in title.split() + alias["key_creator"].split():
                if len(word) > 2:
                    buckets[word].add(item_id)
            compact = title.replace(" ", "")
            buckets["^" + compact[:3]].add(item_id)
            buckets["$" + compact[-4:]].add(item_id)
            buckets["=" + alias["base"]].add(item_id)
    limit = max(60, len(items) // 10)  # a word on most items tells us nothing
    seen = set()
    for members in buckets.values():
        if len(members) > limit:
            continue
        ordered = sorted(members)
        for index, a in enumerate(ordered):
            for b in ordered[index + 1:]:
                if (a, b) not in seen:
                    seen.add((a, b))
                    yield a, b


def candidates(db, chart_id, items=None):
    """Possible duplicates, most confident first: [{a, b, confidence, reason}]."""
    items = catalog(db, chart_id) if items is None else items
    refused = {frozenset(row) for row in db.execute(
        "SELECT alias_a, alias_b FROM distinct_pairs WHERE chart_id = ?", (chart_id,))}
    found = []
    for a_id, b_id in _pairs_worth_comparing(items):
        a, b = items[a_id], items[b_id]
        if a["lists"] & b["lists"]:
            continue  # one list ranked both, so they are different things
        if any(frozenset((x["id"], y["id"])) in refused for x in a["aliases"] for y in b["aliases"]):
            continue
        scores = [score for x in a["aliases"] for y in b["aliases"] if (score := matching.compare(x, y))]
        if scores:
            confidence, reason = max(scores)
            keep, other = (a, b) if a["count"] >= b["count"] else (b, a)
            found.append({"a": keep, "b": other, "confidence": confidence, "reason": reason})
    return sorted(found, key=lambda c: (-c["confidence"], c["a"]["title"].lower()))


def merge_confident(db, chart_id, threshold):
    """Merge every pair at or above the threshold. Returns the number of items absorbed."""
    merged = 0
    while True:
        # Each item changes at most once per scan, so every merge is judged on current data.
        touched, before = set(), merged
        for pair in candidates(db, chart_id):
            ids = {pair["a"]["id"], pair["b"]["id"]}
            if pair["confidence"] >= threshold and not ids & touched:
                merged += merge(db, chart_id, pair["a"]["id"], [pair["b"]["id"]])
                touched |= ids
        if merged == before:
            return merged


def _owned(db, chart_id, item_id):
    return db.execute("SELECT * FROM items WHERE id = ? AND chart_id = ?", (item_id, chart_id)).fetchone()


def merge(db, chart_id, keep_id, other_ids):
    """Fold other items into keep_id. Returns the number of items absorbed."""
    keep = _owned(db, chart_id, keep_id)
    if not keep:
        return 0
    items = catalog(db, chart_id)
    previous_name = [keep["title"], keep["creator"]]
    moved, names = [], []
    for other_id in dict.fromkeys(other_ids):
        other = _owned(db, chart_id, other_id)
        if not other or other_id == keep_id:
            continue
        alias_ids = [r["id"] for r in db.execute("SELECT id FROM aliases WHERE item_id = ?", (other_id,))]
        keep_aliases = [r["id"] for r in db.execute("SELECT id FROM aliases WHERE item_id = ?", (keep_id,))]
        # A newer decision overrides an older "different".
        for x in alias_ids:
            for y in keep_aliases:
                db.execute(
                    "DELETE FROM distinct_pairs WHERE (alias_a = ? AND alias_b = ?) OR (alias_a = ? AND alias_b = ?)",
                    (x, y, y, x))
        db.execute("UPDATE aliases SET item_id = ? WHERE item_id = ?", (keep_id, other_id))
        db.execute("DELETE FROM items WHERE id = ?", (other_id,))
        moved.append({"title": other["title"], "creator": other["creator"], "image": other["image"], "aliases": alias_ids})
        names.append(items.get(other_id, {}).get("title") or "an unused item")
    if moved:
        kept = items.get(keep_id)
        if kept and keep["title"] is None:
            # The kept name must stay, even if the absorbed spelling is more common.
            db.execute("UPDATE items SET title = ?, creator = ? WHERE id = ?",
                       (kept["title"], kept["creator"], keep_id))
        summary = f"Merged {', '.join(names)} into {kept['title'] if kept else 'item'}"
        db.execute(
            "INSERT INTO merge_log (chart_id, summary, moved) VALUES (?, ?, ?)",
            (chart_id, summary, json.dumps({"keep": keep_id, "name": previous_name, "items": moved})))
    return len(moved)


def undo(db, chart_id, log_id):
    row = db.execute("SELECT * FROM merge_log WHERE id = ? AND chart_id = ?", (log_id, chart_id)).fetchone()
    if not row:
        return False
    saved = json.loads(row["moved"])
    if "name" in saved:
        db.execute("UPDATE items SET title = ?, creator = ? WHERE id = ? AND chart_id = ?",
                   (*saved["name"], saved["keep"], chart_id))
    for record in saved["items"]:
        item_id = db.execute(
            "INSERT INTO items (chart_id, title, creator, image) VALUES (?, ?, ?, ?)",
            (chart_id, record["title"], record["creator"], record["image"])).lastrowid
        for alias_id in record["aliases"]:
            db.execute("UPDATE aliases SET item_id = ? WHERE id = ? AND chart_id = ?", (item_id, alias_id, chart_id))
    db.execute("DELETE FROM merge_log WHERE id = ?", (log_id,))
    prune(db, chart_id)
    return True


def keep_apart(db, chart_id, item_a, item_b):
    """Remember that two items are different things."""
    if item_a == item_b or not (_owned(db, chart_id, item_a) and _owned(db, chart_id, item_b)):
        return
    for a in db.execute("SELECT id FROM aliases WHERE item_id = ?", (item_a,)).fetchall():
        for b in db.execute("SELECT id FROM aliases WHERE item_id = ?", (item_b,)).fetchall():
            remember_distinct(db, chart_id, a["id"], b["id"])


def remember_distinct(db, chart_id, a, b):
    db.execute("INSERT OR IGNORE INTO distinct_pairs VALUES (?, ?, ?)", (chart_id, min(a, b), max(a, b)))


def split(db, chart_id, alias_id):
    """Move one spelling out into its own item. Returns the new item id."""
    alias = db.execute("SELECT * FROM aliases WHERE id = ? AND chart_id = ?", (alias_id, chart_id)).fetchone()
    if not alias:
        return None
    others = [r["id"] for r in db.execute(
        "SELECT id FROM aliases WHERE item_id = ? AND id != ?", (alias["item_id"], alias_id))]
    if not others:
        return None
    item_id = _new_item(db, chart_id)
    db.execute("UPDATE aliases SET item_id = ? WHERE id = ?", (item_id, alias_id))
    for other in others:
        remember_distinct(db, chart_id, alias_id, other)
    # If the old item was showing the name that just left, let it pick again.
    db.execute("UPDATE items SET title = NULL, creator = NULL WHERE id = ? AND title = ?",
               (alias["item_id"], alias["title"]))
    return item_id


def prune(db, chart_id):
    """Drop items that no longer have any spelling."""
    db.execute(
        "DELETE FROM items WHERE chart_id = ? AND id NOT IN (SELECT item_id FROM aliases WHERE chart_id = ?)",
        (chart_id, chart_id))
