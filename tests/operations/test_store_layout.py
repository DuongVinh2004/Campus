"""The number written into the store follows its tables: change a table without a new line in CHANGES and the first test fails."""
import hashlib
import logging

from campus247.application.announcements.service import AnnouncementService
from campus247.infrastructure.repositories.sqlite_accounts import ensure_accounts_schema
from campus247.infrastructure.repositories.sqlite_campus_ops import CampusOpsStore
from campus247.infrastructure.repositories.sqlite_records import ensure_records_schema
from campus247.infrastructure.repositories.sqlite_training import ensure_training_schema
from campus247.ports.store_layout import CHANGES

PREFIXES = {"schema_version": "ops", "accounts_schema_version": "acc", "training_schema_version": "trn", "records_schema_version": "rec",
            "announcements_schema_version": "ann"}
# part: (number, the start of the SHA-256 of its CREATE statements). A failure here means: add a line to CHANGES, then both values.
LAYOUTS = {
    "schema_version": (8, "e8c041b06cf02d25"),
    "accounts_schema_version": (2, "3ec7f1ea010491c5"),
    "training_schema_version": (7, "86edd71f47d7febd"),
    "records_schema_version": (3, "1cf1c2a4adc49471"),
    "announcements_schema_version": (4, "725c3c1329a715fb"),
}


def full(path):
    store = CampusOpsStore(path)
    ensure_accounts_schema(store)
    ensure_training_schema(store)
    ensure_records_schema(store)
    AnnouncementService(store, None)
    return store


def layout(store, part):
    rows = store.query("SELECT name, sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY type, name")
    text = "\n".join(" ".join(r["sql"].split()) for r in rows if r["name"].startswith(PREFIXES[part] + "_"))
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def numbers(store):
    return {r["key"]: int(r["value"]) for r in store.query("SELECT key, value FROM ops_meta") if r["key"] in CHANGES}


def test_a_changed_table_comes_with_a_new_number(tmp_path):
    store = full(tmp_path / "campus-ops.sqlite3")
    assert {part: (numbers(store)[part], layout(store, part)) for part in CHANGES} == LAYOUTS


def test_a_file_that_said_one_all_along_is_told_what_it_has(tmp_path):
    path = tmp_path / "campus-ops.sqlite3"
    store = full(path)
    with store.tx() as c:  # as every file was before 2026-12-28
        c.execute("DROP TABLE ops_layout_history")
        c.execute("UPDATE ops_meta SET value = '1' WHERE key IN (%s)" % ",".join("?" * len(CHANGES)), tuple(CHANGES))
    store = full(path)
    assert numbers(store) == {part: len(changes) for part, changes in CHANGES.items()}
    lines = store.query("SELECT part, version, change FROM ops_layout_history ORDER BY part, version")
    assert [(r["version"], r["change"]) for r in lines if r["part"] == "training_schema_version"] == list(enumerate(CHANGES["training_schema_version"], 1))[1:]
    full(path)
    assert store.query("SELECT part, version, change FROM ops_layout_history ORDER BY part, version") == lines


def test_an_older_build_does_not_lower_the_number(tmp_path, caplog):
    store = full(tmp_path / "campus-ops.sqlite3")
    with store.tx() as c:
        c.execute("UPDATE ops_meta SET value = '99' WHERE key = 'records_schema_version'")
    with caplog.at_level(logging.WARNING, logger="campus247.store_layout"):
        ensure_records_schema(store)
    assert numbers(store)["records_schema_version"] == 99 and "store_layout_newer part=records_schema_version file=99" in caplog.text
