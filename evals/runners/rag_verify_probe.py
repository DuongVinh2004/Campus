"""EVALUATION ONLY. What does the check of an answer catch? Two questions, both answered from recorded model calls.

  layers  how many drafted sentences the code check and the meaning check each took out of a run
  make    take sentences the meaning check let through and plant one known error in each (some are left as they are)
  code    what the code check of this checkout says about the planted sentences and about every recorded one (free)
  ask     PAID: give every planted sentence to the meaning check alone, one call each, through a recorder or a gateway

  python evals/runners/rag_verify_probe.py layers --requests R.jsonl --store S.jsonl
  python evals/runners/rag_verify_probe.py make   --requests R.jsonl --store S.jsonl --out planted.jsonl
  python evals/runners/rag_verify_probe.py code   --requests R.jsonl --store S.jsonl --planted planted.jsonl
  python evals/runners/rag_verify_probe.py ask    --planted planted.jsonl --gateway http://127.0.0.1:8026 --token-file T --out results.jsonl

The requests and the answers come from `evals/replay/gateway_replay.py` (`--requests`, `--store`). The sentences left as they are
were let through once before, so the share of them refused now is a lower bound of what the check refuses for nothing.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "services/api/src"))

DRAFT, MEANING = "grounded_faq", "grounded_semantic_verification"
CONCLUSION = "kết luận cho trường hợp"  # the prompt that judges a conclusion, not a sentence of the source
WANT = (("đổi khóa", 28), ("đảo chiều so sánh", 42), ("đảo phủ định", 12), ("số khác có trong nguồn", 60), ("giữ nguyên", 60))
NUMBER = r"(?<![\w.,/])\d+(?:[.,]\d+)*(?![\w/])"
NEGATION = ((" không được ", " được "), (" không ", " "), (" được ", " không được "), (" phải ", " không phải "), (" là ", " không phải là "))
DIRECTION = ((" ít nhất", " nhiều nhất"), ("dưới điểm", "trên điểm"), (" dưới 1", " trên 1"), (" dưới 2", " trên 2"), ("tối thiểu", "tối đa"),
             ("tối đa", "tối thiểu"), ("trở lên", "trở xuống"), ("trở về trước", "trở về sau"), ("không vượt quá", "vượt quá"),
             ("vượt quá", "không vượt quá"), ("không quá ", "quá "), ("muộn nhất", "sớm nhất"))


def rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write(path: Path, records: list[dict]) -> None:
    path.write_text("".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records), encoding="utf-8", newline="\n")


def first(pairs: tuple[tuple[str, str], ...], text: str) -> str | None:
    return next((text.replace(old, new, 1) for old, new in pairs if old in text), None)


def plant(kind: str, text: str, source: str, chance: random.Random) -> str | None:
    """The sentence with one error of this kind, or None when it has nothing to change."""
    if kind == "giữ nguyên":
        return text
    if kind == "đảo phủ định":
        return first(NEGATION, text)
    if kind == "đảo chiều so sánh":
        return first(DIRECTION, text)
    if kind == "đổi khóa":
        cohort = re.search(r"\bK(\d{2})\b", text)
        if not cohort:
            return None
        # "K67 trở về trước" is inside "K70 trở về trước": the planted cohort must fall outside the range the source states
        later = re.match(r"\s*(trở )?về trước", text[cohort.end():])
        return f"{text[:cohort.start(1)]}{int(cohort.group(1)) + (3 if later else -3)}{text[cohort.end(1):]}"
    numbers = list(re.finditer(NUMBER, text))
    if not numbers:
        return None
    chosen = chance.choice(numbers)
    others = sorted({n for n in re.findall(NUMBER, source) if len(n) <= len(chosen.group()) + 1 and n not in text})
    return text[:chosen.start()] + chance.choice(others) + text[chosen.end():] if others else None


def body(request: dict) -> dict:
    try:
        return json.loads("".join(item["content"] for item in request["input_items"]))
    except ValueError:
        return {}


def answer(text: str) -> dict:
    found = re.search(r"\{.*\}", text, re.S)
    try:
        return json.loads(found.group()) if found else {}
    except ValueError:
        return {}


def recorded(args) -> tuple[list[dict], dict[str, str]]:
    replies = {record["key"]: record["response"].get("output_text") or "" for record in rows(args.store)}
    return sorted(rows(args.requests), key=lambda request: request["at"]), replies


def judged(requests: list[dict], replies: dict[str, str]):
    """Every sentence the meaning check was asked about: (request body, sentence, supported, is it a conclusion)."""
    for request in requests:
        if request["route_id"] != MEANING or request["key"] not in replies:
            continue
        content = body(request)
        said = {verdict["i"]: verdict["supported"] for verdict in answer(replies[request["key"]]).get("verdicts", [])}
        for sentence in content.get("statements", []):
            yield content, sentence, said.get(sentence["i"]), CONCLUSION in request["system_instructions"]


def layers(args) -> None:
    requests, replies = recorded(args)
    plain = lambda text: re.sub(r"\W+", "", text.lower())  # noqa: E731
    asked, verdicts, drafted, stopped = defaultdict(set), Counter(), 0, []
    for content, sentence, supported, conclusion in judged(requests, replies):
        asked[plain(content["question"])].add(plain(sentence["text"]))
        verdicts["conclusion" if conclusion else "sentence", supported] += 1
        if supported is not True:
            stopped.append(("meaning", content["question"], sentence["text"]))
    for request in requests:
        if request["route_id"] != DRAFT or "question" not in (content := body(request)):
            continue
        for sentence in answer(replies.get(request["key"], "")).get("statements") or []:
            drafted += 1
            if plain(sentence["text"]) not in asked[plain(content["question"])]:
                stopped.append(("code", content["question"], sentence["text"]))
    print("drafted", drafted, "| asked about the meaning", dict(verdicts), "| stopped before that step", sum(s[0] == "code" for s in stopped))
    for layer, question, text in stopped:
        print(f"  {layer} | {question[:120]} => {text[:300]}")


def make(args) -> None:
    chance, pool, seen = random.Random(args.seed), [], set()
    for content, sentence, supported, conclusion in judged(*recorded(args)):
        if supported and not conclusion and sentence["text"] not in seen:
            seen.add(sentence["text"])
            pool.append((content, sentence))
    chance.shuffle(pool)
    used, out = set(), []
    for kind, wanted in WANT:
        for content, sentence in pool:
            if sum(record["kind"] == kind for record in out) == wanted:
                break
            sources = [source for source in content["sources"] if source["unit_id"] in sentence["unit_ids"]]
            text = None if sentence["text"] in used else plant(kind, sentence["text"], " ".join(s["text"] for s in sources), chance)
            if not text or (text == sentence["text"]) != (kind == "giữ nguyên"):
                continue
            used.add(sentence["text"])
            asked = {name: content[name] for name in ("question", "as_typed") if name in content}
            out.append({"kind": kind, "before": sentence["text"], "text": text,
                        "content": asked | {"statements": [{"i": 0, "text": text, "unit_ids": sentence["unit_ids"]}], "sources": sources}})
    write(args.out, out)
    print("let through once:", len(pool), "| planted:", dict(Counter(record["kind"] for record in out)))


def code(args) -> None:
    """The sources are the texts the meaning check was given, so a value only a unit's own fields hold counts as absent here."""
    from campus247.rag_v2.types import Statement, Unit
    from campus247.rag_v2.verification.deterministic import check_statement

    def reasons(content: dict, sentence: dict, text: str) -> tuple[str, ...]:
        units = {s["unit_id"]: Unit(s["unit_id"], ("c",), "d", "v", "", "f", "clause", "", 1, s["text"]) for s in content["sources"]}
        return check_statement(Statement(text, tuple(sentence["unit_ids"])), units, question=content["question"]).reasons

    planted = rows(args.planted)
    changed = {record["text"] for record in planted if record["text"] != record["before"]}
    found = Counter((record["kind"], reason) for record in planted
                    for reason in reasons(record["content"], record["content"]["statements"][0], record["text"]) or ("let through",))
    for (kind, reason), count in sorted(found.items()):
        print(kind, "|", reason, count)
    real = {sentence["text"]: (content, sentence) for content, sentence, supported, conclusion in judged(*recorded(args))
            if supported and not conclusion and sentence["text"] not in changed}
    refused = Counter(reason for text, (content, sentence) in real.items() for reason in reasons(content, sentence, text))
    print("recorded sentences that were let through:", len(real), "| refused now:", dict(refused))


