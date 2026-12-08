"""
The chart and dedupe system without any interface.

A Session holds the lists in an in-memory database. Dedupe decisions are an ordered log,
saved to a JSON file and replayed on every run, so undo is simply "forget the last one".
"""

import json
import os
import re
from pathlib import Path

from . import db as database
from . import dedupe, ranking

CONFIDENT = 90


def natural_order(label):
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", label)]


class Session:
    def __init__(self, decisions_file=None):
        """Raises ValueError if the decisions file exists but cannot be understood."""
        self.path = Path(decisions_file) if decisions_file else None
        self.lists = []  # {edition, name, entries}
        self.decisions = self._load()
        self.started_with = len(self.decisions)
        self.scoring = "balanced"
        self.size = 100
        self.db = None
        self.chart_id = 1
        self.rebuild()

    # ------------------------------------------------------------ lists

    def add(self, group):
        """
        Add one parsed list. Returns its final name, or None if the identical list is already there.
        Call rebuild() after adding.
        """
        taken = {g["name"]: g for g in self.lists if g["edition"] == group["edition"]}
        name, number = group["name"], 2
        while name in taken:
            if taken[name]["entries"] == group["entries"]:
                return None
            name, number = f"{group['name']} ({number})", number + 1
        self.lists.append({**group, "name": name})
        return name

    def editions(self):
        """Edition labels, oldest first. Lists that name none belong to the newest."""
        named = sorted({g["edition"] for g in self.lists if g["edition"]}, key=natural_order)
        return named or ["Current"]

    def rebuild(self):
        if self.db:
            self.db.close()
        self.db = database.connect(":memory:")
        self.db.executescript(database.SCHEMA)
        self.db.execute("INSERT INTO charts (id, name) VALUES (1, 'chart')")
        labels = self.editions()
        ids = {}
        for position, label in enumerate(labels, 1):
            ids[label] = self.db.execute(
                "INSERT INTO editions (chart_id, label, position) VALUES (1, ?, ?)", (label, position)).lastrowid
        self.stats = {"entries": 0, "known": 0, "matched": 0, "new": 0}
        for group in self.lists:
            list_id = self.db.execute(
                "INSERT INTO lists (edition_id, name) VALUES (?, ?)",
                (ids[group["edition"] or labels[-1]], group["name"])).lastrowid
            for position, entry in enumerate(group["entries"], 1):
                alias_id, how = dedupe.resolve(self.db, 1, entry["title"], entry["creator"], entry.get("code", ""))
                self.db.execute(
                    "INSERT INTO entries (list_id, alias_id, position, title, creator, code) VALUES (?, ?, ?, ?, ?, ?)",
                    (list_id, alias_id, position, entry["title"], entry["creator"], entry.get("code", "")))
                self.stats["entries"] += 1
                self.stats[how] += 1
        for decision in self.decisions:
            self._apply(decision)

    # ------------------------------------------------------------ dedupe

    def items(self):
        return dedupe.catalog(self.db, 1)

    def candidates(self):
        return dedupe.candidates(self.db, 1)

    @staticmethod
    def keys(item):
        return [[a["key_title"], a["key_creator"]] for a in item["aliases"]]

    def merge(self, keep, other):
        self._decide({"do": "merge", "keep": self.keys(keep), "other": self.keys(other),
                      "name": [keep["title"], keep["creator"]]})

    def different(self, a, b):
        self._decide({"do": "different", "a": self.keys(a), "b": self.keys(b)})

    def split(self, alias):
        self._decide({"do": "split", "spelling": [alias["key_title"], alias["key_creator"]]})

    def merge_confident(self):
        """Merge every pair rated CONFIDENT or higher. Returns how many merges were made."""
        count = 0
        while pair := next((c for c in self.candidates() if c["confidence"] >= CONFIDENT), None):
            self.merge(pair["a"], pair["b"])
            count += 1
        return count

    def can_undo(self):
        return len(self.decisions) > self.started_with

    def undo(self):
        """Take back the last decision made in this run."""
        if not self.can_undo():
            return False
        self.decisions.pop()
        self._save()
        self.rebuild()
        return True

    def _decide(self, decision):
        self.decisions.append(decision)
        self._apply(decision)
        self._save()

    def _alias(self, key):
        return self.db.execute(
            "SELECT * FROM aliases WHERE chart_id = 1 AND key_title = ? AND key_creator = ?", tuple(key)).fetchone()

    def _item_ids(self, keys):
        return list(dict.fromkeys(row["item_id"] for key in keys if (row := self._alias(key))))

    def _apply(self, decision):
        """Spellings that are not in this run's lists are simply skipped."""
        if decision["do"] == "split":
            alias = self._alias(decision["spelling"])
            if alias:
                dedupe.split(self.db, 1, alias["id"])
        elif decision["do"] == "different":
            for a in self._item_ids(decision["a"]):
                for b in self._item_ids(decision["b"]):
                    dedupe.keep_apart(self.db, 1, a, b)
        else:
            keep, other = self._item_ids(decision["keep"]), self._item_ids(decision["other"])
            if keep and other:
                found = list(dict.fromkeys(keep + other))
                dedupe.merge(self.db, 1, found[0], found[1:])
                self.db.execute("UPDATE items SET title = ?, creator = ? WHERE id = ?", (*decision["name"], found[0]))

    def _load(self):
        if not self.path or not self.path.exists():
            return []
        try:
            decisions = json.loads(self.path.read_text(encoding="utf-8"))["decisions"]
            needed = {"merge": ("keep", "other", "name"), "different": ("a", "b"), "split": ("spelling",)}
            if not all(all(field in d for field in needed[d["do"]]) for d in decisions):
                raise KeyError("missing field")
            return decisions
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise ValueError(f"{self.path} is not a readable decisions file. Fix or move it, then try again.") from error

    def _save(self):
        if not self.path:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name(self.path.name + ".tmp")
        temporary.write_text(json.dumps({"decisions": self.decisions}, indent=1, ensure_ascii=False), encoding="utf-8")
        os.replace(temporary, self.path)  # never leaves a half-written file

    # ------------------------------------------------------------ chart

    def timeline(self):
        chart = {"id": 1, "scoring": self.scoring, "size": self.size}
        return ranking.timeline(self.db, chart)
