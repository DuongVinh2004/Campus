"""Summarise strict UI crawl JSON files: per account, per page, per mode."""
import json, sys, collections
from pathlib import Path
files = sys.argv[1:]
for f in files:
    d = json.load(open(f, encoding="utf-8"))
    print(f"\n######## {d['username']}  pages={len(d['pages'])}")
    agg = collections.Counter()
    for p in d["pages"]:
        tag = f"{p['mode']:<13} {p['path']:<28}"
        issues = []
        if p.get("status") not in (200,):
            issues.append(f"status={p.get('status')}")
        if p.get("url") and p["url"].split("?")[0] != p["path"]:
            issues.append(f"->{p['url']}")
        for k in ("hOverflow", "contrastCount", "clippedCount"):
            if p.get(k):
                issues.append(f"{k}={p[k]}")
        for k in ("dupNames", "imgsNoAlt", "headingSkips", "codes", "junk", "console", "failed", "wide"):
            if p.get(k):
                issues.append(f"{k}={len(p[k])}")
        if p.get("h1") != 1:
            issues.append(f"h1={p.get('h1')}")
        bad = [c for c in p.get("controls", []) if c.get("issues")]
        if bad:
            issues.append(f"ctrlIssues={len(bad)}")
        clicks = collections.Counter(c.get("result") for c in p.get("clicks", []))
        cbad = {k: v for k, v in clicks.items() if k in ("error", "write-without-dialog", "no-effect", "not-found-after-reset")}
        if cbad:
            issues.append("clicks:" + ",".join(f"{k}={v}" for k, v in cbad.items()))
        perf = p.get("perf") or {}
        if (perf.get("cls") or 0) > 0.1:
            issues.append(f"CLS={perf['cls']:.3f}")
        if (perf.get("lcp") or 0) > 2500:
            issues.append(f"LCP={perf['lcp']:.0f}")
        for i in issues:
            agg[i.split("=")[0].split(":")[0]] += 1
        if issues:
            print(tag, " ".join(issues))
    print("AGG", dict(agg))
