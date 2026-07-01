# Provenance Guard

A multi-signal AI-content attribution service: submit text, get back a confidence
score and a plain-language transparency label, and appeal a verdict you disagree
with. Built for CodePath AI201, Project 4.

All results below are from a real run against the Groq API (`llama-3.3-70b-versatile`),
not the local mock fallback.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate          # Mac/Linux
pip install -r requirements.txt
cp .env.example .env               # then add your real GROQ_API_KEY
python3 app.py
```

## Architecture

See `planning.md` for the full architecture narrative and diagram. In short:
`POST /submit` runs text through two independent signals — an LLM semantic
judgment (Groq) and a stylometric heuristic score (pure Python) — combines them
into a weighted confidence score, maps that to one of three transparency
labels, and logs everything. `POST /appeal` lets a creator contest a verdict,
flipping status to `under_review` and logging the appeal linked to the original
decision. `GET /log` exposes the structured audit trail.

## Detection Signals

**Signal 1 — LLM semantic classification (Groq, `llama-3.3-70b-versatile`)**
Prompts the model to return `{"ai_probability": 0.0-1.0, "reasoning": "..."}`,
capturing holistic semantic coherence and stylistic "tells" learned from broad
exposure to both AI and human text. We chose this because it's the only signal
capable of judging *meaning*, not just surface statistics.

**Signal 2 — Stylometric heuristics (pure Python)**
Computes sentence-length coefficient of variation, type-token ratio, and
punctuation density, and averages them into a second score. We chose this as a
genuinely independent, structural check — it can't be fooled by fluent-sounding
nonsense, and it doesn't depend on any external API being available or correct.

We picked these two specifically because they're **independent failure modes**:
the LLM signal can be wrong about text it doesn't have enough context to judge;
the stylometric signal can be wrong about short or intentionally repetitive
text. When they disagree, that disagreement is informative in itself (it's part
of why the combined score lands in "uncertain" rather than a confident verdict).

**Combining them:**
```
confidence = 0.6 * llm_score + 0.4 * stylometric_score
```
The LLM signal is weighted higher because it captures context the stylometric
signal structurally can't; the stylometric signal acts as a corroborating
check that can pull an overconfident LLM score back toward uncertain.

## Confidence Scoring & Calibration

Confidence is `P(AI-generated)` on a continuous 0–1 scale, not a binary flag.
Because a false positive (calling a human's work AI) is worse than a false
negative on a writing platform, the thresholds are **asymmetric**:

| Confidence | Attribution |
|---|---|
| `< 0.35` | `likely_human` |
| `0.35 – 0.55` | `uncertain` |
| `> 0.55` | `likely_ai` |

It takes a high score to declare "likely AI" but only a moderate-low score to
declare "likely human" — the wide uncertain band is deliberate, and it's where
borderline/formal human writing (the highest false-positive risk) is designed
to land.

**Threshold calibration note:** the `likely_ai` threshold started at `0.75`
in planning, but real Groq calibration testing (below) showed that even
deliberately obvious AI-generated text only produced a combined confidence of
0.55 — the LLM signal itself doesn't overclaim (it returned 0.8, not 0.95+),
and stylometrics alone can't push a score past 0.75. We lowered the threshold
to `0.55` so genuinely AI-flavored text is actually reachable. **This is a
real trade-off, not a clean fix:** our clearly-AI sample (0.5532) and our
borderline-formal-human sample (0.5467) are separated by only 0.0065 —
close enough that a slightly different formal human sample could plausibly
cross into `likely_ai` too. We chose to accept that risk rather than leave
`likely_ai` unreachable; see Known Limitations below.

**Real calibration results (4 test inputs, real Groq API, `llama-3.3-70b-versatile`):**

| Input | llm_score | stylometric_score | confidence | attribution |
|---|---|---|---|---|
| Clearly AI-generated paragraph | 0.8 | 0.183 | **0.5532** | likely_ai |
| Casual, human ramen review | 0.2 | 0.0 | **0.12** | likely_human |
| Borderline formal human (monetary policy) | 0.8 | 0.167 | **0.5467** | uncertain |
| Borderline edited AI (remote work) | 0.7 | 0.238 | **0.5151** | uncertain |

Two real findings from this data:
- **The false-positive design works as intended.** The formal-human sample
  scored almost identically to the clearly-AI sample on the LLM signal alone
  (both 0.8) — real evidence that formal human writing genuinely can look
  AI-like to an LLM judge. Because of the wide uncertain band, that formal
  human sample lands in `uncertain` rather than being falsely labeled AI.
- **Clearly-AI vs. clearly-human produces a large, unambiguous gap** (0.5532
  vs. 0.12) even though the two borderline/formal cases land close together —
  confirming the signals discriminate well at the extremes and are
  (correctly) less confident in between.

Example real reasoning returned by the LLM signal (not mock) for the clearly
AI-generated sample (content_id `8bfd0d6a-5aab-4c23-8275-865623c256c4`):
> "The text exhibits characteristics typical of AI-generated writing, such as
> generic abstraction and listy transitions, and lacks idiosyncrasy and
> concrete specific detail, suggesting a high likelihood of AI origin,
> although the coherent structure and phrasing naturalness could also be
> indicative of skilled human writing."

And for the clearly human-written ramen review (content_id
`ec576b9f-f88e-4653-9ec4-a9d8e20f186c`):
> "The text features idiosyncratic language and specific, concrete details,
> such as the physical sensation of thirst and the comparison of the spicy
> version, which are typical of human writing, and lacks the generic
> abstraction and hedging often found in AI-generated text."

## Transparency Label Variants

Exact text shown to a reader, substituting `{pct}` with the confidence as a
whole-number percentage:

- **High-confidence AI:**
  > "This content shows strong indicators of AI generation (estimated {pct}% likelihood). This is an automated assessment, not a certainty — the creator can appeal this result."

- **High-confidence Human:**
  > "This content shows no significant indicators of AI generation (estimated {pct}% likelihood of AI involvement). Automated detection is imperfect and this result may change on appeal."

- **Uncertain:**
  > "Our system could not confidently determine whether this content is AI-generated or human-written (estimated {pct}% likelihood of AI involvement). Please treat this result as inconclusive, not a verdict."

All three are phrased as estimates, not verdicts, and all three mention the
appeal path — deliberately, given the false-positive risk.

**All three variants confirmed live** against the real server (not just unit
tests of `labels.py`):
- `likely_ai` — content_id `8bfd0d6a-5aab-4c23-8275-865623c256c4`, confidence
  0.5532: *"This content shows strong indicators of AI generation (estimated
  55% likelihood). This is an automated assessment, not a certainty — the
  creator can appeal this result."*
- `likely_human` — content_id `ec576b9f-f88e-4653-9ec4-a9d8e20f186c`,
  confidence 0.12: *"This content shows no significant indicators of AI
  generation (estimated 12% likelihood of AI involvement). Automated
  detection is imperfect and this result may change on appeal."*
- `uncertain` — content_id `e8067c40-d205-4b16-bc90-2546fadbe2d1`, confidence
  0.5467: *"Our system could not confidently determine whether this content
  is AI-generated or human-written (estimated 55% likelihood of AI
  involvement). Please treat this result as inconclusive, not a verdict."*

## Appeals Workflow

`POST /appeal` with `{"content_id": "...", "creator_reasoning": "..."}`:
- Looks up the original classification by `content_id`
- Flips status to `under_review`
- Logs the appeal, linked to the original decision (confidence/attribution/label)
- Returns a confirmation — no automated re-classification occurs

```bash
curl -s -X POST http://localhost:5001/appeal \
  -H "Content-Type: application/json" \
  -d '{"content_id": "c2628a27-44c7-4f65-afdc-5b284d7350c1", "creator_reasoning": "I wrote this myself from personal experience. I am a non-native English speaker and my writing style may appear more formal than typical."}' \
  | python3 -m json.tool
