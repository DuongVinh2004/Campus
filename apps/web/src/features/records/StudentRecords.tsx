"use client";

// /student-records (Vietnamese only): one student's class, contact, courses and, for the training office, results. An officer
// of another office finds only students with a case that is open, or was answered in the last 30 days. Every opening is written to the log.
import React, { useEffect, useState, type FormEvent } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { ArrowLeft, ChevronRight } from "lucide-react";
import { SearchField } from "@/components/shared/fields";
import { studentRecordsApi, type StudentRecord } from "@/lib/records-api";
import { roleGate, useShellActor } from "@/lib/shell-actor";
import { TranscriptView } from "./TranscriptView";
import { Code } from "@/components/shared/Code";
import { AbsencePill, Empty, Facts, Forbidden, Loading, LoadError, RecordsNote, useLoad } from "./shared";

/** UAM student_record.view. */
const READERS = ["TRAINING_OFFICER", "SUPPORT_OFFICER"];
const WHO = "Phòng Đào tạo và cán bộ xử lý hồ sơ";
const SHORTEST = 3;

export function StudentRecords() {
  const params = useSearchParams();
  const gate = roleGate(useShellActor(), READERS);
  if (gate === "deny") return <Forbidden who={WHO} />;
  if (gate === "wait") return <Loading />;
  const code = params.get("code");
  return <div className="tr-office rec">{code ? <Opened key={code} code={code} words={params.get("q") ?? ""} /> : <Find key={params.get("q")} words={params.get("q") ?? ""} />}<RecordsNote /></div>;
}

/** The records opened since this page was loaded, newest first. Only in memory and only for the person who opened them: a shared computer keeps nothing. */
const RECENT = 5;
let recent: { who: string; people: { code: string; name: string; className: string | null }[] } = { who: "", people: [] };
const remember = (who: string, person: { student_code: string; display_name: string | null; class_code: string | null }) => {
  const before = recent.who === who ? recent.people.filter(x => x.code !== person.student_code) : [];
  recent = { who, people: [{ code: person.student_code, name: person.display_name ?? "Chưa có tên", className: person.class_code }, ...before].slice(0, RECENT) };
};

const listHref = (words: string) => `/student-records${words ? `?q=${encodeURIComponent(words)}` : ""}`;

function Find({ words }: { words: string }) {
  const router = useRouter();
  const [text, setText] = useState(words);
  const [short, setShort] = useState(false);
  const found = useLoad(words ? `find-student:${words}` : null, () => studentRecordsApi.search(words));
  const who = useShellActor()?.id ?? "";
  const seen = recent.who === who ? recent.people : [];
  const search = (event: FormEvent) => {
    event.preventDefault();
    const asked = text.trim();
    setShort(asked.length < SHORTEST);
    if (asked.length >= SHORTEST) router.push(listHref(asked));
  };
  return (
    <section className="campus-panel rec-panel" aria-label="Tìm sinh viên">
      <form className="rec-find" role="search" onSubmit={search} noValidate>
        <SearchField label="Mã sinh viên hoặc họ tên" value={text} placeholder="Ví dụ: 0212367 hoặc Nguyễn Văn A" onChange={value => { setText(value); setShort(false); }} />
        <button type="submit" className="fluent-btn-primary">Tìm</button>
      </form>
      {short && <p role="alert" className="campus-field-error">Nhập ít nhất {SHORTEST} ký tự.</p>}
      {found.forbidden ? <Forbidden who={WHO} /> : found.error ? <LoadError message={found.error} onRetry={found.reload} /> : !words && seen.length > 0 ? <>
        <h2>Bạn vừa mở</h2>
        <ul className="rec-sessions">{seen.map(item => (
          <li key={item.code}><Link className="rec-session" href={`/student-records?code=${encodeURIComponent(item.code)}`}>
            <span><strong>{item.name}</strong><span>{item.code} · {item.className ? `lớp ${item.className}` : "chưa có lớp"}</span></span><span className="rec-session-do" data-quiet>Mở hồ sơ</span><ChevronRight size={20} aria-hidden="true" />
          </Link></li>
        ))}</ul>
        <p className="campus-note">Danh sách này mất khi bạn tải lại trang. Mỗi lần mở hồ sơ đều được ghi nhật ký.</p>
      </> : !words ? <Empty title="Tìm một sinh viên để mở hồ sơ">Mỗi lần mở hồ sơ đều được ghi nhật ký. Chỉ mở khi cần cho công việc.</Empty> : !found.data ? <Loading label="Đang tìm…" /> : (
        <>
          {found.data.items.length === 0 ? <Empty>{found.data.all_students ? "Không tìm thấy sinh viên nào." : "Không tìm thấy trong những sinh viên đang có hồ sơ chờ xử lý hoặc vừa được trả lời trong 30 ngày."}</Empty> : (
            <ul className="rec-sessions">{found.data.items.map(item => (
              <li key={item.student_code}><Link className="rec-session" href={`/student-records?code=${encodeURIComponent(item.student_code)}&q=${encodeURIComponent(words)}`}>
                <span><strong>{item.display_name}</strong><span>{item.student_code} · {item.class_code ? `lớp ${item.class_code}` : "chưa có lớp"}</span></span><span className="rec-session-do" data-quiet>Mở hồ sơ</span><ChevronRight size={20} aria-hidden="true" /></Link></li>
            ))}</ul>
          )}
          {found.data.more && <p className="campus-note">Chỉ hiện {found.data.limit} người đầu tiên. Nhập thêm để thu hẹp.</p>}
        </>
      )}
    </section>
  );
}

