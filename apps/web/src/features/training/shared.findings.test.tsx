import React from "react";
import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { FindingList, groupFindings } from "./shared";

afterEach(cleanup);

// The server's ROOM_CLASH wording (domain/training/rules.py room_clashes): one finding per occurrence, each with its own ref.
const clash = (day: string, n: number) => ({
  code: "ROOM_CLASH", level: "BLOCK" as const, basis: "—", ref: `m1@${n}|m2@${n}`,
  message: `Phòng A1-201 trùng giờ: EN2010-66IT1 (06:30 ${day}/2039) và MI2020-66IT1 (06:30 ${day}/2039).`,
});

describe("groupFindings", () => {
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

  it("shows the merged line once with the days", () => {
    render(<FindingList findings={[clash("05/08", 1), clash("12/08", 2)]} />);
    expect(screen.getAllByText(/ROOM_CLASH/)).toHaveLength(1);
    expect(screen.getByTestId("finding-count")).toHaveTextContent("2 lần: 05/08, 12/08");
    expect(screen.queryByText(/Căn cứ/)).toBeNull();
  });
});
