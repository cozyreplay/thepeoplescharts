"""Web pages and actions."""

import csv
import io
import json
import re

from flask import (Blueprint, Response, abort, current_app, flash, g, jsonify, redirect, render_template,
                   request, url_for)

from . import db as database
from . import dedupe, pictures, ranking, store
from .textparse import clean, parse_input, to_lines
from .updater import UpdateError

bp = Blueprint("charts", __name__)
BULK_THRESHOLD = 90
# Appearance choices, kept in cookies. The first value of each is the default.
APPEARANCE = {
    "theme": {"system": "Match my computer", "light": "Light", "dark": "Dark"},
    "layout": {"left": "Left", "centered": "Centered"},
}


def db():
    if "db" not in g:
        g.db = database.connect(current_app.config["DATABASE"])
    return g.db


def get_chart(chart_id):
    chart = db().execute("SELECT * FROM charts WHERE id = ?", (chart_id,)).fetchone()
    return chart or abort(404)


def get_edition(chart_id, edition_id):
    """The requested edition, or the latest one when none is requested."""
    editions = ranking.editions_of(db(), chart_id)
    if edition_id is None:
        with_lists = {r[0] for r in db().execute("SELECT DISTINCT edition_id FROM lists")}
        return next((e for e in reversed(editions) if e["id"] in with_lists), editions[-1])
    return next((e for e in editions if e["id"] == edition_id), None) or abort(404)


def page(template, chart, tab, **context):
    items = context.get("items")
    if items is None:
        items = context["items"] = dedupe.catalog(db(), chart["id"])
    if "queue" not in context:
        context["queue"] = dedupe.candidates(db(), chart["id"], items)
    return render_template(template, chart=chart, tab=tab, editions=ranking.editions_of(db(), chart["id"]), **context)


def plural(count, word):
    return f"{count} {word}{'' if count == 1 else 's'}"


@bp.app_context_processor
def navigation():
    chosen = {
        name: request.cookies.get(name) if request.cookies.get(name) in options else next(iter(options))
        for name, options in APPEARANCE.items()
    }
    return {
        **chosen,
        "appearance_options": APPEARANCE,
        "all_charts": db().execute("SELECT id, name FROM charts ORDER BY name COLLATE NOCASE").fetchall(),
        "movement_text": ranking.movement_text,
        "plural": plural,
        "version": current_app.extensions["updater"].current,
    }


# ------------------------------------------------------------------ updates

@bp.get("/update/status")
def update_status():
    """Automatic checks can be turned off; the button in Settings (force) always works."""
    force = request.args.get("force") == "1"
    if not force and not current_app.config["CHECK_UPDATES"]:
        return jsonify(available=False)
    return jsonify(current_app.extensions["updater"].status(force))


@bp.post("/update/install")
def update_install():
    try:
        return jsonify(installed=current_app.extensions["updater"].install())
    except UpdateError as error:
        return jsonify(error=str(error)), 409


# ------------------------------------------------------------------ home and charts

@bp.post("/appearance")
def appearance():
    chart_id = request.form.get("chart", type=int)
    response = redirect(url_for(".settings", chart_id=chart_id) if chart_id else url_for(".home"))
    for name, options in APPEARANCE.items():
        value = request.form.get(name)
        if value in options:
            response.set_cookie(name, value, max_age=60 * 60 * 24 * 365, samesite="Lax", httponly=True)
    return response


@bp.get("/")
def home():
    charts = db().execute(
        "SELECT c.*, "
        "(SELECT COUNT(*) FROM editions e WHERE e.chart_id = c.id) AS editions, "
        "(SELECT COUNT(*) FROM lists l JOIN editions e ON e.id = l.edition_id WHERE e.chart_id = c.id) AS lists "
        "FROM charts c ORDER BY c.id DESC").fetchall()
    return render_template("home.html", charts=charts)


@bp.post("/charts")
def create_chart():
    with db():
        chart_id = store.create_chart(db(), request.form.get("name", ""))
    return redirect(url_for(".lists", chart_id=chart_id))


@bp.post("/restore")
def restore():
    upload = request.files.get("backup")
    try:
        data = json.loads(upload.read().decode("utf-8-sig"))
        with db():
            chart_id = store.restore(db(), data)
    except (AttributeError, ValueError) as error:
        flash(f"Could not restore: {error}", "error")
        return redirect(url_for(".home"))
    flash("Backup restored.")
    return redirect(url_for(".chart", chart_id=chart_id))


