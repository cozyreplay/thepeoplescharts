"""Reading ranked lists from pasted text, CSV/TSV and JSON."""

import csv
import io
import json
import re

ALIASES = {
    "rank": ("rank", "position", "pos", "#"),
    "title": ("title", "name", "item", "song", "track", "album", "movie", "film", "game", "book", "team"),
    "creator": ("by", "creator", "artist", "author", "director", "developer", "detail"),
    "list": ("list", "platform", "source", "voter"),
    "edition": ("edition", "week", "date", "period"),
    "code": ("isrc", "isbn", "upc", "ean", "code"),
}

SEPARATOR = re.compile(r"\s+[-–—|]\s+")
NUMBERING = re.compile(r"^(?:[-*•]\s+|#\d{1,4}[.):]?\s+|\d{1,4}[.)\]](?:\s+|(?=\D)))")
BARE_NUMBER = re.compile(r"^(\d+)\s+(?=\S)")
EMPTY_CODES = {"", "unknown", "none", "n/a", "na", "null", "-"}


def clean(value):
    return "" if value is None else " ".join(str(value).split())


def clean_code(value):
    code = re.sub(r"[\s-]", "", clean(value)).upper()
    return "" if code.lower() in EMPTY_CODES or "XXX" in code else code


def entry(title, creator="", code=""):
    return {"title": clean(title), "creator": clean(creator), "code": clean_code(code)}


def parse_lines(text):
    """One item per line, best first."""
    lines = [line.lstrip().rstrip(" ") for line in text.splitlines() if line.strip()]

    # Bare numbers ("1 Chess") are ranks only if every line counts up from 1,
    # so that titles such as "7 Lanterns" survive.
    counts_up = len(lines) > 1 and all(
        (match := BARE_NUMBER.match(line)) and int(match[1]) == index
        for index, line in enumerate(lines, 1)
    )

    result = []
    for line in lines:
        line = NUMBERING.sub("", line)
        if counts_up:
            line = BARE_NUMBER.sub("", line)
        line = line.strip(" ")
        # A tab, when present, is the only divider, so titles may contain dashes.
        parts = re.split(r"\t+", line) if "\t" in line else SEPARATOR.split(line)
        item = entry(parts[0], " - ".join(parts[1:]))
        if item["title"]:
            result.append(item)
    return result


def to_lines(entries):
    """Editable text of a list; parse_lines reads it back unchanged."""
    lines = []
    for index, item in enumerate(entries, 1):
        title, creator = item["title"], item["creator"]
        divider = "\t" if SEPARATOR.search(title) else " - " if creator else ""
        lines.append(f"{index}. {title}{divider}{creator}")
    return "\n".join(lines)


def header_map(cells):
    found = {}
    for cell in cells:
        name = clean(cell).lower()
        for field, names in ALIASES.items():
            if field not in found and name in names:
                found[field] = cell
    return found


def group_records(records, fallback):
    """Flat records -> [{edition, name, entries}], ordered by rank where given."""
    groups = {}
    for index, record in enumerate(records):
        columns = header_map(record.keys())

        def get(field):
            return record.get(columns[field]) if field in columns else ""

        item = entry(get("title"), get("creator"), get("code"))
        if not item["title"]:
            continue
        key = (clean(get("edition")), clean(get("list")) or fallback)
        try:
            rank = float(get("rank"))
        except (TypeError, ValueError):
            rank = float("inf")
        groups.setdefault(key, []).append((rank, index, item))

    return [
        {"edition": edition, "name": name, "entries": [row[2] for row in sorted(rows, key=lambda r: r[:2])]}
        for (edition, name), rows in groups.items()
    ]


def parse_input(text, fallback="List"):
    """Parse JSON, CSV/TSV with a header row, or plain lines."""
    body = text.lstrip("﻿").strip()
    fallback = clean(fallback) or "List"
    if not body:
        return []

    if re.match(r'^\[\s*[{"\]]', body):
        data = json.loads(body)
        if all(isinstance(value, str) for value in data):
            entries = [entry(value) for value in data if clean(value)]
            return [{"edition": "", "name": fallback, "entries": entries}] if entries else []
        return group_records([value for value in data if isinstance(value, dict)], fallback)

    first = body.splitlines()[0]
    for delimiter in ("\t", ",", ";"):
        if delimiter not in first:
            continue
        header = [clean(cell) for cell in next(csv.reader([first], delimiter=delimiter))]
        columns = header_map(header)
        # Every column must be recognised, so "Salt, Inc." is not taken for a header.
        if "title" not in columns or len(columns) != len(header):
            continue
        rows = csv.reader(io.StringIO(body), delimiter=delimiter)
        next(rows)
        return group_records([dict(zip(header, row)) for row in rows], fallback)

    entries = parse_lines(body)
    return [{"edition": "", "name": fallback, "entries": entries}] if entries else []
