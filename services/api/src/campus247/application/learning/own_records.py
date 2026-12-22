"""What one person wrote and did in their classes, for the copy of their own data (application/privacy/export.py).

A pure read: every row is picked by the person's own account id. What classmates wrote is never in it, and neither is a
lecturer's list of who answered.
"""
from __future__ import annotations

from typing import Any

OWN_READS = {"own_records"}
OWN_COLLECTIONS = ("offerings", "members", "versions", "materials", "annotations", "bookmarks", "questions", "replies", "exit_tickets", "exit_submissions",
                   "page_feedback", "practice_items", "practice_attempts", "concepts", "concept_mastery", "idea_cards")


def _pick(row: dict[str, Any], *keys: str) -> dict[str, Any]:
    return {key: row[key] for key in keys if key in row}


class LearningOwnRecords:
    async def own_records(self, actor) -> dict[str, list[dict[str, Any]]]:
        self.identity(actor)
        async with self.read_state(actor, "own_records") as state:
            return self.collect_own_records(state, actor.subject_id)

    @staticmethod
    def collect_own_records(state, subject: str) -> dict[str, list[dict[str, Any]]]:
        def rows(name):
            return (state.get(name) or {}).values()

        def lecture(version_id):
            version = (state.get("versions") or {}).get(version_id) or {}
            return ((state.get("materials") or {}).get(version.get("material_id")) or {}).get("title")

        def mine(name, owner):
            return [row for row in rows(name) if row.get(owner) == subject]

        classes, tickets = state.get("offerings") or {}, state.get("exit_tickets") or {}
        items, concepts = state.get("practice_items") or {}, state.get("concepts") or {}
        questions = {row["id"]: row for row in rows("questions")}
        return {
            "classes": [{"class": (classes.get(m["offering_id"]) or {}).get("title"), **_pick(m, "role", "status", "created_at")} for m in mine("members", "actor_subject_id")],
            "notes": [{"lecture": lecture(n["version_id"]), **_pick(n, "page_no", "body", "status", "created_at")} for n in mine("annotations", "owner_id")],
            "bookmarks": [{"lecture": lecture(b["version_id"]), **_pick(b, "page_no", "label", "status", "created_at")} for b in mine("bookmarks", "actor_id")],
            "questions": [{"lecture": lecture(q["version_id"]), **_pick(q, "page_no", "body", "visibility", "status", "created_at")} for q in mine("questions", "author_id")],
            "replies": [{"lecture": lecture((questions.get(r["question_id"]) or {}).get("version_id")), **_pick(r, "body", "visibility", "status", "created_at")}
                        for r in mine("replies", "author_id")],
            "exit_ticket_answers": [{"question": (tickets.get(a["ticket_id"]) or {}).get("question"), **_pick(a, "answer", "submitted_at")}
                                    for a in mine("exit_submissions", "student_id")],
            "page_feedback": [{"lecture": lecture(f["version_id"]), **_pick(f, "page_no", "category", "status", "updated_at")} for f in mine("page_feedback", "actor_subject_id")],
            "practice_answers": [{"question": (items.get(a["item_id"]) or {}).get("prompt"), **_pick(a, "correct", "choices", "at")} for a in mine("practice_attempts", "student_id")],
            "concept_mastery": [{"concept": (concepts.get(m["concept_id"]) or {}).get("label"), **_pick(m, "p_known", "attempts", "correct", "last_attempt_at")}
                                for m in mine("concept_mastery", "student_id")],
            "idea_cards": [{"lecture": lecture(c["source"]["version_id"]), "page_no": c["source"]["page_no"],
                            **_pick(c, "problem", "idea", "verification", "source_description", "status")} for c in mine("idea_cards", "owner_id")],
        }
