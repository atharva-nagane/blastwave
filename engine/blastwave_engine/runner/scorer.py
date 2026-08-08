from __future__ import annotations

import math
import re

from blastwave_engine.compiler import Rubric
from blastwave_engine.runner import DiagnosisSubmission, ScoreBreakdown

_STOPWORDS = {"the", "a", "an", "on", "in", "of", "to", "is", "was", "and", "with", "its", "at", "for"}
_SPLIT_RE = re.compile(r"[^a-z0-9\-]+")


def _tokens(s: str) -> list[str]:
    parts = _SPLIT_RE.split(s.lower())
    return [t for t in parts if len(t) > 1 and t not in _STOPWORDS]


def _overlap(a: str, b: str) -> float:
    """Overlap coefficient: |A∩B| / min(|A|,|B|). Rewards a short precise
    answer that hits the key terms without penalising it for the rubric's
    extra words."""
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return 0.0
    tb_set = set(tb)
    hits = sum(1 for t in ta if t in tb_set)
    return hits / min(len(ta), len(tb))


def _best_cause_match(submitted: str, rubric: Rubric) -> float:
    candidates = [rubric.true_root_cause, *rubric.acceptable_causes]
    return max((_overlap(submitted, c) for c in candidates), default=0.0)


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def _round1(x: float) -> float:
    """Round-half-away-from-zero to 1 decimal (Python's builtin round()
    uses banker's rounding, which would silently disagree at exact .x5
    boundaries)."""
    return math.floor(x * 10 + 0.5) / 10


def score(submission: DiagnosisSubmission, rubric: Rubric, elapsed_secs: int) -> ScoreBreakdown:
    cause_sim = _best_cause_match(submission.root_cause, rubric)
    correctness = 50.0 * _clamp(cause_sim / 0.6, 0.0, 1.0)

    if not rubric.key_evidence:
        evidence = 25.0
    else:
        hits = sum(
            1
            for hint in rubric.key_evidence
            if any(_overlap(cited, hint.description) >= 0.5 for cited in submission.evidence_cited)
        )
        evidence = 25.0 * (hits / len(rubric.key_evidence))

    target = max(rubric.target_mitigation_seconds, 1)
    speed = 15.0 * _clamp(target / max(elapsed_secs, 1), 0.0, 1.0)

    identified = cause_sim >= 0.5
    has_mitigation = bool(submission.mitigation_action.strip())
    method = (5.0 if identified else 0.0) + (5.0 if has_mitigation else 0.0)

    return ScoreBreakdown(
        correctness=_round1(correctness),
        evidence=_round1(evidence),
        speed=_round1(speed),
        method=_round1(method),
        total=_round1(correctness + evidence + speed + method),
    )
