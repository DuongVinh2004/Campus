import React, { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";
import { DateInput } from "./DateInput";
import { CheckedForm, Field, FilePick } from "./fields";

afterEach(cleanup);

describe("DateInput", () => {
  const drawn = (container: HTMLElement) => container.querySelector("[data-text]")!.getAttribute("data-text");
  it.each([
    ["date", "2026-12-22", "Thứ Ba 22/12/2026"], ["time", "08:00", "08:00"], ["datetime-local", "2026-12-22T08:00", "08:00, Thứ Ba 22/12/2026"],
  ] as const)("draws a %s value the Vietnamese way over the native field", (type, value, text) => {
    const { container } = render(<label>Bắt đầu <DateInput type={type} value={value} onChange={() => {}} /></label>);
    expect(drawn(container)).toBe(text);
    // Still the native field, with its own value and a label the drawn words do not leak into.
    expect(screen.getByLabelText("Bắt đầu")).toHaveValue(value);
  });
  it("says what to choose while it is empty", () => {
    const { container } = render(<DateInput value="" aria-label="Ngày" onChange={() => {}} />);
    expect(drawn(container)).toBeTruthy();
    expect(container.querySelector(".campus-date")).not.toHaveAttribute("data-filled");
  });
});

describe("CheckedForm", () => {
  function Example({ onSubmit }: { onSubmit: (title: string) => void }) {
    const [file, setFile] = useState<File | null>(null);
    return (
      <CheckedForm label="Thêm" submit="Lưu" onSubmit={data => onSubmit(String(data.get("title")))}>
        <Field label="Tên"><input name="title" required data-min={3} /></Field>
        <FilePick label="Tệp PDF" name="file" accept=".pdf" hint="Tối đa 50 MB" required file={file} onFile={setFile} />
        <details><summary>Thêm nữa</summary><Field label="Lý do"><textarea name="reason" required data-need="Lý do (ít nhất một câu)" /></Field></details>
      </CheckedForm>
    );
  }
  it("names everything that is missing, goes to the first one and sends nothing until it is all there", () => {
    const sent = vi.fn();
    const { container } = render(<Example onSubmit={sent} />);
    fireEvent.click(screen.getByRole("button", { name: "Lưu" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Cần điền: Tên, Tệp PDF, Lý do (ít nhất một câu).");
    expect(screen.getByLabelText("Tên")).toHaveFocus();
    expect(screen.getByLabelText("Tên")).toHaveAttribute("aria-invalid", "true");
    fireEvent.change(screen.getByLabelText("Tên"), { target: { value: "ab" } });
    expect(screen.getByRole("alert")).toHaveTextContent("Tên"); // too short is still missing
    fireEvent.change(screen.getByLabelText("Tên"), { target: { value: "Quy chế" } });
    fireEvent.change(screen.getByLabelText("Tệp PDF"), { target: { files: [new File(["x".repeat(2048)], "quy-che.pdf")] } });
    expect(screen.getByText("quy-che.pdf").parentElement).toHaveTextContent("quy-che.pdf, 2 KB");
    // What is missing sits in a closed fold: it opens so the person can see the field that has the focus.
    fireEvent.click(screen.getByRole("button", { name: "Lưu" }));
    expect(container.querySelector("details")).toHaveAttribute("open");
    expect(sent).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText("Lý do"), { target: { value: "Bản mới" } });
    expect(screen.queryByRole("alert")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Lưu" }));
    expect(sent).toHaveBeenCalledExactlyOnceWith("Quy chế");
  });
});
