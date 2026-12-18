# Python dependency update — 2026-12-18

Owner approval: given in chat on 2026-12-18 for the Python minor/patch group of Dependabot pull request #81, together
with the request to update `orjson`. Reference in `scripts/verify_dependencies.py` and `pyproject.toml`:
`DIRECT-HUMAN-2026-12-18-PYTHON-UPDATES-001`, bound to the exact bytes of `uv.lock` (`candidate-lock-sha256`
`35f5f3bd…c0ca`). No package was added or removed (150 resolved, 134 outside the allowlist, as before).

## Changes

- Direct pins: langchain-core 1.8.4 → 1.8.5, uvicorn[standard] 0.54.0 → 0.55.0, httpx 0.28.1 → 0.29.0,
  openai 3.58.0 → 3.60.0.
- `uv lock` (uv 0.12.22) on these pins changed only those four packages. The resulting `uv.lock` is byte-identical to the
  one Dependabot proposed in #81.

## orjson: not updated, no fixed release exists

`orjson 3.12.0` is affected by PYSEC-2026-4403, -4404, -4405 and -4406. On 2026-12-18 OSV lists `last_affected 3.13.0`
for -4403, -4405 and -4406 (-4404 has no version range), and 3.13.0 (07/10/2026) is the newest release on PyPI. Moving
to 3.13.0 would not remove any of the four advisories, so the pin stays at 3.12.0 until a fixed release is published.

Exposure: no project code imports `orjson` (`services/`, `scripts/`); it is pulled in only by `langsmith` and
`langgraph-sdk`, whose clients parse responses from their own services, not requests from users. FastAPI's
`ORJSONResponse` is not used.

## Not covered

- The local runtime on 8015 uses its own virtual environments and was not changed by this update.
