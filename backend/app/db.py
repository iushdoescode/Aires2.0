from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import get_settings

settings = get_settings()
connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
# A remote database costs a network round trip per query, so skip the liveness ping before each
# request and instead recycle connections before the pooler would drop them as idle.
engine = create_engine(settings.database_url, connect_args=connect_args, pool_pre_ping=False, pool_recycle=240)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    from . import models  # noqa: F401  (registers tables)

    Base.metadata.create_all(engine)
    _add_missing_columns()


def _add_missing_columns() -> None:
    """create_all only creates new tables, so add columns introduced after a table existed."""
    from sqlalchemy import inspect, text

    added = {
        "resumes": {"user_id": "VARCHAR(32) REFERENCES users(id)"},
        "prep_plans": {"review_skills": "BOOLEAN NOT NULL DEFAULT FALSE"},
    }
    indexed = {("resumes", "user_id")}
    inspector = inspect(engine)
    with engine.begin() as conn:
        for table, columns in added.items():
            existing = {c["name"] for c in inspector.get_columns(table)}
            for name, ddl in columns.items():
                if name not in existing:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))
                    if (table, name) in indexed:
                        conn.execute(text(f"CREATE INDEX IF NOT EXISTS ix_{table}_{name} ON {table} ({name})"))
