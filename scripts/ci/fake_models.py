"""Stand-in for the embedding (18081) and reranking (18082) servers in the PostgreSQL tests: the same small HTTP protocol, no model.

A text becomes the normalised counts of its words, so a question is near the passages that share its words. It says nothing about
how well the real models find an answer; that is measured apart (evals/)."""
from __future__ import annotations

import json
import math
import re
import threading
import unicodedata
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from zlib import crc32

from campus247.application.knowledge.platform_models import EMBED_MODEL, EMBED_REVISION, RERANK_MODEL, RERANK_REVISION

SIZE = 1024


def words(text: str) -> list[str]:
    plain = "".join(c for c in unicodedata.normalize("NFD", text.casefold()) if not unicodedata.combining(c))
    return re.findall(r"\w+", plain) or ["-"]


def embed(text: str) -> list[float]:
    vector = [0.0] * SIZE
    for word in words(text):
        vector[crc32(word.encode()) % SIZE] += 1.0
    length = math.sqrt(sum(v * v for v in vector))
    return [v / length for v in vector]


def relevance(question: str, text: str) -> float:
    asked = set(words(question))
    return 10.0 * len(asked & set(words(text))) / len(asked) - 5.0


class Handler(BaseHTTPRequestHandler):
    def reply(self, value) -> None:
        body = json.dumps(value).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        embedding = self.server.server_port == 18081
        self.reply({"model_id": EMBED_MODEL if embedding else RERANK_MODEL, "model_sha": EMBED_REVISION if embedding else RERANK_REVISION,
                    "model_type": {"embedding" if embedding else "reranker": {}}, "auto_truncate": False})

    def do_POST(self) -> None:
        asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/embed":
            self.reply([embed(text) for text in asked["inputs"]])
        else:
            self.reply(sorted(({"index": i, "score": relevance(asked["query"], text)} for i, text in enumerate(asked["texts"])),
                              key=lambda row: -row["score"]))

    def log_message(self, *args) -> None:
        pass


@contextmanager
def running():
    servers = [ThreadingHTTPServer(("127.0.0.1", port), Handler) for port in (18081, 18082)]
    for server in servers:
        threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield
    finally:
        for server in servers:
            server.shutdown()
            server.server_close()
