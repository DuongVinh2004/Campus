import { describe, expect, it } from "vitest";
import { featureLabel, viDate } from "./RoomFinder";

describe("room labels a student reads", () => {
  it("never shows a raw feature code and writes dates day first", () => {
    expect(featureLabel("MAY_THI_NGHIEM")).toBe("Máy thí nghiệm");
    expect(featureLabel("PHONG_CACH_AM")).toBe("Phong cach am");
    expect(featureLabel("WIFI")).toBe("Wi‑Fi");
    expect(viDate("2026-12-15")).toBe("15/12/2026");
    expect(viDate("hôm nay")).toBe("hôm nay");
  });
});