@bp.get("/charts/<int:chart_id>")
def chart(chart_id):
    current = get_chart(chart_id)
    edition = get_edition(chart_id, request.args.get("edition", type=int))
    items = dedupe.catalog(db(), chart_id)
    result = next(t for t in ranking.timeline(db(), current, items) if t["edition"]["id"] == edition["id"])
    missing = sum(1 for row in result["rows"] if not row["looked_up"])
    return page("chart.html", current, "chart", items=items, edition=edition, result=result,
                missing=missing, pause=pictures.PAUSE.get(current["pictures"], 1))


@bp.route("/charts/<int:chart_id>/settings", methods=["GET", "POST"])
def settings(chart_id):
    current = get_chart(chart_id)
    if request.method == "POST":
        with db():
            form = request.form
            store.update_settings(db(), chart_id, form.get("name"), form.get("scoring"), form.get("size"),
                                  form.get("pictures"))
        flash("Settings saved.")
        return redirect(url_for(".settings", chart_id=chart_id))
    return page("settings.html", current, "settings", scoring=ranking.SCORING, sources=pictures.LABELS)


@bp.post("/charts/<int:chart_id>/delete")
def delete_chart(chart_id):
    current = get_chart(chart_id)
    with db():
        db().execute("DELETE FROM charts WHERE id = ?", (chart_id,))
    flash(f"Deleted “{current['name']}”.")
    return redirect(url_for(".home"))


# ------------------------------------------------------------------ editions and lists

@bp.get("/charts/<int:chart_id>/lists")
def lists(chart_id):
    current = get_chart(chart_id)
    edition = get_edition(chart_id, request.args.get("edition", type=int))
    rows = db().execute(
        "SELECT l.*, COUNT(e.id) AS size FROM lists l LEFT JOIN entries e ON e.list_id = l.id "
        "WHERE l.edition_id = ? GROUP BY l.id ORDER BY l.id", (edition["id"],)).fetchall()
    editing, text = None, ""
    wanted = request.args.get("list", type=int)
    if wanted:
        editing = next((r for r in rows if r["id"] == wanted), None) or abort(404)
        text = to_lines(db().execute(
            "SELECT title, creator FROM entries WHERE list_id = ? ORDER BY position", (wanted,)).fetchall())
    return page("lists.html", current, "lists", edition=edition, rows=rows, editing=editing, text=text)


def report(total):
    entries = f"{total['entries']} {'entry' if total['entries'] == 1 else 'entries'}"
    message = f"Added {plural(total['lists'], 'list')} with {entries}: "
    message += f"{total['new']} new, {total['matched']} matched automatically, {total['known']} already known."
    if total["replaced"]:
        message += f" Replaced {plural(total['replaced'], 'list')} with the same name."
    flash(message)


@bp.post("/charts/<int:chart_id>/lists")
def save_list(chart_id):
    get_chart(chart_id)
    edition = get_edition(chart_id, request.form.get("edition", type=int))
    list_id = request.form.get("list", type=int)
    name = clean(request.form.get("name"))[:80]
    back = url_for(".lists", chart_id=chart_id, edition=edition["id"])

    parsed, failed = [], []
    uploads = [u for u in request.files.getlist("files") if u.filename]
    sources = [(request.form.get("text", ""), name or "List", "the text box")]
    for upload in uploads:
        stem = re.sub(r"\.[^.]+$", "", upload.filename)
        try:
            sources.append((upload.read().decode("utf-8-sig"), stem, upload.filename))
        except UnicodeDecodeError:
            failed.append(upload.filename)
    for text, fallback, label in sources:
        if label == "the text box" and not name:
            used = db().execute("SELECT COUNT(*) FROM lists WHERE edition_id = ?", (edition["id"],)).fetchone()[0]
            fallback = f"List {used + 1}"
        try:
            parsed += parse_input(text, fallback)
        except ValueError:
            failed.append(label)

    if failed:
        flash(f"Could not read {', '.join(failed)}. Nothing was changed.", "error")
        return redirect(back)
    if not parsed:
        flash("Paste a list or choose a file first.", "error")
        return redirect(back)

    with db():
        if list_id:
            if not db().execute("SELECT 1 FROM lists WHERE id = ? AND edition_id = ?",
                                (list_id, edition["id"])).fetchone():
                abort(404)
            if len(parsed) != 1:
                flash("Editing changes one list at a time. Nothing was changed.", "error")
                return redirect(back)
            store.write_list(db(), chart_id, edition["id"], name or parsed[0]["name"], parsed[0]["entries"], list_id)
            flash("List saved.")
        else:
            total = store.import_parsed(db(), chart_id, parsed, edition["id"])
            report(total)
            back = url_for(".lists", chart_id=chart_id, edition=total["edition_id"])
    return redirect(back)


