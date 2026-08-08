from blastwave_engine.compiler import EvidenceHint, Rubric
from blastwave_engine.runner import DiagnosisSubmission
from blastwave_engine.runner.scorer import score


def _rubric() -> Rubric:
    return Rubric(
        true_root_cause="network latency injected on a downstream dependency",
        key_evidence=[EvidenceHint(description="rate-svc call latency rises", query="")],
        target_mitigation_seconds=300,
        acceptable_causes=["network latency on rate-svc"],
    )


def test_a_correct_fast_answer_scores_high():
    s = DiagnosisSubmission(
        root_cause="network latency on rate-svc",
        mitigation_action="roll back the network change",
        evidence_cited=["rate-svc call latency rises"],
    )
    out = score(s, _rubric(), 120)
    assert out.correctness == 50.0
    assert out.evidence == 25.0
    assert out.speed == 15.0
    assert out.method == 10.0
    assert out.total == 100.0


def test_a_wrong_slow_answer_scores_low():
    s = DiagnosisSubmission(root_cause="the database ran out of disk", mitigation_action="", evidence_cited=[])
    out = score(s, _rubric(), 1200)
    assert out.correctness < 20.0
    assert out.evidence == 0.0
    assert out.total < 30.0
