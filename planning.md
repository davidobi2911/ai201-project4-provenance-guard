# Provenance Guard Planning

## Milestone 1: Architecture Narrative

Provenance Guard receives a piece of text, evaluates whether it looks AI-generated, produces a transparency label for the user, and records each decision in an audit log. The system must also support appeals so a creator can challenge a label without erasing the original decision history.

## Required Feature Map

The official required features are:

- **Content submission endpoint**: `POST /submit` accepts text-based content and returns an attribution result, confidence score, and transparency label text.
- **Multi-signal detection pipeline**: The detector uses at least two distinct signals. This plan uses repetition/burstiness and lexical specificity.
- **Confidence scoring with uncertainty**: The API returns a score instead of a binary result. Scores near the middle produce an uncertain label, while scores near either end produce high-confidence labels.
- **Transparency label**: The user-facing label has three required variants: high-confidence AI, high-confidence human, and uncertain.
- **Appeals workflow**: Creators can contest a classification. Appeals capture reasoning, are logged beside the original decision, and move content to `under_review`.
- **Rate limiting**: The submission endpoint is rate-limited to reduce abuse and accidental overuse.
- **Audit log**: Every attribution decision and appeal is captured in structured audit entries with signal scores, confidence score, label, and status changes.

The core components are:

- **API layer**: Receives requests, validates required fields, applies rate limits, and returns structured JSON responses.
- **Submission service**: Coordinates the full detection workflow for a submitted text.
- **Signal 1: Repetition and burstiness detector**: Measures sentence-level variation and repeated phrasing.
- **Signal 2: Lexical specificity detector**: Measures how concrete, specific, and varied the vocabulary is.
- **Confidence scorer**: Combines both signal scores into one probability-like confidence score and keeps uncertainty visible.
- **Transparency label generator**: Converts the combined score into user-facing label text and a severity category.
- **Audit log**: Records submissions, signal outputs, labels, appeals, and status changes.
- **Appeal service**: Accepts creator appeals, updates the case status, and records the appeal event.

### Submission Flow

When a user submits text to `POST /submit`, the API layer validates the request body. The required input is the raw text. Optional metadata can include a creator identifier, source, title, or external content ID.

After validation, the API layer passes the raw text and metadata to the submission service. The submission service creates a new submission ID and sends the text to the first detection signal.

Signal 1 evaluates repetition and burstiness. It looks at sentence lengths, repeated words or phrases, and how uniform the structure feels across the text. It returns a numeric signal score plus a short explanation.

The submission service then sends the same raw text to Signal 2. Signal 2 evaluates lexical specificity. It checks whether the text uses concrete, content-specific vocabulary or generic wording. It also looks for vocabulary variety. It returns its own numeric signal score plus a short explanation.

The confidence scorer receives both signal scores. It combines them into a single confidence score from `0.0` to `1.0`, where higher means the text is more likely to be AI-generated. The scorer should not pretend to be certain. When the signals disagree or the text is short, the confidence score should stay closer to the middle and the explanation should mention uncertainty.

The transparency label generator receives the combined score, signal explanations, and uncertainty notes. It produces a label such as:

- `High confidence human-written`
- `Uncertain origin`
- `High confidence AI-generated`

The label text should explain that this is a probabilistic assessment, not proof of authorship.

The audit log records the submission ID, raw score outputs, combined score, generated label, timestamp, metadata, and current status. The API layer then returns the submission ID, confidence score, label, signal summaries, and appeal instructions to the user.

### Appeal Flow

When a creator believes the label is wrong, they submit `POST /appeal` with the submission ID, creator contact or identifier, and an explanation. The API layer validates that the referenced submission exists and that the appeal includes enough information to review.

The appeal service changes the submission status from `completed` to `under_review` and creates a related appeal record with `pending_review` status. It does not delete or overwrite the original score, label, or audit record.

The audit log records the appeal event, including the submission ID, appeal ID, appeal reason, timestamp, and status change. The API returns the appeal ID, current status, and the original submission ID.

## Detection Signal Decisions

### Signal 1: Repetition and Burstiness

This signal measures how much the text varies across sentences and how often words, phrases, or sentence structures repeat.

Human writing often has uneven rhythm. Sentence length, clause structure, and word choice tend to vary naturally, especially in drafts, personal writing, and argumentative work. AI-generated writing can be smoother and more uniform because language models often optimize for fluent continuation and balanced structure.

