"use client";

// Making accounts, changing them and giving a temporary password (Vietnamese only, SYSTEM_ADMIN). A temporary password is shown once,
// right after the confirmation: the server keeps only its digest, so closing the list without saving it means issuing a new one.
import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { Copy, Download, FileSpreadsheet, KeyRound, Smartphone, UserPlus } from "lucide-react";
import { AccessibleDialog } from "@/components/shared/AccessibleDialog";
import { DateInput } from "@/components/shared/DateInput";
import { CheckedForm, Field, FilePick } from "@/components/shared/fields";
import { Facts, Loading, LoadError, NOTE_MIN, REASON_MAX, RecordOutcome, SaveFileButton, useLoad, useRecordWrite, useUnsaved } from "@/features/records/shared";
import { accountsAdminApi, type AccountDetail, type AccountFields, type AccountResult, type TemporaryAccount } from "@/lib/account-api";
import { ROLE_LABEL } from "@/lib/role-labels";
import { viDateTime } from "@/lib/training-api";

export type AccountWork = { kind: "create" } | { kind: "import" } | { kind: "open"; subjectId: string; name: string };

/** The two ways to add accounts, above the list. */
export function AddAccounts({ onWork }: { onWork: (work: AccountWork) => void }) {
  return (
    <div className="rec-actions">
      <button type="button" className="fluent-btn-primary" onClick={() => onWork({ kind: "create" })}><UserPlus size={18} aria-hidden="true" />Tạo tài khoản</button>
      <button type="button" className="fluent-btn-secondary" onClick={() => onWork({ kind: "import" })}><FileSpreadsheet size={18} aria-hidden="true" />Tạo từ tệp Excel</button>
    </div>
  );
}

// A write of any form inside the dialog holds it open: its answer can carry a password that is shown only once.
const Hold = createContext<() => () => void>(() => () => {});
function useHold(busy: boolean) {
  const hold = useContext(Hold);
  useEffect(() => busy ? hold() : undefined, [busy, hold]);
}

/** One piece of work on accounts in a dialog. `anyone` is an account of the list: the roles and departments to choose from come with it. */
export function AccountDialog({ work, anyone, onClose, onDone }: { work: AccountWork; anyone: string; onClose: () => void; onDone: () => void }) {
  const [made, setMade] = useState<TemporaryAccount[] | null>(null);
  const [lost, setLost] = useState(false);
  const [writing, setWriting] = useState(0);
  const hold = useCallback(() => { setWriting(n => n + 1); return () => setWriting(n => n - 1); }, []);
  const close = () => { if (!writing) onClose(); };
  const finish = (result: AccountResult, passwords: boolean) => {
    onDone();
    if (result.accounts?.length) setMade(result.accounts); else if (passwords) setLost(true); else onClose();
  };
  if (made) return <Passwords accounts={made} onClose={onClose} />;
  const title = work.kind === "create" ? "Tạo tài khoản" : work.kind === "import" ? "Tạo tài khoản từ tệp Excel" : work.name;
  return (
    <AccessibleDialog open closeOnBackdrop={false} onClose={close} preventClose={writing > 0} labelledBy="account-title" className="campus-sheet adm-account-sheet">
      <div className="campus-sheet-head"><h2 id="account-title">{title}</h2></div>
      {lost ? <>
        <div className="campus-alert" data-tone="warning"><p>Đã ghi xong, nhưng mật khẩu tạm chỉ hiện một lần và lần đó đã mất kết nối. Mở tài khoản và cấp lại mật khẩu tạm.</p></div>
        <div className="campus-sheet-foot"><button type="button" className="fluent-btn-primary" onClick={onClose}>Đóng</button></div>
      </> : <Hold.Provider value={hold}>{work.kind === "import" ? <Import onClose={close} onDone={finish} /> : <Editor subjectId={work.kind === "open" ? work.subjectId : null} anyone={anyone} onClose={close} onDone={finish} />}</Hold.Provider>}
    </AccessibleDialog>
  );
}

