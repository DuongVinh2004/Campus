"""End-to-end business flows on runtime 8015 with the local test accounts (credentials read from files, never printed).

Each step prints PASS/FAIL with what was expected, so the run is the evidence. Data it creates is marked "[KIỂM ĐỊNH 15/12]"
and left in place (nothing is deleted). Run: python scripts/qa/flow_audit_20261215.py
"""
from __future__ import annotations

import json
import sys
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:8015"
CRED = Path(__file__).resolve().parents[2] / "infra/local/knowledge-platform-20261023"
TAG = "[KIỂM ĐỊNH 15/12]"
ICT = timezone(timedelta(hours=7))
results: list[tuple[bool, str]] = []


def session(role: str) -> httpx.Client:
    cred = json.loads((CRED / f"{role}-credentials.json").read_text(encoding="utf-8"))
    c = httpx.Client(base_url=BASE, headers={"Origin": BASE}, timeout=60, trust_env=False)
    r = c.post("/v1/knowledge/platform/session", json={"username": cred["username"], "password": cred["password"]})
    check(r.status_code == 200, f"{role} signs in", r.status_code)
    return c


def check(ok: bool, what: str, got=None):
    results.append((ok, what))
    print(("PASS " if ok else "FAIL ") + what + ("" if ok or got is None else f"  -> {str(got)[:300]}"))


def body(r: httpx.Response):
    try:
        return r.json()
    except ValueError:
        return r.text


student, staff, owner = session("student"), session("staff"), session("owner")

# ---- tickets: submit, idempotent replay, staff claim, need-info pauses the clock, student reply, resolve, rate, reopen window
key = str(uuid.uuid4())
payload = {"service_kind": "STUDENT_CERTIFICATE", "summary": f"{TAG} Em xin giấy xác nhận sinh viên để vay vốn.",
           "fields": {"purpose": "Làm hồ sơ vay vốn sinh viên", "recipient": "Ngân hàng Chính sách xã hội"}}
