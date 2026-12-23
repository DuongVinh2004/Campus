"""Demo import (plan §8.1): parity with the timetable the seed wrote, idempotent rerun, links that change no content,
findings with their clause in the receipt, and a verify that fails on any difference."""
import argparse
import hashlib
import sqlite3

import pytest
import training_import_demo as cli  # scripts/ is on sys.path (conftest)
from campus247.application.training.materializer import compare
from campus247.infrastructure.repositories import demo_semester as sem
from campus247.infrastructure.repositories import training_demo_import as importer
from campus247.infrastructure.repositories.sqlite_training import SqliteTimetableSource

CONTENT = "id, owner_key, kind, course_code, course_name, starts_at, ends_at, location, instructor, note, source, created_at, updated_at, deleted_at"


def content(store):
    return store.query(f"SELECT {CONTENT} FROM ops_schedule ORDER BY id")


def test_parity_with_the_seeded_timetable(demo_ops, days_off):
    store, members, _, _ = demo_ops
    seeded = store.one("SELECT COUNT(*) AS n FROM ops_schedule WHERE kind IN ('CLASS','EXAM')")["n"]
    before = content(store)
    result = importer.run(store, members, days_off)
    assert content(store) == before  # linking changes no row content
    assert result["lecturers_without_account"] == [] and result["link"]["unmatched_published_total"] == 0
    assert result["link"]["published_rows"] == result["link"]["linked"] == seeded
    tables = {t: v["created"] for t, v in result["tables"].items()}
    assert tables["trn_terms"] == 2 and tables["trn_sections"] == len(sem.sections()) == 96
    assert tables["trn_meetings"] == sum(len(s) for t in sem.TERMS for s in t.slots.values())
    assert tables["trn_enrolments"] == sum(len([m for m in members if m[1] == c]) * len({k for _, _, k, _ in t.slots[c]})
                                           for t in sem.TERMS for c in t.slots)
    source = SqliteTimetableSource(store)
    verdict = compare(store, source, source.term_ids(importer.YEAR_CODE))
    assert verdict["equal"] and verdict["published_rows"] == verdict["stored_rows"] == seeded
    assert verdict["missing_in_ops_schedule"] == verdict["extra_in_ops_schedule"] == verdict["content_drift"] == []
    assert store.one("SELECT COUNT(*) AS n FROM ops_schedule WHERE kind IN ('CLASS','EXAM') AND materialized_key IS NULL")["n"] == 0
    for f in result["findings"]["findings"]:  # report mode: recorded with the clause, nothing blocked
        assert f["basis"] and f["message"] and f["level"] in ("BLOCK", "WARN", "LIST")


def test_rerun_creates_nothing_and_keeps_links(demo_ops, days_off):
    store, members, _, _ = demo_ops
    first = importer.run(store, members, days_off)
    links = store.query("SELECT id, section_id, meeting_key, exam_id, materialized_key FROM ops_schedule ORDER BY id")
    trn = {t: store.query(f"SELECT * FROM {t} ORDER BY id") for t in first["tables"]}
    second = importer.run(store, members, days_off)
    assert all(v["created"] == 0 for v in second["tables"].values())
    assert second["link"]["linked"] == 0 and second["link"]["already_linked"] == first["link"]["linked"]
    assert store.query("SELECT id, section_id, meeting_key, exam_id, materialized_key FROM ops_schedule ORDER BY id") == links
    assert {t: store.query(f"SELECT * FROM {t} ORDER BY id") for t in first["tables"]} == trn
    assert second["findings"]["by_code"] == first["findings"]["by_code"]


