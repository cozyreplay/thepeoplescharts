"""The terminal interface: add lists, review duplicates, see the chart."""

import argparse
import csv
import io
import json
import shutil
import sys
from pathlib import Path

from . import __version__
from .ranking import SCORING
from .session import CONFIDENT, Session
from .textparse import parse_input

FILE_TYPES = (".txt", ".csv", ".tsv", ".json")


def safe(text):
    """List contents are untrusted: never let them send control codes to the terminal."""
    return "".join(c for c in str(text) if c.isprintable())


def name_of(thing):
    return safe(thing["title"] + (f" - {thing['creator']}" if thing["creator"] else ""))


def plural(count, word, many=None):
    return f"{count} {word if count == 1 else many or word + 's'}"


def ask(prompt):
    return input(f"{prompt} ").strip()


def heading(text):
    print(f"\n=== {text} " + "=" * max(3, 60 - len(text)))


def ask_number(prompt, default=1):
    while True:
        answer = ask(f"{prompt} [{default}]:")
        if not answer:
            return default
        if answer.isdigit() and 1 <= int(answer) <= 500:
            return int(answer)
        print("Please type a number from 1 to 500.")


# ---------------------------------------------------------------- input

def clean_path(answer):
    """Accept paths as typed, quoted, or dragged onto the terminal window."""
    answer = answer.strip()
    if answer.startswith("& "):  # PowerShell drag and drop
        answer = answer[2:].strip()
    if len(answer) > 1 and answer[0] == answer[-1] and answer[0] in "\"'":
        answer = answer[1:-1]
    return Path(answer).expanduser()


def read_text(path):
    data = path.read_bytes()
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252")  # spreadsheets saved on Windows


def add_groups(session, groups):
    for group in groups:
        name = session.add(group)
        edition = f" [{safe(group['edition'])}]" if group["edition"] else ""
        if name is None:
            print(f"  skipped {safe(group['name'])}{edition}: already added")
        else:
            print(f"  added {safe(name)}{edition}: {plural(len(group['entries']), 'entry', 'entries')}")


def load_file(session, path):
    """Returns True if at least one list was read."""
    try:
        groups = parse_input(read_text(path), path.stem)
    except (OSError, ValueError, csv.Error) as error:
        print(f"  could not read {path.name}: {safe(error)}")
        return False
    if not groups:
        print(f"  {path.name} has no entries.")
        return False
    add_groups(session, groups)
    return True


def add_files(session):
    count = ask_number("How many chart files?")
    for number in range(1, count + 1):
        while True:
            answer = ask(f"Location of file {number} of {count} (a folder also works, Enter to skip):")
            if not answer:
                break
            path = clean_path(answer)
            if path.is_dir():
                files = sorted(p for p in path.iterdir()
                               if p.suffix.lower() in FILE_TYPES and not (session.path and p.resolve() == session.path.resolve()))
                if not files:
                    print("  That folder has no .txt, .csv, .tsv or .json files.")
                    continue
                if any([load_file(session, p) for p in files]):
                    break
            elif path.is_file():
                if load_file(session, path):
                    break
            else:
                print("  There is no file at that location.")


def paste_block():
    """Lines until two empty ones in a row, so a blank line inside a paste is harmless."""
    lines, blank = [], 0
    while blank < 2:
        line = input()
        blank = 0 if line.strip() else blank + 1
        lines.append(line)
    return "\n".join(lines)


def add_text(session):
    count = ask_number("How many lists will you type or paste?")
    for number in range(1, count + 1):
        used = len(session.lists) + 1
        name = ask(f"Name of list {number} of {count} [List {used}]:") or f"List {used}"
        while True:
            print("Best first, one per line (Title - Creator). Press Enter on an empty line twice to finish.")
            try:
                groups = parse_input(paste_block(), name)
            except (ValueError, csv.Error):
                print("That looks like JSON or CSV but could not be read. Try again.")
                continue
            if groups:
                add_groups(session, groups)
                break
            print("Nothing entered.")