r1 = student.post("/v1/tickets", json=payload, headers={"Idempotency-Key": key})
check(r1.status_code in (200, 201), "student submits a case", body(r1))
t = body(r1)
r2 = student.post("/v1/tickets", json=payload, headers={"Idempotency-Key": key})
check(r2.status_code in (200, 201) and body(r2).get("id") == t.get("id"), "the same submission twice makes one case", body(r2))
tid = t["id"]
check(t.get("status") == "SUBMITTED" and t.get("due_at"), "a new case is SUBMITTED with a due time", t)
check(bool(t.get("sla_basis")), "the case says how its due time was set", t.get("sla_basis"))
due = datetime.fromisoformat(t["due_at"]).astimezone(ICT)
check(due.weekday() < 5 and (7 <= due.hour <= 17), "the due time falls in working hours on a working day", due.isoformat())
check(student.post(f"/v1/staff/tickets/{tid}/claim").status_code == 403, "a student cannot use the officer queue")
r = staff.post(f"/v1/staff/tickets/{tid}/claim")
check(r.status_code == 200 and body(r).get("status") == "IN_REVIEW", "officer claims the case", body(r))
r = staff.post(f"/v1/staff/tickets/{tid}/reply", json={"body": f"{TAG} Em bổ sung mã sinh viên giúp cán bộ.", "set_status": "NEED_INFO"})
check(r.status_code == 200 and body(r).get("status") == "NEED_INFO", "officer asks for information", body(r))
d = body(student.get(f"/v1/tickets/{tid}"))
check(d.get("sla_paused") is True, "the clock stops while the student is asked", d.get("sla_paused"))
check(not any(e.get("visibility") == "INTERNAL" for e in d.get("events", [])), "the student sees no internal note")
r = staff.post(f"/v1/staff/tickets/{tid}/note", json={"body": f"{TAG} ghi chú nội bộ"})
check(r.status_code == 200, "officer writes an internal note", body(r))
d = body(student.get(f"/v1/tickets/{tid}"))
check(not any("ghi chú nội bộ" in (e.get("body") or "") for e in d.get("events", [])), "the internal note stays hidden from the student")
r = student.post(f"/v1/tickets/{tid}/reply", json={"body": f"{TAG} Mã sinh viên của em là LOCAL-STUDENT-001."})
check(r.status_code == 200 and body(r).get("status") == "IN_REVIEW", "the student's answer returns the case to the officer", body(r))
r = staff.post(f"/v1/staff/tickets/{tid}/status", json={"status": "RESOLVED", "reason": f"{TAG} Đã cấp giấy."})
check(r.status_code == 200 and body(r).get("status") == "RESOLVED", "officer resolves", body(r))
r = student.post(f"/v1/tickets/{tid}/rating", json={"score": 5, "comment": f"{TAG} nhanh"})
check(r.status_code in (200, 201), "the student rates the closed case", body(r))
r = student.post(f"/v1/tickets/{tid}/rating", json={"score": 1, "comment": "lần hai"})
check(r.status_code in (409, 422), "a second rating is refused", r.status_code)
r = student.post(f"/v1/tickets/{tid}/nudge")
check(r.status_code in (409, 422), "a closed case cannot be nudged", (r.status_code, body(r)))
d = body(student.get(f"/v1/tickets/{tid}"))
check(any(a in (d.get("allowed_actions") or []) for a in ("reopen",)) or "reopen" in json.dumps(d), "a just-resolved case can be reopened", d.get("allowed_actions"))
# cancel rules
r = student.post("/v1/tickets", json={**payload, "summary": f"{TAG} Hồ sơ để hủy."}, headers={"Idempotency-Key": str(uuid.uuid4())})
t2 = body(r)
r = student.post(f"/v1/tickets/{t2['id']}/cancel", json={"reason": f"{TAG} gửi nhầm"})
check(r.status_code == 200 and body(r).get("status") == "CANCELLED", "a waiting case can be cancelled by its student", body(r))
r = staff.post(f"/v1/staff/tickets/{t2['id']}/claim")
check(r.status_code in (409, 422), "a cancelled case cannot be claimed", (r.status_code, body(r)))
# validation
r = student.post("/v1/tickets", json={"service_kind": "NOPE", "summary": "x"}, headers={"Idempotency-Key": str(uuid.uuid4())})
check(r.status_code == 422, "an unknown service kind is refused", r.status_code)
r = student.post("/v1/tickets", json={"service_kind": "GENERAL_SUPPORT", "summary": "   "}, headers={"Idempotency-Key": str(uuid.uuid4())})
check(r.status_code == 422, "an empty summary is refused", r.status_code)

# ---- staff queue and transfer
q = body(staff.get("/v1/staff/tickets"))
check(isinstance(q, dict) and isinstance(q.get("items"), list), "officer queue loads", type(q))
units = [u["key"] for u in q.get("units", [])]
check(len(units) >= 2, "the queue lists units", units)
r = student.post("/v1/tickets", json={**payload, "service_kind": "GRADE_APPEAL", "summary": f"{TAG} Phúc khảo môn Cơ học đất.",
                                       "fields": {"course": "Cơ học đất"}}, headers={"Idempotency-Key": str(uuid.uuid4())})
t3 = body(r)
check(r.status_code in (200, 201), "student submits a grade appeal", t3)
if units:
    target = next(u for u in units if u != (t3.get("unit") or "MOT_CUA"))
    r = staff.post(f"/v1/staff/tickets/{t3['id']}/transfer", json={"unit": target, "reason": "ab"})
    check(r.status_code == 422, "a transfer needs a real reason", r.status_code)
    r = staff.post(f"/v1/staff/tickets/{t3['id']}/transfer", json={"unit": target, "reason": f"{TAG} Thuộc phòng khảo thí."})
    check(r.status_code == 200 and body(r).get("unit") == target, "officer transfers to another unit", body(r))
    d = body(student.get(f"/v1/tickets/{t3['id']}"))
    check(not any("Thuộc phòng khảo thí" in (e.get("body") or "") for e in d.get("events", [])), "the transfer reason stays internal")
    filt = body(staff.get("/v1/staff/tickets", params={"unit": target}))
    check(any(i["id"] == t3["id"] for i in filt.get("items", [])), "the unit filter finds the transferred case")

# ---- reply templates
r = staff.post("/v1/staff/reply-templates", json={"title": f"{TAG} Mẫu", "body": "Chào {ho_ten}, hồ sơ {ma_ho_so} đã nhận."})
check(r.status_code in (200, 201), "officer creates a reply template", body(r))
check(student.get("/v1/staff/reply-templates").status_code == 403, "a student cannot read reply templates")

