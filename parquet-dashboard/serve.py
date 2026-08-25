"""
A tiny static file server that correctly handles HTTP Range requests
(206 Partial Content), which hyparquet needs to fetch only the byte ranges
it wants from a Parquet file. Python's built-in http.server ignores Range
headers and always returns the whole file, so this adds just enough logic
to behave like a real object store (S3, Cloudflare R2, ...) would.

Serves this directory (parquet-dashboard/) so both frontend/ and data/ are
reachable. Open http://localhost:8000/frontend/ once it's running.

Run with:  uv run python serve.py
"""

import functools
import http.server
import os
import re

PORT = 8000
DIRECTORY = os.path.dirname(os.path.abspath(__file__))

RANGE_RE = re.compile(r"bytes=(\d*)-(\d*)")


class _RangeFile:
    """Wraps a file object so reads stop after `length` bytes."""

    def __init__(self, f, length):
        self.f = f
        self.remaining = length

    def read(self, size=-1):
        if self.remaining <= 0:
            return b""
        if size < 0 or size > self.remaining:
            size = self.remaining
        data = self.f.read(size)
        self.remaining -= len(data)
        return data

    def close(self):
        self.f.close()


class RangeRequestHandler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Range, Content-Type")
        self.send_header(
            "Access-Control-Expose-Headers", "Content-Range, Content-Length, Accept-Ranges"
        )
        self.send_header("Accept-Ranges", "bytes")
        super().end_headers()

    def send_head(self):
        path = self.translate_path(self.path)
        if os.path.isdir(path) or not os.path.isfile(path):
            return super().send_head()

        file_size = os.path.getsize(path)
        range_header = self.headers.get("Range")
        ctype = self.guess_type(path)

        if range_header is None:
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(file_size))
            self.end_headers()
            return open(path, "rb")

        match = RANGE_RE.match(range_header)
        if not match:
            self.send_error(416, "Invalid Range header")
            return None

        start_str, end_str = match.groups()
        if start_str == "":
            # suffix range, e.g. "bytes=-500" -> last 500 bytes
            length = int(end_str)
            start = max(0, file_size - length)
            end = file_size - 1
        else:
            start = int(start_str)
            end = int(end_str) if end_str else file_size - 1
        end = min(end, file_size - 1)

        if start > end or start >= file_size:
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{file_size}")
            self.end_headers()
            return None

        length = end - start + 1
        self.send_response(206)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
        self.send_header("Content-Length", str(length))
        self.end_headers()

        f = open(path, "rb")
        f.seek(start)
        return _RangeFile(f, length)

    def do_OPTIONS(self):
        self.send_response(204)
        self.end_headers()


def main():
    handler = functools.partial(RangeRequestHandler, directory=DIRECTORY)
    with http.server.ThreadingHTTPServer(("", PORT), handler) as httpd:
        print(f"Serving {DIRECTORY} at http://localhost:{PORT}/")
        print(f"Open http://localhost:{PORT}/frontend/ in a browser.")
        httpd.serve_forever()


if __name__ == "__main__":
    main()