def gather_lists(session):
    heading("Add your lists")
    while True:
        print("  1) Chart files\n  2) Type or paste text")
        if session.lists:
            print("  Enter) Done adding")
        choice = ask("Choose:")
        if choice == "1":
            add_files(session)
        elif choice == "2":
            add_text(session)
        elif not choice and session.lists:
            break
        else:
            print("Please choose 1 or 2.")
            continue
        if session.lists:
            print()
    session.rebuild()
    if any(g["edition"] for g in session.lists) and not all(g["edition"] for g in session.lists):
        print(f"Lists without a week or edition were counted in the newest one: {safe(session.editions()[-1])}")


# ---------------------------------------------------------------- dedupe

def review(session):
    heading("Duplicates")
    stats = session.stats
    print(f"{plural(stats['entries'], 'entry', 'entries')} read. "
          f"{plural(len(session.items()), 'unique item')}. "
          f"{plural(stats['matched'], 'new spelling')} matched automatically.")

    skipped = set()
    while True:
        waiting = [(frozenset(map(tuple, session.keys(c["a"]) + session.keys(c["b"]))), c)
                   for c in session.candidates()]
        waiting = [(key, c) for key, c in waiting if key not in skipped]
        if not waiting:
            print("\nNo more possible duplicates to review.")
            break
        key, pair = waiting[0]
        strong = sum(1 for _, c in waiting if c["confidence"] >= CONFIDENT)
        print(f"\n{plural(len(waiting), 'possible duplicate')} left.  {pair['confidence']}% - {pair['reason']}")
        for number, item in ((1, pair["a"]), (2, pair["b"])):
            print(f"  {number}) {name_of(item)}   (on {plural(len(item['lists']), 'list')})")
        options = "1/2 = same, keep that name | d = different | Enter = skip"
        if strong:
            options += f" | a = merge all {CONFIDENT}%+ ({strong})"
        if session.can_undo():
            options += " | u = undo"
        answer = ask(f"{options} | q = finish\n>").lower()
        if answer == "1":
            session.merge(pair["a"], pair["b"])
        elif answer == "2":
            session.merge(pair["b"], pair["a"])
        elif answer == "d":
            session.different(pair["a"], pair["b"])
        elif answer == "a" and strong:
            print(f"Merged {plural(session.merge_confident(), 'pair')}.")
        elif answer == "u" and session.can_undo():
            session.undo()
            skipped.clear()
            print("Undone.")
        elif answer == "q":
            break
        elif not answer:
            skipped.add(key)
        else:
            print("I did not understand that.")
    combined(session)


def combined(session):
    """Show what is being counted as one item, and let the user take any of it apart."""
    while True:
        groups = sorted((i for i in session.items().values() if len(i["aliases"]) > 1),
                        key=lambda i: i["title"].casefold())
        if not groups and not session.can_undo():
            return
        options = []
        if groups:
            options.append(f"v = check the {plural(len(groups), 'combined item')}")
        if session.can_undo():
            options.append("u = undo last decision")
        answer = ask(f"\n{' | '.join(options)} | Enter = show the chart\n>").lower()
        if not answer:
            return
        if answer == "u" and session.can_undo():
            session.undo()
            print("Undone.")
        elif answer == "v" and groups:
            spellings = []
            for item in groups:
                print(f"\n  {name_of(item)}")
                for alias in item["aliases"]:
                    spellings.append(alias)
                    print(f"    [{len(spellings)}] {name_of(alias)}")
            number = ask("\nNumber of a spelling to split off (Enter to go back):")
            if number.isdigit() and 1 <= int(number) <= len(spellings):
                session.split(spellings[int(number) - 1])
                print("Split into a separate item.")
        else:
            print("I did not understand that. Press Enter to see the chart.")


# ---------------------------------------------------------------- chart

def movement(row):
    if row["movement"] == "up":
        return f"+{row['previous'] - row['rank']}"
    if row["movement"] == "down":
        return f"-{row['rank'] - row['previous']}"
    return {"new": "NEW", "back": "BACK", "same": "="}.get(row["movement"], "")


def fit(text, width):
    return text if len(text) <= width else text[:width - 3] + "..."


