"""The provider's server: answers AKP fact patterns from its own facts, signed. Standard library only, plus the key."""
import gzip, json, os, sys, threading, time, urllib.error, urllib.request
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from . import keys, __version__
from .facts import Store

BOOT = os.urandom(8).hex()   # new on every start: lets the engine tell a restart from a long poll, and check this provider again

MAX_PATTERNS, MAX_LIMIT = 200, 5000


class Provider:
    def __init__(self, root, config):
        self.root, self.config = root, config
        self.key = keys.load_or_create(root / "akp.key")
        self.store = Store(root)
        self.lock = threading.Lock()

    def refresh(self):
        """Reload when facts change on disk, so new facts are served without a restart"""
        fresh = Store(self.root)
        if fresh.version != self.store.version:
            if not fresh.facts:
                print("The facts folder is now empty; still serving the previous facts.", file=sys.stderr); return
            with self.lock: self.store = fresh
            print(f"Reloaded: {len(fresh.facts):,} facts.", flush=True)

    def well_known(self):
        c = self.config.data
        return {"akp": "1", "name": c.get("name"), "url": c.get("url"), "public_key": keys.public(self.key), "model": c.get("model", ""),
                "challenge": c.get("challenge"), "facts": len(self.store.facts), "software": f"akp-provider/{__version__}",
                "endpoints": {"health": "/akp/v1/health", "coverage": "/akp/v1/coverage", "facts": "/akp/v1/facts"}}

    def facts(self, req):
        pats = req.get("patterns")
        if not isinstance(pats, list) or not pats: raise ValueError("Send patterns: [{s, r, o}].")
        if len(pats) > MAX_PATTERNS: raise ValueError(f"At most {MAX_PATTERNS} patterns per request.")
        limit = max(1, min(int(req.get("limit", 1000)), MAX_LIMIT))
        store, results = self.store, []
        for p in pats:
            found, cut = store.match(p.get("s"), p.get("r"), p.get("o"), p.get("otype"), limit)
            results.append({"facts": [{**f, "source": store.source(f)} for f in found], "truncated": cut})
        return {"akp": "1", "nonce": req.get("nonce"), "at": int(time.time()), "version": store.version, "results": results}


def answer(p, method, path, raw=b"", headers=None):
    """One request, however it arrived -> (status, body object, sign it?)"""
    headers = headers or {}
    path = path.split("?")[0]
    if method == "GET":
        if path == "/.well-known/akp.json": return 200, p.well_known(), True
        if path == "/akp/v1/health": return 200, {"ok": True, "facts": len(p.store.facts), "version": p.store.version, "boot": BOOT}, False
        if path == "/akp/v1/coverage": return 200, p.store.coverage(p.config.data.get("domains", [])), True
        if path == "/":
            return 200, {"akp": "1", "name": p.config.data.get("name"), "facts": len(p.store.facts),
                         "about": "An Agent Knowledge Protocol provider: https://github.com/SergiuDeveloper/agent-knowledge-protocol"}, False
        return 404, {"error": "Not found."}, False
    if method != "POST" or path != "/akp/v1/facts": return 404, {"error": "Not found."}, False
    try:
        if len(raw) > 1_000_000: raise ValueError("Request too large.")
        c = p.config.data
        if c.get("require_engine_signature"):
            sig = headers.get("AKP-Engine-Signature") or headers.get("akp-engine-signature") or ""
            if not keys.verify(c.get("engine_public_key", ""), raw, sig): return 403, {"error": "Not signed by the engine."}, False
        req = json.loads(raw or b"{}")
        if c.get("require_engine_signature") and abs(time.time() - req.get("at", 0)) > 60:
            return 403, {"error": "Request too old."}, False
        return 200, p.facts(req), True
    except (ValueError, TypeError, json.JSONDecodeError) as e:
        return 400, {"error": str(e)}, False


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()


