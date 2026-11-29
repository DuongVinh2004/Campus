"""Loopback NLI service for the RAG v2 negation second opinion (upgrade plan 6.2.1, flag chat.nli_verifier).

Model: Xenova/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7, onnx/model_quantized.onnx by default (MIT, multilingual incl. Vietnamese),
downloaded with the owner's approval on 2026-11-29. Every file is pinned by sha256 (the Hugging Face LFS ids for the
weights and tokenizer). It reuses the reviewed onnxruntime 1.30.0 C API engine and the pinned `tokenizers` install of the
BGE servers; no network beyond binding 127.0.0.1:<port>; request text is never logged.

    POST /nli   {"pairs": [{"premise": str, "hypothesis": str}, ...]}  (1..16 pairs)
             -> {"scores": [{"entailment": p, "neutral": p, "contradiction": p}, ...]}
    GET  /info  model identity and limits
"""
from __future__ import annotations

import argparse
import ctypes as ct
import hashlib
import json
import math
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "infra/local/rag-fixture"
MODEL_DIR = FIXTURE / "nli-mdeberta-xnli-20261129"
MODEL_ID = "Xenova/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7"
PINNED = {  # sha256 of each shared file; tokenizer.json is the publisher's LFS object id
    "tokenizer.json": "e23095eb61ba944c7be3a5d3e8ec19e37ce7ced0daa03550bde03e83c21b3f8a",
    "config.json": "6fa26b4513097fd276f824ee3eedb695eff1f96b992d2df5fcff85b6a33990a0",
}
MODELS = {  # selectable weights, each pinned to the publisher's LFS object id
    # Fails the NLI bench (near-constant output): kept only for the record of that measurement.
    "onnx/model_int8.onnx": "0e00534691cac71d2a9a0319bce19df9d7c6f003acea00bef9967560584c1a77",
    "onnx/model_quantized.onnx": "ccb655bf617edf1d3b0ccdc5b4576a4322e28cee5ce9ab8cd21af4b1f13e6836",
}
DEFAULT_MODEL = "onnx/model_quantized.onnx"
REVISION = "0864ced79bf1ef851bfaf9dd9de0aa54d735d9d0"
MAX_PAIRS, MAX_CHARS, MAX_TOKENS, MAX_BODY = 16, 4000, 512, 256 * 1024
RUN_DEADLINE_S = 4.0


