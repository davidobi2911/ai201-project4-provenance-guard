from __future__ import annotations

import json
import math
import re
import uuid
from collections import Counter
from datetime import datetime, timezone
from html import escape
from pathlib import Path
from typing import Any

from flask import Flask, jsonify, request
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address


app = Flask(__name__)
limiter = Limiter(
    get_remote_address,
    app=app,
    default_limits=["60 per minute"],
    storage_uri="memory://",
)

AUDIT_LOG_PATH = Path("audit_log.jsonl")
SUBMISSIONS: dict[str, dict[str, Any]] = {}
APPEALS: dict[str, dict[str, Any]] = {}
GENERIC_TERMS = {
    "important",
    "various",
    "many",
    "overall",
    "essential",
    "significant",
    "different",
    "several",
    "things",
    "aspects",
    "factors",
    "people",
    "society",
    "today",
    "clearly",
    "generally",
}
GENERIC_PHRASES = {
    "in conclusion",
    "it is important",
    "it is essential",
    "plays a vital role",
    "in today's world",
}


def utc_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def tokenize_words(text: str) -> list[str]:
    return re.findall(r"[a-zA-Z']+", text.lower())


def split_sentences(text: str) -> list[str]:
    return [sentence.strip() for sentence in re.split(r"[.!?]+", text) if sentence.strip()]


def clamp(value: float, minimum: float = 0.0, maximum: float = 1.0) -> float:
    return max(minimum, min(maximum, value))


def phrase_repetition_ratio(words: list[str], n: int) -> float:
    if len(words) < n:
        return 0.0

    phrases = [tuple(words[index : index + n]) for index in range(len(words) - n + 1)]
    counts = Counter(phrases)
    repeated_instances = sum(count - 1 for count in counts.values() if count > 1)
    return repeated_instances / len(phrases)


def normalized_sentence_variance(sentence_lengths: list[int]) -> float:
    if len(sentence_lengths) < 2:
        return 0.0

    mean_length = sum(sentence_lengths) / len(sentence_lengths)
    if mean_length == 0:
        return 0.0

    variance = sum((length - mean_length) ** 2 for length in sentence_lengths) / len(
        sentence_lengths
    )
    coefficient_of_variation = math.sqrt(variance) / mean_length
    return clamp(coefficient_of_variation)


def analyze_repetition_burstiness(text: str) -> dict[str, Any]:
    sentences = split_sentences(text)
    words = tokenize_words(text)
    sentence_lengths = [len(tokenize_words(sentence)) for sentence in sentences]

    bigram_repetition = phrase_repetition_ratio(words, 2)
    trigram_repetition = phrase_repetition_ratio(words, 3)
    repeated_phrase_ratio = clamp((bigram_repetition + trigram_repetition) / 2)
    sentence_length_variance = normalized_sentence_variance(sentence_lengths)

    if len(sentences) < 3:
        return {
            "name": "repetition_burstiness",
            "score": 0.5,
            "features": {
                "sentence_length_variance": round(sentence_length_variance, 2),
                "repeated_phrase_ratio": round(repeated_phrase_ratio, 2),
                "sentence_count": len(sentences),
            },
            "explanation": "The text has too few sentences for a strong rhythm judgment.",
        }

    uniformity_score = clamp((0.35 - sentence_length_variance) / 0.35)
    repetition_score = clamp(repeated_phrase_ratio * 5)
    score = clamp((0.65 * uniformity_score) + (0.35 * repetition_score))

    if score >= 0.7:
        explanation = (
            "Sentence lengths are relatively uniform and repeated phrasing appears "
            "across the text."
        )
    elif score >= 0.45:
        explanation = "The text shows a mixed rhythm with some repeated structure."
    else:
        explanation = "Sentence rhythm varies substantially with limited repeated phrasing."

    return {
        "name": "repetition_burstiness",
        "score": round(score, 2),
        "features": {
            "sentence_length_variance": round(sentence_length_variance, 2),
            "repeated_phrase_ratio": round(repeated_phrase_ratio, 2),
            "sentence_count": len(sentences),
        },
        "explanation": explanation,
    }