@bp.post("/charts/<int:chart_id>/lists/<int:list_id>/delete")
def delete_list(chart_id, list_id):
    row = db().execute(
        "SELECT l.* FROM lists l JOIN editions e ON e.id = l.edition_id WHERE l.id = ? AND e.chart_id = ?",
        (list_id, chart_id)).fetchone() or abort(404)
    with db():
        db().execute("DELETE FROM lists WHERE id = ?", (list_id,))
    flash(f"Removed “{row['name']}”.")
    return redirect(url_for(".lists", chart_id=chart_id, edition=row["edition_id"]))


@bp.post("/charts/<int:chart_id>/editions")
def create_edition(chart_id):
    get_chart(chart_id)
    with db():
        edition_id = store.add_edition(db(), chart_id, request.form.get("label", ""))
    return redirect(url_for(".lists", chart_id=chart_id, edition=edition_id))


@bp.post("/charts/<int:chart_id>/editions/<int:edition_id>")
def change_edition(chart_id, edition_id):
    edition = get_edition(chart_id, edition_id)
    action = request.form.get("action")
    with db():
        if action == "rename" and clean(request.form.get("label")):
            db().execute("UPDATE editions SET label = ? WHERE id = ?",
                         (clean(request.form["label"])[:80], edition["id"]))
        elif action == "delete":
            if len(ranking.editions_of(db(), chart_id)) > 1:
                db().execute("DELETE FROM editions WHERE id = ?", (edition["id"],))
                return redirect(url_for(".lists", chart_id=chart_id))
            flash("A chart needs at least one edition.", "error")
    return redirect(url_for(".lists", chart_id=chart_id, edition=edition["id"]))


# ------------------------------------------------------------------ dedupe

@bp.get("/charts/<int:chart_id>/duplicates")
def duplicates(chart_id):
    current = get_chart(chart_id)
    log = db().execute("SELECT * FROM merge_log WHERE chart_id = ? ORDER BY id DESC LIMIT 20", (chart_id,)).fetchall()
    return page("duplicates.html", current, "duplicates", log=log, threshold=BULK_THRESHOLD)


@bp.post("/charts/<int:chart_id>/duplicates")
def decide(chart_id):
    get_chart(chart_id)
    action = request.form.get("action")
    with db():
        if action == "merge":
            dedupe.merge(db(), chart_id, request.form.get("keep", type=int), [request.form.get("other", type=int)])
        elif action == "different":
            dedupe.keep_apart(db(), chart_id, request.form.get("keep", type=int), request.form.get("other", type=int))
        elif action == "bulk":
            merged = dedupe.merge_confident(db(), chart_id, BULK_THRESHOLD)
            flash(f"Merged {plural(merged, 'duplicate')}. You can undo any of them below.")
        elif action == "undo":
            if dedupe.undo(db(), chart_id, request.form.get("log", type=int)):
                flash("Merge undone.")
    return redirect(url_for(".duplicates", chart_id=chart_id))


@bp.get("/charts/<int:chart_id>/items")
def item_list(chart_id):
    current = get_chart(chart_id)
    items = dedupe.catalog(db(), chart_id)
    query = request.args.get("q", "").strip()
    needle = query.casefold()
    shown = sorted(
        (i for i in items.values()
         if not needle or any(needle in f"{a['title']} {a['creator']}".casefold() for a in i["aliases"])
         or needle in f"{i['title']} {i['creator']}".casefold()),
        key=lambda i: (i["title"].casefold(), i["creator"].casefold()))
    return page("items.html", current, "items", items=items, shown=shown, query=query)


@bp.post("/charts/<int:chart_id>/items/merge")
def merge_items(chart_id):
    get_chart(chart_id)
    chosen = request.form.getlist("item", type=int)
    if len(chosen) < 2:
        flash("Tick at least two items to merge.", "error")
    else:
        items = dedupe.catalog(db(), chart_id)
        chosen.sort(key=lambda i: -items.get(i, {}).get("count", 0))  # keep the most used
        with db():
            merged = dedupe.merge(db(), chart_id, chosen[0], chosen[1:])
        flash(f"Merged {plural(merged + 1, 'item')} into one. Undo it on the Duplicates page.")
    return redirect(url_for(".item_list", chart_id=chart_id, q=request.form.get("q") or None))


@bp.get("/charts/<int:chart_id>/items/<int:item_id>")
def item(chart_id, item_id):
    current = get_chart(chart_id)
    items = dedupe.catalog(db(), chart_id)
    found = items.get(item_id) or abort(404)
    history = []
    for step in ranking.timeline(db(), current, items):
        row = next((r for r in step["rows"] if r["id"] == item_id), None)
        history.append({"edition": step["edition"], "row": row})
    return page("item.html", current, "items", items=items, item=found, history=history)