def test_imported_plan_matches_the_catalog(demo_ops, days_off):
    store, members, subjects, _ = demo_ops
    importer.run(store, members, days_off)
    terms = {r["code"]: r for r in store.query("SELECT * FROM trn_terms")}
    assert (terms["HK1"]["exam_weeks"], terms["HK2"]["exam_weeks"]) == (5, 4)
    year = store.one("SELECT * FROM trn_years")
    assert (year["status"], year["source"], year["week1_monday"]) == ("APPROVED", "IMPORTED_DEMO", "2026-09-07")
    # HK2 starts in year week 24, the numbering of the student handbook (HK II from week 24).
    week = store.one("""SELECT m.weeks FROM trn_meetings m JOIN trn_sections s ON s.id = m.section_id JOIN trn_terms t ON t.id = s.term_id
                        WHERE t.code = 'HK2' AND m.code = 'T2-CA1' LIMIT 1""")["weeks"]
    assert week.startswith("[24,") and "32" in week and "35" not in week  # 03/05/2027 (week 35, Monday) is a day off
    kinds = {r["kind"]: r["n"] for r in store.query("SELECT kind, COUNT(*) AS n FROM trn_meetings GROUP BY kind")}
    assert set(kinds) == {"LT", "TH", "TN"}
    curricula = store.query("SELECT * FROM trn_curricula ORDER BY program_code")
    assert [c["program_code"] for c in curricula] == ["CNTT", "KT", "KX", "XD"] and all(c["simulated"] for c in curricula)
    assert all(c["cohort"] == "K66" and "mô phỏng" in c["name"].lower() for c in curricula)
    from campus247.application.training.service import _normal_cohort
    assert {_normal_cohort(v) for v in ("66", " k66 ", "K66")} == {"K66"} and _normal_cohort(None) == ""
    sections = store.query("SELECT lecturer_subject_id, lecturer_name FROM trn_sections")
    assert all(subjects[s["lecturer_name"]] == s["lecturer_subject_id"] for s in sections)


def test_verify_fails_on_any_difference(demo_ops, days_off, capsys):
    store, members, _, _ = demo_ops
    importer.run(store, members, days_off)
    args = argparse.Namespace(db=str(store.path))
    assert cli.verify(args) == 0
    row = store.one("SELECT id, location FROM ops_schedule WHERE kind='CLASS' ORDER BY id LIMIT 1")
    with store.tx() as c:
        c.execute("UPDATE ops_schedule SET location='H3-206' WHERE id=?", (row["id"],))
    capsys.readouterr()
    assert cli.verify(args) == 1
    out = capsys.readouterr().out
    assert '"missing_in_ops_schedule_count": 1' in out and '"extra_in_ops_schedule_count": 1' in out and '"equal": false' in out
    with store.tx() as c:
        c.execute("UPDATE ops_schedule SET location=? WHERE id=?", (row["location"], row["id"]))
        c.execute("UPDATE ops_schedule SET deleted_at='2026-12-21T00:00:00+00:00' WHERE id=?", (row["id"],))
    assert cli.verify(args) == 1  # a published row that disappeared is a difference too


def test_plan_writes_nothing_and_paths_must_be_local(demo_ops, tmp_path, capsys):
    store, *_ = demo_ops
    sqlite3.connect(store.path).execute("PRAGMA wal_checkpoint(TRUNCATE)").close()
    digest = hashlib.sha256(store.path.read_bytes()).hexdigest()
    assert cli.plan(argparse.Namespace(db=str(store.path))) == 0
    assert '"linked": ' in capsys.readouterr().out
    assert hashlib.sha256(store.path.read_bytes()).hexdigest() == digest
    assert store.one("SELECT name FROM sqlite_master WHERE name='trn_years'") is None
    for bad in (r"\\server\share\campus-ops.sqlite3", "//server/share/campus-ops.sqlite3", "file:campus-ops.sqlite3",
                str(tmp_path / "missing.sqlite3"), str(tmp_path / "campus-ops.db")):
        with pytest.raises(SystemExit):
            cli.local_db(cli.Path(bad))
    assert cli.verify(argparse.Namespace(db=str(store.path))) == 1  # nothing imported yet


def test_import_command_backs_up_and_writes_a_receipt(demo_ops, tmp_path):
    store, *_ = demo_ops
    out = tmp_path / "out"
    assert cli.do_import(argparse.Namespace(db=str(store.path), out=str(out))) == 0
    receipts = sorted(out.glob("import-receipt-*.json"))
    backups = sorted(out.glob("backup-*/campus-ops.sqlite3"))
    assert len(receipts) == 1 and len(backups) == 1 and (backups[0].parent / "manifest.json").exists()
    text = receipts[0].read_text(encoding="utf-8")
    assert '"pending"' in text and "GĐ5" in text and '"findings"' in text
    copy = sqlite3.connect(backups[0])
    assert copy.execute("SELECT COUNT(*) FROM sqlite_master WHERE name='trn_years'").fetchone()[0] == 0  # taken before the write
    copy.close()


