"""
Maps a (confidence, attribution) pair to the exact transparency label text
shown to a reader. See planning.md, section "3. Transparency Label Design"
for the design rationale — every variant is phrased as an estimate, not a
verdict, and every variant mentions the appeal path.
"""

_LABEL_TEMPLATES = {
    "likely_ai": (
        "This content shows strong indicators of AI generation (estimated "
        "{pct}% likelihood). This is an automated assessment, not a "
        "certainty — the creator can appeal this result."
    ),
    "likely_human": (
        "This content shows no significant indicators of AI generation "
        "(estimated {pct}% likelihood of AI involvement). Automated "
        "detection is imperfect and this result may change on appeal."
    ),
    "uncertain": (
        "Our system could not confidently determine whether this content is "
        "AI-generated or human-written (estimated {pct}% likelihood of AI "
        "involvement). Please treat this result as inconclusive, not a "
        "verdict."
    ),
}


def get_label(confidence, attribution):
    """Returns the exact label string for the given confidence/attribution."""
    template = _LABEL_TEMPLATES[attribution]
    pct = round(confidence * 100)
    return template.format(pct=pct)


def all_label_variants():
    """Returns all three label templates, for documentation/testing purposes."""
    return dict(_LABEL_TEMPLATES)
