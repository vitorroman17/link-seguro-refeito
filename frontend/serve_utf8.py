from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os, mimetypes
os.chdir(os.path.dirname(__file__) or ".")
class Handler(SimpleHTTPRequestHandler):
    def send_head(self):
        path = self.translate_path(self.path)
        if os.path.isdir(path):
            for index in ("index.html","index.htm"):
                p=os.path.join(path,index)
                if os.path.exists(p): path=p; break
        try:
            f = open(path, "rb")
        except OSError:
            self.send_error(404, "File not found"); return None
        ctype, _ = mimetypes.guess_type(path)
        self.send_response(200)
        if ctype:
            if ctype.startswith("text/") or ctype=="application/javascript":
                self.send_header("Content-Type", f"{ctype}; charset=utf-8")
            else:
                self.send_header("Content-Type", ctype)
        else:
            self.send_header("Content-Type", "application/octet-stream")
        fs = os.fstat(f.fileno())
        self.send_header("Content-Length", str(fs.st_size))
        self.end_headers()
        return f
if __name__ == "__main__":
    port = int(os.environ.get("PORT","99"))
    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as httpd:
        httpd.serve_forever()
