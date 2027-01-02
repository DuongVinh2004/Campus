// Every area the registry (campus247/features/registry.py) may give a feature has a heading on /admin/features: six groups in a row once read "Khác".
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, it } from "vitest";
import { AREA_LABEL } from "./FeatureFlagsPanel";

it("names every area of the registry, each differently", () => {
  const registry = readFileSync(resolve(process.cwd(), "../../services/api/src/campus247/features/registry.py"), "utf8");
  const areas = [.../^AREAS = \{([^}]+)\}/m.exec(registry)![1].matchAll(/"([a-z_]+)"/g)].map(match => match[1]);
  expect(areas.length).toBeGreaterThan(20);
  expect(areas.filter(area => !AREA_LABEL[area])).toEqual([]);
  expect(new Set(Object.values(AREA_LABEL)).size).toBe(Object.keys(AREA_LABEL).length);
});
