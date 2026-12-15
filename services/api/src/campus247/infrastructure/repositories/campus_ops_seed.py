"""Synthetic local seed for rooms and the local student's timetable.

Everything here is invented for the local campus workspace. It is labelled ``LOCAL_SYNTHETIC`` in the
store and the UI says so; it is not data from HUCE systems.
"""
from __future__ import annotations

from datetime import timedelta, timezone

ICT = timezone(timedelta(hours=7))

_CLASSROOM_FEATURES = ["WIFI", "MAY_CHIEU", "DIEU_HOA"]


def _room(code, name, building, floor, capacity, kind, features, status="ACTIVE"):
    return dict(code=code, name=name, building=building, floor=floor, capacity=capacity, kind=kind,
                features=features, status=status)


def _build_rooms():
    rooms = [
        _room("H1-301", "Phòng 301 - Giảng đường H1", "Giảng đường H1", 3, 50, "lecture", _CLASSROOM_FEATURES),
        _room("H1-302", "Phòng 302 - Giảng đường H1", "Giảng đường H1", 3, 25, "lecture", ["WIFI", "DIEU_HOA"]),
        _room("H2-HT", "Hội trường H2", "Hội trường H2", 1, 150, "hall", ["MAY_CHIEU", "MICRO", "SAN_KHAU", "DIEU_HOA"]),
    ]
    for n in (201, 202, 203, 204, 205, 206):
        rooms.append(_room(f"H3-{n}", f"Phòng {n} - Giảng đường H3", "Giảng đường H3", n // 100, 60, "lecture", _CLASSROOM_FEATURES))
    for n in (301, 302, 303, 304):
        rooms.append(_room(f"H3-{n}", f"Phòng {n} - Giảng đường H3", "Giảng đường H3", n // 100, 80 if n == 301 else 60, "lecture", _CLASSROOM_FEATURES))
    for n in (101, 102, 103):
        rooms.append(_room(f"H5-{n}", f"Phòng {n} - Giảng đường H5", "Giảng đường H5", 1, 45, "lecture", ["WIFI", "MAY_CHIEU"]))
    for n in (201, 202, 203, 204, 205, 206):
        rooms.append(_room(f"A1-{n}", f"Phòng {n} - Nhà A1", "Nhà A1", 2, 40, "lecture", ["WIFI", "MAY_CHIEU"]))
    for n in (401, 402, 403):
        rooms.append(_room(f"A2-{n}", f"Phòng {n} - Nhà A2", "Nhà A2", 4, 70, "lecture", _CLASSROOM_FEATURES))
    for n in (1, 2, 3, 4):
        status = "MAINTENANCE" if n == 4 else "ACTIVE"
        rooms.append(_room(f"L2-0{n}", f"Phòng máy tính L2-0{n}", "Nhà thực hành L2", 1, 40, "lab",
                           ["MAY_TINH", "WIFI", "MAY_CHIEU", "DIEU_HOA"], status))
    rooms += [
        _room("A1-M01", "Phòng họp nhóm A1-M01", "Nhà A1", 1, 12, "meeting", ["WIFI", "MAN_HINH", "DIEU_HOA"]),
        _room("A1-M02", "Phòng họp nhóm A1-M02", "Nhà A1", 1, 12, "meeting", ["WIFI", "MAN_HINH", "DIEU_HOA"]),
        _room("TV-01", "Phòng học nhóm Thư viện 01", "Thư viện", 2, 8, "study", ["WIFI", "BANG_TRANG"]),
        _room("TV-02", "Phòng học nhóm Thư viện 02", "Thư viện", 2, 8, "study", ["WIFI", "BANG_TRANG"]),
        _room("TV-03", "Phòng học nhóm Thư viện 03", "Thư viện", 2, 10, "study", ["WIFI", "BANG_TRANG", "MAN_HINH"]),
    ]
    # Rooms the semester catalog adds (lecture halls of other faculties, studios, a library hall...): one room list for
    # the timetable, the room finder and the occupancy check.
    from campus247.infrastructure.repositories.demo_semester import EXTRA_ROOMS
    known = {r["code"] for r in rooms}
    for code, name, building, floor, capacity, kind, features, *status in EXTRA_ROOMS:
        if code not in known:
            rooms.append(_room(code, name, building, floor, capacity, kind, list(features), *status))
    return rooms


ROOMS = _build_rooms()


# The local student account studies in class 66IT1 of the one semester catalog (demo_semester.py): the schedule page,
# room occupancy and the learning area all read that catalog, so the account's timetable is that class's timetable.
LOCAL_STUDENT_CLASS = "66IT1"


def student_timetable(owner_key: str) -> list[dict]:
    """Weekly classes for 15 teaching weeks plus mid-term and final exams of the local student's class (all synthetic)."""
    from campus247.infrastructure.repositories.demo_semester import timetable
    return timetable(LOCAL_STUDENT_CLASS)