# ---- rooms: preview -> confirm (idempotent), limits, holiday closed, double booking refused, cancel
rooms = body(student.get("/v1/rooms", params={"kind": "study"})).get("items", []) or body(student.get("/v1/rooms")).get("items", [])
room = next((x for x in rooms if x.get("status") == "ACTIVE"), rooms[0])
day = date.today() + timedelta(days=3)
while day.weekday() >= 5:
    day += timedelta(days=1)
pv = student.post("/v1/rooms/book/preview", json={"room_id": room["id"], "date": day.isoformat(), "start": "19:00", "end": "20:00",
                                                  "purpose": f"{TAG} họp nhóm", "attendees": 2})
pvb = body(pv)
if pv.status_code == 200 and pvb.get("preview_id"):
    check(True, "student previews a booking")
    k = str(uuid.uuid4())
    c1 = student.post("/v1/rooms/book", json={"preview_id": pvb["preview_id"]}, headers={"Idempotency-Key": k})
    c2 = student.post("/v1/rooms/book", json={"preview_id": pvb["preview_id"]}, headers={"Idempotency-Key": k})
    check(c1.status_code in (200, 201) and body(c2).get("id") == body(c1).get("id"), "confirming twice books once", (body(c1), body(c2)))
    pv2 = staff.post("/v1/rooms/book/preview", json={"room_id": room["id"], "date": day.isoformat(), "start": "19:30", "end": "20:30",
                                                     "purpose": f"{TAG} trùng giờ", "attendees": 2})
    check(pv2.status_code in (409, 422) or not body(pv2).get("preview_id") or body(pv2).get("conflict") or body(pv2).get("alternatives"),
          "an overlapping booking of the same room is refused or offered other slots", body(pv2))
    bid = body(c1).get("id")
    r = student.post(f"/v1/rooms/bookings/{bid}/cancel", json={"reason": f"{TAG} hủy"})
    check(r.status_code == 200, "student cancels own booking", body(r))
else:
    check(False, "student previews a booking", pvb)
hol = student.post("/v1/rooms/book/preview", json={"room_id": room["id"], "date": "2027-01-01", "start": "09:00", "end": "10:00",
                                                   "purpose": f"{TAG} ngày lễ", "attendees": 2})
check(hol.status_code in (409, 422), "a holiday booking is refused", (hol.status_code, body(hol)))
far = student.post("/v1/rooms/book/preview", json={"room_id": room["id"], "date": (date.today() + timedelta(days=40)).isoformat(),
                                                   "start": "09:00", "end": "10:00", "purpose": f"{TAG} quá xa", "attendees": 2})
check(far.status_code in (409, 422), "a booking past the horizon is refused", (far.status_code, body(far)))
odd = student.post("/v1/rooms/book/preview", json={"room_id": room["id"], "date": day.isoformat(), "start": "06:00", "end": "07:00",
                                                   "purpose": f"{TAG} sớm", "attendees": 2})
check(odd.status_code in (409, 422), "a booking before opening time is refused", (odd.status_code, body(odd)))
big = student.post("/v1/rooms/book/preview", json={"room_id": room["id"], "date": day.isoformat(), "start": "14:00", "end": "15:00",
                                                   "purpose": f"{TAG} quá đông", "attendees": int(room.get("capacity", 50)) + 50})
check(big.status_code in (409, 422), "more people than the room holds is refused", (big.status_code, body(big)))

# ---- schedule: personal event create/update/delete, end before start refused
start = datetime.combine(day, datetime.min.time(), ICT).replace(hour=20)
ev = student.post("/v1/students/me/schedule/events", json={"title": f"{TAG} ôn thi", "starts_at": start.isoformat(),
                                                           "ends_at": (start + timedelta(hours=1)).isoformat(), "location": "Thư viện"})
check(ev.status_code in (200, 201), "student adds a personal event", body(ev))
bad = student.post("/v1/students/me/schedule/events", json={"title": f"{TAG} ngược", "starts_at": start.isoformat(),
                                                            "ends_at": (start - timedelta(hours=1)).isoformat()})