This signal cannot prove authorship. A careful human writer can produce polished, repetitive, or formulaic text. An AI model can also be prompted to vary its rhythm. Short texts are especially hard to judge because there are not enough sentences to measure reliable variation.

Implementation output:

```json
{
  "name": "repetition_burstiness",
  "score": 0.68,
  "features": {
    "sentence_length_variance": 0.22,
    "repeated_phrase_ratio": 0.18,
    "sentence_count": 8
  },
  "explanation": "Sentence lengths are relatively uniform and repeated phrasing appears across the text."
}
```

The `score` is a float from `0.0` to `1.0`, where higher means more AI-like. The first implementation will split sentences with simple punctuation rules, tokenize words with a lowercase word regex, compare sentence length variance, and count repeated two-word or three-word phrases. If there are fewer than three sentences, the signal should return a cautious score near `0.50` with an explanation that the text is too short for a strong rhythm judgment.

### Signal 2: Lexical Specificity

This signal measures whether the text uses concrete, topic-specific vocabulary instead of broad generic language. It also measures vocabulary variety.

Human writing about familiar material often includes specific names, constraints, examples, terminology, sensory details, or lived context. AI-generated writing can drift toward general claims, safe phrasing, and broad summaries when it lacks grounding or when the prompt is vague.

This signal cannot capture all valid writing styles. A human beginner, a non-native speaker, or someone writing a simple overview may use generic language. An AI system with a detailed prompt or retrieval context may produce highly specific language. This signal can also be biased against short, plain, or accessibility-focused writing.

Implementation output:

```json
{
  "name": "lexical_specificity",
  "score": 0.60,
  "features": {
    "unique_word_ratio": 0.54,
    "generic_word_ratio": 0.12,
    "content_word_ratio": 0.49
  },
  "explanation": "The vocabulary is somewhat generic and has limited topic-specific detail."
}
```

The `score` is a float from `0.0` to `1.0`, where higher means more AI-like. The first implementation will use a small built-in list of generic words and phrases such as `important`, `various`, `many`, `overall`, `in conclusion`, and `it is essential`. It will also estimate specificity from unique word ratio and the share of longer content words. This heuristic intentionally avoids outside model calls so the API can be tested deterministically.

### Combining Signals

The combined confidence score represents confidence that the text is AI-generated. It is not a probability proven by training data; it is a calibrated project score built from deterministic signals.

Initial formula:

```text
raw_score = (0.55 * repetition_burstiness.score) + (0.45 * lexical_specificity.score)
```

Adjustment rules:

- If the text has fewer than `80` words, pull the score 20% toward `0.50` because short content is harder to classify.
- If the two signal scores differ by more than `0.35`, pull the score 15% toward `0.50` because the signals disagree.
- Clamp the final confidence score to the range `0.0` to `1.0` and round to two decimals in API responses.

Example:

```text
repetition_burstiness = 0.68
lexical_specificity = 0.60
raw_score = (0.55 * 0.68) + (0.45 * 0.60) = 0.64
final confidence_score = 0.64
```

## Uncertainty Representation

A confidence score of `0.60` means the system sees more AI-like evidence than human-like evidence, but not enough to make a high-confidence claim. In the product, `0.60` maps to the uncertain label, not a hard accusation. The user-facing explanation should say the content has mixed signals.

Scores are calibrated by keeping the middle band intentionally wide. Because these are heuristic signals rather than a trained classifier, the system should only emit high-confidence labels when both the score and the evidence are strong.

Thresholds:

- `0.00` to `0.25`: `human_high_confidence`
- `0.26` to `0.74`: `uncertain`
- `0.75` to `1.00`: `ai_high_confidence`

Interpretation examples:

- `0.12`: Strongly human-like according to the available signals.
- `0.51`: Essentially uncertain; the signals are balanced.
- `0.60`: Some AI-like signals, but still uncertain.
- `0.95`: Strongly AI-like according to both signals.

## False Positive Scenario

A human creator submits a polished article that uses repeated section structure and generic explanatory wording. Signal 1 rates it as somewhat AI-like because the sentence rhythm is consistent. Signal 2 also rates it as somewhat AI-like because the vocabulary is broad and not very specific.

The confidence scorer should reflect uncertainty instead of returning an aggressive label. If both signals are only moderately high, the combined score should produce `Uncertain origin`, not `High confidence AI-generated`. The label should state that the result is a probabilistic signal and should not be treated as proof.

