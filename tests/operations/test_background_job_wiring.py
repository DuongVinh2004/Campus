"""The background loops of announcements, procedures, policy rules and policy impact: each calls a method its service has, goes on after
an error, and stops when it is cancelled. Only scripts/knowledge_platform.py starts them, so nothing else would notice a wrong name."""
import asyncio
from unittest.mock import Mock, create_autospec

import pytest
from campus247.application.announcements.jobs import announcement_jobs, proactive_jobs
from campus247.application.announcements.service import AnnouncementService
from campus247.application.answer_evidence.receipts import AnswerReceiptService
from campus247.application.policy_impact.jobs import (
    run_answer_source_notices,
    run_impact_snapshot,
)
from campus247.application.policy_impact.service import ImpactService
from campus247.application.policy_rules.jobs import run_rule_staleness
from campus247.application.policy_rules.service import PolicyRulesService
from campus247.application.proactive.engine import ProactiveEngine
from campus247.application.procedures.jobs import run_procedure_expiry
from campus247.application.procedures.service import ProcedureService


def service(kind):
    return create_autospec(kind, instance=True)


def loops():
    announcements, engine = service(AnnouncementService), service(ProactiveEngine)
    for name, make in announcement_jobs(announcements):
        yield name, make, getattr(announcements, {"announcement_publisher": "run_publisher_once", "announcement_reconcile": "run_reconcile_once",
                                                  "announcement_expiry": "run_expiry_once", "announcement_ack_reminders": "run_ack_reminders_once"}[name])
    for name, make in proactive_jobs(engine):
        yield name, make, getattr(engine, {"proactive_nudges": "run_once", "proactive_digest": "run_digest_once"}[name])
    procedures, rules, receipts, impact = service(ProcedureService), service(PolicyRulesService), service(AnswerReceiptService), service(ImpactService)
    yield "procedure_expiry", lambda: run_procedure_expiry(procedures, interval_s=0), procedures.expire_stale
    yield "rule_staleness", lambda: run_rule_staleness(rules, interval_s=0), rules.check_staleness
    yield "answer_source_notices", lambda: run_answer_source_notices(receipts, lambda *a: None, interval_s=0), receipts.notify_changed_sources
    impact.current_release = Mock(side_effect=[f"release-{i}" for i in range(1000)])
    yield "impact_snapshot", lambda: run_impact_snapshot(impact, interval_s=0), impact.on_new_release


LOOPS = {name: (make, work) for name, make, work in loops()}


@pytest.mark.asyncio
@pytest.mark.parametrize("name", LOOPS)
async def test_the_loop_does_its_work_survives_an_error_and_stops(name, monkeypatch):
    make, work = LOOPS[name]
    pause = asyncio.sleep
    monkeypatch.setattr(asyncio, "sleep", lambda seconds: pause(0))
    answers = iter([RuntimeError("the database is busy")])
    work.side_effect = lambda *args: (_ for _ in ()).throw(error) if (error := next(answers, None)) else ({"status": "ok"} if name == "impact_snapshot" else [])
    task = asyncio.create_task(make())
    async with asyncio.timeout(10):
        while work.call_count < 3 and not task.done():
            await pause(0.005)
    assert not task.done(), "an error of one pass ended the loop"
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
