"""
Structured, append-only audit log backed by a single JSON file
(audit_log.json). Simple by design for this project's scope — swapping in
SQLite later would only change this module.

Every attribution decision and every appeal is written here. Nothing is ever
mutated in place except the lightweight `status` map used to answer "what's
the current status of this content_id" without scanning the whole log.
"""

import json
import os
import threading
from datetime import datetime, timezone

_LOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "audit_log.json")
_lock = threading.Lock()


def _now():
    return datetime.now(timezone.utc).isoformat()


def _load():
    if not os.path.exists(_LOG_PATH):
        return {"entries": [], "status": {}}
    with open(_LOG_PATH, "r") as f:
        try:
            return json.load(f)
        except json.JSONDecodeError:
            return {"entries": [], "status": {}}


def _save(data):
    with open(_LOG_PATH, "w") as f:
        json.dump(data, f, indent=2)


def log_classification(content_id, creator_id, llm_score, stylometric_score,
                        confidence, attribution, label):
    """Writes a structured entry for a new /submit classification."""
    entry = {
        "type": "classification",
        "content_id": content_id,
        "creator_id": creator_id,
        "timestamp": _now(),
        "llm_score": llm_score,
        "stylometric_score": stylometric_score,
        "confidence": confidence,
        "attribution": attribution,
        "label": label,
        "status": "classified",
    }
    with _lock:
        data = _load()
        data["entries"].append(entry)
        data["status"][content_id] = "classified"
        _save(data)
    return entry


def get_original_entry(content_id):
    """Finds the most recent classification entry for a given content_id."""
    data = _load()
    matches = [
        e for e in data["entries"]
        if e.get("content_id") == content_id and e.get("type") == "classification"
    ]
    return matches[-1] if matches else None


def get_status(content_id):
    data = _load()
    return data["status"].get(content_id)


def log_appeal(content_id, creator_reasoning):
    """
    Writes an appeal entry linked to the original classification, and flips
    the content's status to "under_review". Returns the new entry, or None
    if content_id doesn't match any known classification.
    """
    original = get_original_entry(content_id)
    if original is None:
        return None

    entry = {
        "type": "appeal",
        "content_id": content_id,
        "timestamp": _now(),
        "creator_reasoning": creator_reasoning,
        "linked_decision": {
            "confidence": original["confidence"],
            "attribution": original["attribution"],
            "label": original["label"],
        },
        "status": "under_review",
    }
    with _lock:
        data = _load()
        data["entries"].append(entry)
        data["status"][content_id] = "under_review"
        _save(data)
    return entry


def get_entries(limit=None):
    """Returns log entries, most recent first. If limit is None, returns all."""
    data = _load()
    entries = list(reversed(data["entries"]))
    if limit is not None:
        entries = entries[:limit]
    return entries
