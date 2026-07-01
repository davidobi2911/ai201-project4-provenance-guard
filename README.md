# Provenance Guard

Provenance Guard is a Flask API that classifies text-based content using multiple heuristic signals, returns an uncertainty-aware transparency label, logs every decision, and lets creators appeal classifications.

The project is intentionally cautious: it does not claim to prove authorship. It produces a confidence score and maps that score to plain-language labels so readers can understand the system's uncertainty.

## Features

- `POST /submit`: accepts text and `creator_id`, runs the detection pipeline, and returns a content ID, attribution result, confidence score, transparency label, and signal details.
- Multi-signal detection pipeline:
  - repetition and burstiness
  - lexical specificity
- Confidence scoring with a wide uncertainty band instead of a binary cutoff at `0.5`.
- Three reader-facing transparency labels.
- `POST /appeal`: lets creators contest a classification and moves content to `under_review`.
- Structured JSONL audit logging for decisions and appeals.
- `GET /log` and `GET /audit/<content_id>` for audit visibility.
- Flask-Limiter rate limiting on `POST /submit`.
- Stretch feature: `GET /analytics` dashboard for detection patterns, appeal rate, and average confidence.

## Architecture

Submission flow: the client sends raw text and a creator ID to `POST /submit`. The API validates the request, runs both detection signals, combines them into a confidence score, generates a transparency label, stores the submission in memory, writes a structured audit entry, and returns the result.

Appeal flow: the creator sends a content ID, creator ID, and reason to `POST /appeal`. The API validates the referenced content, creates an appeal record, changes the content status to `under_review`, writes an appeal audit entry, and returns the appeal status.

```mermaid
flowchart TD
  A[Client] -->|POST /submit: raw text + creator_id| B[Flask API]
  B -->|validated text| C[Detection pipeline]
  C -->|raw text| D[Signal 1: repetition and burstiness]
  C -->|raw text| E[Signal 2: lexical specificity]
  D -->|signal score + explanation| F[Confidence scorer]
  E -->|signal score + explanation| F
  F -->|combined score| G[Transparency label generator]
  G -->|label + confidence + signals| H[Audit log]
  H -->|structured decision event| I[JSON response]

  J[Creator] -->|POST /appeal: content_id + reason| K[Flask API]
  K -->|validated appeal| L[Appeal service]
  L -->|content status: under_review| M[Audit log]
  M -->|structured appeal event| N[JSON response]
```

## Setup

```bash
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
```

The development server runs at:

```text
http://127.0.0.1:5000
```

The `.env` file is ignored by git and can contain:

```env
GROQ_API_KEY=your_key_here
```

The current implementation does not call Groq; the API key is reserved for possible future model-backed signals.

## API

### Submit Content

```bash
curl -s -X POST http://127.0.0.1:5000/submit \
  -H "Content-Type: application/json" \
  -d '{"text": "It is important to understand that technology plays a vital role in today'\''s world. It is important to understand that technology plays a vital role in today'\''s world. It is important to understand that education plays a vital role in today'\''s world. It is important to understand that communication plays a vital role in today'\''s world. It is important to understand that innovation plays a vital role in today'\''s world. In conclusion, many different factors are essential for society overall, and these various aspects are significant for people today.", "creator_id": "test-user-1"}' | python -m json.tool
```

Response shape:

```json
{
  "content_id": "5de1d8d4-7888-4527-8a59-5f291c9a945d",
  "attribution": "ai_high_confidence",
  "confidence": 0.77,
  "label": {
    "category": "ai_high_confidence",
    "text": "High confidence AI-generated. Our system found strong AI-generation signals in this content. This is a probabilistic assessment, not proof, and the creator may appeal."
  },
  "signals": {
    "repetition_burstiness": {
      "score": 0.77
    },
    "lexical_specificity": {
      "score": 0.77
    }
  },
  "status": "classified"
}
```

### Submit Appeal

```bash
curl -s -X POST http://127.0.0.1:5000/appeal \
  -H "Content-Type: application/json" \
  -d '{"content_id": "5de1d8d4-7888-4527-8a59-5f291c9a945d", "creator_id": "test-user-1", "reason": "I wrote this myself and want a human review."}' | python -m json.tool
```

Response shape:

```json
{
  "appeal_id": "83c3f622-308b-40ae-980c-97ba5fcf65cb",
  "content_id": "5de1d8d4-7888-4527-8a59-5f291c9a945d",
  "content_status": "under_review",
  "message": "Appeal received, content marked under review, and appeal added to the audit log.",
  "status": "pending_review"
}
```

### Audit Log

