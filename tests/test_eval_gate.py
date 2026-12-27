from app.rag import AskResponse, Citation
from evals.run import citation_passes


def test_citation_gate_requires_explicit_valid_labeled_markers():
    citation = Citation(source="policy.md", chunk_id="a", snippet="", number=1)
    answer = AskResponse(question="q", answer="Policy [1]", refused=False,
                         citations=[citation])
    assert citation_passes(answer, ["policy.md"])
    assert not citation_passes(answer, ["other.md"])
    answer.answer = "Policy [1] and [99]"
    assert not citation_passes(answer, ["policy.md"])
    answer.answer = "Policy"
    assert not citation_passes(answer, ["policy.md"])
    answer.answer = "Policy [1]"
    answer.refused = True
    assert not citation_passes(answer, ["policy.md"])
    assert not citation_passes(None, ["policy.md"])