const CONTACT: [keyof StudentRecord["contact"], string][] = [["phone", "Điện thoại"], ["personal_email", "Email cá nhân"], ["address", "Địa chỉ liên hệ"], ["emergency_name", "Người liên hệ khi khẩn cấp"], ["emergency_relation", "Quan hệ"], ["emergency_phone", "Điện thoại người đó"]];

function Opened({ code, words }: { code: string; words: string }) {
  const record = useLoad(`student:${code}`, () => studentRecordsApi.open(code));
  const who = useShellActor()?.id ?? "";
  const opened = record.data?.person;
  useEffect(() => { if (opened && who) remember(who, opened); }, [who, opened]);
  const back = <Link href={listHref(words)} className="campus-text-button rec-back"><ArrowLeft size={18} aria-hidden="true" />Tìm sinh viên khác</Link>;
  if (record.forbidden) return <>{back}<Forbidden who={WHO} /></>;
  if (record.error) return <>{back}<LoadError message={record.error} onRetry={record.reload} /></>;
  if (!record.data) return <>{back}<Loading label="Đang mở hồ sơ…" /></>;
  const { person, contact, classes, transcript } = record.data;
  const reach = CONTACT.filter(([key]) => key in contact).map(([key, label]) => ({ label, value: contact[key] || "Chưa có" }));
  return (
    <>
      {back}
      <section className="campus-panel rec-panel" aria-label="Thông tin sinh viên">
        <h2>{person.display_name ?? "Chưa có tên"}</h2>
        <Facts items={[{ label: "Mã sinh viên", value: person.student_code }, { label: "Lớp", value: person.class_code || "Chưa có" }, { label: "Ngành", value: person.program_code || "Chưa có" }, { label: "Khóa", value: person.cohort || "Chưa có" }]} />
        <h3>Liên hệ</h3>
        <Facts items={reach} />
        <p className="campus-note">Thông tin liên hệ do sinh viên tự khai, chưa được đối chiếu.</p>
      </section>
      <section className="campus-panel rec-panel" aria-label="Lớp học phần">
        <h2>Lớp học phần</h2>
        {classes.length === 0 ? <Empty>Sinh viên chưa có lớp học phần nào.</Empty> : (
          <ul className="campus-lines">{classes.map(item => <li key={item.id}><strong>{item.course_name}</strong><span><Code>{item.section_code}</Code> · {item.credits} tín chỉ · {item.term_name} · {item.lecturer_name ?? "Chưa có giảng viên"}</span><AbsencePill absence={item.absence} /></li>)}</ul>
        )}
      </section>
      {transcript && <><h2 className="rec-part">Kết quả học tập</h2><TranscriptView data={transcript} who={{ name: person.display_name, code: person.student_code, group: person.class_code }} /></>}
    </>
  );
}
