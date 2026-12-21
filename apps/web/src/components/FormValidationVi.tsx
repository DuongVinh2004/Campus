"use client";

import { useEffect } from "react";

type Field = HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement;

/** The browser's own check of a form field, in Vietnamese (it otherwise speaks the browser's language, often English). */
export function vietnameseValidity(el: Field): string {
  const v = el.validity;
  const input = el instanceof HTMLInputElement ? el : null;
  if (v.valueMissing) {
    if (input?.type === "checkbox") return "Hãy đánh dấu ô này để tiếp tục.";
    if (input?.type === "radio") return "Hãy chọn một lựa chọn.";
    if (input?.type === "file") return "Hãy chọn tệp.";
    if (el instanceof HTMLSelectElement) return "Hãy chọn một mục trong danh sách.";
    if (input && ["date", "datetime-local", "time", "month"].includes(input.type)) return "Hãy chọn ngày giờ.";
    return "Hãy nhập thông tin này.";
  }
  if (v.badInput) return input?.type === "number" ? "Hãy nhập một số hợp lệ." : "Giá trị chưa hợp lệ.";
  if (v.typeMismatch) {
    if (input?.type === "email") return "Địa chỉ email chưa đúng, ví dụ ten@huce.edu.vn.";
    if (input?.type === "url") return "Địa chỉ web chưa đúng, cần bắt đầu bằng https://.";
    return "Giá trị chưa đúng định dạng.";
  }
  if (v.rangeUnderflow) return `Giá trị nhỏ nhất là ${input?.min}.`;
  if (v.rangeOverflow) return `Giá trị lớn nhất là ${input?.max}.`;
  if (v.stepMismatch) return "Giá trị chưa đúng bước cho phép.";
  if (v.tooShort) return `Cần ít nhất ${(el as HTMLInputElement).minLength} ký tự (đang có ${el.value.length}).`;
  if (v.tooLong) return `Tối đa ${(el as HTMLInputElement).maxLength} ký tự.`;
  if (v.patternMismatch) return el.title ? `Chưa đúng định dạng: ${el.title}` : "Giá trị chưa đúng định dạng yêu cầu.";
  return "";
}

/** Mounted once in the root layout: every form on every page gets Vietnamese validation messages. Renders nothing. */
export function FormValidationVi() {
  useEffect(() => {
    const ours = new WeakSet<Field>();
    const onInvalid = (event: Event) => {
      const el = event.target as Field;
      if (!el || typeof el.setCustomValidity !== "function") return;
      // A message the page set on purpose stays; only the browser's default wording is replaced.
      if (el.validity.customError && !ours.has(el)) return;
      const message = vietnameseValidity(el);
      if (message) { ours.add(el); el.setCustomValidity(message); }
    };
    const onEdit = (event: Event) => {
      const el = event.target as Field;
      if (el && ours.has(el)) { el.setCustomValidity(""); ours.delete(el); }
    };
    document.addEventListener("invalid", onInvalid, true);
    document.addEventListener("input", onEdit, true);
    document.addEventListener("change", onEdit, true);
    return () => {
      document.removeEventListener("invalid", onInvalid, true);
      document.removeEventListener("input", onEdit, true);
      document.removeEventListener("change", onEdit, true);
    };
  }, []);
  return null;
}