@bp.post("/charts/<int:chart_id>/items/<int:item_id>")
def change_item(chart_id, item_id):
    get_chart(chart_id)
    row = db().execute("SELECT 1 FROM items WHERE id = ? AND chart_id = ?", (item_id, chart_id)).fetchone()
    if not row:
        abort(404)
    with db():
        if request.form.get("action") == "split":
            new_id = dedupe.split(db(), chart_id, request.form.get("alias", type=int))
            if new_id:
                flash("Split into a separate item.")
        else:
            title = clean(request.form.get("title"))[:200] or None
            creator = clean(request.form.get("creator"))[:200] if title else None
            db().execute("UPDATE items SET title = ?, creator = ?, image = NULL WHERE id = ?", (title, creator, item_id))
            flash("Name saved.")
    return redirect(url_for(".item", chart_id=chart_id, item_id=item_id))


# ------------------------------------------------------------------ history, pictures, export

@bp.get("/charts/<int:chart_id>/history")
def history(chart_id):
    current = get_chart(chart_id)
    items = dedupe.catalog(db(), chart_id)
    steps = [s for s in ranking.timeline(db(), current, items) if s["rows"]]
    ranks = {}
    for number, step in enumerate(steps):
        for row in step["rows"]:
            ranks.setdefault(row["id"], [None] * len(steps))[number] = row["rank"]
    table = sorted(
        ({"item": items[item_id], "ranks": values, "peak": min(r for r in values if r),
          "run": sum(1 for r in values if r)} for item_id, values in ranks.items()),
        key=lambda r: (r["peak"], -r["run"], r["item"]["title"].casefold()))
    return page("history.html", current, "history", items=items, steps=steps, table=table)


@bp.post("/charts/<int:chart_id>/pictures")
def next_picture(chart_id):
    """Look up one missing picture. The browser calls this repeatedly, with pauses."""
    current = get_chart(chart_id)
    edition = get_edition(chart_id, request.args.get("edition", type=int))
    if current["pictures"] == "none":
        return jsonify(error="Pictures are turned off."), 400
    step = next(t for t in ranking.timeline(db(), current) if t["edition"]["id"] == edition["id"])
    missing = [row for row in step["rows"] if not row["looked_up"]]
    if not missing:
        return jsonify(remaining=0)
    row = missing[0]
    try:
        url = pictures.find(current["pictures"], f"{row['title']} {row['creator']}".strip())
    except (OSError, ValueError):
        return jsonify(error="The picture service did not answer. Try again later."), 502
    with db():
        db().execute("UPDATE items SET image = ? WHERE id = ?", (url, row["id"]))
    return jsonify(remaining=len(missing) - 1, id=row["id"], url=url)


def file_name(name, extension):
    return (re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-").lower() or "chart") + "." + extension


def attachment(body, mimetype, name):
    return Response(body, mimetype=mimetype, headers={"Content-Disposition": f'attachment; filename="{name}"'})


def csv_cell(value):
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text  # no spreadsheet formulas


@bp.get("/charts/<int:chart_id>/export.<kind>")
def export(chart_id, kind):
    current = get_chart(chart_id)
    if kind == "json":
        body = json.dumps(store.backup(db(), current), indent=2, ensure_ascii=False)
        return attachment(body, "application/json", file_name(current["name"], "json"))

    edition = get_edition(chart_id, request.args.get("edition", type=int))
    rows = next(t for t in ranking.timeline(db(), current) if t["edition"]["id"] == edition["id"])["rows"]
    if kind == "csv":
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(["rank", "title", "creator", "score", "previous", "peak", "editions", "lists"])
        for row in rows:
            writer.writerow([csv_cell(v) if isinstance(v, str) else v for v in (
                row["rank"], row["title"], row["creator"], round(row["score"], 4), row["previous"],
                row["peak"], row["run"], len(row["ranks"]))])
        return attachment("﻿" + out.getvalue(), "text/csv", file_name(current["name"], "csv"))
    if kind == "txt":
        lines = [f"{r['rank']}. {r['title']}" + (f" - {r['creator']}" if r["creator"] else "") for r in rows]
        body = f"{current['name']} ({edition['label']})\n\n" + "\n".join(lines) + "\n"
        return Response(body, mimetype="text/plain")
    if kind == "html":
        body = render_template("standalone.html", chart=current, edition=edition, rows=rows)
        return attachment(body, "text/html", file_name(current["name"], "html"))
    abort(404)
