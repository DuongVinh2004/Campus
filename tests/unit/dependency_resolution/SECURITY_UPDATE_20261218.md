# Web dependency security update — 2026-12-18

The three open Dependabot alerts on `main` (all npm, `pnpm-lock.yaml` and `apps/web/package.json`; no Python alert). Each
version is the lowest one that fixes the advisory, not the latest release. No package was added or removed.

| Alert | Package | From | To | Kind | Advisory |
| --- | --- | --- | --- | --- | --- |
| #124 | ws | 8.21.3 | 8.23.0 | transitive, dev only (jsdom, happy-dom) | GHSA-37g9-w4hg-h9qr, high: memory exhaustion through unbounded automatic pongs |
| #125 | katex | 0.16.47 | 0.18.2 | direct (`apps/web/package.json`) | GHSA-238p-pmpm-9mq7, low: an already polluted `Object.prototype` can turn on `trust` |
| #126 | katex | 0.16.47 | 0.18.2 | transitive (rehype-katex 7.0.1, micromark-extension-math 3.1.0) | same advisory |

## How

- **ws**: lockfile only. jsdom 25 and happy-dom 21 accept `^8`, so 8.23.0 is inside their ranges. ws is reached only by
  the vitest DOM environments; the built application does not include it.
- **katex**: the direct pin moves to 0.18.2. rehype-katex 7.0.1 and micromark-extension-math 3.1.0 are the latest
  releases and both declare `katex ^0.16.0`, which no fixed version satisfies (the fix exists only from 0.18.2). The root
  `package.json` therefore has a pnpm override `"katex@<0.18.2": "0.18.2"`. It only replaces vulnerable versions, so a
  later upgrade of the direct pin is not held back. The copy that actually renders the formulas is rehype-katex's, so
  pinning only the direct dependency would not have fixed anything.
- Breaking changes between 0.16.47 and 0.18.2: 0.17.0 changed the internal `__defineFunction` API (not used here);
  0.18.0 prefixes some internal CSS classes with `katex-` (`strut`, `vbox`, `base`, …). The web code only targets
  `.katex` and `.katex-display`, which are unchanged. rehype-katex only calls `katex.renderToString`.

## Exposure before the fix

- katex: `LectureTutor.tsx` passes `trust: false` as its own option and replaces every `a` with a `span`, so the
  advisory's `trust` path did not produce a link there, and no prototype-pollution source is known in the app.
- ws: development and test only; the production Next server does not use the npm `ws` package.

## Evidence

- Lockfile diff: only katex 0.16.47 → 0.18.2 (one copy for the direct and both transitive uses), ws 8.21.3 → 8.23.0
  and the `overrides` block; integrity hashes equal the registry's. `pnpm install --frozen-lockfile` accepts it, and
  `apps/web`, rehype-katex, jsdom and happy-dom resolve the new versions.
- Advisory check (script run with Node against both versions in the pnpm store): with `Object.prototype.trust = true`
  and no own `trust`, 0.16.47 renders `\href{javascript:…}` as a link and 0.18.2 does not. With the tutor's options,
  14 renders (7 formulas, inline and display) succeed on both versions with no link.
- ws 8.23.0 contains the fix (`maxPendingAutoPongs`, default 60).
- Web, on Node 26.5.1 with pnpm 9.12.0: `tsc --noEmit` clean; vitest 215 files / 1199 tests passed in one full run (the
  7 `LectureTutor` tests, which typeset a formula, among them); `next build` completed and the built CSS is KaTeX 0.18's
  (`.katex .katex-strut`).
- `tests/operations/test_campus_parser_runtime.py`, which reads the root `package.json` scripts: passed.
- Not measured: CI runs Node 22.23.5; the live runtime on 8015 and the cloud VM still run the old packages until they
  are rebuilt.

## Outside the alerts

- Next.js bundles its own copy of ws (`next/dist/compiled/ws`, no version stated, without `maxPendingAutoPongs`).
  Dependabot does not track it. Next loads it only as a `WebSocket` fallback when Node has none (Node 22 has one) and in
  the development hot-reload server. It changes only with a Next.js upgrade.
