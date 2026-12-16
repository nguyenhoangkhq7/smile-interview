from adaptive_questioning.evidence.models import Observation


def test_feedback_boundary_only_cleans_generated_reason():
    for bad in ["evidence_form = ACTUAL", "checks: [{requirement_id: 1}]", "B" * 1800]:
        o = Observation(criterion_id="c1", performance="BELOW", observation="CONTRADICTS",
                        response_excerpt=bad, rationale=bad)
        assert o.response_excerpt == bad and "chưa đúng" in o.rationale
    good = "Dùng @Test và Assert.assertEquals đúng cách."
    assert Observation(criterion_id="c1", performance="AT_TARGET", observation="SUPPORTS",
                       rationale=good).rationale == good
