from __future__ import annotations

from contextlib import contextmanager

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app import config


class Base(DeclarativeBase):
    pass


_engine = None
_factory = None


def engine():
    global _engine, _factory
    if _engine is None:
        config.RUNTIME.mkdir(parents=True, exist_ok=True)
        _engine = create_engine(f"sqlite:///{config.DB_PATH}", connect_args={"check_same_thread": False, "timeout": 30})

        @event.listens_for(_engine, "connect")
        def _pragmas(conn, _):
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA journal_mode=WAL")

        _factory = sessionmaker(_engine, expire_on_commit=False)
    return _engine


def dispose():
    global _engine, _factory
    if _engine is not None:
        _engine.dispose()
    _engine = _factory = None


def init_db():
    from app.models import tables  # noqa: F401  (registers mappers)

    Base.metadata.create_all(engine())


@contextmanager
def session_scope():
    engine()
    s: Session = _factory()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()
