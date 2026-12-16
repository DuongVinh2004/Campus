// Moves the browser clock (Date only; timers stay real) to CAMPUS_AUDIT_CLOCK for every web test file.
// Used by the audit to find screens and tests that stop working after the demo semester ends.
import { vi } from "vitest";

const target = process.env.CAMPUS_AUDIT_CLOCK;
if (target) {
  vi.useFakeTimers({ toFake: ["Date"], now: new Date(target), shouldAdvanceTime: true });
}
