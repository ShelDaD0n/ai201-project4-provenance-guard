# Provenance Guard — Planning Document

## Architecture

### Narrative

A creator submits a piece of text to `POST /submit` along with a `creator_id`. The
Flask app generates a unique `content_id` (uuid4) for the submission and runs the
text through two independent detection signals: an LLM-based semantic judgment
(Groq, `llama-3.3-70b-versatile`) and a stylometric heuristic score computed in
pure Python. `scoring.py` combines the two signal outputs into a single calibrated
confidence score representing P(AI-generated). `labels.py` maps that confidence
score to one of three transparency label variants. Every submission — signals,
combined score, label, and status — is written to a structured audit log
(`audit_log.py`, JSON-backed). The endpoint responds with the `content_id`,
attribution, confidence, label, and the individual signal scores.

If a creator disagrees with a verdict, they call `POST /appeal` with the
`content_id` and their reasoning. The app looks up the original record, flips its
status to `under_review`, and writes a new audit log entry linking the appeal to
the original decision. `GET /log` exposes the most recent structured entries for
documentation and grading visibility.

### Diagram

```
SUBMISSION FLOW
================
Creator
  |
  | POST /submit  { text, creator_id }
  v
[Flask app.py]
  |
  |--> generate content_id (uuid4)
  |
  |--> Signal 1 (signals/llm_signal.py)
  |       Groq API call -> llm_score (0.0-1.0, P(AI)), llm_reasoning
  |
  |--> Signal 2 (signals/stylometric_signal.py)
  |       pure python -> stylometric_score (0.0-1.0, P(AI))
  |       [sentence length variance, type-token ratio, punctuation density]
  |
  |--> scoring.py
  |       combine(llm_score, stylometric_score) -> confidence (0.0-1.0)
  |       classify(confidence) -> attribution ("likely_ai" | "uncertain" | "likely_human")
  |
  |--> labels.py
  |       get_label(confidence, attribution) -> label_text (one of 3 variants)
  |
  |--> audit_log.py
  |       log_entry(content_id, creator_id, timestamp, llm_score,
  |                  stylometric_score, confidence, attribution,
  |                  label_text, status="classified")
  |
  v
Response: { content_id, attribution, confidence, label,
            signals: { llm_score, stylometric_score } }


APPEAL FLOW
===========
Creator
  |
  | POST /appeal  { content_id, creator_reasoning }
  v
[Flask app.py]
  |
  |--> lookup original entry by content_id (audit_log.py)
  |
  |--> update status -> "under_review"
  |
  |--> audit_log.py
  |       log_appeal(content_id, creator_reasoning, timestamp,
  |                   linked_decision=original entry)
  |
  v
Response: { content_id, status: "under_review", message: "Appeal received" }
```

---

## 1. Detection Signals

**Signal 1 — LLM semantic classification (Groq, `llama-3.3-70b-versatile`)**
- **Measures:** Whether the text *reads* as human or AI-generated — holistic
  semantic coherence, idea structure, phrasing naturalness, and stylistic
  "tells" the model has picked up from exposure to both AI and human text at scale.
- **Output shape:** A float `llm_score` in `[0.0, 1.0]` representing P(AI-generated),
  produced by prompting the model to return strict JSON: `{"ai_probability": 0.0-1.0, "reasoning": "..."}`.
  We parse `ai_probability` directly rather than mapping a categorical label, so we
  get a continuous signal instead of a binary one.
- **Blind spot:** It's a black box — we can't verify its internal reasoning is
  sound, and it can be confidently wrong. It's known to be less reliable on very
  short text (not enough signal), on heavily edited/paraphrased AI output, and it
  has a documented bias toward flagging simple, formal, or non-idiomatic writing
  (e.g., from non-native English speakers) as AI-generated.

**Signal 2 — Stylometric heuristics (pure Python)**
- **Measures:** Structural/statistical properties of the writing: sentence length
  variance, type-token ratio (vocabulary diversity), and punctuation density.
  These are computed directly from the text with no external calls.
- **Output shape:** Each metric is normalized to `[0,1]` and averaged into a single
  `stylometric_score` in `[0.0, 1.0]`, also representing P(AI-generated) — low
  sentence-length variance, low vocabulary diversity, and flat/uniform punctuation
  push the score up (more "AI-like" == more uniform).
- **Blind spot:** Short texts don't provide enough data for stable statistics.
  Heavily polished, formal human writing (academic prose, professional essays)
  can score as "AI-like" purely from register, not authorship. Creative work that
  intentionally uses repetition (poetry, refrains) can also score falsely high.

**Why these two:** One signal is semantic (what the text *means* and how natural
it reads), the other is structural (measurable statistical shape of the text).
They fail in different situations, so when they agree we can be more confident,
and when they disagree that disagreement itself is informative (surfaced as
higher uncertainty, not silently averaged away).

