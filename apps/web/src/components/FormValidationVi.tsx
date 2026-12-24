"use client";

import { useEffect } from "react";
import { say } from "@/lib/api/page-language";

type Field = HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement;

/** The browser's own check of a form field, in the language of the page (it otherwise speaks the browser's language). */
export function vietnameseValidity(el: Field): string {
  const v = el.validity;
  const input = el instanceof HTMLInputElement ? el : null;
  if (v.valueMissing) {
    if (input?.type === "checkbox") return say("Hãy đánh dấu ô này để tiếp tục.", "Please tick this box to go on.");
    if (input?.type === "radio") return say("Hãy chọn một lựa chọn.", "Please choose one option.");
    if (input?.type === "file") return say("Hãy chọn tệp.", "Please choose a file.");
    if (el instanceof HTMLSelectElement) return say("Hãy chọn một mục trong danh sách.", "Please choose an item from the list.");
    if (input && ["date", "datetime-local", "time", "month"].includes(input.type)) return say("Hãy chọn ngày giờ.", "Please choose a date and time.");
    return say("Hãy nhập thông tin này.", "Please fill in this box.");
  }
  if (v.badInput) return input?.type === "number" ? say("Hãy nhập một số hợp lệ.", "Please enter a number.") : say("Giá trị chưa hợp lệ.", "This value is not valid.");
  if (v.typeMismatch) {
    if (input?.type === "email") return say("Địa chỉ email chưa đúng, ví dụ ten@huce.edu.vn.", "This is not an email address, for example ten@huce.edu.vn.");
    if (input?.type === "url") return say("Địa chỉ web chưa đúng, cần bắt đầu bằng https://.", "This is not a web address: it starts with https://.");
    return say("Giá trị chưa đúng định dạng.", "This value is not in the right format.");
  }
  if (v.rangeUnderflow) return say(`Giá trị nhỏ nhất là ${input?.min}.`, `The smallest value is ${input?.min}.`);
  if (v.rangeOverflow) return say(`Giá trị lớn nhất là ${input?.max}.`, `The largest value is ${input?.max}.`);
  if (v.stepMismatch) return say("Giá trị chưa đúng bước cho phép.", "This value falls between two allowed steps.");
  if (v.tooShort) return say(`Cần ít nhất ${(el as HTMLInputElement).minLength} ký tự (đang có ${el.value.length}).`, `At least ${(el as HTMLInputElement).minLength} characters are needed (${el.value.length} now).`);
  if (v.tooLong) return say(`Tối đa ${(el as HTMLInputElement).maxLength} ký tự.`, `At most ${(el as HTMLInputElement).maxLength} characters.`);
  if (v.patternMismatch) return el.title ? say(`Chưa đúng định dạng: ${el.title}`, `Not in the right format: ${el.title}`) : say("Giá trị chưa đúng định dạng yêu cầu.", "This value is not in the format asked for.");
  return "";
}

/** Mounted once in the root layout: every form on every page gets validation messages in the language of the page. Renders nothing. */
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
