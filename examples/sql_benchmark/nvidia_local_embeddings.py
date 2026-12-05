"""Loopback LM Studio embedding and cosine-ranking adapter for the NVIDIA catalog."""

import argparse
import json
import math
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.request import Request, urlopen

MODEL = "text-embedding-nomic-embed-text-v1.5"
LM_STUDIO = "http://127.0.0.1:1234/v1/embeddings"
CATALOG_DIMENSIONS = 2048


def embed(texts, mode):
    prefix = "search_query: " if mode == "query" else "search_document: "
    body = {"model": MODEL, "input": [prefix + value for value in texts], "encoding_format": "float"}
    request = Request(LM_STUDIO, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urlopen(request, timeout=100) as response:
        data = json.load(response)
    vectors = [entry["embedding"] for entry in sorted(data["data"], key=lambda entry: entry["index"])]
    if len(vectors) != len(texts) or any(len(vector) != 768 for vector in vectors):
        raise ValueError("Embedding output count or dimension mismatch")
    return vectors


def cosine(left, right):
    norm = math.sqrt(sum(x * x for x in left) * sum(y * y for y in right))
    return sum(x * y for x, y in zip(left, right)) / norm if norm else 0.0


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        try:
            length = int(self.headers["Content-Length"])
            if not 0 < length <= 4_000_000:
                raise ValueError("Invalid request length")
            body = json.loads(self.rfile.read(length))
            if self.path == "/v1/embeddings":
                inputs = body["input"]
                vectors = embed([inputs] if isinstance(inputs, str) else inputs, body.get("input_type"))
                result = {"object": "list", "model": MODEL, "usage": {"prompt_tokens": 0, "total_tokens": 0},
                          "data": [{"index": i, "object": "embedding",
                                    "embedding": vector + [0.0] * (CATALOG_DIMENSIONS - len(vector))}
                                   for i, vector in enumerate(vectors)]}
            elif self.path == "/v1/rerank":
                query = embed([body["query"]], "query")[0]
                vectors = embed(body["documents"], "passage")
                result = {"results": [{"index": index, "relevance_score": cosine(query, vector)}
                                      for index, vector in enumerate(vectors)]}
            else:
                self.send_error(404)
                return
        except Exception as error:
            self.log_error("%s: %s", type(error).__name__, error)
            self.send_error(502, "Local embedding service failed")
            return
        payload = json.dumps(result).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=17854)
    args = parser.parse_args()
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