**Combining into a confidence score:**
```
confidence = 0.6 * llm_score + 0.4 * stylometric_score
```
The LLM signal is weighted higher (0.6) because it captures semantic context the
stylometric signal structurally cannot; the stylometric signal (0.4) acts as a
corroborating/dampening check rather than an equal partner — e.g., it can pull a
falsely-confident LLM score back toward uncertain territory instead of driving the
verdict on its own.

## 2. Uncertainty Representation

`confidence` is P(AI-generated) on a continuous `[0.0, 1.0]` scale — not a binary
flag. A score of 0.6 means "leans slightly toward AI-generated, but not enough to
act on with confidence." Because a false positive (calling a human's work AI) is
worse than a false negative on a writing platform, the thresholds are intentionally
**asymmetric** — it takes a high score to declare "likely AI," but only a
moderate-low score to declare "likely human":

| Range | Attribution | Meaning |
|---|---|---|
| `confidence < 0.35` | `likely_human` | Low AI signal on both dimensions |
| `0.35 <= confidence <= 0.75` | `uncertain` | Genuine ambiguity — the wide band here is deliberate |
| `confidence > 0.75` | `likely_ai` | High bar required before we tell a reader "this is AI" |

The "likely_ai" band is deliberately narrow (>0.75) and the "uncertain" band is
deliberately wide (0.35–0.75) so that borderline/formal human writing — the
scenario most likely to produce a false positive — lands in "uncertain" rather
than "likely AI."

## 3. Transparency Label Design

Exact label text returned to the reader, keyed off `attribution`:

- **High-confidence AI** (`confidence > 0.75`):
  > "This content shows strong indicators of AI generation (estimated {confidence}% likelihood). This is an automated assessment, not a certainty — the creator can appeal this result."

- **High-confidence Human** (`confidence < 0.35`):
  > "This content shows no significant indicators of AI generation (estimated {confidence}% likelihood of AI involvement). Automated detection is imperfect and this result may change on appeal."

- **Uncertain** (`0.35 <= confidence <= 0.75`):
  > "Our system could not confidently determine whether this content is AI-generated or human-written (estimated {confidence}% likelihood of AI involvement). Please treat this result as inconclusive, not a verdict."

`{confidence}` is substituted with the score as a whole-number percentage
(e.g., `82`). All three variants explicitly name the result as an estimate and
mention the appeal path — the false-positive risk means we never want a reader to
read a label as a final, unappealable verdict.

## 4. Appeals Workflow

- **Who:** Any creator whose content has been classified (identified by `content_id`).
- **What they provide:** `content_id` + free-text `creator_reasoning` explaining
  why they believe the classification is wrong.
- **What the system does:** Looks up the original decision by `content_id`,
  changes its `status` from `classified` to `under_review`, and writes a new
  audit log entry that captures the appeal reasoning and links back to the
  original decision (same `content_id`, plus the original `confidence`/`attribution`
  for context). No automated re-classification occurs.
- **What a human reviewer would see:** Querying `GET /log` (or filtering the log
  by `content_id`) surfaces both the original classification entry and the
  appeal entry side by side — original signals/confidence/label, followed by the
  creator's stated reasoning and the current `under_review` status.

## 5. Anticipated Edge Cases

1. **Formal, non-idiomatic human writing** (e.g., a non-native English speaker's
   carefully-structured, somewhat repetitive prose) — both signals can drift
   AI-ward because the LLM signal associates simple/formal phrasing with AI, and
   the stylometric signal sees low sentence-length variance from careful,
   deliberate writing. This is the primary false-positive risk this system is
   designed around (hence the asymmetric thresholds).
2. **Very short submissions** (a few sentences) — the stylometric signal needs
   enough text to compute meaningful variance/TTR; on short input its output is
   closer to noise than signal. The combined score under-weights it implicitly
   through disagreement, but it's a known weak spot worth naming rather than
   hiding.

---

## AI Tool Plan

- **M3 (submission endpoint + first signal):** Provide the AI tool with the
  *Detection Signals* section above plus the architecture diagram. Ask it to
  generate: (1) the Flask app skeleton with a `POST /submit` route stub, and
  (2) the `llm_signal.py` function. Verify by calling the signal function
  directly on 2–3 sample inputs and inspecting the raw `ai_probability` before
  wiring it into the route.
- **M4 (second signal + confidence scoring):** Provide *Detection Signals* +
  *Uncertainty Representation* + the diagram. Ask for: (1) `stylometric_signal.py`,
  and (2) `scoring.py`'s combine/classify logic. Verify the generated thresholds
  match the table above exactly, then run the four test inputs (clear AI, clear
  human, two borderline) and confirm scores are ordered as expected.
- **M5 (production layer):** Provide *Transparency Label Design* + *Appeals
  Workflow* + the diagram. Ask for: (1) `labels.py`'s label-generation function,
  and (2) the `POST /appeal` route. Verify all three label variants are reachable
  by feeding confidence values that fall in each band, and that an appeal call
  flips status to `under_review` and appears correctly in `GET /log`.
