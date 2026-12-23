import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { weekOfToday } from "@/lib/training-api";
import { sectionName, shortTerm, syncText, weekRanges } from "./shared";
import { Field, CheckedForm } from "@/components/shared/fields";

afterEach(cleanup);

describe("names and weeks", () => {
  it("writes runs of weeks as ranges", () => {
    expect(weekRanges([24, 25, 26, 28, 30, 31])).toBe("24–26, 28, 30–31");
    expect(weekRanges([7])).toBe("7");
    expect(weekRanges([])).toBe("");
  });

  it("does not repeat the course code a section code starts with", () => {
    expect(sectionName({ course_code: "IT3090", section_code: "IT3090-01" })).toBe("IT3090-01");
    expect(sectionName({ course_code: "IT3090", section_code: "66IT1" })).toBe("IT3090 66IT1");
  });

  it("says in words what still waits to be sent", () => {
    expect(syncText({ total: 0, pending: {} } as never)).toBe("Mọi thay đổi đã đến lịch cá nhân và Học liệu.");
    expect(syncText({ total: 3, pending: { NOTIFY: 2, LEARNING_SYNC: 1 } } as never)).toBe("Còn 3 việc đang chờ gửi: 2 thông báo, 1 lớp trong Học liệu.");
  });

  it("opens on the week of today, kept inside the weeks shown", () => {
    const weeks = [24, 25, 26];
    const monday = "2026-08-03"; // week 24 starts on 11/01/2027
    expect(weekOfToday(weeks, monday, Date.parse("2027-01-20T03:00:00Z"))).toBe(25);
    expect(weekOfToday(weeks, monday, Date.parse("2026-12-22T03:00:00Z"))).toBe(24);
    expect(weekOfToday(weeks, monday, Date.parse("2027-06-01T03:00:00Z"))).toBe(26);
  });
});

describe("CheckedForm", () => {
  const Form = ({ onSubmit }: { onSubmit: () => void }) => {
    const [name, setName] = React.useState("");
    const [reason, setReason] = React.useState("");
    return (
      <CheckedForm label="Lớp học phần" submit="Lưu" busy={false} onSubmit={onSubmit}>
        <Field label="Tên lớp"><input required value={name} onChange={e => setName(e.target.value)} /></Field>
        <Field label="Lý do (ít nhất 8 ký tự)"><textarea required data-min={8} value={reason} onChange={e => setReason(e.target.value)} /></Field>
      </CheckedForm>
    );
  };

  it("names every field that is missing or too short, moves to the first one and sends nothing until they are filled", () => {
    const onSubmit = vi.fn();
    render(<Form onSubmit={onSubmit} />);
    const save = screen.getByRole("button", { name: "Lưu" });
    fireEvent.click(save);
    expect(screen.getByRole("alert")).toHaveTextContent("Cần điền: Tên lớp, Lý do (ít nhất 8 ký tự).");
    expect(screen.getByRole("textbox", { name: "Tên lớp" })).toHaveFocus();
    fireEvent.change(screen.getByRole("textbox", { name: "Tên lớp" }), { target: { value: "IT3090-01" } });
    fireEvent.change(screen.getByRole("textbox", { name: /Lý do/ }), { target: { value: "ngắn" } });
    fireEvent.click(save);
    expect(screen.getByRole("alert")).toHaveTextContent("Cần điền: Lý do (ít nhất 8 ký tự).");
    expect(onSubmit).not.toHaveBeenCalled();
    fireEvent.change(screen.getByRole("textbox", { name: /Lý do/ }), { target: { value: "Phòng đang sửa chữa" } });
    fireEvent.click(save);
    expect(onSubmit).toHaveBeenCalledTimes(1);
  });
});
