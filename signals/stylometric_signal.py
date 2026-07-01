"""
Signal 2: Stylometric heuristics (pure Python, no external calls).

Captures: measurable statistical properties of the text that tend to differ
between AI-generated and human writing — AI text tends to be more uniform,
human writing more variable.

Metrics used:
  - Sentence length variance (low variance -> more AI-like)
  - Type-token ratio / vocabulary diversity (low diversity -> more AI-like)
  - Punctuation density (very flat/uniform punctuation -> more AI-like)

Output: a float `stylometric_score` in [0.0, 1.0] representing P(AI-generated),
the average of three normalized sub-scores.

Blind spot: short texts don't provide enough data for stable statistics.
Heavily polished, formal human writing (academic prose) can score AI-like
purely from register. Creative work using intentional repetition (poetry)
can also score falsely high.
"""

import re
import statistics


def _split_sentences(text):
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    return [s for s in sentences if s.strip()]


def _split_words(text):
    return re.findall(r"[A-Za-z']+", text.lower())


def _sentence_length_variance_score(sentences):
    if len(sentences) < 3:
        # Not enough sentences for a meaningful variance estimate.
        return 0.5
    lengths = [len(_split_words(s)) for s in sentences]
    if len(lengths) < 2 or statistics.mean(lengths) == 0:
        return 0.5
    variance = statistics.pvariance(lengths)
    mean_len = statistics.mean(lengths)
    coeff_of_variation = (variance ** 0.5) / mean_len
    # Low coefficient of variation (uniform sentence lengths) -> AI-like (high score).
    # Empirically, human writing often has CoV > 0.4-0.5; AI text often < 0.3.
    score = 1.0 - min(1.0, coeff_of_variation / 0.6)
    return max(0.0, min(1.0, score))


def _type_token_ratio_score(words):
    if len(words) < 10:
        return 0.5
    ttr = len(set(words)) / len(words)
    # Low TTR (repetitive vocabulary) -> AI-like (high score).
    # TTR naturally falls with length, so we compare against a rough baseline of 0.55.
    score = 1.0 - min(1.0, ttr / 0.55)
    return max(0.0, min(1.0, score))


def _punctuation_density_score(text):
    if len(text) < 20:
        return 0.5
    punctuation_marks = re.findall(r"[,;:\-—]", text)
    density = len(punctuation_marks) / len(text)
    # AI text often uses commas/semicolons/em-dashes at a very consistent,
    # moderate-to-high density (structured, listy prose). Extremely low
    # density (casual, run-on human text) or very irregular density leans human.
    # We treat density in a "too smooth/consistent" middle band as AI-like.
    baseline = 0.035
    score = min(1.0, density / baseline) if density <= baseline else max(0.0, 1.0 - (density - baseline) / baseline)
    return max(0.0, min(1.0, score))


def get_stylometric_score(text):
    """
    Returns dict: {"stylometric_score": float, "components": {...}}
    """
    sentences = _split_sentences(text)
    words = _split_words(text)

    variance_score = _sentence_length_variance_score(sentences)
    ttr_score = _type_token_ratio_score(words)
    punct_score = _punctuation_density_score(text)

    combined = (variance_score + ttr_score + punct_score) / 3.0

    return {
        "stylometric_score": round(combined, 4),
        "components": {
            "sentence_length_variance_score": round(variance_score, 4),
            "type_token_ratio_score": round(ttr_score, 4),
            "punctuation_density_score": round(punct_score, 4),
            "sentence_count": len(sentences),
            "word_count": len(words),
        },
    }


if __name__ == "__main__":
    samples = [
        "Artificial intelligence represents a transformative paradigm shift in "
        "modern society. It is important to note that while the benefits of AI "
        "are numerous, it is equally essential to consider the ethical "
        "implications. Furthermore, stakeholders across various sectors must "
        "collaborate to ensure responsible deployment.",
        "ok so i finally tried that new ramen place downtown and honestly? "
        "underwhelming. the broth was fine but they put WAY too much sodium "
        "in it and i was thirsty for like three hours after. my friend got "
        "the spicy version and said it was better. probably won't go back "
        "unless someone drags me there",
    ]
    for s in samples:
        print(get_stylometric_score(s))
