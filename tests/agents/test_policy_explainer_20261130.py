"""AG6: important rule changes become code-written nudges for the cohorts they concern; a model sentence is number-checked."""
import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from campus247.application.agents.policy_explainer import PolicyChangeProvider, check_summary, explain, summarize


def unit(uid, text, cohorts=()):
    return SimpleNamespace(unit_id=uid, path="Điều 5 > Khoản 2", doc_title="Quy định học phí 2026-2027", text=text,
                           scope={"cohorts": list(cohorts)} if cohorts else {})


OLD = unit("o1", "Học phí K68 là 18 nghìn đồng một tín chỉ.", ("K68",))
NEW = unit("n1", "Học phí K68 là 20 nghìn đồng một tín chỉ.", ("K68",))
CHANGE = {"status": "MODIFIED", "labels": ["NUMERIC"], "severity": "HIGH", "old_unit_id": "o1", "new_unit_id": "n1",
          "numeric": [{"old": "18", "new": "20"}]}


def test_the_line_is_written_by_code_from_the_change():
    assert explain(CHANGE, OLD, NEW) == "Điều 5 > Khoản 2 của «Quy định học phí 2026-2027»: số liệu đổi 18 → 20."
    assert explain({**CHANGE, "severity": "LOW"}, OLD, NEW) is None
    assert explain({"status": "ADDED", "severity": "MEDIUM"}, None, NEW).startswith("Có quy định mới")
    assert "không được" in explain({**CHANGE, "labels": ["NEGATION"], "numeric": []}, OLD, NEW)


def test_a_model_sentence_is_kept_only_with_the_changed_numbers():
    assert check_summary("Học phí K68 tăng từ 18 lên 20 nghìn đồng mỗi tín chỉ.", OLD.text, NEW.text)
    assert check_summary("Học phí K68 tăng từ 18 lên 25 nghìn đồng mỗi tín chỉ.", OLD.text, NEW.text) is None
    assert check_summary("Xem https://x.vn để biết học phí mới của khóa 68 ngay.", OLD.text, NEW.text) is None


class Impact:
    def __init__(self):
        self.snapshots = SimpleNamespace(load=lambda release: [OLD] if release == "r1" else [NEW])

    def report(self):
        return {"status": "ANALYZED", "old_release": "r1", "new_release": "r2", "items": [CHANGE]}


def test_nudges_reach_the_concerned_cohort_and_respect_the_mode():
    provider = PolicyChangeProvider(Impact(), cohort_of={"s68": 68, "s70": 70, "unknown": None}.get)
    now = datetime(2026, 11, 30, tzinfo=timezone.utc)
    got = list(provider.items(["s68", "s70", "unknown"], now))
    assert [i.subject_id for i in got] == ["s68"]          # K70 and an unknown cohort never get a K68 change
    assert got[0].kind == "POLICY_CHANGE" and got[0].key == "policy:r2:n1" and "18 → 20" in got[0].reason
    assert list(PolicyChangeProvider(Impact(), mode=lambda: "shadow").items(["s68"], now)) == []


@pytest.mark.asyncio
async def test_summarize_masks_contacts_and_checks_the_reply():
    class Gateway:
        def __init__(self):
            self.sent = []

        async def generate(self, request):
            from campus247.ports.llm import LlmResponse, LlmResponseStatus
            self.sent.append(request.input_items[0]["content"])
            value = {"sentence": "Học phí K68 tăng từ 18 lên 20 nghìn đồng một tín chỉ."}
            return LlmResponse(LlmResponseStatus.COMPLETED, "f", "f", structured_output=value, output_text=json.dumps(value))
    gateway = Gateway()
    text = await summarize(gateway, OLD.text + " Liên hệ 0912345678.", NEW.text)
    assert text.startswith("Học phí K68 tăng") and "0912345678" not in gateway.sent[0]


@pytest.mark.asyncio
async def test_a_rejected_sentence_is_paid_for_once_and_an_unreachable_model_is_asked_again(tmp_path):
    from campus247.application.agents.policy_explainer import SummaryStore, fill_summaries
    from campus247.ports.llm import LlmResponse, LlmResponseStatus

    class Gateway:
        calls, up = 0, False

        async def generate(self, request):
            self.calls += 1
            if not self.up:
                raise TimeoutError
            value = {"sentence": "từ " * 60}                                   # too long: check_summary refuses it
            return LlmResponse(LlmResponseStatus.COMPLETED, "f", "f", structured_output=value, output_text=json.dumps(value))
    provider, gateway, store = PolicyChangeProvider(Impact()), Gateway(), SummaryStore(tmp_path / "s.json")
    await fill_summaries(provider, gateway, store)
    await fill_summaries(provider, gateway, store)
    assert gateway.calls == 2                                                  # nobody answered: tried again
    gateway.up = True
    for _ in range(5):
        await fill_summaries(provider, gateway, store)
    assert gateway.calls == 3
    assert "từ từ" not in PolicyChangeProvider(Impact(), summaries=store.get).changes()[0][1]
