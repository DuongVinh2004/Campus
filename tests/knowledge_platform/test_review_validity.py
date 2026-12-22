"""Every gate asks the same question about a review; its behaviour is tested in test_sole_approver_postgres.py."""
from pathlib import Path

from campus247.application.knowledge.review_validity import VALID_REVIEWER_SQL
from campus247.infrastructure.knowledge.runtime import ELIGIBILITY, RELATION, served_corpus_query

SOURCE = Path(__file__).resolve().parents[2] / "services/api/src/campus247"


def test_serving_queries_carry_the_shared_reviewer_rule():
    assert VALID_REVIEWER_SQL in ELIGIBILITY and VALID_REVIEWER_SQL in served_corpus_query(RELATION)


def test_no_gate_compares_reviewer_and_author_on_its_own():
    own = [path.name for path in SOURCE.rglob("*.py") if path.name != "review_validity.py"
           and any(text in path.read_text(encoding="utf-8") for text in ("reviewer_id<>", "reviewer_id <>", 'reviewed["reviewer_id"]'))]
    assert own == []
