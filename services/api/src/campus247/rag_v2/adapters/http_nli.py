"""NliScorer over the loopback NLI service (scripts/serve_nli.py), for the negation second opinion (plan 6.2.1).

Called from a worker thread (`asyncio.to_thread` in the service), so it is synchronous. Only 127.0.0.1:18083 is
reachable; one bounded request per statement; any failure raises and `rescue` keeps the regex decision.
"""
from __future__ import annotations

import json
import math
import urllib.request

URL = "http://127.0.0.1:18083"
TIMEOUT_S = 2.0
MAX_CHARS = 4000


class HttpNliScorer:
    def __init__(self, url: str = URL, *, timeout_s: float = TIMEOUT_S, opener=None):
        if not url.startswith("http://127.0.0.1:"):
            raise ValueError("NLI service must be loopback")
        self.url, self.timeout = url.rstrip("/"), timeout_s
        # No proxies: a loopback call must never leave the machine.
        self._open = opener or urllib.request.build_opener(urllib.request.ProxyHandler({})).open

    def score(self, premise: str, hypothesis: str) -> tuple[float, float]:
        body = json.dumps({"pairs": [{"premise": premise[:MAX_CHARS], "hypothesis": hypothesis[:MAX_CHARS]}]}).encode()
        request = urllib.request.Request(self.url + "/nli", data=body, method="POST",
                                         headers={"Content-Type": "application/json"})
        with self._open(request, timeout=self.timeout) as response:
            if response.status != 200:
                raise ValueError("NLI service returned a non-success status")
            payload = json.loads(response.read(64 * 1024))
        scores = payload.get("scores") if isinstance(payload, dict) else None
        if not isinstance(scores, list) or len(scores) != 1 or not isinstance(scores[0], dict):
            raise ValueError("invalid NLI response")
        entail, contradict = scores[0].get("entailment"), scores[0].get("contradiction")
        if not all(type(v) is float and math.isfinite(v) and 0.0 <= v <= 1.0 for v in (entail, contradict)):
            raise ValueError("invalid NLI probabilities")
        return entail, contradict
