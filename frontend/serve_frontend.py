import os, urllib.parse, posixpath, http.server, socketserver

PORT = int(os.environ.get("PORT", "99"))
ROOT = os.path.dirname(__file__)

def _safe_join(root, url_path):
    # limpa ? e #, normaliza como POSIX e protege contra caminhos absolutos/.. e dois-pontos (C:)
    path = urllib.parse.urlsplit(url_path).path
    path = posixpath.normpath(urllib.parse.unquote(path))
    parts = [p for p in path.split('/') if p and p not in ('.',)]
    dest = root
    for p in parts:
        if p.startswith('/') or p.startswith('\\') or '..' in p or ':' in p:
            continue
        dest = os.path.join(dest, p)
    return dest

class H(http.server.SimpleHTTPRequestHandler):
    def translate_path(self, path):
        p = _safe_join(ROOT, path)
        # Se pedirem '/', deixe o SimpleHTTPRequestHandler procurar index.html
        if os.path.isdir(p):
            return p
        return p

    def do_GET(self):
        # Força index.html quando pedirem '/' (com ou sem ?v=)
        url = urllib.parse.urlsplit(self.path)
        if url.path in ('', '/'):
            self.path = '/index.html'
        return super().do_GET()

    def end_headers(self):
        # Tipos e cache
        url = urllib.parse.urlsplit(self.path)
        if url.path.endswith(".js"):
            self.send_header("Content-Type", "application/javascript; charset=utf-8")
            self.send_header("Cache-Control", "public, max-age=604800")
        elif url.path.endswith(".css"):
            self.send_header("Content-Type", "text/css; charset=utf-8")
            self.send_header("Cache-Control", "public, max-age=604800")
        elif url.path.endswith(".html") or url.path in ('', '/'):
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
        super().end_headers()

class S(socketserver.TCPServer):
    allow_reuse_address = True

os.chdir(ROOT)
with S(("127.0.0.1", PORT), H) as httpd:
    print(f"Serving {ROOT} at http://127.0.0.1:{PORT}")
    httpd.serve_forever()
