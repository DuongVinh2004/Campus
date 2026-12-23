"""CI has to build the web the way the release is built, or the pages people use are only built for the first time on deploy."""
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def test_ci_builds_the_web_with_the_release_settings():
    release = dict(re.findall(r'environment\["(NEXT_PUBLIC_[A-Z_]+)"\] = "([^"]*)"',
                              (ROOT / "scripts/knowledge_platform_frontend.py").read_text(encoding="utf-8")))
    assert release["NEXT_PUBLIC_KNOWLEDGE_PLATFORM"] == release["NEXT_PUBLIC_CAMPUS_OPERATIONS"] == "true"
    steps = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))["jobs"]["web-tests"]["steps"]
    build = next(step for step in steps if step.get("run") == "pnpm --filter web build")
    assert {key: value for key, value in build["env"].items() if key.startswith("NEXT_PUBLIC_")} == release