def handler(p):
    class H(BaseHTTPRequestHandler):
        server_version = f"akp-provider/{__version__}"

        def log_message(self, *a): pass

        def send(self, code, obj, sign=False):
            body = encode(obj)
            headers = {"Content-Type": "application/json; charset=utf-8", "Access-Control-Allow-Origin": "*", "AKP-Version": "1"}
            if sign: headers["AKP-Signature"] = keys.sign(p.key, body)          # over the uncompressed body
            if len(body) > 1024 and "gzip" in self.headers.get("Accept-Encoding", ""):
                body = gzip.compress(body, 5); headers["Content-Encoding"] = "gzip"
            self.send_response(code)
            for k, v in headers.items(): self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers(); self.wfile.write(body)

        def do_GET(self): self.send(*answer(p, "GET", self.path, headers=dict(self.headers)))

        def do_POST(self):
            n = int(self.headers.get("Content-Length", 0))
            if n > 1_000_000: return self.send(400, {"error": "Request too large."})
            self.send(*answer(p, "POST", self.path, self.rfile.read(n), dict(self.headers)))
    return H


def connect(p, engine, workers=4):
    """Answer the network over connections this provider opens to the engine: no public address, no open port.
    Each worker keeps one long poll open and answers what it brings."""
    c = p.config.data
    pid, token = c.get("provider_id"), c.get("api_token")
    if not pid or not token: sys.exit("Register first, so the engine knows this provider: akp register")
    hdr = {"Content-Type": "application/json", "Authorization": f"Bearer {token}", "User-Agent": f"akp-provider/{__version__}", "AKP-Version": "1"}
    def post(path, obj, timeout):
        req = urllib.request.Request(engine + path, json.dumps(obj).encode(), hdr)
        with urllib.request.urlopen(req, timeout=timeout) as r: return json.load(r)
    state = {"up": None}
    def work():
        wait = 1
        while True:
            try:
                reqs = post("/v1/link/poll", {"provider_id": pid, "boot": BOOT}, 60).get("requests", [])
                if state["up"] is not True: print(f"Connected to {engine}: answering the network.", flush=True); state["up"] = True
                wait = 1
                replies = []
                for r in reqs:
                    code, obj, sign = answer(p, r.get("method", "GET"), r.get("path", "/"), (r.get("body") or "").encode(), r.get("headers") or {})
                    body = encode(obj)
                    replies.append({"id": r["id"], "status": code, "body": body.decode(), "signature": keys.sign(p.key, body) if sign else None})
                if replies: post("/v1/link/reply", {"provider_id": pid, "replies": replies}, 120)
            except urllib.error.HTTPError as e:
                if e.code == 401: sys.exit("The engine refused this provider's token. Register again: akp register")
                if state["up"] is not False: print(f"Lost the connection ({e}); retrying.", file=sys.stderr, flush=True); state["up"] = False
                time.sleep(wait); wait = min(wait * 2, 60)
            except Exception as e:
                if state["up"] is not False: print(f"Lost the connection ({e}); retrying.", file=sys.stderr, flush=True); state["up"] = False
                time.sleep(wait); wait = min(wait * 2, 60)
    ts = [threading.Thread(target=work, daemon=True) for _ in range(workers)]
    for t in ts: t.start()
    return ts


def serve(root, config, host, port):
    p = Provider(root, config)
    if not p.store.facts:
        sys.exit("No facts to serve, so this provider cannot start.\n"
                 "AKP providers must serve facts. Add some first:\n"
                 "  akp add \"Article\"      fetch a Wikipedia article to turn into facts\n"
                 "  akp import-openaristotle --topic \"Epilepsy\"   start from OpenAristotle's facts")
    def watch():
        while True:
            time.sleep(10)
            try: p.refresh()
            except Exception as e: print(f"Reload failed: {e}", file=sys.stderr)
    threading.Thread(target=watch, daemon=True).start()
    if not config.data.get("url"):
        # no public address: connect to the engine instead of waiting to be called. It still answers on this machine
        # (health checks, your own tools); nothing outside reaches that unless you open the port.
        connect(p, (config.data.get("engine") or "https://agent-knowledge-protocol.com").rstrip("/"))
        httpd = ThreadingHTTPServer((host, port), handler(p))
        print(f"Serving {len(p.store.facts):,} facts by connecting to the network: no public address or open port needed.\nYour private dashboard: akp dashboard", flush=True)
        try: httpd.serve_forever()
        except KeyboardInterrupt: pass
        return
    httpd = ThreadingHTTPServer((host, port), handler(p))
    print(f"Serving {len(p.store.facts):,} facts on http://{host}:{port}  (public address: {config.data.get('url') or 'not set'})\nYour private dashboard: akp dashboard", flush=True)
    try: httpd.serve_forever()
    except KeyboardInterrupt: pass
