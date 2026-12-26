"""Local, synthetic, disposable directory benchmark. Run with python -m tests.benchmark."""

from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from alembic import command
from alembic.config import Config
from sqlalchemy import event

from app import create_app

with TemporaryDirectory() as root:
    app = create_app(
        {
            "TESTING": True,
            "DATABASE": str(Path(root) / "bench.db"),
            "SECRET_KEY": "benchmark",
        }
    )
    config = Config("alembic.ini")
    engine = app.extensions["engine"]
    config.attributes["engine"] = engine
    command.upgrade(config, "head")
    r = app.test_cli_runner().invoke(args=["seed-demo", "--size", "10000"])
    if r.exception:
        raise r.exception
    queries = []
    event.listen(engine, "before_cursor_execute", lambda *args: queries.append(1))
    client = app.test_client()
    for url in ["/", "/search?q=رضایی", "/search?q=۲۱۰۱"]:
        client.get(url)
        samples = []
        for _ in range(30):
            queries.clear()
            start = perf_counter()
            assert client.get(url).status_code == 200
            samples.append(round(1000 * (perf_counter() - start)))
        print(
            url,
            "median",
            median(samples),
            "p95",
            sorted(samples)[28],
            "ms",
            len(queries),
            "queries",
            flush=True,
        )
    engine.dispose()
