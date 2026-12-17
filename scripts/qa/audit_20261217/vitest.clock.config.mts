// Web tests with a moved clock: pnpm exec vitest run --config ../../scripts/qa/audit_20261217/vitest.clock.config.mts (from apps/web)
import path from "node:path";
import { fileURLToPath } from "node:url";
import { defineConfig, mergeConfig } from "vitest/config";
import base from "../../../apps/web/vitest.config";

const here = path.dirname(fileURLToPath(import.meta.url));
export default mergeConfig(base, defineConfig({
  root: path.resolve(here, "../../../apps/web"),
  test: { setupFiles: [path.resolve(here, "../../../apps/web/src/test/setup.ts"), path.resolve(here, "vitest.clock.setup.ts")] },
}));