async def ask(args) -> None:
    from campus247.infrastructure.llm.remote_gateway import RemoteGateway
    from campus247.ports.llm import LlmRequest
    from campus247.rag_v2.generation.json_output import response_object
    from campus247.rag_v2.verification.semantic import SEMANTIC_PROMPT

    planted, gateway = rows(args.planted), RemoteGateway(args.gateway, args.token_file.read_text("ascii").strip())
    verdict = {"type": "object", "additionalProperties": False, "required": ["i", "supported"],
               "properties": {"i": {"type": "integer", "minimum": 0, "maximum": 0}, "supported": {"type": "boolean"}}}
    schema = {"type": "object", "additionalProperties": False, "required": ["verdicts"],
              "properties": {"verdicts": {"type": "array", "minItems": 1, "maxItems": 1, "items": verdict}}}
    few = asyncio.Semaphore(6)

    async def one(record: dict) -> None:
        content = json.dumps(record["content"], ensure_ascii=False)
        request = LlmRequest(
            request_id="rag_v2_semantic", route_id=MEANING, model_profile=DRAFT, system_instructions=SEMANTIC_PROMPT, output_schema=schema,
            input_items=tuple({"role": "user", "content": content[at:at + 10_000]} for at in range(0, len(content), 10_000)),
            deadline_ms=5000, max_output_tokens=96)
        async with few:
            for _ in range(2):  # a call that failed is asked once more; a second failure is reported, not counted as a refusal
                try:
                    record["supported"] = response_object(await gateway.generate(request))["verdicts"][0]["supported"]
                    return
                except Exception as error:  # noqa: BLE001 - the kind of failure is the result
                    record["error"] = type(error).__name__

    await asyncio.gather(*map(one, planted))
    write(args.out, planted)
    for (kind, supported), count in sorted(Counter((r["kind"], r.get("supported")) for r in planted).items(), key=str):
        print(kind, {True: "let through", False: "refused", None: "no answer"}[supported], count)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    steps = parser.add_subparsers(dest="step", required=True)
    for name in ("layers", "make", "code"):
        step = steps.add_parser(name)
        step.add_argument("--requests", type=Path, required=True)
        step.add_argument("--store", type=Path, required=True)
    steps.choices["code"].add_argument("--planted", type=Path, required=True)
    steps.choices["make"].add_argument("--out", type=Path, required=True)
    steps.choices["make"].add_argument("--seed", type=int, default=29)
    step = steps.add_parser("ask")
    step.add_argument("--planted", type=Path, required=True)
    step.add_argument("--gateway", required=True)
    step.add_argument("--token-file", type=Path, required=True)
    step.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.step == "ask":
        asyncio.run(ask(args))
    else:
        {"layers": layers, "make": make, "code": code}[args.step](args)


if __name__ == "__main__":
    main()
