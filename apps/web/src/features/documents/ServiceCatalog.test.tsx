import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { ServiceCatalog } from "./ServiceCatalog";

const flags = vi.hoisted(() => ({ on: true }));
vi.mock("@/lib/features", async original => ({ ...(await original<object>()), useFeature: () => flags.on }));

describe("ServiceCatalog", () => {
  beforeEach(() => { flags.on = true; });
  afterEach(cleanup);

  it("leads a student to the guided procedures, which had no way in but a card in the chat", () => {
    render(<ServiceCatalog authenticated onChoose={vi.fn()} />);
    expect(screen.getByRole("link", { name: /Làm thủ tục từng bước/ })).toHaveAttribute("href", "/services/procedures");
  });

  it("does not offer them while the feature is off or to an account that cannot start one", () => {
    flags.on = false;
    const { unmount } = render(<ServiceCatalog authenticated onChoose={vi.fn()} />);
    expect(screen.queryByRole("link", { name: /Làm thủ tục từng bước/ })).toBeNull();
    unmount();
    flags.on = true;
    render(<ServiceCatalog authenticated={false} signedIn onChoose={vi.fn()} />);
    expect(screen.queryByRole("link", { name: /Làm thủ tục từng bước/ })).toBeNull();
  });
});
