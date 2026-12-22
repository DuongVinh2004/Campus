"""Recipient directory over the campus accounts (F1.2): roles, faculty, cohort (from the class code), class, subject list.

Class-section membership comes from `sections` (infrastructure/training/class_sections.py), or from the two callables, so
this works without the training office.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from typing import Any

from campus247.domain.announcements import AudienceSpec, Recipient, cohort_of, matches


class LocalRecipientDirectory:
    def __init__(self, accounts: Callable[[], list[dict]], *, offering_members: Callable[[str], set[str]] | None = None,
                 lecturers: Callable[[str], set[str]] | None = None, sections: Any = None):
        self._accounts, self._sections = accounts, sections
        self._members = offering_members or (sections.members if sections is not None else None)
        self._lecturers = lecturers or (sections.lecturers if sections is not None else None)

    def all_recipients(self) -> list[Recipient]:
        out = []
        for a in self._accounts():
            # Every role counts: a lecturer who heads a department is reached by a notice to department heads too.
            roles = tuple(a.get("roles") or (a["role"],))
            out.append(Recipient(a["subject_id"], roles, a.get("faculty_code"), cohort_of(a.get("class_code")), a.get("class_code")))
        return sorted(out, key=lambda r: r.subject_id)

    def names(self) -> dict[str, str]:
        return {a["subject_id"]: a["display_name"] for a in self._accounts() if a.get("display_name")}

    def _members_for(self, spec: AudienceSpec) -> dict[str, set[str]]:
        if not self._members:
            return {}
        return {o: set(self._members(o)) for g in spec.groups for o in g.offering_ids}

    def recipients(self, spec: AudienceSpec) -> Iterator[Recipient]:
        members = self._members_for(spec)
        for who in self.all_recipients():
            if matches(spec, who, members):
                yield who

    def teaches(self, subject_id: str, offering_id: str) -> bool:
        return self._lecturers is not None and subject_id in self._lecturers(offering_id)

    def sections_of(self, subject_id: str) -> list[dict[str, Any]]:
        return self._sections.taught_by(subject_id) if self._sections is not None else []

    def section_labels(self, section_ids: Iterable[str]) -> dict[str, str]:
        return self._sections.labels(section_ids) if self._sections is not None else {}
