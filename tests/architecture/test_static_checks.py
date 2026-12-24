"""The list of modules with known type errors only gets shorter, and names modules that exist."""
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
KNOWN = 115  # lower it together with the list in mypy.toml


def test_no_module_is_added_to_the_known_type_errors():
    (listed,) = tomllib.loads((ROOT / "mypy.toml").read_text(encoding="utf-8"))["tool"]["mypy"]["overrides"]
    modules = listed["module"]
    assert len(modules) == len(set(modules)) <= KNOWN
    source = ROOT / "services/api/src"
    gone = [m for m in modules if not (source / (m.replace(".", "/") + ".py")).is_file() and not (source / m.replace(".", "/") / "__init__.py").is_file()]
    assert not gone, "take these out of mypy.toml"
