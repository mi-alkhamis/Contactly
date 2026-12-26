from pathlib import Path

from flask import current_app, g
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from werkzeug.local import LocalProxy

from .utils import norm, sort_key


def engine_for(path):
    engine = create_engine(
        "sqlite:///" + str(Path(path).resolve()), connect_args={"timeout": 10}
    )

    @event.listens_for(engine, "connect")
    def setup(conn, _):
        conn.execute("PRAGMA foreign_keys=ON")
        conn.create_function("normalize_fa", 1, norm, deterministic=True)
        conn.create_function("sort_fa", 1, sort_key, deterministic=True)

    return engine


def session():
    if "db" not in g:
        g.db = Session(current_app.extensions["engine"])
    return g.db


db = LocalProxy(session)


def close_db(exc):
    if (s := g.pop("db", None)) is not None:
        s.close()
