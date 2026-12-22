# Python dependency update — 2026-12-22

Owner approval: in chat on 2026-12-22 the owner answered "làm nhanh triệt để" to a list of remaining work that named the
eight packages of Dependabot pull request #117 and the OpenTelemetry group Dependabot could not update. Reference in
`scripts/verify_dependencies.py` and `pyproject.toml`: `DIRECT-HUMAN-2026-12-22-PYTHON-UPDATES-001`, bound to the exact bytes of
`uv.lock` (`candidate-lock-sha256` `53e00486…1cec`). No package was added or removed (150 resolved, 134 outside the
allowlist, as before).

## Changes

- Pull request #117: langgraph 1.2.24 → 1.2.25, langchain-core 1.8.5 → 1.9.2, fastapi 0.165.0 → 0.165.2,
  uvicorn[standard] 0.55.0 → 0.56.0, pydantic-settings 2.16.3 → 2.16.4, sqlalchemy[asyncio] 2.1.9 → 2.1.10,
  openai 3.60.0 → 3.66.0; dev tool locust 2.47.0 → 2.48.0.
- OpenTelemetry: api, sdk, exporters and proto 1.45.2 → 1.46.1; instrumentation family 0.66b2 → 0.67b1. The packages pin
  each other exactly, so they only resolve when they move together; Dependabot tried them one at a time and failed. sdk
  1.46.1 requires semantic-conventions 0.67b1, so 0.67b2 (17/12/2026) does not fit it. The prerelease exception now names
  exactly `0.67b1`; `0.66b2` is denied again. Both were released on 2026-12-04, past the 14-day wait.

## Advisories without a fixed release (OSV, 2026-12-22)

- orjson 3.12.0: unchanged since 2026-12-18; 3.13.0, the newest release, is still listed as affected.
- pillow 13.0.0: GHSA-rr9w-vmjp-9cg9 (moderate, published 2026-12-22), a crash in `ImageMath` integer division. 13.0.0 is
  the newest release. No code in this repository uses `ImageMath`.

## Not covered

- The local runtime on 8015 uses its own virtual environments and was not changed by this update.
