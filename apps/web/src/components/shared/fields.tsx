"use client";

// A labelled control, a search field and a form that names what is missing, for the working screens (training office, knowledge).
import React, { cloneElement, useContext, useEffect, useId, useRef, useState, type FormEvent, type ReactElement, type ReactNode } from "react";
import { FileUp, Search } from "lucide-react";
import { fileSize } from "@/lib/file-size";
import { InDialog } from "./AccessibleDialog";
import { focusBack, focusLost, placeOf } from "./focus";

/** A labelled control: the label above it, an optional hint below. */
export function Field({ label, hint, wide, children }: {
  label: ReactNode; hint?: ReactNode; wide?: boolean; children: ReactElement<{ id?: string; "aria-describedby"?: string }>;
}) {
  const id = useId();
  return (
    <div className="campus-field" data-wide={wide || undefined}>
      <label htmlFor={id}>{label}</label>
      {cloneElement(children, { id, ...(hint ? { "aria-describedby": `${id}-hint` } : {}) })}
      {hint && <small id={`${id}-hint`}>{hint}</small>}
    </div>
  );
}

export function SearchField({ label, value, placeholder, onChange }: { label: string; value: string; placeholder: string; onChange: (value: string) => void }) {
  const id = useId();
  return (
    <div className="campus-field campus-field-search">
      <label htmlFor={id}>{label}</label>
      <span className="desk-search"><Search size={18} aria-hidden="true" />
        <input id={id} type="search" value={value} placeholder={placeholder} onChange={event => onChange(event.target.value)} /></span>
    </div>
  );
}

type Control = HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement;
const isControl = (element: Element): element is Control => /^(INPUT|SELECT|TEXTAREA)$/.test(element.tagName);

/**
 * Choosing a file: a button that looks like the others over the native file field, then the name and size of what was
 * chosen. The field itself is the native one, so `name`, `required` and the browser's own file list keep working.
 */
export function FilePick({ label, name, accept, hint, required, file, onFile }: {
  label: string; name: string; accept: string; hint: string; required?: boolean; file: File | null; onFile: (file: File | null) => void;
}) {
  const id = useId();
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => { if (!file && input.current) input.current.value = ""; }, [file]);
  return (
    <div className="campus-field" data-wide>
      <span className="campus-field-name" aria-hidden="true">{label}</span>
      <div className="campus-upload">
        <input ref={input} id={id} type="file" name={name} accept={accept} required={required} className="sr-only" aria-label={label}
          aria-describedby={`${id}-hint`} data-need={label} onChange={event => onFile(event.target.files?.[0] ?? null)} />
        <label htmlFor={id}><FileUp size={18} aria-hidden="true" />{file ? "Chọn tệp khác" : "Chọn tệp"}</label>
        <small id={`${id}-hint`}>{file ? <><strong>{file.name}</strong>, {fileSize(file.size)}</> : hint}</small>
      </div>
    </div>
  );
}

/** What is wrong with a control's answer: nothing typed, too few characters, something in the wrong shape, or a value outside its limits. */
type Problem = "missing" | "brief" | "format" | "range";
const SAYS: Record<Problem, string> = { missing: "Cần điền", brief: "Còn ngắn", format: "Chưa đúng dạng", range: "Ngoài khoảng cho phép" };

/** The limits of a number or date field in words: "từ 1 đến 500", "từ 01/06/2027". */
function limits(control: Control): string | undefined {
  const say = (value: string) => value.replace(/^(\d{4})-(\d{2})-(\d{2})$/, "$3/$2/$1");
  const [min, max] = ["min", "max"].map(name => say(control.getAttribute(name) ?? ""));
  return [min && `từ ${min}`, max && `đến ${max}`].filter(Boolean).join(" ") || undefined;
}