The response should include an appeal path. The creator can call `POST /appeal` with the submission ID and an explanation. The appeal does not remove the original audit entry. Instead, it adds a new audit event and changes the content status to `under_review`. This protects the creator from silent, irreversible classification while keeping the system accountable.

This scenario affects Milestone 2 decisions:

- Labels must avoid absolute language.
- Confidence thresholds should include a middle uncertainty band.
- Short or mixed-signal submissions should be treated cautiously.
- The appeal endpoint must be available from the first usable API version.
- The audit log must preserve both the original decision and the appeal event.

## Transparency Label Design

The API returns both a machine-readable label category and the exact text that would be displayed to a reader.

### High-Confidence AI

Category: `ai_high_confidence`

Display text:

```text
High confidence AI-generated. Our system found strong AI-generation signals in this content. This is a probabilistic assessment, not proof, and the creator may appeal.
```

Use when `confidence_score >= 0.75`.

### High-Confidence Human

Category: `human_high_confidence`

Display text:

```text
High confidence human-written. Our system found strong human-writing signals in this content. This is a probabilistic assessment, not proof.
```

Use when `confidence_score <= 0.25`.

### Uncertain

Category: `uncertain`

Display text:

```text
Origin uncertain. This content has mixed signals, so we cannot confidently determine whether it was written by a person or generated with AI.
```

Use when `0.26 <= confidence_score <= 0.74`.

## Appeals Workflow

Anyone with the submission ID and creator identifier can submit an appeal. In a real platform, the creator identifier would be authenticated. For this project API, the appeal request must include enough information to connect the appeal to a submission and explain the dispute.

Required appeal fields:

- `submission_id`: The original content decision being contested.
- `creator_id`: The creator or account contesting the decision.
- `reason`: The creator's explanation of why the classification is wrong.

Optional appeal fields:

- `contact`: Email or other contact field for follow-up.
- `supporting_context`: Draft history, prompt disclosure, publication context, or other relevant notes.

When an appeal is received:

- The system verifies the submission exists.
- The system creates an `appeal_id`.
- The content status changes from `completed` to `under_review`.
- The appeal status is set to `pending_review`.
- The original classification, signals, confidence score, and label remain unchanged.
- A structured `appeal_created` audit event is appended beside the original decision events.

A human reviewer opening the appeal queue should see:

- Appeal ID and submission ID.
- Creator ID and contact if provided.
- Current content status and appeal status.
- Original text or a preview.
- Original confidence score and transparency label.
- Signal scores and explanations.
- Creator's appeal reason and supporting context.
- Audit history for the submission.

Automated re-classification is intentionally out of scope for the required feature. The appeal workflow is about contestability, traceability, and changing status to `under_review`.

## Anticipated Edge Cases

- **Repetitive poetry**: A human-written poem may intentionally repeat phrases, use short lines, and rely on simple vocabulary. Signal 1 may score the repetition as AI-like, and Signal 2 may treat the simple vocabulary as generic. The wide uncertainty band should prevent overconfident AI labels for this case.
- **Highly polished student essay**: A human essay that uses a standard five-paragraph structure and transition phrases like `overall`, `in conclusion`, and `it is important` may look generic. The lexical specificity signal may score it as AI-like even when it is human-written.
- **AI text with detailed prompting**: AI-generated text based on a detailed prompt may include names, concrete examples, and varied sentence structure. Both signals may score it as human-like because the heuristics do not inspect provenance or drafting history.
- **Very short content**: A title, caption, haiku, or two-sentence excerpt does not provide enough evidence for stable rhythm or vocabulary analysis. The scoring logic should pull short-text results toward `0.50` and explain the uncertainty.

## API Surface

### `POST /submit`

Accepts a text submission and returns a transparency label.

Request body:

```json
{
  "text": "Text to evaluate",
  "creator_id": "optional creator identifier",
  "title": "optional title",
  "source": "optional source or platform",
  "external_id": "optional external content ID"
}
```

Response body:

```json
{
  "submission_id": "sub_123",
  "status": "completed",
  "confidence_score": 0.64,
  "attribution_result": "uncertain",
  "label": {
    "category": "uncertain",
    "text": "Origin uncertain",
    "explanation": "This content has mixed signals. We cannot confidently determine whether it was written by a person or generated with AI."
  },
  "signals": {
    "repetition_burstiness": {
      "score": 0.68,
      "explanation": "Sentence structure is relatively uniform with repeated phrasing."
    },
    "lexical_specificity": {
      "score": 0.60,
      "explanation": "Vocabulary is somewhat generic for the topic."
    }
  },
  "appeal": {
    "endpoint": "/appeal",
    "required_fields": ["submission_id", "creator_id", "reason"]
  }
}
```

