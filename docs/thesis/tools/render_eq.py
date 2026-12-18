"""Render display equations (matplotlib mathtext) for build_docx.cjs. Input: JSON list of {tex, out}."""
import json
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

matplotlib.rcParams["mathtext.fontset"] = "stix"
matplotlib.rcParams["font.family"] = "STIXGeneral"

for job in json.load(open(sys.argv[1], encoding="utf-8")):
    fig = plt.figure(figsize=(0.01, 0.01))
    fig.text(0, 0, f"${job['tex']}$", fontsize=14)
    fig.savefig(job["out"], dpi=300, bbox_inches="tight", pad_inches=0.04, transparent=False, facecolor="white")
    plt.close(fig)
    print("eq", job["out"])