```bash
curl -s http://127.0.0.1:5000/log | python -m json.tool
```

`GET /log` returns recent audit entries:

```json
{
  "entries": [
    {
      "type": "submission_scored",
      "content_id": "8fbcde44-4a7c-4a0e-b25e-1e42acbf3943",
      "creator_id": "human-creator",
      "confidence": 0.13,
      "attribution": "human_high_confidence",
      "status": "classified"
    },
    {
      "type": "submission_scored",
      "content_id": "c5c7ae08-2d1a-4172-9415-a9846d87fb40",
      "creator_id": "ai-creator",
      "confidence": 0.77,
      "attribution": "ai_high_confidence",
      "status": "classified"
    },
    {
      "type": "appeal_created",
      "appeal_id": "83c3f622-308b-40ae-980c-97ba5fcf65cb",
      "content_id": "c5c7ae08-2d1a-4172-9415-a9846d87fb40",
      "creator_id": "ai-creator",
      "appeal_status": "pending_review",
      "content_status": "under_review"
    }
  ]
}
```

Runtime audit entries are written to `audit_log.jsonl`, which is ignored by git.

### Analytics Dashboard

Open the dashboard in a browser after generating a few submissions:

```text
http://127.0.0.1:5000/analytics
```

This stretch feature shows:

- total submissions
- total appeals
- appeal rate
- average confidence
- counts for each attribution label
- recent audit events

## Detection Signals

### Signal 1: Repetition and Burstiness

This signal measures sentence rhythm and repeated phrasing. It splits the content into sentences, tokenizes words, estimates sentence-length variation, and counts repeated two-word and three-word phrases.

The reason for this signal is that many AI-generated passages have a smooth, balanced rhythm and reuse similar structural patterns. Human writing often has more uneven pacing, especially when it includes concrete events, revisions, or personal detail.

Blind spot: this signal can misread intentionally repetitive human writing, such as poetry, speeches, or stylized essays. It can also miss AI text that was prompted to vary sentence length.

Output shape:

```json
{
  "name": "repetition_burstiness",
  "score": 0.77,
  "features": {
    "sentence_length_variance": 0.13,
    "repeated_phrase_ratio": 0.54,
    "sentence_count": 6
  },
  "explanation": "Sentence lengths are relatively uniform and repeated phrasing appears across the text."
}
```

### Signal 2: Lexical Specificity

This signal measures whether the text uses specific, varied vocabulary or broad generic wording. It uses unique word ratio, generic word or phrase ratio, and content-word ratio.

The reason for this signal is that unguided AI writing often leans on broad phrases like `it is important`, `overall`, and `many different factors`. Human writing about familiar material often includes more concrete nouns, local details, and varied word choice.

Blind spot: this signal can misread simple human writing as AI-like, especially beginner writing, accessibility-focused prose, or five-paragraph essays. It can also under-score AI text if the prompt includes detailed facts and concrete examples.

Output shape:

```json
{
  "name": "lexical_specificity",
  "score": 0.77,
  "features": {
    "unique_word_ratio": 0.37,
    "generic_word_ratio": 0.22,
    "content_word_ratio": 0.18
  },
  "explanation": "The vocabulary is generic and has limited topic-specific detail."
}
```

## Confidence Scoring

The confidence score is the system's confidence that the text is AI-generated. It is not a scientifically calibrated probability; it is a transparent project score built from deterministic heuristics.

Formula:

```text
raw_score = (0.55 * repetition_burstiness.score) + (0.45 * lexical_specificity.score)
```

Adjustments:

- Text under `80` words is pulled 20% toward `0.50`, because short text is harder to classify.
- If the two signal scores differ by more than `0.35`, the score is pulled 15% toward `0.50`, because the signals disagree.
- The final score is clamped to `0.0-1.0` and rounded to two decimals.

Thresholds:

- `0.00-0.25`: `human_high_confidence`
- `0.26-0.74`: `uncertain`
- `0.75-1.00`: `ai_high_confidence`

I chose a wide uncertainty band because false positives are costly. A score like `0.51` or `0.60` should not produce an accusation; it should tell the reader the system saw mixed evidence. If this were deployed for real, I would replace these hand-tuned heuristics with a validated evaluation set, calibration curves, and periodic bias testing across genre, dialect, and language background.

Example high-confidence case from testing:

```text
Input style: repetitive generic prose using phrases like "It is important to understand..." and "plays a vital role..."
Confidence: 0.77
Label: ai_high_confidence
```

Example lower-confidence case from testing:

```text
Input style: short descriptive paragraph about a sunset and quiet neighborhood.
Confidence: 0.41
Label: uncertain
```

