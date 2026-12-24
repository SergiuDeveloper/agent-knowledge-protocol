"""Your private dashboard: what you serve, how the network sees you, and how to keep its trust.

`akp dashboard` serves it on this machine only (127.0.0.1), never on your public address: it shows your contact
email and the reports on your facts. It reads this folder, and the engine with your API token.
"""
import collections, json, sys, threading, time, urllib.error, urllib.request, webbrowser
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from . import __version__
from .config import Config
from .facts import Store, check as check_facts

PAGE = Path(__file__).resolve().parent / "dashboard.html"
UA = {"User-Agent": f"akp-provider/{__version__}", "AKP-Version": "1"}


def get(url, token=None, timeout=10):
    """-> (json or None, error or None, milliseconds)"""
    h = {**UA, **({"Authorization": f"Bearer {token}"} if token else {})}
    t = time.monotonic()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout) as r:
            return json.load(r), None, round((time.monotonic() - t) * 1000)
    except urllib.error.HTTPError as e:
        try: why = json.load(e).get("error", f"HTTP {e.code}")
        except Exception: why = f"HTTP {e.code}"
        return None, why, None
    except (OSError, ValueError) as e:
        return None, str(getattr(e, "reason", e)), None


class Dashboard:
    def __init__(self, root, engine):
        self.root, self.engine, self.cfg = Path(root), engine.rstrip("/"), Config(root)
        self.cache, self.lock = {}, threading.Lock()

    def cached(self, key, ttl, fn):
        with self.lock:
            hit = self.cache.get(key)
            if hit and time.time() - hit[0] < ttl: return hit[1]
        v = fn()
        with self.lock: self.cache[key] = (time.time(), v)
        return v

    def local(self):
        """What this folder serves; recomputed when the facts change."""
        store = Store(self.root)
        def build():
            n, details, errors = check_facts(self.root / "facts")
            cov = store.coverage()
            arts = store.articles
            topics = [{**t, "page": arts.get(t["id"], {}).get("page", "")} for t in cov["topics"]]
            concepts = sorted(((v[1] or c.replace("_", " "), v[0]) for c, v in cov["concepts"].items()), key=lambda x: -x[1])
            no_source = sum(1 for t in topics if not t["url"])
            return {"facts": cov["facts"], "details": details, "errors": errors[:30], "error_count": len(errors),
                    "topics": topics, "relations": sorted(cov["relations"].items(), key=lambda x: -x[1]),
                    "concepts": concepts[:40], "concept_count": len(cov["concepts"]), "no_source": no_source,
                    "wikidata": len(cov.get("wikidata", {}))}
        return self.cached(("local", store.version), 3600, build)

    def data(self):
        c = self.cfg.data
        out = {"settings": {k: c.get(k, "") for k in ("name", "owner", "contact", "url", "page", "model", "domains", "port", "protocol")},
               "engine": self.engine, "provider_id": c.get("provider_id", ""), "registered": bool(c.get("api_token")),
               "local": self.local(), "version": __version__}
        port = c.get("port") or 8400
        h, err, _ = self.cached("here", 15, lambda: get(f"http://127.0.0.1:{port}/akp/v1/health", timeout=3))
        out["server_here"] = {"ok": bool(h), "error": err, "port": port}
        if c.get("url"):
            h, err, ms = self.cached("public", 30, lambda: get(f"{c['url'].rstrip('/')}/akp/v1/health", timeout=8))
            out["server_public"] = {"ok": bool(h), "error": err, "ms": ms}
        if c.get("provider_id") and c.get("api_token"):
            v, err, _ = self.cached("engine", 30, lambda: get(f"{self.engine}/v1/providers/{c['provider_id']}/private", c["api_token"]))
            out["network"], out["network_error"] = v, err
        return out


def serve(root, engine, port=8410, open_browser=True):
    d = Dashboard(root, engine)

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def send(self, code, body, ctype):
            b = body.encode() if isinstance(body, str) else body
            self.send_response(code)
            self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(b)))
            self.send_header("Cache-Control", "no-store"); self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'")
            self.end_headers(); self.wfile.write(b)
        def do_GET(self):
            host = (self.headers.get("Host") or "").split(":")[0]
            if host not in ("127.0.0.1", "localhost"):                      # no DNS rebinding: this page is yours only
                return self.send(403, "This dashboard only answers on this machine.", "text/plain")
            path = self.path.split("?")[0]
            if path == "/": return self.send(200, PAGE.read_text(encoding="utf-8"), "text/html; charset=utf-8")
            if path == "/data.json":
                try: return self.send(200, json.dumps(d.data()), "application/json")
                except Exception as e: return self.send(500, json.dumps({"error": str(e)}), "application/json")
            self.send(404, "Not found", "text/plain")

    try: srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    except OSError as e: sys.exit(f"Could not open port {port}: {e}. Try: akp dashboard --port 8411")
    url = f"http://127.0.0.1:{port}/"
    print(f"Your dashboard: {url}\nIt answers on this machine only. Ctrl+C to stop.", flush=True)
    if open_browser: threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try: srv.serve_forever()
    except KeyboardInterrupt: print()
