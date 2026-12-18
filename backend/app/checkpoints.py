"""Where LangGraph saves the prep graph's state after every step.

Postgres in production (the same Supabase database), SQLite next to the local database otherwise.
Saved state is what lets a prep pause for the user's review and resume later, and lets "Try again"
continue from the step that failed instead of starting over.
"""
import re
import sqlite3
from functools import lru_cache
from pathlib import Path

from langgraph.checkpoint.base import BaseCheckpointSaver

from .config import get_settings


@lru_cache
def get_checkpointer() -> BaseCheckpointSaver:
    url = get_settings().database_url
    if url.startswith("sqlite"):
        from langgraph.checkpoint.sqlite import SqliteSaver

        db_path = url.split(":///", 1)[1] if ":///" in url else ""
        path = Path(db_path).with_name(Path(db_path).stem + "-graph.db") if db_path else ":memory:"
        saver = SqliteSaver(sqlite3.connect(str(path), check_same_thread=False))
    else:
        from langgraph.checkpoint.postgres import PostgresSaver
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool

        conninfo = re.sub(r"^postgres(ql)?\+\w+://", "postgresql://", url)
        pool = ConnectionPool(
            conninfo,
            min_size=1,
            max_size=4,
            max_idle=240,  # drop idle connections before Supabase's pooler does
            check=ConnectionPool.check_connection,
            # No prepared statements, so it also works through a transaction-mode pooler
            kwargs={"autocommit": True, "prepare_threshold": None, "row_factory": dict_row},
            open=True,
        )
        saver = PostgresSaver(pool)
    saver.setup()  # creates its tables the first time
    return saver