```

**Real response:**
```json
{
  "content_id": "c2628a27-44c7-4f65-afdc-5b284d7350c1",
  "status": "under_review",
  "message": "Appeal received."
}
```

Verified against `GET /log`: the original classification for that `content_id`
(the "borderline edited AI" calibration input — `confidence: 0.5151`,
`attribution: uncertain`) is followed by a linked appeal entry showing
`"status": "under_review"` and the `creator_reasoning` populated. See sample
log entries below.

(Note: we ran the app on port `5001` instead of the default `5000` — macOS's
built-in AirPlay Receiver listens on `5000` by default and intercepts requests
before they reach Flask, returning a `403` from `Server: AirTunes` instead of
a connection error. Swapped the port in `app.py`'s `app.run(...)` call rather
than disabling a system service.)

## Rate Limiting

`10 per minute; 100 per day` on `POST /submit`, via Flask-Limiter with in-memory
storage.

**Reasoning:** a single creator submitting their own work realistically submits
a new piece every few minutes at most, not every few seconds — 10/minute is
generous headroom for that pattern while still blocking a script that floods
the endpoint. 100/day covers someone submitting many drafts or chapters across
a working session without allowing unbounded load from one account.

**Evidence — 12 rapid requests against the limit (real server, port 5001):**
```
200
200
200
200
200
200
200
200
200
200
429
429
```
First 10 succeed, remaining 2 are rejected with `429` — confirms the limit is
enforced.

## Audit Log

Structured JSON log (`audit_log.json`), one entry per classification and one
per appeal, linked by `content_id`. `GET /log?limit=N` returns the most recent
`N` entries. Real entries from the run above — a classification followed by
its linked appeal, same `content_id`:

```json
{
  "entries": [
    {
      "type": "appeal",
      "content_id": "c2628a27-44c7-4f65-afdc-5b284d7350c1",
      "creator_reasoning": "I wrote this myself from personal experience. I am a non-native English speaker and my writing style may appear more formal than typical.",
      "linked_decision": {
        "attribution": "uncertain",
        "confidence": 0.5151,
        "label": "Our system could not confidently determine whether this content is AI-generated or human-written (estimated 52% likelihood of AI involvement). Please treat this result as inconclusive, not a verdict."
      },
      "status": "under_review",
      "timestamp": "2026-07-01T03:51:59.970676+00:00"
    },
    {
      "type": "classification",
      "content_id": "c2628a27-44c7-4f65-afdc-5b284d7350c1",
      "creator_id": "calibration-edited-ai",
      "llm_score": 0.7,
      "stylometric_score": 0.2377,
      "confidence": 0.5151,
      "attribution": "uncertain",
      "label": "Our system could not confidently determine whether this content is AI-generated or human-written (estimated 52% likelihood of AI involvement). Please treat this result as inconclusive, not a verdict.",
      "status": "classified",
      "timestamp": "2026-07-01T03:32:25.597726+00:00"
    }
  ]
}
```

## Known Limitations

1. **Stylometric heuristics are unreliable on short text.** Type-token ratio in
   particular is heavily confounded by text length — on the ~40–60 word test
   passages used for calibration, TTR clustered around 0.85–0.90 for every
   sample regardless of whether it was AI-generated or human-written, because
   short passages rarely repeat words no matter who wrote them. This isn't a
   bug we papered over — it's a real property of the metric that we're naming
   directly rather than pretending the signal is more informative than it is
   on short inputs.
2. **The LLM signal can misfire on formal, non-idiomatic human writing** —
   exactly the false-positive scenario the asymmetric thresholds are designed
   to protect against, but the protection is a mitigation, not a fix. A
   careful, formal human writer (e.g., a non-native English speaker, or
   someone writing in an academic register) can still land in "uncertain"
   rather than a clean "likely_human," which is a real friction cost for that
   writer even though it avoids the worse outcome of a false "likely_ai" label.

## Spec Reflection

**Where the spec guided implementation:** the false-positive-averse framing in
`planning.md`'s Uncertainty Representation section (an asymmetric threshold,
biased toward "uncertain" over a false "likely_ai") shaped every scoring
decision, and it held up under real testing — the borderline-formal-human
sample scored nearly identically to the clearly-AI sample on the raw LLM
signal (both 0.8), and the wide uncertain band caught that correctly instead
of mislabeling it.

**Where implementation diverged from the spec:** the planned `likely_ai`
threshold of `0.75` turned out to be unreachable in practice. We designed it
assuming an LLM classifier might return near-1.0 confidence on obviously
AI-generated text, but the real Groq model returned a more hedged 0.8 even on
a deliberately blatant AI paragraph, and our weighting (0.6 LLM / 0.4
stylometric) couldn't push the combined score past ~0.55 no matter how
AI-flavored the stylometrics were. We lowered the threshold to `0.55` after
seeing this, which makes `likely_ai` reachable but narrows the safety margin
between it and our closest false-positive case to just 0.0065 — a real,
documented trade-off rather than a clean resolution (see Confidence Scoring
and Known Limitations above).

## AI Usage

- Directed the AI tool to generate the Flask skeleton, `llm_signal.py`, and
  `stylometric_signal.py` from the architecture diagram and detection-signals
  section of `planning.md`. Reviewed and revised the stylometric thresholds
  after testing showed type-token ratio was uninformative on our short
  (~40-60 word) calibration inputs.
- When `curl` returned an empty response with no error message on `POST
  /submit`, I told the AI to analyze the request step by step and point out
  where it begins to not make sense — rather than guess at the fix myself. It
  walked through re-running with `curl -v` to surface the actual response
  headers, which showed `Server: AirTunes/950.7.1` instead of Flask — meaning
  the request was silently being intercepted by macOS's AirPlay Receiver on
  port 5000, never reaching the app at all. I changed `app.run(port=5000)` to
  `port=5001)` in `app.py` rather than disabling the system AirPlay service.

## Portfolio Walkthrough

*(Record a short 1–2 minute walkthrough showing `/submit`, `/appeal`, and
`/log` working end-to-end, and talk through your signal-weighting and
threshold decisions. Link or note the recording here.)*