### `POST /appeal`

Accepts a creator appeal for an existing submission.

Request body:

```json
{
  "submission_id": "sub_123",
  "creator_id": "creator_456",
  "reason": "I wrote this myself and can provide drafts or context.",
  "contact": "optional contact info"
}
```

Response body:

```json
{
  "appeal_id": "app_789",
  "submission_id": "sub_123",
  "status": "pending_review",
  "content_status": "under_review",
  "message": "Appeal received, content marked under review, and appeal added to the audit log."
}
```

### `GET /submission/<submission_id>`

Returns the stored result for a submission.

Response body:

```json
{
  "submission_id": "sub_123",
  "status": "under_review",
  "confidence_score": 0.64,
  "attribution_result": "uncertain",
  "label": {
    "category": "uncertain",
    "text": "Origin uncertain"
  },
  "created_at": "2026-06-30T20:30:00Z"
}
```

### `GET /audit/<submission_id>`

Returns the audit trail for a submission.

Response body:

```json
{
  "submission_id": "sub_123",
  "events": [
    {
      "type": "submission_scored",
      "timestamp": "2026-06-30T20:30:00Z",
      "details": {
        "confidence_score": 0.64,
        "attribution_result": "uncertain",
        "label": "Origin uncertain"
      }
    },
    {
      "type": "appeal_created",
      "timestamp": "2026-06-30T20:35:00Z",
      "details": {
        "appeal_id": "app_789",
        "appeal_status": "pending_review",
        "content_status": "under_review"
      }
    }
  ]
}
```

### `GET /health`

Returns a minimal health check for deployment and local testing.

Response body:

```json
{
  "status": "ok"
}
```

### `GET /log`

Returns recent structured audit log entries. This supports the required project documentation by making at least three audit entries visible during testing.

Response body:

```json
{
  "events": [
    {
      "type": "submission_received",
      "submission_id": "sub_123",
      "timestamp": "2026-06-30T20:30:00Z"
    },
    {
      "type": "submission_scored",
      "submission_id": "sub_123",
      "timestamp": "2026-06-30T20:30:01Z"
    },
    {
      "type": "appeal_created",
      "submission_id": "sub_123",
      "appeal_id": "app_789",
      "timestamp": "2026-06-30T20:35:00Z"
    }
  ]
}
```

## Architecture

The submission flow starts at `POST /submit`, where the API validates raw text and metadata, sends the text through both detection signals, combines the signal outputs into a confidence score, generates a transparency label, writes structured audit events, and returns the result. The appeal flow starts at `POST /appeal`, where the API validates the submission ID and creator reasoning, marks the content `under_review`, writes an appeal audit event, and returns the appeal status.

```mermaid
flowchart TD
  A[Client] -->|POST /submit: raw text + metadata| B[API layer]
  B -->|validated text| C[Submission service]
  C -->|raw text| D[Signal 1: repetition and burstiness]
  D -->|signal score + explanation| F[Confidence scorer]
  C -->|raw text| E[Signal 2: lexical specificity]
  E -->|signal score + explanation| F
  F -->|combined score + uncertainty notes| G[Transparency label generator]
  G -->|label category + label text| H[Audit log]
  F -->|signal scores + combined score| H
  H -->|recorded submission event| I[API response]
  I -->|submission ID + score + label + appeal instructions| A

  A2[Creator] -->|POST /appeal: submission ID + reason| B2[API layer]
  B2 -->|validated appeal request| C2[Appeal service]
  C2 -->|appeal status: pending_review; content status: under_review| H2[Audit log]
  H2 -->|recorded appeal event| I2[API response]
  I2 -->|appeal ID + status| A2
```

## Threshold Summary

Initial label thresholds:

- `0.00` to `0.25`: `High confidence human-written`
- `0.26` to `0.74`: `Uncertain origin`
- `0.75` to `1.00`: `High confidence AI-generated`

These thresholds should be treated as product defaults, not scientific truth. They should be revisited after testing against known human-written and AI-generated examples. A score like `0.51` should land in the uncertainty band, while a score like `0.95` should produce the high-confidence AI label.

## Rate Limiting Plan

Initial submission limit: `10 submissions per minute per client IP`.

This is strict enough to prevent accidental loops and casual abuse during the project demo, but loose enough for manual testing and normal use. Appeal and read-only endpoints can use a more permissive default, such as `60 requests per minute per client IP`, because they do not run the detection pipeline.

