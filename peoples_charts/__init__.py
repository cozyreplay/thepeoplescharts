"""The People's Charts: combine many ranked lists into one chart."""

import secrets
from pathlib import Path

from flask import Flask, abort, g, request, session

from . import db as database
from .updater import Updater

__version__ = "1.1.0"


def create_app(data_dir=None, check_updates=True):
    root = Path(__file__).resolve().parent.parent
    data_dir = Path(data_dir or root / "data")
    data_dir.mkdir(parents=True, exist_ok=True)

    key_file = data_dir / "secret_key"
    if not key_file.exists():
        key_file.write_text(secrets.token_hex(32), encoding="ascii")

    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=key_file.read_text(encoding="ascii"),
        DATABASE=str(data_dir / "charts.db"),
        MAX_CONTENT_LENGTH=8 * 1024 * 1024,
        MAX_FORM_MEMORY_SIZE=4 * 1024 * 1024,
        SESSION_COOKIE_SAMESITE="Strict",
    )
    database.init(app.config["DATABASE"])
    app.config["CHECK_UPDATES"] = check_updates
    app.extensions["updater"] = Updater(__version__, root)

    @app.before_request
    def protect():
        # This server has no logins, so only answer to this computer's own names
        # (stops DNS rebinding) and require a token on every change (stops other sites).
        if request.host.rsplit(":", 1)[0] not in ("127.0.0.1", "localhost"):
            abort(403)
        if request.method == "POST":
            sent = request.form.get("csrf") or request.headers.get("X-CSRF-Token", "")
            if not secrets.compare_digest(sent.encode(), session.get("csrf", "").encode() or b"-"):
                abort(400, "This page expired. Go back, reload and try again.")

    @app.context_processor
    def csrf_token():
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(16)
        return {"csrf": session["csrf"]}

    @app.after_request
    def headers(response):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' https: data: blob:; "
            "base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        return response

    @app.teardown_appcontext
    def close(_error):
        connection = g.pop("db", None)
        if connection is not None:
            connection.close()

    from .views import bp
    app.register_blueprint(bp)
    return app