def show_chart(session, step, with_history):
    heading(f"Chart: {safe(step['edition']['label'])}  ({SCORING[session.scoring]['label']} scoring)")
    if not step["rows"]:
        print("Nothing to rank.")
        return
    extra = "  PEAK  RUN" if with_history else ""
    move_head = "MOVE  " if with_history else ""
    fixed = 5 + len(move_head) + 7 + 8 + len(extra)
    width = max(24, min(shutil.get_terminal_size().columns - fixed - 1, 70))
    print(f"{'#':>4} {move_head}{'TITLE':<{width}}  LISTS   SCORE{extra}")
    for row in step["rows"]:
        move = f"{movement(row):<6}" if with_history else ""
        history = f"  {row['peak']:>4}  {row['run']:>3}" if with_history else ""
        print(f"{row['rank']:>4} {move}{fit(name_of(row), width):<{width}}  {len(row['ranks']):>5}  {row['score']:>6.3f}{history}")
    if step["dropped"]:
        print("\nDropped off: " + ", ".join(safe(r["title"]) for r in step["dropped"]))


def export_text(session, step, suffix):
    rows = step["rows"]
    columns = ["rank", "title", "creator", "score", "previous", "peak", "editions", "lists"]
    table = [[r["rank"], r["title"], r["creator"], round(r["score"], 4), r["previous"], r["peak"], r["run"],
              len(r["ranks"])] for r in rows]
    if suffix == ".json":
        records = [dict(zip(columns, values)) for values in table]
        return json.dumps(records, indent=2, ensure_ascii=False)
    if suffix == ".csv":
        out = io.StringIO()
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(columns)
        for values in table:
            # A leading quote stops spreadsheets running a title as a formula.
            writer.writerow(["'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@") else v for v in values])
        return "﻿" + out.getvalue()
    lines = [f"{r['rank']}. {r['title']}" + (f" - {r['creator']}" if r["creator"] else "") for r in rows]
    return "\n".join(lines) + "\n"


def export(session, step):
    answer = ask("Save as (end with .csv, .json or .txt, Enter to cancel):")
    if not answer:
        return
    path = clean_path(answer)
    if path.suffix.lower() not in (".csv", ".json", ".txt"):
        print("The name has to end with .csv, .json or .txt.")
        return
    if path.exists() and ask(f"{path.name} already exists. Replace it? (y/n)").lower() != "y":
        return
    try:
        path.write_text(export_text(session, step, path.suffix.lower()), encoding="utf-8")
    except OSError as error:
        print(f"Could not save: {error}")
        return
    print(f"Saved to {path.resolve()}")


def chart_menu(session):
    chosen = None
    while True:
        steps = session.timeline()
        labels = [s["edition"]["label"] for s in steps]
        filled = [s for s in steps if s["rows"]]
        step = next((s for s in steps if s["edition"]["label"] == chosen), None) or (filled or steps)[-1]
        show_chart(session, step, len(filled) > 1)

        options = ["x = save to a file", "s = switch scoring", f"n = chart length ({session.size})", "d = duplicates"]
        if len(labels) > 1:
            options.insert(0, "e = another edition")
        while True:
            answer = ask(f"\n{' | '.join(options)} | q = quit\n>").lower()
            if answer == "x":
                export(session, step)
                continue
            break
        if answer == "q":
            return
        if answer == "s":
            names = list(SCORING)
            session.scoring = names[(names.index(session.scoring) + 1) % len(names)]
            print(SCORING[session.scoring]["help"])
        elif answer == "n":
            session.size = ask_number("How many places?", session.size)
        elif answer == "d":
            review(session)
        elif answer == "e" and len(labels) > 1:
            for number, label in enumerate(labels, 1):
                print(f"  {number}) {safe(label)}")
            number = ask_number("Which edition?", len(labels))
            chosen = labels[min(number, len(labels)) - 1]


def main(argv=None):
    parser = argparse.ArgumentParser(description="Combine ranked lists into one chart, without duplicates.")
    parser.add_argument("--decisions", default="decisions.json",
                        help="where your duplicate decisions are remembered (default: %(default)s)")
    parser.add_argument("--version", action="version", version=f"The People's Charts CLI {__version__}")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")  # never crash on a character the terminal lacks

    try:
        session = Session(args.decisions)
    except ValueError as error:
        print(error)
        return 1
    print(f"The People's Charts CLI {__version__}")
    if session.decisions:
        print(f"Remembering {plural(len(session.decisions), 'duplicate decision')} from {args.decisions}")
    try:
        gather_lists(session)
        review(session)
        chart_menu(session)
    except (KeyboardInterrupt, EOFError):
        print("\nStopped.")
    except OSError as error:
        print(f"\nCould not write {args.decisions}: {error}")
        return 1
    return 0
