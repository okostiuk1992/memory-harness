"""Read how a MemConstruct store routed the target query of a VibeMemBench case."""

import json
import sqlite3
from typing import TypedDict


class Routing(TypedDict):
    scopes: list[str]
    scope_source: str
    classifier: str
    vector_records: int


def routing(db: sqlite3.Connection) -> Routing:
    """Return how the store routed the target query: its labels and the vector records."""
    labels = json.loads(
        db.execute("SELECT labels FROM tasks WHERE id='target'").fetchone()[0]
    )
    event = json.loads(
        db.execute(
            "SELECT result FROM events WHERE task='target' ORDER BY seq DESC LIMIT 1"
        ).fetchone()[0]
    )
    return {
        "scopes": labels["scopes"],
        "scope_source": labels["scope_source"],
        "classifier": labels.get("classifier_override", labels["classifier"]),
        "vector_records": len(event.get("vector_scores", {})),
    }