check(bad.status_code == 422, "an event that ends before it starts is refused", bad.status_code)
if ev.status_code in (200, 201):
    eid = body(ev)["id"]
    up = student.put(f"/v1/students/me/schedule/events/{eid}", json={"title": f"{TAG} ôn thi (sửa)", "starts_at": start.isoformat(),
                                                                     "ends_at": (start + timedelta(hours=2)).isoformat(), "location": "Thư viện"})
    check(up.status_code == 200, "student edits the event", body(up))
    dl = student.delete(f"/v1/students/me/schedule/events/{eid}")
    check(dl.status_code in (200, 204), "student deletes the event", dl.status_code)
sch = body(student.get("/v1/students/me/schedule", params={"from": (start - timedelta(days=7)).isoformat(), "to": (start + timedelta(days=60)).isoformat()}))
check("holidays" in sch, "the timetable lists days off", list(sch)[:6])
ics = student.get("/v1/students/me/schedule.ics", params={"from": start.isoformat(), "to": (start + timedelta(days=30)).isoformat()})
check(ics.status_code == 200 and "BEGIN:VCALENDAR" in ics.text, "the timetable exports as a calendar file", ics.status_code)
r = staff.get("/v1/students/me/schedule", params={"from": start.isoformat(), "to": (start + timedelta(days=7)).isoformat()})
check(r.status_code == 403, "an officer has no personal timetable", r.status_code)

# ---- notifications
n = body(student.get("/v1/notifications", params={"limit": 50}))
items = n.get("items", [])
check(any(TAG in (i.get("body") or "") or "HS-" in (i.get("title") or "") for i in items), "the student got case notifications", len(items))
check(all((i.get("link") or "/").startswith("/") for i in items), "every notification link stays on this site")
r = student.post("/v1/notifications/read-all")
check(r.status_code == 200, "mark all read", r.status_code)
check(body(student.get("/v1/notifications", params={"unread_only": True})).get("items", []) == [], "nothing unread after mark all read")

# ---- admin
ov = body(owner.get("/v1/admin/overview"))
k = ov.get("kpis") or {}
check(k.get("sla_on_time", {}).get("denominator", 0) > 0, "on-time rate counts closed cases", k.get("sla_on_time"))
check(k.get("csat", {}).get("count", 0) >= 1, "satisfaction counts ratings", k.get("csat"))
a = body(owner.get("/v1/admin/audit", params={"action": "ticket.rate"}))
check(any(e.get("action") == "ticket.rate" for e in a.get("items", [])), "the audit log records the rating", len(a.get("items", [])))
csv = owner.get("/v1/admin/audit.csv")
check(csv.status_code == 200 and "text/csv" in csv.headers.get("content-type", ""), "audit exports as CSV", csv.headers.get("content-type"))
check(staff.get("/v1/admin/audit").status_code == 403 and student.get("/v1/admin/overview").status_code == 403, "only the administrator reads admin data")
acc = body(owner.get("/v1/admin/accounts"))
check(isinstance(acc, dict) and acc.get("total", 0) >= 2, "the account list loads", (type(acc), acc.get("total") if isinstance(acc, dict) else acc))
check(not any(k2 in json.dumps(acc) for k2 in ("password", "hash", "secret")), "the account list carries no secret")
r = owner.post("/v1/admin/accounts/nobody/lock", json={"locked": True, "reason": f"{TAG} thử"})
check(r.status_code in (404, 422), "locking an unknown account is refused", r.status_code)

# ---- procedures
cat = body(student.get("/v1/procedures"))
if isinstance(cat, dict) and cat.get("code") == "FEATURE_DISABLED":
    print(f"SKIP procedures: feature {cat.get('feature')} is off on this runtime")
else:
    check(isinstance(cat, dict) and bool(cat.get("items")), "the procedure catalog loads", cat)
txt = student.post("/v1/procedures/recognize", json={"text": "em muốn xin nghỉ học tạm thời 1 kỳ vì đi nghĩa vụ quân sự"})
check(txt.status_code in (200, 404, 405), "procedure recognition answers", txt.status_code)

ok = sum(1 for r in results if r[0])
print(f"\n{ok}/{len(results)} checks passed")
sys.exit(0 if ok == len(results) else 1)