function Editor({ subjectId, anyone, onClose, onDone }: { subjectId: string | null; anyone: string; onClose: () => void; onDone: (result: AccountResult, passwords: boolean) => void }) {
  const found = useLoad(`admin-account:${subjectId ?? anyone}`, () => accountsAdminApi.one(subjectId ?? anyone));
  if (found.error || found.forbidden) return <LoadError missing={found.missing} message={found.error} denied={"Chỉ quản trị hệ thống làm được việc này."} onRetry={found.reload} />;
  if (!found.data) return <Loading label="Đang mở tài khoản…" />;
  const account = subjectId ? found.data : null;
  return (
    <>
      {account && <Facts items={[
        { label: "Tên đăng nhập", value: account.username }, { label: "Mã", value: account.code || "Chưa có" }, { label: "Vai trò", value: account.roles.map(role => ROLE_LABEL[role] ?? role).join(", ") },
        { label: "Mật khẩu", value: account.must_change ? `Đang dùng mật khẩu tạm, hết hạn ${viDateTime(account.temp_expires_at)}` : account.password_changed_at ? `Đổi lần cuối ${viDateTime(account.password_changed_at)}` : account.can_reset ? "Mật khẩu ban đầu, chưa đổi trên web" : "Đổi bằng tệp trên máy chủ" },
      ]} />}
      {account && !account.editable ? <p className="campus-note">Tài khoản này được quản lý bằng tệp trên máy chủ nên không sửa ở đây.</p> : <AccountForm account={account} choices={found.data} onClose={onClose} onDone={result => onDone(result, !account)} />}
      {account && <Extra account={account} onDone={onDone} />}
      {account && !account.editable && <div className="campus-sheet-foot"><button type="button" className="fluent-btn-secondary" onClick={onClose}>Đóng</button></div>}
    </>
  );
}

const EMPTY: AccountFields = { username: "", role: "STUDENT", display_name: "", student_code: "", staff_code: "", class_code: "", program_code: "", cohort: "", department_code: "", heads_department: false, service_unit: "", birth_date: "" };
// What only one role has: it is sent for that role alone, and taken away when the role is.
const ONLY: Record<string, (keyof AccountFields)[]> = { STUDENT: ["student_code", "class_code", "program_code", "cohort"], LECTURER: ["department_code", "heads_department"], SUPPORT_OFFICER: ["service_unit"] };
const DESK = "MOT_CUA";

