# Dependency addition — 2026-12-24

Owner approval: in chat on 2026-12-24 the owner approved `docs/ACADEMIC_RECORDS_PLAN_20261224.md` with the defaults of its
section 13, one of which is adding `openpyxl`. Reference in `scripts/verify_dependencies.py` and `pyproject.toml`:
`DIRECT-HUMAN-2026-12-24-OPENPYXL-001`, bound to the exact bytes of `uv.lock` (`candidate-lock-sha256` `b40f2f71…8f49`).

## Change

| Package | Version | Licence | Why | Wheel (sha256) |
|---|---|---|---|---|
| `openpyxl` | 3.1.5 (2024-06-28) | MIT | Class lists and mark sheets as `.xlsx`: the format lecturers keep marks in | `5282c12b…9de2` |
| `et-xmlfile` | 2.0.0 (2024-10-25) | MIT | The one dependency of openpyxl | `7a91720b…2caa` |

152 packages resolved (150 before), 135 outside the allowlist (134 before: `et-xmlfile`; `openpyxl` is in the allowlist). No
other version changed: the difference of `uv.lock` is these two records and the two lines of the project. Both are the newest
release, pure Python, and PyPI lists no advisory for them.

## How it is used

- An uploaded workbook is untrusted. openpyxl does not guard against XML bombs by itself (its documentation says so), and
  `defusedxml` is not installed: `infrastructure/records/workbook.py` therefore checks the archive before openpyxl opens it (size,
  number of parts, unpacked size, no document type or entity declaration in any XML part, no macro) and reads values only.
- A text cell that a spreadsheet would run as a formula is written with a leading apostrophe.
