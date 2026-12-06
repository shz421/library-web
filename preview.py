import argparse
import json
from functools import partial
from email.parser import BytesParser
from email.policy import default
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit


class PreviewHandler(SimpleHTTPRequestHandler):
    routes = {"/about-us", "/readers", "/user-profile", "/privacy-policy", "/dmca"}

    def rewrite_route(self):
        parts = urlsplit(self.path)
        route = parts.path.rstrip("/")
        if route in self.routes:
            self.path = urlunsplit((parts.scheme, parts.netloc, route + ".html", parts.query, parts.fragment))

    def do_GET(self):
        self.rewrite_route()
        super().do_GET()

    def do_HEAD(self):
        self.rewrite_route()
        super().do_HEAD()

    def do_POST(self):
        if urlsplit(self.path).path != "/__preview/dmca-submit":
            self.send_error(404)
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 7 * 1024 * 1024:
                self._json(413, {"error": "Preview request is too large"})
                return
            content_type = self.headers.get("Content-Type", "")
            message = BytesParser(policy=default).parsebytes(
                b"MIME-Version: 1.0\r\nContent-Type: "
                + content_type.encode("ascii", "ignore")
                + b"\r\n\r\n"
                + self.rfile.read(length)
            )
            fields = {}
            photos = []
            for part in message.iter_parts():
                name = part.get_param("name", header="content-disposition")
                payload = part.get_payload(decode=True) or b""
                filename = part.get_filename()
                if name == "photos" and filename:
                    photos.append((part.get_content_type(), len(payload)))
                elif name:
                    fields[name] = payload.decode(part.get_content_charset() or "utf-8", "replace")

            if fields.get("website", "").strip():
                self._json(400, {"error": "Invalid submission"})
                return
            try:
                book_ids = json.loads(fields.get("book_ids", "[]"))
                books = json.loads(fields.get("book_titles", "[]"))
            except json.JSONDecodeError:
                book_ids, books = [], []
            if not isinstance(book_ids, list) or not isinstance(books, list) or not book_ids or len(book_ids) != len(books):
                self._json(400, {"error": "Select a book from the catalog"})
                return
            if len(fields.get("description", "").split()) < 10:
                self._json(400, {"error": "Request details must contain at least 10 words"})
                return
            if len(photos) != 3 or any(size <= 0 or size > 2 * 1024 * 1024 for _, size in photos):
                self._json(400, {"error": "Attach exactly 3 photos, each no larger than 2 MB"})
                return
            if any(media not in {"image/jpeg", "image/png", "image/webp"} for media, _ in photos):
                self._json(400, {"error": "Photos must be JPEG, PNG, or WebP images"})
                return

            self._json(201, {"success": True, "preview": True, "reportId": "LOCAL-PREVIEW"})
        except Exception:
            self._json(400, {"error": "Could not read the preview submission"})

    def _json(self, status, data):
        payload = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Serve Sawlai on the local network")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    handler = partial(PreviewHandler, directory=str(Path(__file__).resolve().parent))
    with ThreadingHTTPServer(("0.0.0.0", args.port), handler) as server:
        print(f"Sawlai preview listening on port {args.port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
