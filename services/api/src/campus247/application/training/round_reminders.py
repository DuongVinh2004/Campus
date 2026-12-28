"""Tells the training office that a round is still open after the last day of its plan.

A round closes when an officer closes it: the plan may have been extended by word of mouth, and closing it by the clock would shut
students out. So nothing closes by itself; the office hears of it on the day after, and twice more in the week that follows.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime, time, timedelta

from campus247.application.campus_ops.reminders import Candidate, deliver
from campus247.application.training.service import TrainingService
from campus247.domain.training import rules
from campus247.domain.training.model import ICT

LOG = logging.getLogger("campus247.training")
AFTER = timedelta(days=7)  # how long the office is told about it
TOLD = (timedelta(days=7), timedelta(days=4), timedelta(days=1))  # before the end of that time: the day after the plan, 3 and 6 days later


def late_rounds(office: TrainingService) -> list[Candidate]:
    """One for each open round past its plan and each officer."""
    now = office.clock()
    rows = office.store.query("""SELECT r.id, r.kind, r.planned_to, r.term_id, t.name, t.year_id FROM trn_rounds r JOIN trn_terms t ON t.id = r.term_id
                                 WHERE r.opened_at IS NOT NULL AND r.closed_at IS NULL AND r.deleted_at IS NULL AND t.deleted_at IS NULL AND r.planned_to < ?""",
                              (now.astimezone(ICT).date().isoformat(),))
    officers = office.officers() if rows else []
    found = []
    for row in rows:
        last = date.fromisoformat(row["planned_to"])
        label = rules.ROUND_LABELS[row["kind"]]
        text = (f"Đợt {label} đã quá ngày dự kiến mà vẫn mở", f"{row['name']}: kế hoạch đến hết ngày {last:%d/%m/%Y}. Đợt vẫn nhận sinh viên cho tới khi bạn đóng.")

        def say(_left: timedelta, text: tuple[str, str] = text) -> tuple[str, str]:
            return text
        found += [Candidate(f"round:{row['id']}", officer, "TRAINING_ROUND", datetime.combine(last + timedelta(days=1), time(), ICT) + AFTER, say,
                            f"/training?tab=rounds&year={row['year_id']}&term={row['term_id']}", TOLD) for officer in officers]
    return found


def remind(office: TrainingService) -> int:
    waiting = late_rounds(office)
    return deliver(office.store, waiting, now=office.clock()) if waiting else 0


async def run_round_reminders(office: TrainingService, *, every_s: float = 1800.0, passes: int | None = None) -> None:
    """Repeat `remind` until cancelled (or `passes` times, for tests). A failed pass is logged and tried again."""
    done = 0
    while passes is None or done < passes:
        try:
            sent = await asyncio.to_thread(remind, office)
            if sent:
                LOG.info("round_reminders_sent count=%d", sent)
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001 -- keep the loop alive; the next pass tries again
            LOG.warning("round_reminders_failed kind=%s", type(error).__name__)
        done += 1
        if passes is None or done < passes:
            await asyncio.sleep(every_s)
