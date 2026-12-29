"""Practice questions and concepts proposed by the real model for the lectures of samples/ and samples-b/, checked by code.

    python evals/lecture_tutor/run_drafts.py --pdfs <folder> --out <file.json>     # where the gateway sidecar runs; paid, about 4 calls a lecture

What is counted: questions offered by the model, kept after the checks of practice_drafts.py, and, as the publication would find them, quotes
that stand word for word on the page of the file. Reading whether a question is worth asking is left to a person: --out holds them all.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import time
from pathlib import Path

import run_live as live


async def main(args) -> None:
    from campus247.application.learning.practice import verify_item_citations
    from campus247.domain.learning import LearningError
    from campus247.ports.identity import IdentityRole
    lectures = [x for x in [*live.samples(), *live.samples("samples-b")] if not args.only or x["key"] in args.only]
    args.at_once = 1
    service, gateway, state = live.service_for(args, lectures)
    who = live.person(0)
    object.__setattr__(who, "roles", (IdentityRole.LECTURER,))
    state["members"]["m0"]["role"] = "INSTRUCTOR"
    state["sessions"]["s"] = {"id": "s", "offering_id": "class"}
    service.practice_offerings = frozenset({"class"})
    for version in state["versions"].values():
        version["offering_id"] = "class"
    gateway.trace = []
    rows = []
    for x in lectures:
        key = x["key"]
        state["links"][f"s:{key}"] = {"offering_id": "class", "active": True}
        state.setdefault("practice_sets", {})[key] = {"id": key, "session_id": "s", "offering_id": "class", "version_id": key, "material_id": key, "status": "DRAFT", "revision": 1}
        started, before = time.monotonic(), len(gateway.trace)
        try:
            got = await service.draft_practice(who, key, {}, model_allowed=True)
        except LearningError as error:
            rows.append({"lecture": key, "error": error.code})
            continue
        texts = dict(enumerate(await service.blobs.extract_pages(f"{key}.pdf", 0), 1))
        rows.append({"lecture": key, "kept": len(got["items"]), "dropped": got["dropped"], "seconds": round(time.monotonic() - started, 1),
                     "not_publishable": sum(bool(verify_item_citations(i["citations"], texts)) for i in got["items"]), "items": got["items"],
                     "trace": [{"route": t["route"], "got": t["got"]} for t in gateway.trace[before:]]})
        print({k: v for k, v in rows[-1].items() if k not in ("items", "trace")}, flush=True)
    concepts = None
    if args.concepts:
        try:
            concepts = await service.suggest_concepts(who, "class", model_allowed=True)
            print("concepts", [c["label"] for c in concepts["proposed"]], "dropped", concepts["dropped"])
        except LearningError as error:
            print("concepts", error.code)
    print("model calls", gateway.calls, "failed", gateway.failed)
    args.out.write_text(json.dumps({"rows": rows, "concepts": concepts, "model_calls": gateway.calls}, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pdfs", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--only", nargs="*")
    parser.add_argument("--concepts", action="store_true")
    parser.add_argument("--gateway", default="http://127.0.0.1:8025")
    parser.add_argument("--embedder", default="http://127.0.0.1:18081")
    parser.add_argument("--token", type=Path, default=live.ROOT / "infra/local/public-rag-20261013/gateway-sidecar.token")
    asyncio.run(main(parser.parse_args()))