def analyze_lexical_specificity(text: str) -> dict[str, Any]:
    words = tokenize_words(text)
    if not words:
        return {
            "name": "lexical_specificity",
            "score": 0.5,
            "features": {
                "unique_word_ratio": 0.0,
                "generic_word_ratio": 0.0,
                "content_word_ratio": 0.0,
            },
            "explanation": "The text has no analyzable words for vocabulary specificity.",
        }

    unique_word_ratio = len(set(words)) / len(words)
    generic_word_hits = sum(1 for word in words if word in GENERIC_TERMS)
    lowered_text = text.lower()
    generic_phrase_hits = sum(1 for phrase in GENERIC_PHRASES if phrase in lowered_text)
    generic_word_ratio = (generic_word_hits + generic_phrase_hits) / len(words)
    content_words = [
        word for word in words if len(word) >= 7 and word not in GENERIC_TERMS
    ]
    content_word_ratio = len(content_words) / len(words)

    generic_score = clamp(generic_word_ratio * 5)
    low_specificity_score = 1 - clamp((unique_word_ratio * 0.55) + content_word_ratio)
    score = clamp((0.60 * low_specificity_score) + (0.40 * generic_score))

    if len(words) < 20:
        score = 0.5 + ((score - 0.5) * 0.5)
        explanation = "The text is short, so vocabulary specificity is uncertain."
    elif score >= 0.7:
        explanation = "The vocabulary is generic and has limited topic-specific detail."
    elif score >= 0.45:
        explanation = "The vocabulary has some specificity but also uses broad wording."
    else:
        explanation = "The vocabulary is varied and includes more specific wording."

    return {
        "name": "lexical_specificity",
        "score": round(score, 2),
        "features": {
            "unique_word_ratio": round(unique_word_ratio, 2),
            "generic_word_ratio": round(generic_word_ratio, 2),
            "content_word_ratio": round(content_word_ratio, 2),
        },
        "explanation": explanation,
    }


def confidence_from_signals(
    repetition_signal: dict[str, Any],
    lexical_signal: dict[str, Any],
    text: str,
) -> float:
    raw_score = (0.55 * repetition_signal["score"]) + (0.45 * lexical_signal["score"])
    word_count = len(tokenize_words(text))
    if word_count < 80:
        raw_score = 0.5 + ((raw_score - 0.5) * 0.8)

    if abs(repetition_signal["score"] - lexical_signal["score"]) > 0.35:
        raw_score = 0.5 + ((raw_score - 0.5) * 0.85)

    return round(clamp(raw_score), 2)


def attribution_from_confidence(score: float) -> str:
    if score >= 0.75:
        return "ai_high_confidence"
    if score <= 0.25:
        return "human_high_confidence"
    return "uncertain"


def label_from_confidence(score: float) -> dict[str, str]:
    attribution = attribution_from_confidence(score)
    if attribution == "ai_high_confidence":
        return {
            "category": attribution,
            "text": (
                "High confidence AI-generated. Our system found strong "
                "AI-generation signals in this content. This is a probabilistic "
                "assessment, not proof, and the creator may appeal."
            ),
        }
    if attribution == "human_high_confidence":
        return {
            "category": attribution,
            "text": (
                "High confidence human-written. Our system found strong "
                "human-writing signals in this content. This is a probabilistic "
                "assessment, not proof."
            ),
        }
    return {
        "category": attribution,
        "text": (
            "Origin uncertain. This content has mixed signals, so we cannot "
            "confidently determine whether it was written by a person or "
            "generated with AI."
        ),
    }


def append_audit_entry(entry: dict[str, Any]) -> None:
    entry.setdefault("event_id", str(uuid.uuid4()))
    with AUDIT_LOG_PATH.open("a", encoding="utf-8") as log_file:
        log_file.write(json.dumps(entry, sort_keys=True) + "\n")


def get_log(limit: int = 25) -> list[dict[str, Any]]:
    if not AUDIT_LOG_PATH.exists():
        return []

    entries = []
    with AUDIT_LOG_PATH.open("r", encoding="utf-8") as log_file:
        for line in log_file:
            line = line.strip()
            if not line:
                continue
            entries.append(json.loads(line))

    return entries[-limit:]


def calculate_analytics(entries: list[dict[str, Any]]) -> dict[str, Any]:
    submissions = [entry for entry in entries if entry.get("type") == "submission_scored"]
    appeals = [entry for entry in entries if entry.get("type") == "appeal_created"]
    label_counts = {
        "human_high_confidence": 0,
        "uncertain": 0,
        "ai_high_confidence": 0,
    }
    confidence_values = []

    for submission in submissions:
        attribution = submission.get("attribution")
        if attribution in label_counts:
            label_counts[attribution] += 1
        confidence = submission.get("confidence")
        if isinstance(confidence, int | float):
            confidence_values.append(float(confidence))

    total_submissions = len(submissions)
    total_appeals = len(appeals)
    appeal_rate = total_appeals / total_submissions if total_submissions else 0.0
    average_confidence = (
        sum(confidence_values) / len(confidence_values) if confidence_values else 0.0
    )

    return {
        "total_submissions": total_submissions,
        "total_appeals": total_appeals,
        "appeal_rate": round(appeal_rate, 2),
        "average_confidence": round(average_confidence, 2),
        "label_counts": label_counts,
        "recent_events": entries[-8:],
    }


