# Python dependency update — 2026-12-23

Owner approval: in chat on 2026-12-23 the owner chose "Duyệt, nâng cấp và merge" on the question "Duyệt nâng thư viện đọc
PDF (pypdf) từ 6.21.4 lên 7.2.0, PR 127?". Reference in `scripts/verify_dependencies.py` and `pyproject.toml`:
`DIRECT-HUMAN-2026-12-23-PYPDF-001`, bound to the exact bytes of `uv.lock` (`candidate-lock-sha256` `1004ab89…64c5`).
No package was added or removed (150 resolved, 134 outside the allowlist, as before).

## Change

- Dependabot pull request #127: pypdf 6.21.4 → 7.2.0 (released on 2026-11-26, past the 14-day wait). It is a new major version.
- It fixes GHSA-vxwm-8m4v-3m2w (CVE-2026-150312): a crafted PDF could make text extraction use a very large amount of memory.
  PyPI lists no advisory for 7.2.0.

## What was compared

- 19 PDF files used in tests here (scans, tables, a damaged file, a 300-page file; the first 60 pages of each, 240 pages in all)
  read with both versions: the text of every page is the same, and so are the text and the position of every fragment
  that is not blank. The training-plan readers (`khgd_pdf.py`, `khgd_table_pdf.py`) use those positions.
- The one difference: 7.2.0 gives a line break the position where it stands, 6.21.4 gave it (0, 0). Both readers skip
  blank fragments.
- `run_full_regression.py --ci` with 7.2.0 installed: 8819 passed. Only the two tests that ask for this approval failed.
