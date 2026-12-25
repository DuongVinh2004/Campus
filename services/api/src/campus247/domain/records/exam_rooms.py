"""Who sits where in an exam: the order, the candidate numbers and the rooms. No regulation of HUCE on this is in the project's documents:
the numbers run from 001 within one exam, the rooms are filled in the order of the exam timetable."""
from __future__ import annotations

import hashlib
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

NAME, CODE, SHUFFLE = "NAME", "CODE", "SHUFFLE"
SORTS = {NAME: "Theo tên", CODE: "Theo mã sinh viên", SHUFFLE: "Xáo trộn"}
CHIEF, ASSISTANT = "CHIEF", "ASSISTANT"
DUTIES = {CHIEF: "Giám thị 1", ASSISTANT: "Giám thị 2"}
PROCTORS_WANTED = 2
_LETTERS = {ch: n for n, ch in enumerate("aăâbcdđeêfghijklmnoôơpqrstuưvwxyz")}
_TONES = {"\u0300": 1, "\u0309": 2, "\u0303": 3, "\u0301": 4, "\u0323": 5}  # huyền, hỏi, ngã, sắc, nặng: the order of Vietnamese dictionaries


def _word(word: str) -> tuple[tuple[int, ...], tuple[int, ...]]:
    letters, tones = [], []
    for ch in unicodedata.normalize("NFC", word.casefold()):
        parts = unicodedata.normalize("NFD", ch)
        tone = next((_TONES[p] for p in parts if p in _TONES), 0)
        bare = unicodedata.normalize("NFC", "".join(p for p in parts if p not in _TONES))
        letters.append(_LETTERS.get(bare, 100 + ord(bare[0]) if bare else 0))
        tones.append(tone)
    return tuple(letters), tuple(tones)


def name_key(name: str) -> tuple:
    """Vietnamese lists go by the given name, the last word, then by the words before it."""
    words = name.split()
    return tuple(_word(w) for w in (words[-1:] + words[:-1]))


@dataclass(frozen=True)
class Candidate:
    enrolment_id: str
    student_code: str
    name: str = ""


@dataclass(frozen=True)
class Seat:
    enrolment_id: str
    student_code: str
    candidate_no: str
    room_code: str


class NotEnoughSeats(ValueError):
    def __init__(self, lacking: int):
        super().__init__(lacking)
        self.lacking = lacking


def in_order(people: Sequence[Candidate], sort: str, seed: str) -> list[Candidate]:
    if sort == CODE:
        return sorted(people, key=lambda p: p.student_code)
    if sort == SHUFFLE:  # the same exam always gives the same order, so a second look shows the same list
        return sorted(people, key=lambda p: hashlib.sha256(f"{seed}|{p.student_code}".encode()).hexdigest())
    return sorted(people, key=lambda p: (name_key(p.name), p.student_code))


def number(prefix: str, n: int) -> str:
    return f"{prefix}{n:03d}"


def arrange(people: Sequence[Candidate], rooms: Sequence[tuple[str, int]], *, sort: str = NAME, prefix: str = "", seed: str = "",
            kept: Mapping[str, Seat] | None = None) -> list[Seat]:
    """A seat for everybody. `kept` (student code -> seat): who is there keeps number and room, only newcomers and people whose room is
    gone are placed, new numbers continue after the highest one. NotEnoughSeats says how many are lacking."""
    if (lacking := len(people) - sum(n for _, n in rooms)) > 0:
        raise NotEnoughSeats(lacking)
    kept = kept or {}
    free = dict(rooms)
    seats: dict[str, Seat] = {}
    for p in sorted(people, key=lambda p: kept[p.student_code].candidate_no if p.student_code in kept else ""):
        old = kept.get(p.student_code)
        if old is not None and free.get(old.room_code, 0) > 0:
            free[old.room_code] -= 1
            seats[p.student_code] = Seat(p.enrolment_id, p.student_code, old.candidate_no, old.room_code)
    last = max((int(n) for s in kept.values() if (n := s.candidate_no.removeprefix(prefix)).isdecimal()), default=0)
    for p in in_order([p for p in people if p.student_code not in seats], sort, seed):
        room = next(code for code, _ in rooms if free[code] > 0)
        free[room] -= 1
        old = kept.get(p.student_code)
        if old is None:
            last += 1
        seats[p.student_code] = Seat(p.enrolment_id, p.student_code, old.candidate_no if old else number(prefix, last), room)
    return sorted(seats.values(), key=lambda s: ([code for code, _ in rooms].index(s.room_code), len(s.candidate_no), s.candidate_no))