def sha256(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as source:
        while block := source.read(1024 * 1024):
            value.update(block)
    return value.hexdigest()


def inside(path: Path) -> Path:
    resolved = path.resolve()
    if not resolved.is_relative_to(ROOT):
        raise ValueError("path outside workspace")
    return resolved


def load_tokenizers():
    """The pinned `tokenizers` install the BGE servers use (same receipts, same hash checks)."""
    import continuation_audit as audit
    if os.name == "nt":
        receipt = json.loads((FIXTURE / "acceptance-20261006-17-tokenizer-installed.json").read_text(encoding="utf-8"))
        for relative, expected in receipt["installed_hashes"].items():
            if sha256(audit.ROOT / relative) != expected:
                raise ValueError("tokenizers install mismatch")
        site = audit.checked(Path(receipt["site_packages"]))
    else:
        receipt = json.loads((FIXTURE / "tokenizers-linux-20261115.json").read_text(encoding="utf-8"))
        site = audit.checked(FIXTURE / "tokenizers-linux-20261115")
        for relative, expected in receipt["hashes"].items():
            if sha256(site / relative) != expected:
                raise ValueError("tokenizers install mismatch")
    sys.path.insert(0, str(site))
    import tokenizers
    if tokenizers.__version__ != "0.21.4" or not Path(tokenizers.__file__).resolve().is_relative_to(Path(site).resolve()):
        raise ValueError("unexpected tokenizers module")
    return tokenizers


class NliSession:
    """One ONNX session over the reviewed C API: int64 inputs by name, one float output `logits` [batch, labels]."""

    def __init__(self, engine, path: Path, threads: int):
        self.engine, self.handle, options = engine, ct.c_void_p(), ct.c_void_p()
        engine.status("CreateSessionOptions", [ct.POINTER(ct.c_void_p)], ct.byref(options))
        try:
            engine.status("SetSessionExecutionMode", [ct.c_void_p, ct.c_int], options, 0)
            engine.status("SetIntraOpNumThreads", [ct.c_void_p, ct.c_int], options, threads)
            engine.status("SetInterOpNumThreads", [ct.c_void_p, ct.c_int], options, 1)
            engine.status("SetSessionGraphOptimizationLevel", [ct.c_void_p, ct.c_int], options, 99)
            engine.status("CreateSession", [ct.c_void_p, ct.c_wchar_p if os.name == "nt" else ct.c_char_p, ct.c_void_p,
                                            ct.POINTER(ct.c_void_p)],
                          engine.env, str(path) if os.name == "nt" else os.fsencode(path), options, ct.byref(self.handle))
        finally:
            engine.function("ReleaseSessionOptions", None, [ct.c_void_p])(options)
        self.inputs = self._names("Input")
        outputs = self._names("Output")
        if "logits" not in outputs or not {"input_ids", "attention_mask"} <= set(self.inputs) \
                or not set(self.inputs) <= {"input_ids", "attention_mask", "token_type_ids"}:
            raise ValueError(f"unexpected NLI graph signature {self.inputs} -> {outputs}")

    def _names(self, kind):
        engine, allocator, count = self.engine, ct.c_void_p(), ct.c_size_t()
        engine.status("GetAllocatorWithDefaultOptions", [ct.POINTER(ct.c_void_p)], ct.byref(allocator))
        engine.status(f"SessionGet{kind}Count", [ct.c_void_p, ct.POINTER(ct.c_size_t)], self.handle, ct.byref(count))
        names = []
        for i in range(count.value):
            pointer = ct.c_void_p()
            engine.status(f"SessionGet{kind}Name", [ct.c_void_p, ct.c_size_t, ct.c_void_p, ct.POINTER(ct.c_void_p)],
                          self.handle, i, allocator, ct.byref(pointer))
            names.append(ct.string_at(pointer.value).decode("ascii"))
            engine.status("AllocatorFree", [ct.c_void_p, ct.c_void_p], allocator, pointer)
        return names

    def run(self, rows: list[list[int]], pad_id: int) -> list[list[float]]:
        engine = self.engine
        width = max(map(len, rows))
        count = len(rows) * width
        tensors = {
            "input_ids": (ct.c_int64 * count)(*(i for row in rows for i in row + [pad_id] * (width - len(row)))),
            "attention_mask": (ct.c_int64 * count)(*(m for row in rows for m in [1] * len(row) + [0] * (width - len(row)))),
            "token_type_ids": (ct.c_int64 * count)(),
        }
        shape = (ct.c_int64 * 2)(len(rows), width)
        names = self.inputs
        memory, options = ct.c_void_p(), ct.c_void_p()
        values = (ct.c_void_p * len(names))()
        outputs = (ct.c_void_p * 1)()
        fired, timer = threading.Event(), None
        try:
            engine.status("CreateCpuMemoryInfo", [ct.c_int, ct.c_int, ct.POINTER(ct.c_void_p)], 1, 0, ct.byref(memory))
            for index, name in enumerate(names):
                data, value = tensors[name], ct.c_void_p()
                engine.status("CreateTensorWithDataAsOrtValue", [ct.c_void_p, ct.c_void_p, ct.c_size_t, ct.POINTER(ct.c_int64),
                                                                  ct.c_size_t, ct.c_int, ct.POINTER(ct.c_void_p)],
                              memory, ct.cast(data, ct.c_void_p), ct.sizeof(data), shape, 2, 7, ct.byref(value))
                values[index] = value.value
            engine.status("CreateRunOptions", [ct.POINTER(ct.c_void_p)], ct.byref(options))

            def terminate():
                fired.set()
                engine.status("RunOptionsSetTerminate", [ct.c_void_p], options)
            timer = threading.Timer(RUN_DEADLINE_S, terminate)
            timer.daemon = True
            timer.start()
            try:
                engine.status("Run", [ct.c_void_p, ct.c_void_p, ct.POINTER(ct.c_char_p), ct.POINTER(ct.c_void_p), ct.c_size_t,
                                      ct.POINTER(ct.c_char_p), ct.c_size_t, ct.POINTER(ct.c_void_p)],
                              self.handle, options, (ct.c_char_p * len(names))(*(n.encode() for n in names)), values,
                              len(names), (ct.c_char_p * 1)(b"logits"), 1, outputs)
            except RuntimeError:
                if fired.is_set():
                    raise TimeoutError("NLI deadline reached") from None
                raise
            timer.cancel()
            info = ct.c_void_p()
            engine.status("GetTensorTypeAndShape", [ct.c_void_p, ct.POINTER(ct.c_void_p)], outputs[0], ct.byref(info))
            try:
                dtype, rank = ct.c_int(), ct.c_size_t()
                engine.status("GetTensorElementType", [ct.c_void_p, ct.POINTER(ct.c_int)], info, ct.byref(dtype))
                engine.status("GetDimensionsCount", [ct.c_void_p, ct.POINTER(ct.c_size_t)], info, ct.byref(rank))
                if dtype.value != 1 or rank.value != 2:
                    raise ValueError("unexpected NLI output")
                dims = (ct.c_int64 * 2)()
                engine.status("GetDimensions", [ct.c_void_p, ct.POINTER(ct.c_int64), ct.c_size_t], info, dims, 2)
                if dims[0] != len(rows) or not 2 <= dims[1] <= 8:
                    raise ValueError("unexpected NLI output shape")
                pointer = ct.c_void_p()
                engine.status("GetTensorMutableData", [ct.c_void_p, ct.POINTER(ct.c_void_p)], outputs[0], ct.byref(pointer))
                data = ct.cast(pointer, ct.POINTER(ct.c_float))
                logits = [[float(data[r * dims[1] + c]) for c in range(dims[1])] for r in range(dims[0])]
            finally:
                engine.function("ReleaseTensorTypeAndShapeInfo", None, [ct.c_void_p])(info)
            if not all(math.isfinite(x) for row in logits for x in row):
                raise ValueError("non-finite NLI output")
            return logits
        finally:
            if timer:
                timer.cancel()
            for value in [*values, *outputs]:
                if value:
                    engine.function("ReleaseValue", None, [ct.c_void_p])(value)
            if options.value:
                engine.function("ReleaseRunOptions", None, [ct.c_void_p])(options)
            if memory.value:
                engine.function("ReleaseMemoryInfo", None, [ct.c_void_p])(memory)


def softmax(row):
    top = max(row)
    exps = [math.exp(x - top) for x in row]
    total = sum(exps)
    return [x / total for x in exps]


class Nli:
    def __init__(self, threads=2, model=DEFAULT_MODEL):
        for relative, expected in {**PINNED, model: MODELS[model]}.items():
            if sha256(inside(MODEL_DIR / relative)) != expected:
                raise ValueError(f"NLI artifact mismatch: {relative}")
        config = json.loads((MODEL_DIR / "config.json").read_text(encoding="utf-8"))
        self.labels = [str(config["id2label"][str(i)]).lower() for i in range(len(config["id2label"]))]
        if set(self.labels) != {"entailment", "neutral", "contradiction"}:
            raise ValueError("unexpected NLI labels")
        tokenizers = load_tokenizers()
        self.tokenizer = tokenizers.Tokenizer.from_file(str(MODEL_DIR / "tokenizer.json"))
        self.tokenizer.no_padding()
        self.tokenizer.enable_truncation(MAX_TOKENS, strategy="only_first")
        self.pad_id = self.tokenizer.token_to_id("[PAD]")
        if self.pad_id is None:
            raise ValueError("tokenizer has no [PAD]")
        sys.path.insert(0, str(FIXTURE))
        # The restricted signed C API engine itself: the BGE servers' subclasses pin four intra-op threads to fixed cores
        # (3;5;7), which belong to them. NLI runs its own small thread count without affinity.
        from onnx_capi_20261011_30 import CPU
        self.engine = CPU()
        self.session = NliSession(self.engine, inside(MODEL_DIR / model), threads)
        self.lock = threading.Lock()

    def score(self, pairs):
        encoded = [self.tokenizer.encode(premise, hypothesis).ids for premise, hypothesis in pairs]
        with self.lock:
            logits = self.session.run(encoded, self.pad_id)
        return [dict(zip(self.labels, softmax(row))) for row in logits]


def serve(port: int, threads: int, model: str = DEFAULT_MODEL):
    def protect(event, args):
        if event == "socket.connect":
            raise RuntimeError("outbound network denied")
        if event == "socket.bind" and args[1] != ("127.0.0.1", port):
            raise RuntimeError("unexpected bind denied")
        if event in {"socket.gethostbyname", "socket.gethostbyaddr"} or (
                event == "socket.getaddrinfo" and args[0] != "127.0.0.1"):
            raise RuntimeError("DNS denied")
    sys.addaudithook(protect)
    started = time.monotonic()
    nli = Nli(threads, model)
    info = {"model_id": MODEL_ID, "revision": REVISION,
            "file": model, "labels": nli.labels, "max_pairs": MAX_PAIRS, "max_tokens": MAX_TOKENS}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # never log request lines or bodies
            pass

        def reply(self, status, payload):
            body = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path != "/info":
                return self.reply(404, {"error": "not_found"})
            self.reply(200, info)

        def do_POST(self):
            if self.path != "/nli":
                return self.reply(404, {"error": "not_found"})
            length = int(self.headers.get("Content-Length") or 0)
            if not 0 < length <= MAX_BODY:
                return self.reply(413, {"error": "body_size"})
            try:
                pairs = json.loads(self.rfile.read(length))["pairs"]
                pairs = [(p["premise"], p["hypothesis"]) for p in pairs]
                if not 1 <= len(pairs) <= MAX_PAIRS or not all(
                        isinstance(a, str) and isinstance(b, str) and a.strip() and b.strip()
                        and len(a) <= MAX_CHARS and len(b) <= MAX_CHARS for a, b in pairs):
                    raise ValueError
            except (ValueError, KeyError, TypeError):
                return self.reply(400, {"error": "invalid_pairs"})
            try:
                self.reply(200, {"scores": nli.score(pairs)})
            except TimeoutError:
                self.reply(503, {"error": "deadline"})
            except Exception as exc:  # noqa: BLE001 -- content-free failure
                print(json.dumps({"nli_failure": type(exc).__name__}), flush=True)
                self.reply(500, {"error": "inference"})

    class LoopbackServer(ThreadingHTTPServer):
        def server_bind(self):  # HTTPServer.server_bind resolves the host name (DNS), which the audit hook denies
            import socketserver
            socketserver.TCPServer.server_bind(self)
            self.server_name, self.server_port = "localhost", self.server_address[1]

    server = LoopbackServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    print(json.dumps({"nli_ready": True, "port": port, "load_s": round(time.monotonic() - started, 1),
                      "inputs": nli.session.inputs}), flush=True)
    server.serve_forever()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=18083)
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--model", choices=sorted(MODELS), default=DEFAULT_MODEL)
    arguments = parser.parse_args()
    sys.path[:0] = [str(FIXTURE)]
    serve(arguments.port, arguments.threads, arguments.model)