/** The controls that still need an answer, marked for the screen reader and tied to the line that says what about each. */
function unanswered(form: HTMLFormElement, messageId: string): { control: Control; text: string; problem: Problem }[] {
  return Array.from(form.elements).filter(isControl).flatMap(control => {
    const min = Number(control.dataset.min ?? 0);
    const short = min > 0 && control.value.trim().length < min;
    const file = control instanceof HTMLInputElement && control.type === "file";
    const invalid = file ? control.required && !control.files?.length : !control.checkValidity();
    const bad = short || invalid;
    if (bad) control.setAttribute("aria-invalid", "true"); else control.removeAttribute("aria-invalid");
    const described = (control.getAttribute("aria-describedby") ?? "").split(" ").filter(id => id && id !== messageId);
    if (bad) described.push(messageId);
    if (described.length) control.setAttribute("aria-describedby", described.join(" ")); else control.removeAttribute("aria-describedby");
    if (!bad) return [];
    const { valueMissing, rangeUnderflow, rangeOverflow } = control.validity;
    const problem: Problem = short && control.value.trim() ? "brief" : short || file || valueMissing ? "missing" : rangeUnderflow || rangeOverflow ? "range" : "format";
    const hint = problem === "missing" ? undefined : control.dataset.hint ?? (problem === "range" ? limits(control) : problem === "brief" ? `ít nhất ${control.dataset.min} ký tự` : undefined);
    const name = control.dataset.need ?? control.labels?.[0]?.textContent?.trim() ?? "ô còn trống";
    return [{ control, problem, text: hint && !name.includes("ít nhất") ? `${name} (${hint})` : name }];
  });
}

/** "Cần điền: A, B. Chưa đúng dạng: C." */
const sentence = (list: { text: string; problem: Problem }[]) => (Object.keys(SAYS) as Problem[]).flatMap(problem => {
  const names = list.filter(item => item.problem === problem).map(item => item.text);
  return names.length ? [`${SAYS[problem]}: ${names.join(", ")}.`] : [];
}).join(" ");

/**
 * A form that checks itself. The button always works: what is missing is named in Vietnamese in one line above it and
 * the first such field gets the focus, instead of a dead button or the browser's own bubble in another language.
 * `data-min` on a control asks for that many characters, `data-need` names it when its label is not enough.
 */
export function CheckedForm({ label, title, note, submit, busy, danger, className = "", onSubmit, onEdit, onClose, closeLabel = "Đóng", children }: {
  label: string; title?: ReactNode; note?: ReactNode; submit: string; busy?: boolean; danger?: boolean; className?: string;
  onSubmit: (data: FormData, form: HTMLFormElement) => void; onEdit?: () => void; onClose?: () => void; closeLabel?: string; children: ReactNode;
}) {
  const form = useRef<HTMLFormElement>(null);
  const [message, setMessage] = useState("");
  const messageId = useId();
  const opened = !!onClose;
  const [opener] = useState(() => onClose && typeof document !== "undefined" ? placeOf(document.activeElement) : null);
  const close = () => { onClose?.(); setTimeout(() => { if (focusLost()) focusBack(opener); }, 0); };
  useEffect(() => {
    if (opened) form.current?.querySelector<HTMLElement>("input:not(:disabled), select:not(:disabled), textarea:not(:disabled)")?.focus();
  }, [opened]);
  const send = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    event.stopPropagation();
    const list = unanswered(event.currentTarget, messageId);
    setMessage(sentence(list));
    if (list.length) { list[0].control.closest("details")?.setAttribute("open", ""); list[0].control.focus(); } else onSubmit(new FormData(event.currentTarget), event.currentTarget);
  };
  const inDialog = useContext(InDialog);
  const leave = onClose && <button type="button" className="fluent-btn-secondary" disabled={busy} onClick={close}>{closeLabel}</button>;
  return (
    <form ref={form} className={`campus-checked-form ${className}`} aria-label={label} noValidate onSubmit={send}
      onChange={event => { onEdit?.(); if (message) setMessage(sentence(unanswered(event.currentTarget, messageId))); }}>
      {title && <h3>{title}</h3>}
      {note && <p className="campus-note">{note}</p>}
      <div className="campus-fields">{children}</div>
      {message && <p id={messageId} role="alert" className="campus-field-error">{message}</p>}
      <div className={inDialog ? "campus-sheet-foot" : "campus-form-foot"}>
        {inDialog && leave}
        <button type="submit" className={danger ? "btn-danger" : "fluent-btn-primary"} disabled={busy}>{submit}</button>
        {!inDialog && leave}
      </div>
    </form>
  );
}
