"""Query OSV for every package pinned in uv.lock (names and versions only)."""
import json, sys, tomllib, urllib.request
lock = tomllib.load(open(sys.argv[1], "rb"))
pkgs = [(p["name"], p["version"]) for p in lock.get("package", []) if "version" in p and p.get("source", {}).get("registry")]
queries = [{"package": {"name": n, "ecosystem": "PyPI"}, "version": v} for n, v in pkgs]
req = urllib.request.Request("https://api.osv.dev/v1/querybatch", data=json.dumps({"queries": queries}).encode(), headers={"Content-Type": "application/json"})
res = json.load(urllib.request.urlopen(req, timeout=60))
hits = []
for (n, v), r in zip(pkgs, res["results"]):
    ids = [x["id"] for x in r.get("vulns", [])]
    if ids:
        hits.append({"package": n, "version": v, "vulns": ids})
print(json.dumps({"packages": len(pkgs), "vulnerable": hits}, indent=1))
