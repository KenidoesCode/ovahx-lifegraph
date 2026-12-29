"""Erase application records and reload reference data. The pseudonym key is kept."""
from __future__ import annotations

from app.database import Base, engine, init_db, session_scope
from app.services.reference import load_reference
from app.services.graph import builder


def initialise() -> None:
    init_db()
    with session_scope() as s:
        load_reference(s)
        builder.rebuild(s)


def reset_database() -> None:
    init_db()
    Base.metadata.drop_all(engine())
    initialise()
