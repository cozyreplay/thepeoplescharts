"""Scoring and history."""

from collections import defaultdict

from . import dedupe

SCORING = {
    "balanced": {
        "label": "Balanced",
        "help": "A #1 is worth 1 point, #2 half, #3 a third, and so on. Rewards being near the top.",
        "points": lambda rank, depth: 1 / rank,
    },
    "points": {
        "label": "Points",
        "help": "Last place gets 1 point and each place higher gets 1 more. Rewards appearing on many lists.",
        "points": lambda rank, depth: depth - rank + 1,
    },
}


def editions_of(db, chart_id):
    return db.execute("SELECT * FROM editions WHERE chart_id = ? ORDER BY position, id", (chart_id,)).fetchall()


def _lists_by_edition(db, chart_id):
    """{edition_id: [(list_name, [item_id, ...])]}"""
    result = defaultdict(dict)
    rows = db.execute(
        "SELECT l.edition_id, l.id AS list_id, l.name, a.item_id FROM entries e "
        "JOIN lists l ON l.id = e.list_id JOIN editions d ON d.id = l.edition_id "
        "JOIN aliases a ON a.id = e.alias_id WHERE d.chart_id = ? ORDER BY l.id, e.position", (chart_id,))
    for row in rows:
        result[row["edition_id"]].setdefault(row["list_id"], (row["name"], []))[1].append(row["item_id"])
    return {edition: list(lists.values()) for edition, lists in result.items()}


def rank_lists(lists, items, scoring):
    rule = SCORING.get(scoring, SCORING["balanced"])["points"]
    depth = max((len(ids) for _, ids in lists), default=0)
    scores = {}
    for name, ids in lists:
        seen = set()
        for rank, item_id in enumerate(ids, 1):
            if item_id in seen:
                continue  # a list counts once per item, at its best position
            seen.add(item_id)
            row = scores.setdefault(item_id, {"score": 0.0, "ranks": []})
            row["score"] += rule(rank, depth)
            row["ranks"].append((name, rank))

    def order(pair):
        item_id, row = pair
        return (-round(row["score"], 9), -len(row["ranks"]), min(r for _, r in row["ranks"]),
                items[item_id]["title"].lower())

    return [
        {**items[item_id], "rank": position, "score": row["score"], "ranks": row["ranks"]}
        for position, (item_id, row) in enumerate(sorted(scores.items(), key=order), 1)
    ]


def timeline(db, chart, items=None):
    """
    Every edition's chart with movement, peak and run, oldest first:
    [{edition, rows, dropped}]
    """
    items = dedupe.catalog(db, chart["id"]) if items is None else items
    lists = _lists_by_edition(db, chart["id"])
    history, previous, started, result = {}, {}, False, []
    for edition in editions_of(db, chart["id"]):
        if edition["id"] not in lists:
            # An empty edition is not a week off the chart for anyone.
            result.append({"edition": edition, "rows": [], "dropped": []})
            continue
        rows = rank_lists(lists[edition["id"]], items, chart["scoring"])[:chart["size"]]
        for row in rows:
            past = history.get(row["id"])
            last = previous.get(row["id"])
            row["previous"] = last["rank"] if last else None
            row["peak"] = min(past[0], row["rank"]) if past else row["rank"]
            row["run"] = past[1] + 1 if past else 1
            if not started:
                row["movement"] = ""
            elif last is None:
                row["movement"] = "back" if past else "new"
            else:
                change = last["rank"] - row["rank"]
                row["movement"] = "up" if change > 0 else "down" if change < 0 else "same"
            history[row["id"]] = (row["peak"], row["run"])
        current = {row["id"]: row for row in rows}
        dropped = [row for item_id, row in previous.items() if item_id not in current]
        result.append({"edition": edition, "rows": rows, "dropped": dropped})
        previous, started = current, True
    return result


def movement_text(row):
    movement = row["movement"]
    if movement == "up":
        return f"▲ {row['previous'] - row['rank']}"
    if movement == "down":
        return f"▼ {row['rank'] - row['previous']}"
    return {"new": "NEW", "back": "BACK", "same": "="}.get(movement, "")
