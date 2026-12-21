"""Owner decision 2026-11-30: a support officer also reads student-facing sources; UAM 2026-12-15 adds the lecturer.
No other role widens."""
from campus247.application.retrieval.context import reading_audiences
from campus247.ports.identity import IdentityRole


def test_a_support_officer_reads_the_student_audience_too():
    assert reading_audiences((IdentityRole.SUPPORT_OFFICER,)) == {"SUPPORT_OFFICER", "STUDENT"}


def test_a_lecturer_reads_the_student_audience_too():
    assert reading_audiences((IdentityRole.LECTURER,)) == {"LECTURER", "STUDENT"}


def test_other_roles_keep_exactly_their_own_audiences():
    assert reading_audiences((IdentityRole.STUDENT,)) == {"STUDENT"}
    assert reading_audiences((IdentityRole.KNOWLEDGE_ADMIN, IdentityRole.SYSTEM_ADMIN)) == {"KNOWLEDGE_ADMIN", "SYSTEM_ADMIN"}
    assert reading_audiences(()) == frozenset()


def test_training_office_and_academic_board_read_student_sources():
    """UAM chat.ask (2026-12-21): both apply the student regulations, so they read the sources written for students."""
    assert reading_audiences((IdentityRole.TRAINING_OFFICER,)) == {"TRAINING_OFFICER", "STUDENT"}
    assert reading_audiences((IdentityRole.ACADEMIC_BOARD,)) == {"ACADEMIC_BOARD", "STUDENT"}
    assert reading_audiences((IdentityRole.LECTURER, IdentityRole.DEPARTMENT_HEAD)) == {"LECTURER", "DEPARTMENT_HEAD", "STUDENT"}
