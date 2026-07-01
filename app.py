import os
import uuid

from dotenv import load_dotenv
from flask import Flask, jsonify, request
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

import audit_log
from labels import get_label
from scoring import score_and_classify
from signals.llm_signal import get_llm_score
from signals.stylometric_signal import get_stylometric_score

load_dotenv()

app = Flask(__name__)

# Rate limiting: 10/minute reflects realistic usage for a single creator
# submitting their own work (a writer isn't submitting a new piece every few
# seconds); 100/day is generous for someone submitting multiple drafts or
# chapters across a day while still bounding the total load a single account
# can place on the system. See README for full reasoning.
limiter = Limiter(
    get_remote_address,
    app=app,
    default_limits=[],
    storage_uri="memory://",
)


@app.route("/submit", methods=["POST"])
@limiter.limit("10 per minute;100 per day")
def submit():
    body = request.get_json(silent=True) or {}
    text = body.get("text")
    creator_id = body.get("creator_id")

    if not text or not creator_id:
        return jsonify({"error": "Both 'text' and 'creator_id' are required."}), 400

    content_id = str(uuid.uuid4())

    llm_result = get_llm_score(text)
    stylometric_result = get_stylometric_score(text)

    confidence, attribution = score_and_classify(
        llm_result["llm_score"], stylometric_result["stylometric_score"]
    )
    label = get_label(confidence, attribution)

    audit_log.log_classification(
        content_id=content_id,
        creator_id=creator_id,
        llm_score=llm_result["llm_score"],
        stylometric_score=stylometric_result["stylometric_score"],
        confidence=confidence,
        attribution=attribution,
        label=label,
    )

    return jsonify({
        "content_id": content_id,
        "attribution": attribution,
        "confidence": confidence,
        "label": label,
        "signals": {
            "llm_score": llm_result["llm_score"],
            "llm_reasoning": llm_result["llm_reasoning"],
            "stylometric_score": stylometric_result["stylometric_score"],
            "stylometric_components": stylometric_result["components"],
        },
    })


@app.route("/appeal", methods=["POST"])
def appeal():
    body = request.get_json(silent=True) or {}
    content_id = body.get("content_id")
    creator_reasoning = body.get("creator_reasoning")

    if not content_id or not creator_reasoning:
        return jsonify({"error": "Both 'content_id' and 'creator_reasoning' are required."}), 400

    entry = audit_log.log_appeal(content_id, creator_reasoning)
    if entry is None:
        return jsonify({"error": f"No classification found for content_id '{content_id}'."}), 404

    return jsonify({
        "content_id": content_id,
        "status": "under_review",
        "message": "Appeal received.",
    })


@app.route("/log", methods=["GET"])
def get_log():
    limit = request.args.get("limit", type=int)
    entries = audit_log.get_entries(limit=limit)
    return jsonify({"entries": entries})


if __name__ == "__main__":
    app.run(debug=True, port=5001)
