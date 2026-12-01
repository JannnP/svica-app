"""Builds the Flask app: menu from the module list, one blueprint per module."""
from __future__ import annotations

import os

from flask import Flask, jsonify, render_template

from core import island
from core.db import DEFAULT_DB, close_db, connect, get_db, init_core
from core.icons import icon
from core.registry import discover_modules


def create_app(db_path: str | None = None) -> Flask:
    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.secret_key = "svica-local-only"
    app.config["DB_PATH"] = db_path or os.environ.get("SVICA_DB") or str(DEFAULT_DB)

    modules = discover_modules()
    app.config["MODULES"] = modules

    conn = connect(app.config["DB_PATH"])
    try:
        init_core(conn)
        for m in modules:
            if m.enabled and m.init_db:
                m.init_db(conn)
    finally:
        conn.close()

    for m in modules:
        if m.enabled and m.blueprint is not None:
            app.register_blueprint(m.blueprint, url_prefix=m.url)

    app.jinja_env.globals["icon"] = icon
    app.teardown_appcontext(close_db)

    @app.context_processor
    def inject_menu():
        return {"menu_modules": modules}

    @app.get("/island/status")
    def island_status():
        resp = jsonify(island.snapshot())
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.post("/island/dismiss")
    def island_dismiss():
        island.dismiss()
        return jsonify(island.snapshot())

    @app.route("/")
    def home():
        conn = get_db()
        summary = {m.id: m.home_summary(conn) for m in modules if m.enabled and m.home_summary}
        # Home's main action is a Jobs scan, so it borrows the Jobs colour (the slate fallback is unreadable in dark mode)
        accent = next((m.colour for m in modules if m.id == "jobs" and m.enabled), None)
        return render_template("home.html", s=summary, accent=accent)

    return app