function AccountForm({ account, choices, onClose, onDone }: { account: AccountDetail | null; choices: AccountDetail; onClose: () => void; onDone: (result: AccountResult) => void }) {
  const write = useRecordWrite();
  useHold(write.busy);
  const start: AccountFields = account ? { ...EMPTY, username: account.username, role: account.roles.find(role => role !== "DEPARTMENT_HEAD") ?? "STUDENT", display_name: account.display_name,
    class_code: account.class_code ?? "", program_code: account.program_code ?? "", cohort: account.cohort ?? "", department_code: account.department_code ?? "", heads_department: account.heads_department, service_unit: account.service_unit ?? "", birth_date: account.birth_date ?? "" } : EMPTY;
  const [form, setForm] = useState(start);
  const set = (part: Partial<AccountFields>) => { write.clear(); setForm(now => ({ ...now, ...part })); };
  const student = form.role === "STUDENT", lecturer = form.role === "LECTURER";
  const text = (name: Exclude<keyof AccountFields, "heads_department">) => ({ value: form[name], onChange: (event: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => set({ [name]: event.target.value }) });
  // A student becomes staff, or the other way round, with a new account (the API refuses the change).
  const roles = Object.entries(choices.roles_allowed).filter(([key]) => !account || (key === "STUDENT") === (start.role === "STUDENT"));
  const save = async () => {
    const own = (Object.keys(form) as (keyof AccountFields)[]).filter(key => !(student && key === "staff_code") && Object.entries(ONLY).every(([role, keys]) => role === form.role || !keys.includes(key)));
    const given = Object.fromEntries(own.filter(key => account ? form[key] !== start[key] : form[key] !== "" && form[key] !== false).map(key => [key, form[key]]));
    // Leaving a role drops what only that role has: the department and its head, or the office.
    if (account && start.role !== form.role) for (const key of ONLY[start.role] ?? []) if (start[key]) Object.assign(given, { [key]: key === "heads_department" ? false : "" });
    const result = await write.run(account ? accountsAdminApi.update(account.subject_id, given) : accountsAdminApi.create(given), account
      ? { title: "Lưu thay đổi của tài khoản?", confirmLabel: "Lưu thay đổi" } : { title: "Tạo tài khoản này?", confirmLabel: "Tạo tài khoản" });
    if (result) onDone(result);
  };
  return (
    <CheckedForm label={account ? "Sửa tài khoản" : "Tạo tài khoản"} submit={account ? "Lưu thay đổi" : "Tạo tài khoản"} busy={write.busy} onSubmit={() => void save()} onClose={onClose}>
      <Field label="Vai trò"><select {...text("role")}>{roles.map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></Field>
      <Field label="Họ và tên"><input required maxLength={100} autoComplete="off" {...text("display_name")} /></Field>
      {!account && <Field label="Tên đăng nhập" hint="Chữ không dấu, số, dấu chấm."><input required maxLength={60} autoComplete="off" autoCapitalize="none" spellCheck={false} {...text("username")} /></Field>}
      {!account && (student
        ? <Field label="Mã sinh viên"><input required maxLength={30} autoComplete="off" {...text("student_code")} /></Field>
        : <Field label="Mã cán bộ"><input required maxLength={30} autoComplete="off" {...text("staff_code")} /></Field>)}
      {student && <Field label="Lớp"><input maxLength={30} autoComplete="off" {...text("class_code")} /></Field>}
      {student && <Field label="Mã ngành"><input maxLength={30} autoComplete="off" {...text("program_code")} /></Field>}
      {student && <Field label="Khóa"><input maxLength={30} autoComplete="off" {...text("cohort")} /></Field>}
      {lecturer && (Object.keys(choices.departments).length > 0
        ? <Field label="Bộ môn"><select {...text("department_code")}><option value="">Chưa chọn</option>{Object.entries(choices.departments).map(([code, name]) => <option key={code} value={code}>{name}</option>)}</select></Field>
        : <Field label="Mã bộ môn"><input maxLength={30} autoComplete="off" {...text("department_code")} /></Field>)}
      {form.role === "SUPPORT_OFFICER" && choices.service_units && <Field label="Đơn vị xử lý hồ sơ" hint="Cán bộ của một phòng chỉ thấy hồ sơ đang ở phòng đó và hồ sơ mình đang giữ."><select {...text("service_unit")}>
        {!form.service_unit && <option value="">Chưa gắn (thấy mọi hồ sơ)</option>}{Object.entries(choices.service_units).map(([key, name]) => <option key={key} value={key}>{key === DESK ? `${name} (thấy mọi hồ sơ)` : name}</option>)}</select></Field>}
      <Field label="Ngày sinh (không bắt buộc)"><DateInput value={form.birth_date} onChange={event => set({ birth_date: event.target.value })} /></Field>
      {lecturer && <label className="campus-check" data-wide><input type="checkbox" checked={form.heads_department} onChange={event => set({ heads_department: event.target.checked })} /><span>Là trưởng bộ môn: duyệt bảng điểm và phân công của bộ môn này</span></label>}
      <RecordOutcome write={write} />
    </CheckedForm>
  );
}

const HELP = {
  reset: { title: "Cấp mật khẩu tạm", submit: "Cấp mật khẩu tạm", call: accountsAdminApi.resetPassword },
  second: { title: "Gỡ xác thực hai bước", submit: "Gỡ xác thực hai bước", call: accountsAdminApi.resetSecondStep },
  clear: { title: "Xóa thông tin liên hệ", submit: "Xóa thông tin", call: accountsAdminApi.clearContact },
};

/** A new temporary password, help for somebody who lost the phone of the second step, and deleting what the person wrote about themselves (for a request to delete personal data). */
function Extra({ account, onDone }: { account: AccountDetail; onDone: (result: AccountResult, passwords: boolean) => void }) {
  const write = useRecordWrite();
  useHold(write.busy);
  const [open, setOpen] = useState<keyof typeof HELP | null>(null);
  const send = async (reason: string) => {
    if (!open) return;
    const { title, submit, call } = HELP[open];
    const result = await write.run(call(account.subject_id, reason), { title: `${title}?`, confirmLabel: submit, destructive: true });
    if (result) onDone(result, open === "reset");
  };
  const secondStep = account.can_reset && account.second_step;
  if (!account.can_reset && !account.has_contact) return null;
  return (
    <div className="adm-account-extra">
      {open ? (
        <CheckedForm label={HELP[open].title} title={HELP[open].title} submit={HELP[open].submit} danger busy={write.busy} onEdit={write.clear}
          onClose={() => { setOpen(null); write.clear(); }} onSubmit={data => void send(String(data.get("reason")).trim())}>
          <Field wide label={`Lý do (ít nhất ${NOTE_MIN} ký tự)`} hint="Lý do được ghi vào nhật ký."><textarea name="reason" rows={2} required data-min={NOTE_MIN} maxLength={REASON_MAX} data-need="lý do" /></Field>
        </CheckedForm>
      ) : (
        <div className="rec-actions">
          {account.can_reset && <button type="button" className="fluent-btn-secondary" onClick={() => setOpen("reset")}><KeyRound size={18} aria-hidden="true" />Cấp mật khẩu tạm</button>}
          {secondStep && <button type="button" className="fluent-btn-secondary" onClick={() => setOpen("second")}><Smartphone size={18} aria-hidden="true" />Gỡ xác thực hai bước</button>}
          {account.has_contact && <button type="button" className="campus-text-button" data-tone="danger" onClick={() => setOpen("clear")}>Xóa thông tin liên hệ người này tự ghi</button>}
        </div>
      )}
      <RecordOutcome write={write} />
    </div>
  );
}

function Import({ onClose, onDone }: { onClose: () => void; onDone: (result: AccountResult, passwords: boolean) => void }) {
  const write = useRecordWrite();
  useHold(write.busy);
  const [file, setFile] = useState<File | null>(null);
  const read = async () => {
    const result = file && await write.run(accountsAdminApi.fromFile(file), { title: "Tạo các tài khoản trong tệp?", confirmLabel: "Tạo tài khoản" });
    if (result) onDone(result, true);
  };
  return (
    <CheckedForm label="Tạo tài khoản từ tệp" note="Mỗi dòng là một tài khoản, tối đa 200 dòng. Một dòng sai thì chưa tài khoản nào được tạo." submit="Đọc tệp" busy={write.busy} onSubmit={() => void read()} onClose={onClose}>
      <div data-wide><SaveFileButton path={accountsAdminApi.templatePath} plain>Tải tệp mẫu</SaveFileButton></div>
      <FilePick label="Tệp danh sách tài khoản" name="file" accept=".xlsx,.csv" hint="Tệp .xlsx hoặc .csv, tối đa 1 MB." required file={file} onFile={chosen => { setFile(chosen); write.clear(); }} />
      <RecordOutcome write={write} />
    </CheckedForm>
  );
}

const asText = (accounts: TemporaryAccount[]) => [["Họ và tên", "Mã", "Tên đăng nhập", "Mật khẩu tạm", "Dùng được đến"], ...accounts.map(a => [a.display_name, a.code, a.username, a.temporary_password, viDateTime(a.expires_at)])].map(line => line.join("\t")).join("\r\n");

function Passwords({ accounts, onClose }: { accounts: TemporaryAccount[]; onClose: () => void }) {
  const [told, setTold] = useState("");
  useUnsaved(true); // reload, a link or Back would lose the list for good
  const copy = async () => { try { await navigator.clipboard.writeText(asText(accounts)); setTold("Đã sao chép."); } catch { setTold("Trình duyệt không cho sao chép. Hãy tải tệp hoặc chép tay."); } };
  const save = () => {
    const url = URL.createObjectURL(new Blob(["\ufeff", asText(accounts)], { type: "text/plain;charset=utf-8" })), link = document.createElement("a");
    link.href = url; link.download = "mat-khau-tam.txt"; link.click(); setTimeout(() => URL.revokeObjectURL(url), 30_000);
    setTold("Đã tải tệp. Xóa tệp sau khi đưa mật khẩu cho từng người.");
  };
  return (
    <AccessibleDialog open preventClose closeOnBackdrop={false} onClose={onClose} labelledBy="passwords-title" className="campus-sheet adm-account-sheet" testId="temporary-passwords">
      <div className="campus-sheet-head"><h2 id="passwords-title">Mật khẩu tạm của {accounts.length === 1 ? accounts[0].display_name : `${accounts.length} tài khoản`}</h2></div>
      <div className="campus-alert" data-tone="warning"><p>Danh sách này chỉ hiện một lần. Đưa mật khẩu trực tiếp cho đúng người; họ phải đổi ở lần đăng nhập đầu, trước {viDateTime(accounts[0].expires_at)}.</p></div>
      <div className="adm-passwords"><table className="campus-table"><thead><tr><th scope="col">Người dùng</th><th scope="col">Tên đăng nhập</th><th scope="col">Mật khẩu tạm</th></tr></thead>
        <tbody>{accounts.map(a => <tr key={a.username}><th scope="row">{a.display_name}<small>{a.code}</small></th><td>{a.username}</td><td><code>{a.temporary_password}</code></td></tr>)}</tbody></table></div>
      <p role="status" className="campus-note">{told}</p>
      <div className="campus-sheet-foot">
        <button type="button" className="fluent-btn-secondary" onClick={() => void copy()}><Copy size={18} aria-hidden="true" />Sao chép</button>
        <button type="button" className="fluent-btn-secondary" onClick={save}><Download size={18} aria-hidden="true" />Tải tệp</button>
        <button type="button" className="fluent-btn-primary" data-autofocus onClick={onClose}>Đã lưu, đóng</button>
      </div>
    </AccessibleDialog>
  );
}