def render_analytics_dashboard(metrics: dict[str, Any]) -> str:
    label_rows = "\n".join(
        f"<tr><td>{escape(label)}</td><td>{count}</td></tr>"
        for label, count in metrics["label_counts"].items()
    )
    event_rows = "\n".join(
        (
            "<tr>"
            f"<td>{escape(str(event.get('timestamp', '')))}</td>"
            f"<td>{escape(str(event.get('type', '')))}</td>"
            f"<td>{escape(str(event.get('content_id', '')))}</td>"
            f"<td>{escape(str(event.get('attribution', event.get('appeal_status', ''))))}</td>"
            "</tr>"
        )
        for event in metrics["recent_events"]
    )

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Provenance Guard Analytics</title>
  <style>
    body {{
      margin: 0;
      font-family: Arial, sans-serif;
      color: #1f2933;
      background: #f5f7fa;
    }}
    main {{
      max-width: 980px;
      margin: 0 auto;
      padding: 32px 20px;
    }}
    h1 {{
      margin: 0 0 20px;
      font-size: 28px;
    }}
    .metrics {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
      gap: 12px;
      margin-bottom: 28px;
    }}
    .metric {{
      background: #ffffff;
      border: 1px solid #d9e2ec;
      border-radius: 8px;
      padding: 16px;
    }}
    .metric span {{
      display: block;
      color: #52606d;
      font-size: 13px;
      margin-bottom: 8px;
    }}
    .metric strong {{
      font-size: 26px;
    }}
    section {{
      margin-top: 24px;
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      background: #ffffff;
      border: 1px solid #d9e2ec;
    }}
    th, td {{
      text-align: left;
      padding: 10px 12px;
      border-bottom: 1px solid #d9e2ec;
      font-size: 14px;
      vertical-align: top;
    }}
    th {{
      background: #edf2f7;
    }}
  </style>
</head>
<body>
  <main>
    <h1>Provenance Guard Analytics</h1>
    <div class="metrics">
      <div class="metric"><span>Total submissions</span><strong>{metrics["total_submissions"]}</strong></div>
      <div class="metric"><span>Total appeals</span><strong>{metrics["total_appeals"]}</strong></div>
      <div class="metric"><span>Appeal rate</span><strong>{metrics["appeal_rate"]:.0%}</strong></div>
      <div class="metric"><span>Average confidence</span><strong>{metrics["average_confidence"]:.2f}</strong></div>
    </div>

    <section>
      <h2>Detection Patterns</h2>
      <table>
        <thead><tr><th>Attribution label</th><th>Count</th></tr></thead>
        <tbody>{label_rows}</tbody>
      </table>
    </section>

    <section>
      <h2>Recent Audit Events</h2>
      <table>
        <thead><tr><th>Timestamp</th><th>Event</th><th>Content ID</th><th>Result</th></tr></thead>
        <tbody>{event_rows}</tbody>
      </table>
    </section>
  </main>