@pytest.fixture()
def align(demo_ops, days_off, tmp_path, monkeypatch, capsys):
    """(store, run): the imported school year, and `seed_demo_campus.py align` on it; run() returns the printed summary."""
    import json

    import seed_demo_campus as seed
    store, members, subjects, _ = demo_ops
    importer.run(store, members, days_off)
    (tmp_path / "identity.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(seed, "LEARNING", tmp_path)
    monkeypatch.setattr(seed, "lecturer_accounts", lambda: {name: {"subject_id": s} for name, s in subjects.items()})
    monkeypatch.setattr(seed, "OPS_DB", store.path)
    monkeypatch.setattr(seed, "backup", lambda *paths: None)
    monkeypatch.setattr(seed, "RECEIPTS", tmp_path)
    monkeypatch.setattr(seed, "write_new", lambda path, value: None)

    def run(dry_run=False):
        capsys.readouterr()
        seed.align(argparse.Namespace(dry_run=dry_run))
        return json.loads(capsys.readouterr().out)
    return store, run


def _exam(store):
    return store.one("""SELECT x.* FROM trn_exams x JOIN trn_sections s ON s.id = x.section_id
                        WHERE s.section_code = 'KX3030-66KX1' AND x.kind = 'MIDTERM'""")


def _set_exam_room(store, exam_id, room, *, published=True):
    with store.tx() as c:
        c.execute("UPDATE trn_exams SET rooms=? WHERE id=?", (f'[{{"room_code": "{room}", "seats": 80}}]', exam_id))
        if published:
            c.execute("UPDATE ops_schedule SET location=? WHERE exam_id=?", (room, exam_id))


def _agree(store):
    source = SqliteTimetableSource(store)
    verdict = compare(store, source, source.term_ids(importer.YEAR_CODE))
    return verdict["equal"] and not verdict["content_drift"]


@pytest.mark.parametrize("published", [True, False])  # False: the server on 2026-12-23, the students' rows already moved
def test_align_moves_the_training_office_with_the_timetables(align, published):
    store, run = align
    clean, exam = content(store), _exam(store)
    lesson = store.one("SELECT * FROM trn_meetings WHERE kind='LT' ORDER BY id LIMIT 1")
    _set_exam_room(store, exam["id"], "H3-301", published=published)
    with store.tx() as c:
        c.execute("UPDATE trn_meetings SET room_code='A2-401' WHERE id=?", (lesson["id"],))
        if published:
            c.execute("UPDATE ops_schedule SET location='A2-401' WHERE meeting_key LIKE ?", (lesson["id"] + ":%",))
    dry = run(dry_run=True)
    assert dry["training_rows_to_align"] == 2 and (dry["rows_to_align"] > 0) is published
    assert store.one("SELECT rooms FROM trn_exams WHERE id=?", (exam["id"],))["rooms"] != exam["rooms"]  # a dry run writes nothing

    run()
    after = _exam(store)
    assert after["rooms"] == exam["rooms"] and after["revision"] == exam["revision"] + 1
    assert store.one("SELECT room_code, kind FROM trn_meetings WHERE id=?", (lesson["id"],)) == {k: lesson[k] for k in ("room_code", "kind")}
    assert _agree(store)
    assert [{**r, "updated_at": ""} for r in content(store)] == [{**r, "updated_at": ""} for r in clean]
    rerun = run()
    assert (rerun["rows_to_align"], rerun["training_rows_to_align"], rerun["left_to_training_office"]) == (0, 0, 0)


def test_align_leaves_what_the_office_changed(align):
    store, run = align
    exam = _exam(store)
    _set_exam_room(store, exam["id"], "H3-301")
    with store.tx() as c:
        store.audit(c, "officer-1", "training.exam.update", exam["id"])
        c.execute("UPDATE trn_sections SET lecturer_name='Người dạy thay' WHERE id=?", (exam["section_id"],))
        c.execute("UPDATE ops_schedule SET instructor='Người dạy thay' WHERE section_id=?", (exam["section_id"],))
    before = content(store)
    summary = run()
    assert (summary["rows_to_align"], summary["training_rows_to_align"]) == (0, 0) and summary["left_to_training_office"] > 0
    assert content(store) == before and _agree(store)


def test_align_writes_nothing_when_the_office_edits_meanwhile(align, monkeypatch):
    import seed_demo_campus as seed
    store, run = align
    exam = _exam(store)
    _set_exam_room(store, exam["id"], "H3-301")
    before = content(store)

    def edit_during_backup(*paths):
        with store.tx() as c:
            c.execute("UPDATE trn_exams SET revision=revision+1 WHERE id=?", (exam["id"],))
    monkeypatch.setattr(seed, "backup", edit_during_backup)
    with pytest.raises(RuntimeError, match="KX3030-66KX1"):
        run()
    assert content(store) == before
