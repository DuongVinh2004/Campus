import React, { useState } from "react";
import { afterEach, describe, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { ResultCount } from "./ResultCount";
import { tabKeys } from "./tab-keys";

afterEach(cleanup);

describe("ResultCount", () => {
  it("says how many are left, that nothing is, and nothing at all while the list is on its way", () => {
    const { container, rerender } = render(<ResultCount count={4} of="Đặt được ngay" />);
    const said = container.querySelector("[aria-live=polite]")!;
    expect(said).toHaveTextContent("Đặt được ngay: 4 kết quả");
    rerender(<ResultCount count={0} />);
    expect(said).toHaveTextContent("không có kết quả nào khớp");
    rerender(<ResultCount count={null} />);
    expect(said).toBeEmptyDOMElement();
  });
});

function Tabs() {
  const all = ["một", "hai", "ba"] as const;
  const [open, setOpen] = useState<typeof all[number]>("một");
  return <div role="tablist" onKeyDown={tabKeys(all, open, setOpen)}>{all.map(name => <button key={name} role="tab" aria-selected={name === open}>{name}</button>)}</div>;
}

describe("tabKeys", () => {
  it("goes round with the arrows, to the ends with Home and End, and takes the focus along", () => {
    render(<Tabs />);
    const press = (key: string) => fireEvent.keyDown(screen.getByRole("tab", { selected: true }), { key });
    for (const [key, name] of [["ArrowLeft", "ba"], ["ArrowRight", "một"], ["End", "ba"], ["Home", "một"], ["a", "một"]]) {
      press(key);
      expect(screen.getByRole("tab", { selected: true })).toHaveTextContent(name);
      if (key !== "a") expect(screen.getByRole("tab", { selected: true })).toHaveFocus();
    }
  });
});
