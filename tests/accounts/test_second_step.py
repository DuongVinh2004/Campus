"""The second step of a sign-in (TOTP and recovery codes), who has to have one, and how a lost phone is helped."""
import concurrent.futures

import pytest

from campus247.domain import access_matrix
from campus247.domain.accounts import second_step as rules
from campus247.infrastructure.identity.secret_box import SecretBox, shared_key
from campus247.infrastructure.repositories.sqlite_accounts import ensure_accounts_schema
from campus247.ports.campus_ops import OpsError
from campus247.ports.identity import LoginRateLimited, SecondStepRequired, SecondStepWrong
from tests.accounts.test_account_routes import ask, web  # noqa: F401 -- the application over the same accounts


def code(aw, secret, ahead=0):
    """What the phone shows now, or `ahead` periods later."""
    return rules.code_at(secret, int(aw.clock().timestamp()) // rules.PERIOD_SECONDS + ahead)


def turned_on(aw, name):
    """(session, secret, recovery codes) of an account that has just set its second step up."""
    session = aw.enter(name)
    secret = aw.a.second_step.begin(session.identity)["secret"]
    return session, secret, aw.a.second_step.confirm(session.identity, code(aw, secret))["recovery_codes"]


def later(aw, **by):
    from datetime import timedelta
    aw.ahead += timedelta(**by)


def test_the_codes_are_those_of_rfc_6238():
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # "12345678901234567890", appendix B; the last six digits of its eight
    for at, eight in ((59, "94287082"), (1111111109, "07081804"), (1111111111, "14050471"), (1234567890, "89005924"), (2000000000, "69279037"),
                      (20000000000, "65353130")):
        assert rules.code_at(secret, at // 30) == eight[-6:]
        assert rules.period_of(secret, eight[-6:], at) == at // 30
        assert rules.period_of(secret, eight[-6:], at + 30) == at // 30 and rules.period_of(secret, eight[-6:], at + 61) is None
    assert len(rules.new_secret()) == 32 and rules.new_secret() != rules.new_secret()
    assert rules.app_link(secret, "gv lan").startswith("otpauth://totp/Campus%2024%2F7:gv%20lan?secret=")


def test_whoever_approves_or_publishes_marks_or_manages_accounts_is_guarded():
    guarded = {role for role in access_matrix.ROLES if rules.is_guarded([role])}
    assert guarded == {"SYSTEM_ADMIN", "KNOWLEDGE_ADMIN", "TRAINING_OFFICER", "DEPARTMENT_HEAD"}


def test_after_it_is_on_the_password_alone_is_not_enough(aw):
    other = aw.enter("qldt")
    session, secret, recovery = turned_on(aw, "qldt")
    assert aw.lives(session) and not aw.lives(other)  # what was open before had not passed it
    assert len(recovery) == len(set(recovery)) == rules.RECOVERY_CODES
    with pytest.raises(SecondStepRequired):
        aw.enter("qldt", process=aw.b)
    with pytest.raises(SecondStepWrong):
        aw.enter("qldt", code="000000" if code(aw, secret, 1) != "000000" else "000001")
    with pytest.raises(SecondStepWrong, match="vừa được dùng"):
        aw.enter("qldt", code=code(aw, secret))  # the code that confirmed it does not open a session as well
    entered = aw.enter("qldt", code=" ".join((code(aw, secret, 1)[:3], code(aw, secret, 1)[3:])), process=aw.b)
    assert aw.a.adapter.resolve_token(entered.token).mfa
    with pytest.raises(ValueError, match="Invalid credentials"):
        aw.enter("qldt", "sai mat khau", code=code(aw, secret, 1))  # a wrong password is told as before, whatever the code
    assert [row["outcome"] for row in aw.a.log.recent()][:5] == ["WRONG", "OK", "WRONG_CODE", "WRONG_CODE", "CODE_ASKED"], "the password was right and nobody typed a code"
    stored = aw.everything_stored()
    assert secret not in stored and not any(one in stored or one.replace("-", "") in stored for one in recovery)


def test_a_sign_in_with_the_password_alone_does_not_slip_in_while_it_is_turned_on(aw):
    owner = aw.enter("qldt")
    secret, checked = aw.a.second_step.begin(owner.identity)["secret"], aw.b.second_step.check

    def slow(subject, typed):
        checked(subject, typed)  # not on yet
        aw.a.second_step.confirm(owner.identity, code(aw, secret))
    aw.b.second_step.check = slow
    with pytest.raises(ValueError):
        aw.enter("qldt", process=aw.b)
    aw.b.second_step.check = checked
    assert aw.lives(owner) and aw.enter("qldt", code=code(aw, secret, 1), process=aw.b)


def test_another_key_is_said_as_it_is_and_no_wrong_code_is_counted(aw, caplog):
    session, secret, recovery = turned_on(aw, "qldt")
    held, aw.a.second_step.box = aw.a.second_step.box, SecretBox(b"x" * 32)
    for typed in [code(aw, secret, 1), recovery[0]] * rules.WRONG_CODES:
        with pytest.raises(SecondStepWrong, match="Máy chủ không đọc được"):
            aw.enter("qldt", code=typed)
    assert "account.second_step" in caplog.text and secret not in caplog.text
    aw.a.second_step.box = held
    assert aw.enter("qldt", code=code(aw, secret, 1)), "the key is back: nothing was counted against the account"
    aw.a.second_step.begin(session.identity, recovery[0])
    aw.a.second_step.box = SecretBox(b"x" * 32)
    with pytest.raises(OpsError) as told:
        aw.a.second_step.confirm(session.identity, "123456")
    assert told.value.code == "NOT_BEGUN"


def test_a_recovery_code_works_once_and_its_owner_is_told(aw):
    _, _, recovery = turned_on(aw, "gv.hoc")
    assert aw.enter("gv.hoc", code=recovery[0].upper()).identity.subject_id == aw.ids["gv.hoc"]
    with pytest.raises(SecondStepWrong):
        aw.enter("gv.hoc", code=recovery[0])
    session = aw.enter("gv.hoc", code=recovery[1])
    assert aw.a.second_step.state(session.identity)["recovery_left"] == rules.RECOVERY_CODES - 2
    told = aw.a.store.one("SELECT count(*) AS n FROM ops_notifications WHERE recipient_subject_id = ? AND title = 'Một mã dự phòng vừa được dùng'",
                          (aw.ids["gv.hoc"],))["n"]
    assert told == 2
    fresh = aw.a.second_step.new_codes(session.identity, recovery[2])["recovery_codes"]
    with pytest.raises(SecondStepWrong):
        aw.enter("gv.hoc", code=recovery[3])
    assert aw.enter("gv.hoc", code=fresh[0])


def test_wrong_codes_stop_for_an_hour_even_from_many_addresses(aw):
    _, secret, recovery = turned_on(aw, "qldt")
    for n in range(rules.WRONG_CODES):
        with pytest.raises(SecondStepWrong):
            aw.enter("qldt", code="aaaaa-aaaaa", address=f"198.51.{n}.7")
    for attempt in (code(aw, secret, 1), recovery[0]):
        with pytest.raises(LoginRateLimited):
            aw.enter("qldt", code=attempt)
    later(aw, minutes=61)
    assert aw.enter("qldt", code=code(aw, secret))


def test_the_switch_asks_the_guarded_accounts_only_and_only_until_it_is_set_up(web):  # noqa: F811
    web.a.required = True
    for name in ("sv.an", "gv.lan", "staff", "bgh", "contributor"):
        session = web.enter(name)
        assert ask(web, session, "GET", "/v1/rooms").status_code == 200, name
        assert "must_set_up_second_step" not in ask(web, session, "GET", "/v1/users/me").json()
    for name in ("owner", "admin", "qldt", "gv.hoc"):  # gv.hoc is the head of a department
        session = web.enter(name)
        held = ask(web, session, "GET", "/v1/rooms")
        assert (held.status_code, held.json()["code"]) == (403, "SECOND_STEP_SETUP_REQUIRED"), name
        assert ask(web, session, "GET", "/v1/users/me").json()["must_set_up_second_step"] is True
        assert ask(web, session, "GET", "/v1/account/second-step").json() == {"on": False, "since": None, "recovery_left": 0, "required": True}
        secret = ask(web, session, "POST", "/v1/account/second-step:begin", json={}).json()["secret"]
        assert ask(web, session, "POST", "/v1/account/second-step:confirm", json={"code": "12"}).json()["code"] == "WRONG_CODE"
        assert ask(web, session, "GET", "/v1/rooms").status_code == 403
        assert len(ask(web, session, "POST", "/v1/account/second-step:confirm", json={"code": code(web, secret)}).json()["recovery_codes"]) == 8
        assert ask(web, session, "GET", "/v1/rooms").status_code == 200
        off = ask(web, session, "POST", "/v1/account/second-step:turn-off", json={"code": code(web, secret, 1)})
        assert (off.status_code, off.json()["code"]) == (409, "SECOND_STEP_REQUIRED_HERE")
    agent = web.a.adapter.owner.mint_token(web.a.adapter.owner.directory()["agent_id"])  # the technical account never signs in with a password
    assert web.client.get("/v1/rooms", headers={"Authorization": f"Bearer {agent}"}).status_code == 200


def test_the_switch_being_off_opens_no_account(aw):
    _, secret, _ = turned_on(aw, "admin")
    assert not aw.a.required
    with pytest.raises(SecondStepRequired):
        aw.enter("admin")
    session = aw.enter("admin", code=code(aw, secret, 1))
    later(aw, seconds=60)
    assert aw.a.second_step.turn_off(session.identity, code(aw, secret)) == {"on": False}
    assert aw.lives(session) and aw.enter("admin")


def test_changing_the_phone_needs_the_old_one_and_a_sign_in_of_just_now(aw):
    session, secret, recovery = turned_on(aw, "sv.an")  # anyone may have one
    assert aw.refused(lambda: aw.a.second_step.begin(session.identity)) == (422, "WRONG_CODE")
    new = aw.a.second_step.begin(session.identity, recovery[0])["secret"]
    with pytest.raises(SecondStepRequired):
        aw.enter("sv.an")
    assert aw.enter("sv.an", code=code(aw, secret, 1))  # until the new phone answers, the old one counts
    aw.a.second_step.confirm(session.identity, code(aw, new))
    with pytest.raises(SecondStepWrong):
        aw.enter("sv.an", code=code(aw, secret, 1))
    assert aw.enter("sv.an", code=code(aw, new, 1))
    later(aw, minutes=11)
    assert aw.refused(lambda: aw.a.second_step.begin(session.identity, code(aw, new))) == (403, "SIGN_IN_AGAIN")
    assert aw.refused(lambda: aw.a.second_step.confirm(session.identity, code(aw, new))) == (409, "NOT_BEGUN")


def test_changing_the_password_keeps_the_second_step(aw):
    session, secret, _ = turned_on(aw, "gv.lan")
    aw.a.accounts.change_password(session.identity, "Mat-Khau-Cu-1", "Mua-Thu-Ha-9")
    assert aw.a.sign_in("gv.lan", "Mua-Thu-Ha-9", "", entered=True)  # what the route does right after, for the person who changed it
    with pytest.raises(SecondStepRequired):
        aw.enter("gv.lan", "Mua-Thu-Ha-9")
    assert aw.enter("gv.lan", "Mua-Thu-Ha-9", code=code(aw, secret, 1))


def test_an_administrator_helps_with_a_lost_phone_but_not_another_administrator(aw, capsys):
    admin = aw.enter("admin")
    session, _, _ = turned_on(aw, "qldt")
    assert aw.a.accounts.one(admin.identity, aw.ids["qldt"])["second_step"] is True
    aw.act(admin, "account.reset_second_step", subject_id=aw.ids["qldt"], reason="Mất điện thoại, đã gặp trực tiếp")
    assert not aw.lives(session) and aw.enter("qldt", process=aw.b)
    assert aw.refused(lambda: aw.act(admin, "account.reset_second_step", subject_id=aw.ids["qldt"], reason="Lần nữa cho chắc")) == (409, "SECOND_STEP_OFF")
    held, _, _ = turned_on(aw, "admin")
    turned_on(aw, "owner")
    for name in ("owner", "admin"):
        assert aw.refused(lambda who=name: aw.act(held, "account.reset_second_step", subject_id=aw.ids[who], reason="Mất điện thoại rồi")) == (409, "FILE_MANAGED")

    from scripts.reset_second_step import main
    store = str(aw.folder / "ops.sqlite3")
    assert main(["--store", store, "--username", "admin"]) == 0 and aw.lives(held)
    assert main(["--store", store, "--username", "admin", "--confirm"]) == 0 and not aw.lives(held)
    assert main(["--store", store, "--username", "admin", "--confirm"]) == 1
    assert aw.enter("admin")
    assert "with the password alone" in capsys.readouterr().out


def test_the_key_is_made_once_and_another_key_opens_nothing(tmp_path):
    key = shared_key(tmp_path / "a.key")
    assert shared_key(tmp_path / "a.key") == key and len(key) == 32 and [f.name for f in tmp_path.iterdir()] == ["a.key"]
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        assert len(set(pool.map(lambda _: shared_key(tmp_path / "c.key"), range(24)))) == 1
    box, other = SecretBox(key), SecretBox(shared_key(tmp_path / "b.key"))
    sealed = box.seal("abc")
    assert box.open(sealed) == "abc" and "abc" not in sealed and box.mark("abc") != other.mark("abc")
    with pytest.raises(ValueError):
        other.open(sealed)


def test_a_store_that_had_the_table_before_gets_the_column(aw):
    """Without it no sign-in at all is recorded."""
    with aw.a.accounts.store.tx() as c:
        c.execute("ALTER TABLE acc_second_step DROP COLUMN at_version")
    ensure_accounts_schema(aw.a.accounts.store)
    turned_on(aw, "qldt")
    assert aw.a.accounts.store.one("SELECT at_version FROM acc_second_step")["at_version"] > 0