The different scores show that the system is not returning a constant value or flipping only at `0.5`.

## Transparency Labels

High-confidence AI:

```text
High confidence AI-generated. Our system found strong AI-generation signals in this content. This is a probabilistic assessment, not proof, and the creator may appeal.
```

High-confidence human:

```text
High confidence human-written. Our system found strong human-writing signals in this content. This is a probabilistic assessment, not proof.
```

Uncertain:

```text
Origin uncertain. This content has mixed signals, so we cannot confidently determine whether it was written by a person or generated with AI.
```

## Appeals Workflow

Creators can appeal a classification by sending:

- `content_id`
- `creator_id`
- `reason`
- optional `contact`
- optional `supporting_context`

When an appeal is received, the system:

- verifies that the content exists
- creates an `appeal_id`
- changes the content status to `under_review`
- stores the appeal in memory
- writes an `appeal_created` audit event
- leaves the original score, signal outputs, and label intact

This design preserves the original decision while making the classification contestable.

## Rate Limiting

`POST /submit` is limited to:

```text
10 requests per minute per client IP
```

I chose this limit because the submission endpoint runs the detection pipeline and writes audit records. Ten requests per minute is enough for manual testing and a demo, but low enough to catch accidental loops or basic abuse.

The app also has a default limit of `60 requests per minute` for other routes.

Verification result:

```text
rate_statuses = [200, 200, 200, 200, 200, 200, 200, 200, 200, 200, 429]
```

The 11th `POST /submit` request from the same test IP returned `429`.

## Stretch Feature: Analytics Dashboard

I completed the analytics dashboard stretch feature. The dashboard is available at `GET /analytics` and derives its metrics from the existing structured audit log.

It shows detection patterns by counting `human_high_confidence`, `uncertain`, and `ai_high_confidence` classifications. It also shows appeal rate and average confidence as an additional metric. I chose this stretch feature because it builds directly on the audit log and helps explain how the classifier is behaving over time.

## Known Limitations

Repetitive poetry is a likely false positive. A human poem may repeat phrases, use short lines, and rely on simple vocabulary for artistic effect. Those exact properties increase the repetition score and can reduce lexical specificity, so the system may push the confidence score toward AI even when the author is human.

Highly polished student essays are another weak case. Formulaic transition phrases such as `in conclusion` and `it is important` can increase the generic-language score. That is why the uncertainty band is intentionally wide.

The system also has no access to provenance evidence such as draft history, keystroke history, document metadata, or creator verification. It only analyzes the final text.

## Spec Reflection

The spec helped most by forcing the response shapes and thresholds to be clear before implementation. Because `planning.md` already defined signal outputs, label thresholds, appeal status changes, and audit event types, the Flask routes could be built against a concrete contract instead of inventing behavior route by route.

One implementation detail diverged from the original plan: the API uses `content_id` as the primary identifier, while parts of the planning document used `submission_id`. I kept `content_id` because the milestone instructions emphasized that field for appeals. The appeal endpoint accepts either `content_id` or `submission_id` for compatibility, but responses use `content_id`.

Another adjustment was tuning the repetition signal. The first version over-scored normal sentence uniformity, causing a human-like sample to stay uncertain. I changed the uniformity calculation so varied human prose can reach the high-confidence human band while repetitive generic prose still reaches the high-confidence AI band.

## AI Usage

1. I used AI to help think through architecture tradeoffs, especially how the detection signals should connect to confidence scoring, labels, appeals, and audit logging. This helped me make the system less binary and more focused on uncertainty, false positives, and creator appeals.

2. I used AI to improve and debug the system during testing. It helped me test edge cases, spot issues in the scoring behavior, and revise the repetition signal after the first version made human writing look too uncertain.

## Portfolio Walkthrough

I cannot record a screen-and-audio walkthrough from this environment. Use this short script to record one locally with your terminal and editor visible.

Suggested recording flow:

1. Show `planning.md` and briefly explain the two flows: submission and appeal.
2. Start the app:

```bash
.venv/bin/python app.py
```

3. Submit one AI-like sample to `/submit` and point out:
   - `content_id`
   - `confidence`
   - `label.category`
   - both signal scores
4. Submit or mention the lower-confidence sample and explain the uncertainty band.
5. Submit an appeal using the `content_id` and show `content_status: under_review`.
6. Open `/log` and show at least three structured entries, including one appeal.
7. Mention rate limiting: `POST /submit` allows 10 requests per minute and returns `429` after the limit.

Keep the walkthrough to about two minutes. The main design points to say out loud are: multi-signal detection, uncertainty-aware labels, contestability through appeals, and structured auditability.
