import os
import secrets
from datetime import timedelta
from pathlib import Path
from uuid import UUID

from flask import Flask, render_template, request, url_for
from flask_login import LoginManager
from flask_wtf import CSRFProtect

from . import admin, commands, directory
from .db import close_db, db, engine_for
from .models import User
from .services import ancestors, unit_choices
from .utils import fa, jalali


def create_app(config=None):
    app = Flask(__name__)
    home = Path(app.instance_path)
    home.mkdir(exist_ok=True)
    app.config.update(
        DATABASE=os.environ.get("CONTACTLY_DB", str(home / "contactly.sqlite3")),
        SECRET_KEY=os.environ.get("CONTACTLY_SECRET"),
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("CONTACTLY_HTTPS") == "1",
        PERMANENT_SESSION_LIFETIME=timedelta(minutes=30),
        MAX_CONTENT_LENGTH=65536,
    )
    app.config.update(config or {})
    if not app.secret_key:
        key = home / "secret"
        if not key.exists():
            with open(
                os.open(key, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w"
            ) as out:
                out.write(secrets.token_hex(32))
        app.secret_key = key.read_text().strip()
    app.extensions["engine"] = engine_for(app.config["DATABASE"])
    app.teardown_appcontext(close_db)

    @app.before_request
    def import_limits():
        # Scope larger bodies to the upload and signed preview before CSRF reads the form.
        if request.endpoint in ("admin.import_contacts", "admin.confirm_import"):
            request.max_content_length = 6 * 1024 * 1024
            request.max_form_memory_size = 6 * 1024 * 1024

    CSRFProtect(app)
    manager = LoginManager(app)

    @manager.user_loader
    def load(uid):
        user = db.get(User, UUID(uid))
        return user if user and user.is_active else None

    app.register_blueprint(directory.bp)
    app.register_blueprint(admin.bp)
    commands.register(app)
    app.jinja_env.filters.update(fa=fa, jalali=jalali)
    app.jinja_env.globals.update(
        ancestors=ancestors, unit_choices=unit_choices, icon_for=icon_for, link=link
    )

    @app.after_request
    def headers(response):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.endpoint != "static":
            response.headers["Cache-Control"] = "no-store"
        return response

    def error(exc):
        return render_template("error.html", code=exc.code), exc.code

    for code in (400, 403, 404, 405, 413, 429, 500):
        app.register_error_handler(code, error)
    return app


def link(**changes):
    args = {
        k: v for k, v in request.args.items() if k in ("q", "page", "scope", "view")
    }
    return url_for(request.endpoint, **(request.view_args or {}), **(args | changes))


def icon_for(name):
    for idx, (word, icon) in enumerate(
        [
            ("انسانی", "users"),
            ("فناوری", "monitor"),
            ("مالی", "wallet"),
            ("بازاریابی", "megaphone"),
            ("فروش", "chart-no-axes-combined"),
            ("حقوقی", "scale"),
            ("پشتیبانی", "headset"),
            ("امنیت", "shield-check"),
            ("حراست", "shield-check"),
            ("آموزش", "graduation-cap"),
            ("تدارکات", "truck"),
            ("شبکه", "network"),
            ("مدیریت", "briefcase-business"),
            ("توسعه", "code-xml"),
            ("فنی", "wrench"),
            ("تولید", "factory"),
            ("حساب", "banknote"),
            ("روابط", "megaphone"),
            ("دبیر", "files"),
            ("انبار", "boxes"),
        ]
    ):
        if word in name:
            return icon, idx % 6
    return "landmark", sum(map(ord, name)) % 6
