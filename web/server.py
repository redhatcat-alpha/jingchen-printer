#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Static file server for the NIIMBOT web page + POST /diag diagnostics sink.

GET  /...    -> files under this directory
POST /diag   -> saved as diag/<timestamp>_<event>.json
"""
import json
import os
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

ROOT = os.path.dirname(os.path.abspath(__file__))
DIAG_DIR = os.path.join(ROOT, "diag")
os.makedirs(DIAG_DIR, exist_ok=True)


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=ROOT, **kwargs)

    def end_headers(self):
        if self.path.endswith(".html") or self.path == "/":
            self.send_header("Cache-Control", "no-store, max-age=0")
        super().end_headers()

    def do_POST(self):
        if urlparse(self.path).path != "/diag":
            self.send_error(404)
            return
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if n <= 0 or n > 2_000_000:
                self.send_error(413)
                return
            data = json.loads(self.rfile.read(n).decode("utf-8"))
            event = "".join(c for c in str(data.get("event", "unknown")) if c.isalnum() or c in "_-")[:40] or "unknown"
            ts = time.strftime("%Y%m%d_%H%M%S")
            path = os.path.join(DIAG_DIR, f"{ts}_{event}.json")
            i = 1
            while os.path.exists(path):
                path = os.path.join(DIAG_DIR, f"{ts}_{event}_{i}.json")
                i += 1
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"ok":true}')
        except Exception as exc:  # noqa: BLE001
            try:
                self.send_error(500, str(exc))
            except Exception:
                pass


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="NIIMBOT web console static server + /diag sink")
    ap.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    args = ap.parse_args()
    print(f"serving {ROOT} on http://{args.host}:{args.port}", flush=True)
    ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()
