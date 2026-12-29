"""What the lecture assistant does beyond the one lecture that is open: point to another lecture of the class, and take a report that an
answer was wrong.

Pointing to another lecture calls no model. When a lecture does not hold what was asked, the other lectures of the same class that this
person may open and ask about are searched by words, and a page is named only when it holds nearly everything the question is about. The
student opens it and asks there; no text of it is shown here beyond its heading.

A report keeps no question, no answer and no name: a count and a keyed hash per page, like the other statistics (study_insights).
"""
from __future__ import annotations

import asyncio
import copy
from collections import OrderedDict
from typing import TYPE_CHECKING, Any

from campus247.application.learning.lecture_index import LectureIndex
from campus247.domain.learning import LearningError, require

ELSEWHERE_KIND = "study_elsewhere"
ELSEWHERE_WAIT_S = 2.5      # files not read by then go on being read, and are there for the next question
ELSEWHERE_LECTURES = 20
ELSEWHERE_SHOWN = 2
READ_AT_ONCE = 2            # each reading is a process of its own; a class may have twenty lectures
LIGHT_CACHE = 60            # word indexes alone, without vectors
MAX_REPORTERS_KEPT = 500


class LearningStudyClass:
    if TYPE_CHECKING:       # a part of LearningService: the rest of it is there at run time
        def __getattr__(self, name: str) -> Any: ...

    # ------------------------------------------------------------------------------------------------ another lecture of the class
    async def _study_elsewhere(self, actor, version_id: str, offering_id: str, question: str) -> list[dict]:
        """Up to two pages of other lectures of the class. Never fails an answer: whatever goes wrong here means nothing is shown."""
        try:
            async with self.read_state(actor, ELSEWHERE_KIND) as s:
                self.access(s, actor, offering_id)
                lectures = self._study_others(s, actor, version_id, offering_id)
            if not lectures:
                return []
            tasks = {asyncio.ensure_future(self._study_light(snapshot)): title for title, snapshot in lectures}
            done, waiting = await asyncio.wait(tasks, timeout=ELSEWHERE_WAIT_S)
            for task in waiting:
                task.add_done_callback(lambda late: late.cancelled() or late.exception())     # read to its end, its failure is nobody's error
            found = []
            for task in done:
                if task.exception() is None and (hit := task.result().holds(question)):
                    passage, share = hit
                    index = task.result()
                    found.append((-share, tasks[task], {"version_id": index.version_id, "title": tasks[task], "page_no": passage.page_no,
                                                        "heading": self._study_heading(index, passage.page_no)}))
            return [row for _, _, row in sorted(found, key=lambda x: x[:2])[:ELSEWHERE_SHOWN]]
        except LearningError:
            return []

    @staticmethod
    def _study_heading(index, page_no) -> str:
        heading = index.heading(page_no)
        return index.veil.restore(heading) if index.veil else heading

    def _study_others(self, s, actor, version_id, offering_id) -> list[tuple[str, dict]]:
        found = []
        for material in s["materials"].values():
            other = material.get("current_published_version_id")
            if material["offering_id"] != offering_id or not other or other == version_id:
                continue
            try:
                version, material, _ = self._study_open(s, actor, other, "ask")
                found.append((material["title"], self._study_snapshot(s, version, material, text_only=True)))
            except LearningError:
                continue        # hidden, switched off, in quarantine or not ready: not spoken of
        return sorted(found, key=lambda x: x[0])[:ELSEWHERE_LECTURES]

    async def _study_light(self, snapshot) -> LectureIndex:
        """The words of a lecture, read once a file. The full index is used when there is one already."""
        for key, index in self.__dict__.get("_study_indexes", {}).items():
            if key[:2] == (snapshot["version_id"], snapshot["sha256"]):
                return index
        cache = self.__dict__.setdefault("_study_light_indexes", OrderedDict())
        key = (snapshot["version_id"], snapshot["sha256"])
        if key in cache:
            cache.move_to_end(key)
            return cache[key]
        building = self.__dict__.setdefault("_study_light_building", {})
        task = building.get(key)
        if task is None or task.get_loop() is not asyncio.get_running_loop():
            task = building[key] = asyncio.create_task(self._study_read_in_turn(snapshot))
            task.add_done_callback(lambda done: building.pop(key, None) if building.get(key) is done else None)
        index = cache[key] = await asyncio.shield(task)
        while len(cache) > LIGHT_CACHE:
            cache.popitem(last=False)
        return index

    async def _study_read_in_turn(self, snapshot) -> LectureIndex:
        async with self.__dict__.setdefault("_study_light_turns", asyncio.Semaphore(READ_AT_ONCE)):
            return await self._study_read(snapshot)

    # ------------------------------------------------------------------------------------------------ "this answer is wrong"
    async def study_report(self, actor, version_id, page_nos, *, still_valid=None) -> dict:
        """A student says an answer did not fit the lecture. Once a person and page; the lecturer sees how many, never who."""
        self.identity(actor)
        async with self.repository.transaction() as s:
            actor = self.recheck(actor, still_valid)
            version, material, _, member = self.version(s, actor, version_id)
            require(member["role"] == "STUDENT", 403, "FORBIDDEN", "Chỉ sinh viên của lớp báo được câu trả lời sai.")
            require(self.study_allowed(actor, version, material), 403, "STUDY_ASSISTANT_OFF", "Trợ giảng AI chưa được bật cho học liệu này.")
            require(1 <= len(page_nos) <= 5 and all(type(n) is int and 1 <= n <= version["page_count"] for n in page_nos), 422, "INVALID_PAGE",
                    "Trang không hợp lệ.")
            learner = self._learner_key(actor.subject_id)
            row = copy.deepcopy(s.setdefault("study_insights", {}).get(version_id))
            # Only an answer that was given can be reported: every one leaves its pages here.
            require(row is not None and all(learner in row["pages"].get(str(n), {}).get("learners", ()) for n in page_nos), 409, "NOTHING_TO_REPORT",
                    "Chưa có câu trả lời nào của trợ giảng cho bạn ở trang này.")
            new = False
            for n in dict.fromkeys(page_nos):
                reporters = row["pages"][str(n)].setdefault("reporters", [])
                if learner not in reporters and len(reporters) < MAX_REPORTERS_KEPT:
                    reporters.append(learner)
                    new = True
            if new:
                s["study_insights"][version_id] = row
            return {"version_id": version_id, "reported": True}
