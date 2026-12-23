"""Makes every process of an evaluation runtime run `campus247` from the branch under test, on the main checkout's data.

The launch scripts, indexes and account files live in the main checkout, and many modules find them (and refuse paths outside them)
from their own `__file__`. So each module keeps the file name it has in the main checkout and only its source text comes from the
branch. Python imports this module at start-up because runtime.py puts this folder on PYTHONPATH.
"""
import importlib.machinery
import importlib.util
import os
import sys
from pathlib import Path

PACKAGE = "campus247"


class BranchLoader(importlib.machinery.SourceFileLoader):
    def __init__(self, name, path, branch):
        super().__init__(name, path)
        self.branch = branch

    def get_code(self, fullname):  # never through a cached file of the main checkout
        return self.source_to_code(self.branch.read_bytes(), self.path)

    def get_data(self, path):
        return self.branch.read_bytes() if path == self.path else super().get_data(path)


class BranchFinder:
    def __init__(self, branch, main):
        self.branch, self.main = Path(branch), Path(main)

    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] != PACKAGE:
            return None
        relative = Path(*name.split("."))
        for file, package in ((relative / "__init__.py", True), (relative.with_suffix(".py"), False)):
            if (self.branch / file).is_file():
                return importlib.util.spec_from_file_location(
                    name, self.main / file, loader=BranchLoader(name, str(self.main / file), self.branch / file),
                    submodule_search_locations=[str(self.main / relative)] if package else None)
        if (self.branch / relative).is_dir():  # a folder without __init__.py
            spec = importlib.machinery.ModuleSpec(name, None, is_package=True)
            spec.submodule_search_locations = [str(self.main / relative)]
            return spec
        raise ModuleNotFoundError(f"No module named {name!r} in the branch under test", name=name)


def data_files(source):
    return {p.relative_to(source): p for p in (Path(source) / PACKAGE).rglob("*")
            if p.is_file() and p.suffix not in {".py", ".pyc"}}


branch, main = os.environ.get("CAMPUS247_EVAL_SOURCE"), os.environ.get("CAMPUS247_EVAL_MAIN_SOURCE")
if branch and main and Path(branch) != Path(main):
    ours, theirs = data_files(branch), data_files(main)
    changed = [str(name) for name in ours if name not in theirs
               or ours[name].read_bytes().replace(b"\r\n", b"\n") != theirs[name].read_bytes().replace(b"\r\n", b"\n")]
    if changed:
        raise SystemExit(f"data files inside {PACKAGE} are read from the main checkout, but this branch changes them: {changed}")
    sys.meta_path.insert(0, BranchFinder(branch, main))