## Audit Log Plan

The audit log should be structured JSON records. At minimum, it must show at least three entries in the README or through `GET /log`.

Planned audit event types:

- `submission_received`: submission ID, timestamp, text length, metadata, and initial status.
- `submission_scored`: submission ID, signal names, signal scores, combined confidence score, attribution result, label text, and status.
- `appeal_created`: submission ID, appeal ID, creator reasoning, appeal status, content status, and timestamp.

## AI Tool Plan

### M3: Submission Endpoint and First Signal

Spec sections to provide to the AI tool:

- `Required Feature Map`
- `Architecture`
- `Detection Signal Decisions`, especially `Signal 1: Repetition and Burstiness`
- `API Surface`, especially `POST /submit`
- `Audit Log Plan`

Prompt goal:

Ask the AI tool to generate a Flask app skeleton with `POST /submit`, request validation, an in-memory submission store, an in-memory audit log, and the first signal function `analyze_repetition_burstiness(text)`.

Verification:

- Call `analyze_repetition_burstiness` directly with a repetitive sample, a varied human-like sample, and a very short sample.
- Confirm the function returns a structured object with `name`, `score`, `features`, and `explanation`.
- Confirm short samples are pulled toward uncertainty instead of extreme scores.
- Send a request to `POST /submit` and confirm it returns a submission ID and records at least `submission_received` and first-signal audit information.

### M4: Second Signal and Confidence Scoring

Spec sections to provide to the AI tool:

- `Detection Signal Decisions`
- `Combining Signals`
- `Uncertainty Representation`
- `Architecture`
- `API Surface`

Prompt goal:

Ask the AI tool to add `analyze_lexical_specificity(text)`, implement the weighted scoring formula, apply short-text and signal-disagreement uncertainty adjustments, and return the full signal map plus `confidence_score`.

Verification:

- Test a generic, polished AI-like paragraph and confirm the score moves higher than a varied, specific human-like paragraph.
- Test a score around `0.51` and confirm it remains uncertain.
- Test a score around `0.95` only when both signals are strongly AI-like.
- Confirm the API response includes both signal outputs, the combined score, and uncertainty-aware explanations.

### M5: Production Layer

Spec sections to provide to the AI tool:

- `Transparency Label Design`
- `Appeals Workflow`
- `Architecture`
- `API Surface`
- `Rate Limiting Plan`
- `Audit Log Plan`

Prompt goal:

Ask the AI tool to add transparency label generation, the `POST /appeal` endpoint, `GET /submission/<submission_id>`, `GET /audit/<submission_id>`, `GET /log`, Flask-Limiter rate limiting, and structured audit entries for all decisions and appeals.

Verification:

- Confirm all three label variants are reachable by testing low, middle, and high confidence scores.
- Submit an appeal and confirm the content status changes to `under_review` while the original score and label remain unchanged.
- Confirm the appeal reason appears in the audit log.
- Confirm `GET /log` exposes at least three structured audit entries.
- Confirm `POST /submit` is rate-limited at `10 submissions per minute per client IP`.

## Stretch Feature Rule

Before starting any stretch feature, update this file with the chosen stretch feature, the implementation plan, API or data model changes, and verification steps. No stretch feature should be implemented from an undocumented plan.

## Stretch Feature Plan: Analytics Dashboard

Chosen stretch feature: **Analytics dashboard**.

Why this stretch feature: The audit log already records submissions, labels, confidence scores, and appeals, so a dashboard can summarize real system behavior without changing the detection pipeline.

Implementation plan:

- Add a helper that reads recent audit log entries and computes dashboard metrics.
- Add `GET /analytics` as a simple HTML view.
- Show detection patterns using counts for `human_high_confidence`, `uncertain`, and `ai_high_confidence`.
- Show appeal rate as `appeals / submissions`.
- Show one additional metric: average confidence score across classified submissions.
- Include recent audit events so the dashboard connects metrics back to concrete records.

Data model changes:

- No new persistent data model is required.
- The dashboard derives metrics from existing JSONL audit events: `submission_scored` and `appeal_created`.

Verification steps:

- Run the demo script to generate submissions and an appeal.
- Request `GET /analytics`.
- Confirm the page shows total submissions, total appeals, appeal rate, average confidence, label counts, and recent events.
- Confirm existing `/submit`, `/appeal`, `/log`, and rate-limit behavior still work.
