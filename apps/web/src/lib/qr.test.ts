import { createHash } from "node:crypto";
import { expect, it } from "vitest";
import { qrModules, qrPath } from "./qr";

const link = "otpauth://totp/Campus%2024%2F7:qldt?secret=GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ&issuer=Campus%2024%2F7";
const print = (text: string) => createHash("sha256").update(qrModules(text)!.map(row => row.map(dark => dark ? "1" : "0").join("")).join("\n")).digest("hex");

// The same squares as segno 1.6.6 draws for the same text, level M and mask (compared for every version from 1 to 13 on 28/12/2026).
it.each([
  [1, "A", "177b3a1897a152aee17ab1ee4b667913c6bb873e6ba357debfc5ba243dabff0e"],
  [6, link, "b36ebbd2142f4def3719777d194eb4842c99baf4dd735539dc6ac5661e2a8220"],
  [7, "x".repeat(122), "91c925bdfb77e72b0588d633a6da626a8e78d53a86b2fc001044e012bc75568f"],
  [10, "x".repeat(213), "f8a692e420006d88c10e55f6fb2f048c68ad07db0d7c3f134adf4ff3fc04aae2"],
  [13, "x".repeat(331), "4e71bbf98fe1cf367a6ff9d9103c7cb09149563759f48fa9bf5e39dfb375404e"],
])("draws version %i as another encoder does", (version, text, expected) => {
  expect(qrModules(text)!.length).toBe(version * 4 + 17);
  expect(print(text)).toBe(expected);
});

it("draws nothing for a text that does not fit or that it cannot write", () => {
  expect(qrModules("x".repeat(332))).toBeNull();
  expect(qrModules("tiếng Việt")).toBeNull();
  expect(qrPath(link)!.size).toBe(6 * 4 + 17 + 8);
});
