"""Simulated training office (Phòng Đào tạo mô phỏng): year plan, terms, class sections, timetable, exams, registration.

Pure domain code: plain data (model.py), the period sets printed in the student handbook (periods.py), the expansion of
weekly meetings into dated sessions and schedule rows (timetable.py) and the checks of QĐ 1486 (rules.py). No I/O; the
SQLite adapter and the application layer feed it plain values. Plan: docs/TIMETABLE_BUSINESS_PLAN_20261221.md.
"""
