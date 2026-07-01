"""
Combines the two detection signals into a single calibrated confidence score
and classifies it into one of three attribution buckets.

See planning.md, section "1. Detection Signals" and "2. Uncertainty
Representation" for the reasoning behind the weights and thresholds below.

NOTE on calibration: thresholds here are calibrated assuming Signal 1 is the
real Groq API call (signals/llm_signal.py), not the keyword-based mock
fallback that runs when GROQ_API_KEY is unset. The mock is intentionally
crude — it exists to let the rest of the pipeline be built and wired before an
API key is available. Real threshold validation (Milestone 4's four test
inputs) must be run with a real GROQ_API_KEY set.
"""

LLM_WEIGHT = 0.6
STYLOMETRIC_WEIGHT = 0.4

# Asymmetric thresholds: a false positive (calling a human's work AI) is worse
# than a false negative on a writing platform, so it takes a high combined
# score to declare "likely_ai", but only a moderate-low score to declare
# "likely_human". The wide band in between is the deliberately large
# "uncertain" bucket.
HUMAN_THRESHOLD = 0.35
AI_THRESHOLD = 0.55


def combine_scores(llm_score, stylometric_score):
    """Weighted average of the two signal scores -> confidence in [0.0, 1.0]."""
    confidence = LLM_WEIGHT * llm_score + STYLOMETRIC_WEIGHT * stylometric_score
    return round(max(0.0, min(1.0, confidence)), 4)


def classify(confidence):
    """Maps a confidence score to one of three attribution buckets."""
    if confidence < HUMAN_THRESHOLD:
        return "likely_human"
    if confidence > AI_THRESHOLD:
        return "likely_ai"
    return "uncertain"


def score_and_classify(llm_score, stylometric_score):
    confidence = combine_scores(llm_score, stylometric_score)
    attribution = classify(confidence)
    return confidence, attribution
