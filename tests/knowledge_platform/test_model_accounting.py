import json

import pytest

from model_usage_accounting import accounting_continuation, exceeds, native_snapshot


def test_uncapped_continuation_preserves_usage_and_crosses_old_caps():
    previous={"counts":{"http":20000,"inference":10000,"tokens":5000000}}
    counts,caps=accounting_continuation(previous)
    assert counts==previous["counts"] and counts is not previous["counts"]
    assert all(cap is None for cap in caps.values())
    assert not any(exceeds(counts[k]+1,caps[k]) for k in counts)
    assert exceeds(10001,10000)


def test_snapshot_orders_six_digit_ordinals_and_rejects_regression(retained_directory):
    def record(ordinal,http,tokens):
        value={"counts":{"inference":ordinal,"http":http,"tokens":tokens},"caps":{"http":None,"inference":None,"tokens":None}}
        (retained_directory/f"native-{ordinal:05d}-reservation.json").write_text(json.dumps(value),encoding="utf-8")
    record(99999,150000,7000000)
    record(100000,150001,7000001)
    assert native_snapshot(retained_directory,lambda p:p)["counts"]["inference"]==100000
    record(100001,150002,6000000)
    with pytest.raises(ValueError,match="regressed"):
        native_snapshot(retained_directory,lambda p:p)


def test_a_record_is_written_whole_and_a_taken_name_is_refused(tmp_path, monkeypatch):
    # A crash or disk snapshot mid-write left an empty newest record that every later start refused (2026-12-16).
    import os
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    import serve_rag_models
    monkeypatch.setattr(serve_rag_models, "checked", lambda p: p)
    synced = []
    real_fsync = os.fsync
    monkeypatch.setattr(serve_rag_models.os, "fsync", lambda fd: (synced.append(fd), real_fsync(fd)))
    seen_before_rename = []
    real_rename = os.rename
    def rename(src, dst):
        seen_before_rename.append((Path(dst).exists(), json.loads(Path(src).read_text(encoding="utf-8"))))
        real_rename(src, dst)
    monkeypatch.setattr(serve_rag_models.os, "rename", rename)
    value = {"counts": {"http": 0, "inference": 7, "tokens": 70}}
    serve_rag_models.retain(tmp_path, "native-00007-reservation", value)
    assert seen_before_rename == [(False, value)] and len(synced) == 1
    assert json.loads((tmp_path / "native-00007-reservation.json").read_text(encoding="utf-8")) == value
    assert sorted(p.name for p in tmp_path.iterdir()) == ["native-00007-reservation.json"]
    with pytest.raises(FileExistsError):
        serve_rag_models.retain(tmp_path, "native-00007-reservation", value)
    assert native_snapshot(tmp_path, lambda p: p)["counts"]["inference"] == 7
