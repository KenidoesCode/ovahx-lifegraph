from __future__ import annotations

import json

from sqlalchemy import delete

from app import config
from app.models.tables import BiologicalEntity, BiologicalRelationship


def load_reference(session) -> int:
    path = config.REFERENCE / "reference.json"
    if not path.exists():
        raise RuntimeError("Missing reference data: run `make setup`")
    data = json.loads(path.read_text(encoding="utf-8"))
    session.execute(delete(BiologicalRelationship))
    session.execute(delete(BiologicalEntity))
    session.add_all(BiologicalEntity(**e) for e in data["entities"])
    session.add_all(BiologicalRelationship(**r) for r in data["relationships"])
    return len(data["entities"])