</body>
</html>"""


@app.get("/health")
def health() -> tuple[Any, int]:
    return jsonify({"status": "ok"}), 200


@app.post("/submit")
@limiter.limit("10 per minute")
def submit() -> tuple[Any, int]:
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Request body must be valid JSON."}), 400

    text = payload.get("text")
    creator_id = payload.get("creator_id")
    if not isinstance(text, str) or not text.strip():
        return jsonify({"error": "Field 'text' is required and must be a non-empty string."}), 400
    if not isinstance(creator_id, str) or not creator_id.strip():
        return (
            jsonify(
                {
                    "error": (
                        "Field 'creator_id' is required and must be a non-empty "
                        "string."
                    )
                }
            ),
            400,
        )

    content_id = str(uuid.uuid4())
    timestamp = utc_timestamp()
    repetition_signal = analyze_repetition_burstiness(text)
    lexical_signal = analyze_lexical_specificity(text)
    confidence = confidence_from_signals(repetition_signal, lexical_signal, text)
    attribution = attribution_from_confidence(confidence)
    label = label_from_confidence(confidence)
    signals = {
        repetition_signal["name"]: repetition_signal,
        lexical_signal["name"]: lexical_signal,
    }

    submission = {
        "content_id": content_id,
        "creator_id": creator_id,
        "text": text,
        "status": "classified",
        "timestamp": timestamp,
        "attribution": attribution,
        "confidence": confidence,
        "label": label,
        "signals": signals,
    }
    SUBMISSIONS[content_id] = submission

    append_audit_entry(
        {
            "type": "submission_scored",
            "content_id": content_id,
            "creator_id": creator_id,
            "timestamp": timestamp,
            "attribution": attribution,
            "confidence": confidence,
            "label": label,
            "signals": {
                repetition_signal["name"]: {
                    "score": repetition_signal["score"],
                    "features": repetition_signal["features"],
                },
                lexical_signal["name"]: {
                    "score": lexical_signal["score"],
                    "features": lexical_signal["features"],
                },
            },
            "status": "classified",
        }
    )

    return (
        jsonify(
            {
                "content_id": content_id,
                "attribution": attribution,
                "confidence": confidence,
                "label": label,
                "signals": signals,
                "status": "classified",
            }
        ),
        200,
    )


@app.post("/appeal")
def appeal() -> tuple[Any, int]:
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Request body must be valid JSON."}), 400

    content_id = payload.get("content_id") or payload.get("submission_id")
    creator_id = payload.get("creator_id")
    reason = payload.get("reason")
    contact = payload.get("contact")
    supporting_context = payload.get("supporting_context")

    if not isinstance(content_id, str) or not content_id.strip():
        return (
            jsonify(
                {
                    "error": (
                        "Field 'content_id' is required and must be a non-empty "
                        "string."
                    )
                }
            ),
            400,
        )
    if content_id not in SUBMISSIONS:
        return jsonify({"error": "No submission exists for the provided content_id."}), 404
    if not isinstance(creator_id, str) or not creator_id.strip():
        return (
            jsonify(
                {
                    "error": (
                        "Field 'creator_id' is required and must be a non-empty "
                        "string."
                    )
                }
            ),
            400,
        )
    if not isinstance(reason, str) or not reason.strip():
        return jsonify({"error": "Field 'reason' is required and must be non-empty."}), 400

    appeal_id = str(uuid.uuid4())
    timestamp = utc_timestamp()
    SUBMISSIONS[content_id]["status"] = "under_review"

    appeal_record = {
        "appeal_id": appeal_id,
        "content_id": content_id,
        "creator_id": creator_id,
        "reason": reason,
        "contact": contact,
        "supporting_context": supporting_context,
        "status": "pending_review",
        "content_status": "under_review",
        "timestamp": timestamp,
    }
    APPEALS[appeal_id] = appeal_record

    append_audit_entry(
        {
            "type": "appeal_created",
            "appeal_id": appeal_id,
            "content_id": content_id,
            "creator_id": creator_id,
            "reason": reason,
            "appeal_status": "pending_review",
            "content_status": "under_review",
            "timestamp": timestamp,
        }
    )

    return (
        jsonify(
            {
                "appeal_id": appeal_id,
                "content_id": content_id,
                "status": "pending_review",
                "content_status": "under_review",
                "message": (
                    "Appeal received, content marked under review, and appeal "
                    "added to the audit log."
                ),
            }
        ),
        200,
    )


@app.get("/submission/<content_id>")
def get_submission(content_id: str) -> tuple[Any, int]:
    submission = SUBMISSIONS.get(content_id)
    if submission is None:
        return jsonify({"error": "No submission exists for the provided content_id."}), 404

    return jsonify({key: value for key, value in submission.items() if key != "text"}), 200


@app.get("/audit/<content_id>")
def get_audit(content_id: str) -> tuple[Any, int]:
    entries = [entry for entry in get_log(limit=1000) if entry.get("content_id") == content_id]
    return jsonify({"content_id": content_id, "entries": entries}), 200


@app.get("/log")
def log() -> tuple[Any, int]:
    return jsonify({"entries": get_log()}), 200


@app.get("/analytics")
def analytics() -> tuple[str, int, dict[str, str]]:
    metrics = calculate_analytics(get_log(limit=1000))
    return render_analytics_dashboard(metrics), 200, {"Content-Type": "text/html"}


if __name__ == "__main__":
    app.run(debug=True)
