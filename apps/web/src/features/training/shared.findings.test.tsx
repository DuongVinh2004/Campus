import React from "react";
import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import type { TrainingFinding } from "@/lib/training-api";
import { FindingList, groupFindings } from "./shared";

afterEach(cleanup);

// The server's ROOM_CLASH wording (rules.room_clashes, label from application/training/report.py), as the browser E2E saw it: one finding per occurrence, each with its own ref.
const clash = (day: string, n: number) => ({
  code: "ROOM_CLASH", level: "BLOCK" as const, basis: "—", ref: `m1@${n}|m2@${n}`,
  message: `Phòng A1-201 trùng giờ: UIE2E2039-NN1-66IT1 ${day} (06:30 ${day}/2039) và UIE2E2039-TOAN1-66IT1 ${day} (06:30 ${day}/2039).`,
});

describe("groupFindings", () => {
  it("puts the same words about several students on one line, and keeps different words apart", () => {
    const low = (who: string, credits: number): TrainingFinding => ({ code: "CREDITS_BELOW_MIN", level: "WARN", basis: "", ref: who, message: `Sinh viên ${who}: tổng ${credits} tín chỉ thấp hơn mức tối thiểu 11,3 tín chỉ.` });
    render(<FindingList findings={[low("SV01", 3), low("SV02", 3), low("SV03", 3), low("SV04", 3), low("SV05", 6)]} />);
    expect(screen.getByText("4 sinh viên (SV01, SV02, SV03, …): tổng 3 tín chỉ thấp hơn mức tối thiểu 11,3 tín chỉ.")).toBeInTheDocument();
    expect(screen.getByText("Sinh viên SV05: tổng 6 tín chỉ thấp hơn mức tối thiểu 11,3 tín chỉ.")).toBeInTheDocument();
  });

  it("merges one clash over many weeks into one line with its days", () => {
    const groups = groupFindings([clash("05/08", 1), clash("12/08", 2), clash("19/08", 3)]);
    expect(groups).toHaveLength(1);
    expect(groups[0].count).toBe(3);
    expect(groups[0].days).toEqual(["05/08", "12/08", "19/08"]);
  });

  it("keeps clashes in different rooms apart", () => {
    const other = { ...clash("05/08", 1), message: clash("05/08", 1).message.replace("A1-201", "A1-202") };
    expect(groupFindings([clash("05/08", 1), other])).toHaveLength(2);
  });

  it("lists the reasons of a refusal without repeating that each must be fixed", () => {
    const { unmount } = render(<FindingList findings={[clash("05/08", 1)]} refused />);
    expect(screen.queryByRole("heading", { name: "Kết quả kiểm theo quy chế" })).toBeNull();
    expect(screen.queryByText("Phải sửa")).toBeNull();
    unmount();
    // A warning among the reasons still needs the labels that tell the two apart.
    render(<FindingList findings={[clash("05/08", 1), { ...clash("06/08", 2), level: "WARN", code: "OTHER" }]} refused />);
    expect(screen.getByText("Phải sửa")).toBeInTheDocument();
  });

  it("shows the merged line once with the days", () => {
    render(<FindingList findings={[clash("05/08", 1), clash("12/08", 2)]} />);
    expect(screen.getAllByText("Trùng phòng")).toHaveLength(1);
    expect(screen.getByTestId("finding-count")).toHaveTextContent("2 lần: 05/08, 12/08");
    expect(screen.queryByText(/Căn cứ/)).toBeNull();
  });
});
