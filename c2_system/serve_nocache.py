#!/usr/bin/env python3
"""Static server for the C2 mock-up.

- Browsers always revalidate (Cache-Control: no-cache) so a refresh shows the latest build, but unchanged files
  come back as a tiny 304 instead of being downloaded again.
- Text files (js, css, html, json, geojson) are gzip-compressed when the browser accepts it: the 1.2 MB
  timeline goes over the network as ~150 kB, which matters on the LAN and Wi-Fi.
"""
import email.utils
import gzip
import http.server
import os
import sys
import threading

GZIP_EXT = {".js", ".css", ".html", ".json", ".geojson", ".svg", ".txt", ".md"}
_cache, _lock = {}, threading.Lock()


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, ".geojson": "application/geo+json", ".json": "application/json"}

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def do_GET(self):
        path = self.translate_path(self.path)
        if os.path.isdir(path):
            path = os.path.join(path, "index.html")
        ext = os.path.splitext(path)[1].lower()
        if ext not in GZIP_EXT or "gzip" not in self.headers.get("Accept-Encoding", "") or not os.path.isfile(path):
            return super().do_GET()
        st = os.stat(path)
        mtime = int(st.st_mtime)
        ims = self.headers.get("If-Modified-Since")
        if ims:
            try:
                if int(email.utils.parsedate_to_datetime(ims).timestamp()) >= mtime:
                    self.send_response(304)
                    self.send_header("Last-Modified", self.date_time_string(mtime))
                    self.end_headers()
                    return
            except (TypeError, ValueError, OverflowError):
                pass
        key = (path, st.st_mtime_ns, st.st_size)
        with _lock:
            body = _cache.get(key)
        if body is None:
            with open(path, "rb") as fh:
                body = gzip.compress(fh.read(), 6)
            with _lock:
                _cache[key] = body
        self.send_response(200)
        self.send_header("Content-Type", self.guess_type(path))
        self.send_header("Content-Encoding", "gzip")
        self.send_header("Vary", "Accept-Encoding")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Last-Modified", self.date_time_string(mtime))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
    http.server.ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
