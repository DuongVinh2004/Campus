// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { GlobalSearch } from "../GlobalSearch";
import { enableFeatureFetchForTests, resetFeaturesForTests } from "@/lib/features";
import PageLink from "./PageLink";

const server = vi.hoisted(() => ({ snapshot: vi.fn() }));
vi.mock("@/lib/features-api", () => ({ featuresApi: { snapshot: server.snapshot } }));

beforeEach(() => { resetFeaturesForTests(); enableFeatureFetchForTests(); });
afterEach(cleanup);
const off = (...keys: string[]) => server.snapshot.mockResolvedValue({ version: 1, features: Object.fromEntries(keys.map(key => [key, false])) });

it("draws no link to a page whose switch is off, whatever follows the address", async () => {
  off("rooms.booking", "agent.procedures");
  render(<><PageLink href="/rooms?day=1">Phòng</PageLink><PageLink plain href="/rooms">Tên phòng</PageLink><PageLink href="/services/procedures?run=1">Từng bước</PageLink>
    <PageLink href="/services">Dịch vụ</PageLink><PageLink href="/help">Trợ giúp</PageLink><PageLink href="https://huce.edu.vn/rooms">Trang trường</PageLink></>);
  expect(screen.getByRole("link", { name: "Phòng" })).toBeTruthy(); // until the server answers nothing flickers away
  await waitFor(() => expect(screen.queryByText("Phòng")).toBeNull());
  expect(screen.queryByText("Từng bước")).toBeNull();
  expect(screen.getByText("Tên phòng").tagName).toBe("SPAN");
  expect(screen.getAllByRole("link").map(link => link.textContent)).toEqual(["Dịch vụ", "Trợ giúp", "Trang trường"]);
});

it("offers no question to the assistant in the search while the assistant is off", async () => {
  off("chat.assistant");
  render(<GlobalSearch pages={[{ href: "/schedule", label: "Lịch học" }] as never} scope="none" />);
  const box = screen.getByRole("combobox");
  fireEvent.focus(box);
  fireEvent.change(box, { target: { value: "lich" } });
  await waitFor(() => expect(screen.getAllByRole("option").map(option => option.textContent)).toEqual(["Lịch học"]));
  fireEvent.change(box, { target: { value: "học bổng xét thế nào" } });
  const sent = vi.fn((event: Event) => event.defaultPrevented);
  window.addEventListener("submit", sent);
  fireEvent.submit(screen.getByRole("search"));
  window.removeEventListener("submit", sent);
  expect(sent).toHaveReturnedWith(true);
});
