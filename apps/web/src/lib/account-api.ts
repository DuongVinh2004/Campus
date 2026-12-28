// One's own account page (services/api/src/campus247/application/accounts/profile.py) and the administrator's work on accounts.
import { recordAction, recordFile, type RecordResult } from "./records-api";
import { takeAway } from "./one-key";
import { trainingRequest } from "./training-api";

export type ContactField = "personal_email" | "phone" | "address";
export type EmergencyField = "emergency_name" | "emergency_phone" | "emergency_relation";
export interface AccountProfile {
  display_name: string; roles: string[]; code: string; code_label: string; birth_date: string | null;
  place: { key: string; label: string; value: string }[]; heads_department: boolean; /** Filled in by the script of the simulated data. */ sample?: boolean; contact: Record<ContactField, string>;
  /** Null for staff. */
  emergency: Record<EmergencyField, string> | null; relations: string[]; revision: number; updated_at: string | null; username: string;
  password: { changeable: boolean; why: string; rules: string[]; changed_at: string | null; must_change: boolean };
}
export interface AccountSession { id: string; device: string; network: string; created_at: string; expires_at: string; current: boolean }

/** The second step of one's own sign-in (application/accounts/second_step.py). */
export interface SecondStepState { on: boolean; since: string | null; recovery_left: number; required: boolean }

export const accountApi = {
  secondStep: () => trainingRequest<SecondStepState>("GET", "/v1/account/second-step"),
  beginSecondStep: (code: string) => trainingRequest<{ secret: string; link: string }>("POST", "/v1/account/second-step:begin", { code }),
  confirmSecondStep: (code: string) => trainingRequest<{ recovery_codes: string[] }>("POST", "/v1/account/second-step:confirm", { code }),
  newRecoveryCodes: (code: string) => trainingRequest<{ recovery_codes: string[] }>("POST", "/v1/account/second-step:recovery-codes", { code }),
  turnOffSecondStep: (code: string) => trainingRequest<{ on: boolean }>("POST", "/v1/account/second-step:turn-off", { code }),
  profile: () => trainingRequest<AccountProfile>("GET", "/v1/account/profile"),
  update: (revision: number, changes: Partial<Record<ContactField | EmergencyField, string>>) =>
    trainingRequest<AccountProfile>("PATCH", "/v1/account/profile", { revision, changes }),
  changePassword: (current: string, next: string) => trainingRequest<{ user_id: string }>("POST", "/v1/account/password", { current, new: next }),
  sessions: async () => (await trainingRequest<{ items: AccountSession[] }>("GET", "/v1/account/sessions")).items,
  closeOthers: () => trainingRequest<{ closed: number }>("POST", "/v1/account/sessions:sign-out-others"),
  close: (id: string) => takeAway("session", id, () => trainingRequest<{ closed: number }>("DELETE", `/v1/account/sessions/${encodeURIComponent(id)}`)),
};

/** What an administrator fills in. Empty text means "none". */
export interface AccountFields {
  username: string; role: string; display_name: string; student_code: string; staff_code: string; class_code: string; program_code: string; cohort: string;
  department_code: string; heads_department: boolean; service_unit: string; birth_date: string;
}
export interface AccountDetail {
  subject_id: string; username: string; display_name: string; roles: string[]; code: string; class_code: string | null; program_code: string | null; cohort: string | null;
  department_code: string | null; source: string; heads_department: boolean; birth_date: string | null; editable: boolean; can_reset: boolean; has_contact: boolean;
  must_change: boolean; temp_expires_at: string | null; password_changed_at: string | null; second_step?: boolean; roles_allowed: Record<string, string>; departments: Record<string, string>;
  /** The office whose cases an officer works on; none or the one-stop desk is all of them. */
  service_unit?: string | null; service_units?: Record<string, string>;
}
export interface TemporaryAccount { username: string; display_name: string; code: string; temporary_password: string; expires_at: string }
/** `accounts` comes once, with the first answer: the server keeps only a digest of the passwords. */
export type AccountResult = RecordResult & { subject_id?: string; accounts?: TemporaryAccount[] };

const manage = "/v1/admin/accounts";
export const accountsAdminApi = {
  one: (subjectId: string) => trainingRequest<AccountDetail>("GET", `${manage}/${encodeURIComponent(subjectId)}`),
  create: (fields: Partial<AccountFields>) => recordAction<AccountResult>("admin/accounts", "account.create", fields),
  update: (subject_id: string, fields: Partial<AccountFields>) => recordAction<AccountResult>("admin/accounts", "account.update", { subject_id, ...fields }),
  resetPassword: (subject_id: string, reason: string) => recordAction<AccountResult>("admin/accounts", "account.reset_password", { subject_id, reason }),
  resetSecondStep: (subject_id: string, reason: string) => recordAction<AccountResult>("admin/accounts", "account.reset_second_step", { subject_id, reason }),
  clearContact: (subject_id: string, reason: string) => recordAction<AccountResult>("admin/accounts", "account.clear_contact", { subject_id, reason }),
  fromFile: (file: File) => recordFile<AccountResult>("admin/accounts", `${manage}/import-preview`, file),
  templatePath: `${manage}/import-template`,
};
