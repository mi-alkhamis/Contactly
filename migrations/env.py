from alembic import context

from app import create_app
from app.models import Base

engine = context.config.attributes.get("engine")
if engine is None:
    engine = create_app().extensions["engine"]
with engine.connect() as conn:
    context.configure(
        connection=conn, target_metadata=Base.metadata, render_as_batch=True
    )
    with context.begin_transaction():
        context.run_migrations()
