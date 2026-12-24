"""akp: run a knowledge provider for the Agent Knowledge Protocol.

  akp init                          set up this folder as a provider
  akp pick 20                       the network picks 20 articles for you to serve, shows the token cost, fetches them
  akp add "Dengue fever" ...        fetch particular Wikipedia articles instead
  akp import-openaristotle --topic "Epilepsy"   start from OpenAristotle's facts (--all for everything)
  akp check                         check every facts file
  akp register                      join the network (no public address needed)
  akp serve                         connect to the network and serve your facts (refuses to start without any)
  akp page https://example.org/about           where citations send users (your own domain only)
  akp status                        how your provider is doing on the network
  akp dashboard                     your private dashboard, on this machine: what you serve, trust, reports, traffic

Settings live in akp.json in this folder. AKP_ENGINE sets another engine.
"""
import argparse, json, os, re, shutil, sys, urllib.error, urllib.parse, urllib.request
from pathlib import Path
from . import keys, __version__
from .config import Config
from .facts import Store, check as check_facts, prolog

PROTOCOL = "1"                 # the AKP version this kit speaks
ENGINE = os.environ.get("AKP_ENGINE", "https://agent-knowledge-protocol.com").rstrip("/")
OPENARISTOTLE = "https://open-aristotle.com"
ROOT = Path(os.environ.get("AKP_HOME", ".")).resolve()
HERE = Path(__file__).resolve().parent
GUIDES = ["ENCODE.md", "semantics.md", "relations.md", "AGENTS.md"]
UA = {"User-Agent": f"akp-provider/{__version__}", "AKP-Version": "1"}


def engine_of(cfg): return (cfg.data.get("engine") or ENGINE).rstrip("/")


def http(url, data=None, token=None, timeout=60):
    body = None if data is None else json.dumps(data).encode()
    h = {**UA, "Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})}
    try:
        with urllib.request.urlopen(urllib.request.Request(url, body, h), timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try: why = json.load(e).get("error", f"HTTP {e.code}")
        except Exception: why = f"HTTP {e.code}"
        sys.exit(f"{url} said: {why}")
    except OSError as e:
        sys.exit(f"Could not reach {url}: {e}")


def need_init():
    cfg = Config(ROOT)
    if not cfg.exists(): sys.exit("This folder is not a provider yet. Run: akp init")
    return cfg


# ------------------------------------------------------------------ commands
def cmd_init(a):
    cfg = Config(ROOT)
    if cfg.exists() and not a.force: sys.exit("This folder is already a provider (akp.json). Use --force to start over.")
    name = a.name or input("Provider name (shown to everyone, e.g. 'Cardiology Notes'): ").strip() or ROOT.name
    (ROOT / "facts").mkdir(exist_ok=True)
    (ROOT / "work").mkdir(exist_ok=True)
    if not (ROOT / "articles.json").exists(): (ROOT / "articles.json").write_text("{}\n", encoding="utf-8")
    key = keys.load_or_create(ROOT / "akp.key")
    gi = ROOT / ".gitignore"
    if not gi.exists(): gi.write_text("akp.key\nakp.json\nwork/\n", encoding="utf-8")
    cfg.save(protocol=PROTOCOL, name=name, owner=a.owner or "", contact=a.contact or "", url=a.url or "", domains=[re.sub(r"[\s_]+", "-", d.strip().lower()).strip("-") for d in (a.domain or [])],
             model=a.model or "", engine=a.engine or ENGINE, port=a.port)
    print(f"Provider '{name}' set up in {ROOT}\nPublic key: {keys.public(key)}\n\nNext:\n"
          "  akp pick 20                 the network picks 20 articles for you (or akp add \"Title\" for your own choice)\n"
          "  your coding agent turns them into facts (see AGENTS.md), then: akp check\n"
          "  akp register && akp serve   join the network; akp serve connects to it, no public address needed")


def fetch_article(title):
    """Download and clean one Wikipedia article -> (page id, title, revision, text)"""
    from . import scrape_wikipedia as s
    s.PACE = 1.0                                          # a few requests, not a crawl
    s.init_worker()
    q = s.api(prop="revisions", rvprop="content|ids|timestamp", rvslots="main", titles=title, redirects=1)
    pages = q["query"]["pages"]
    if not pages or pages[0].get("missing") or not pages[0].get("revisions"): sys.exit(f"Wikipedia has no article called {title!r}.")
    p = pages[0]; r = p["revisions"][0]
    _, text, _, status = s.clean_one((p["pageid"], p["title"], r["revid"], r["timestamp"], r["slots"]["main"]["content"]))
    if status != "ok": sys.exit(f"{p['title']}: this article cannot be used ({status}).")
    return p["pageid"], p["title"], r["revid"], text


def cmd_add(a):
    need_init()
    arts = json.loads((ROOT / "articles.json").read_text(encoding="utf-8"))
    for g in GUIDES: shutil.copyfile(HERE / "guides" / g, ROOT / "work" / g)
    for title in a.titles:
        pid, real, rev, text = fetch_article(title)
        art = f"w{pid}"
        d = ROOT / "work" / art; d.mkdir(parents=True, exist_ok=True)
        (d / "article.txt").write_text(f"## [{art}] {real}\n{text}\n", encoding="utf-8")
        arts[art] = {"title": real, "url": f"https://en.wikipedia.org/w/index.php?curid={pid}&oldid={rev}", "revid": rev}
        print(f"{real}: {len(text.split()):,} words -> work/{art}/article.txt\n  Write its facts to facts/{art}_1.pl, {art}_2.pl, ... (rules: work/ENCODE.md)")
    (ROOT / "articles.json").write_text(json.dumps(arts, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print("\nAsk your coding agent: \"Read AGENTS.md and turn the articles in work/ into facts.\" Then: akp check")


# Tokens a coding agent spends turning articles into facts, measured on OpenAristotle's articles: it reads the guides
# and each article (more than once, while writing and checking), and writes about 0.21 fact lines per word, ~20 tokens each.
GUIDE_TOKENS, READ_PER_WORD, LINES_PER_WORD, TOKENS_PER_LINE, REREAD = 15_000, 1.35, 0.21, 20, 2.5


def tokens_for(words):
    """-> (input tokens, output tokens) to turn articles of these word counts into facts"""
    out = sum(w * LINES_PER_WORD * TOKENS_PER_LINE for w in words)
    inp = GUIDE_TOKENS * max(1, len(words)) + sum(w * READ_PER_WORD for w in words) * REREAD + out
    return int(inp), int(out)


def word_counts(titles):
    out = {}
    for t in titles:
        try:
            u = "https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode({"action": "query", "list": "search", "srsearch": f'intitle:"{t}"',
                                                                               "srlimit": 5, "format": "json", "formatversion": 2})
            with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=20) as r:
                hits = json.load(r)["query"]["search"]
            out[t] = next((h["wordcount"] for h in hits if h["title"] == t), hits[0]["wordcount"] if hits else 0)
        except Exception: out[t] = 0
    return out


def cmd_pick(a):
    """The network chooses which articles this provider serves; shows what turning them into facts will cost, then fetches them"""
    cfg = need_init()
    key = keys.load_or_create(ROOT / "akp.key")
    r = http(f"{engine_of(cfg)}/v1/picks?" + urllib.parse.urlencode({"n": a.n, "key": keys.public(key)}))
    arts = r.get("articles") or []
    if not arts: sys.exit("The network has nothing to suggest right now. Try again later.")
    words = word_counts([x["title"] for x in arts])
    print(f"The network picked {len(arts)} article{'s' if len(arts) != 1 else ''} for you:\n")
    for x in arts: print(f"  {x['title']:<48} {words.get(x['title'], 0):>7,} words   {x.get('why') or ''}")
    inp, out = tokens_for([words.get(x["title"], 0) or 3000 for x in arts])
    total = sum(words.values())
    print(f"\nTurning them into facts will use about {inp + out:,} tokens of your coding agent "
          f"({inp:,} read, {out:,} written) for {total:,} words of articles.\n"
          "Your agent's provider bills these tokens to you. The real number depends on the agent and the model.")
    if not a.yes and input("\nFetch these articles? [y/N] ").strip().lower() not in ("y", "yes"): sys.exit("Nothing fetched.")
    a.titles = [x["title"] for x in arts]
    cmd_add(a)


def cmd_check(a):
    need_init()
    n, m, errs = check_facts(ROOT / "facts")
    print(f"{n:,} facts, {m:,} details, {len(errs)} errors")
    for e in errs[:60]: print("  ERROR", e)
    if not n: print("No facts yet: a provider must serve facts. Run akp add, or akp import-openaristotle.")
    if errs or not n: sys.exit(1)


def cmd_import(a):
    need_init()
    if not (a.all or a.topic): sys.exit('Name topics with --topic "Epilepsy" (repeat it), or take everything with --all.')
    print("Downloading OpenAristotle's facts...", flush=True)
    with urllib.request.urlopen(urllib.request.Request(f"{OPENARISTOTLE}/data/kb.json", headers={**UA, "Accept-Encoding": "gzip"}), timeout=300) as r:
        raw = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            import gzip; raw = gzip.decompress(raw)
    kb = json.loads(raw)
    want = {t.casefold() for t in a.topic or []}
    take = {k: v for k, v in kb["articles"].items() if a.all or v["title"].casefold() in want}
    missing = want - {v["title"].casefold() for v in take.values()}
    if missing: print("Not in OpenAristotle:", ", ".join(sorted(missing)), file=sys.stderr)
    if not take: sys.exit("Nothing to import.")
    kinds = {0: "concept", 1: "text", 2: "number"}
    val = lambda t, v: prolog(kinds[t], v if t != 2 else (float(v) if "." in str(v) or "e" in str(v).lower() else int(v)))
    groups, concepts = {}, set()
    for i, s, r, t, o, det in kb["stmts"]:
        art = i.rsplit("_s", 1)[0]
        if art in take:
            concepts.add(s)
            if t == 0: concepts.add(o)
            lines = groups.setdefault(art, [])
            lines.append(f"stmt({i}, {s}, {r}, {val(t, o)}).")
            lines += [f"meta({i}, {k}, {val(dt, dv)})." for k, dt, dv in det]
    (ROOT / "facts").mkdir(exist_ok=True)
    for art, lines in groups.items():
        (ROOT / "facts" / f"{art}_1.pl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    arts = json.loads((ROOT / "articles.json").read_text(encoding="utf-8"))
    arts.update({k: {"title": v["title"], "url": v.get("url", ""), "from": "OpenAristotle"} for k, v in take.items()})
    (ROOT / "articles.json").write_text(json.dumps(arts, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    wd = {c: q for c, q in kb.get("wikidata", {}).items() if c in concepts}
    old = json.loads((ROOT / "wikidata.json").read_text()) if (ROOT / "wikidata.json").exists() else {}
    (ROOT / "wikidata.json").write_text(json.dumps({**old, **wd}, indent=0) + "\n", encoding="utf-8")
    n = sum(1 for g in groups.values() for l in g if l.startswith("stmt("))
    print(f"Imported {n:,} facts from {len(groups)} article{"s" if len(groups) != 1 else ""} (OpenAristotle, CC BY-SA 4.0, https://open-aristotle.com).")


def cmd_serve(a):
    cfg = need_init()
    from .server import serve
    serve(ROOT, cfg, a.host, a.port or cfg.data.get("port") or 8400)


def cmd_register(a):
    cfg = need_init()
    if a.url: cfg.save(url=a.url.rstrip("/"))
    if a.engine: cfg.save(engine=a.engine.rstrip("/"))
    c = cfg.data
    if not Store(ROOT).facts: sys.exit("No facts: a provider must serve facts before it can join. See: akp add")
    for k, label in (("owner", "Your name or organization"), ("contact", "Contact email (not shown publicly)"),
                     ("model", "The AI model that writes your facts, e.g. claude-opus-5-5")):
        if not c.get(k): cfg.save(**{k: input(f"{label}: ").strip()})
    c, key = cfg.data, keys.load_or_create(ROOT / "akp.key")
    eng = engine_of(cfg)
    r = http(f"{eng}/v1/providers/register", {"protocol": PROTOCOL, "model": c.get("model", ""), "name": c["name"], "url": c.get("url") or None, "site": c.get("site") or None, "owner": c.get("owner", ""), "contact": c.get("contact", ""),
                                             "domains": c.get("domains", []), "public_key": keys.public(key), "provider_id": c.get("provider_id")})
    cfg.save(provider_id=r["provider_id"], challenge=r["challenge"])
    if c.get("url"):
        print(f"Proving you control {c['url']}: your server now shows a one-time token at /.well-known/akp.json ...", flush=True)
        v = http(f"{eng}/v1/providers/verify", {"provider_id": r["provider_id"], "challenge": r["challenge"]}, timeout=120)
    else:
        # no public address: prove this folder holds the key, then akp serve connects to the network itself
        v = http(f"{eng}/v1/providers/verify", {"provider_id": r["provider_id"], "challenge": r["challenge"],
                                                 "signature": keys.sign(key, r["challenge"].encode())}, timeout=120)
    cfg.save(api_token=v["api_token"], engine_public_key=v.get("engine_public_key", ""), challenge=r["challenge"])
    if v.get("status") == "connecting":
        print("Registered. Now start it, and it joins the network as soon as it connects (no public address or open port needed):\n  akp serve")
    elif v.get("status") == "held":
        print(f"Received: {v['facts']:,} facts on {v['topics']:,} topic{'s' if v['topics'] != 1 else ''}. {v.get('note', 'Waiting for approval.')}")
    else:
        print(f"Registered: {v['facts']:,} facts on {v['topics']:,} topic{'s' if v['topics'] != 1 else ''} are now part of the network.")
        if v.get("note"): print(v["note"])
    print(f"Your public page: {v['dashboard']}\nYour private dashboard: akp dashboard")
    print("You serve facts as is, with no warranty; neither you nor AKP is liable for their use: https://agent-knowledge-protocol.com/terms")


def cmd_status(a):
    cfg = need_init()
    s = Store(ROOT); c = cfg.data
    print(f"{c.get('name')}: {len(s.facts):,} facts on {len(s.articles):,} articles, public address {c.get('url') or 'not set'}")
    if c.get("provider_id"):
        p = http(f"{engine_of(cfg)}/v1/providers/{c['provider_id']}")
        print(json.dumps({k: p.get(k) for k in ("live", "trust", "availability_24h", "median_ms", "facts", "reports")}, indent=1))
        print("More in your private dashboard: akp dashboard")
    else:
        print("Not registered yet: akp register")


def cmd_dashboard(a):
    cfg = need_init()
    from .dashboard import serve
    serve(ROOT, engine_of(cfg), a.port, not a.no_browser)


def same_site(page, url):
    from urllib.parse import urlparse
    def site(h):
        h = (h or "").lower().rstrip("."); parts = h.split(".")
        two = ".".join(parts[-2:]) in {"co.uk", "org.uk", "ac.uk", "gov.uk", "com.au", "net.au", "org.au", "co.jp", "co.nz", "com.br", "co.in", "co.za"}
        return ".".join(parts[-3:] if two else parts[-2:])
    p, u = urlparse(page), urlparse(url)
    return p.scheme == "https" and bool(p.hostname) and site(p.hostname) == site(u.hostname)


def cmd_page(a):
    cfg = Config(ROOT); c = cfg.data
    if not a.page:
        print(f"Citations send users to: {c.get('page') or 'the source document of each fact'}")
        arts = json.loads((ROOT / "articles.json").read_text(encoding="utf-8"))
        for k, v in arts.items():
            if v.get("page"): print(f"  {k} ({v.get('title', k)}): {v['page']}")
        return
    page = "" if a.page == "none" else a.page
    home = c.get("url") or c.get("site")
    if page and not home:
        from urllib.parse import urlparse
        home = f"https://{urlparse(page).hostname}"; cfg.save(site=home)
        print(f"Your website is now {home}: citations may only send users there. Run akp register again to tell the network.")
    if page and not same_site(page, home):
        sys.exit(f"The page must be https and on your own domain ({home}): the engine refuses any other.")
    if a.topic:
        path = ROOT / "articles.json"; arts = json.loads(path.read_text(encoding="utf-8"))
        if a.topic not in arts: sys.exit(f"No topic {a.topic} in articles.json.")
        if page: arts[a.topic]["page"] = page
        else: arts[a.topic].pop("page", None)
        path.write_text(json.dumps(arts, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"Citations of {a.topic} now send users to {page or 'the default'}.")
    else:
        cfg.save(page=page)
        print(f"Citations now send users to {page or 'the source document of each fact'}.")
    print("Restart akp serve to apply it.")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="akp", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"akp {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init", help="set up this folder as a provider")
    p.add_argument("--name"); p.add_argument("--owner"); p.add_argument("--contact"); p.add_argument("--url")
    p.add_argument("--domain", action="append", help="e.g. medicine (repeat for more)"); p.add_argument("--engine")
    p.add_argument("--model", help="the AI model that writes your facts, e.g. claude-opus-5-5")
    p.add_argument("--port", type=int, default=8400); p.add_argument("--force", action="store_true")
    p.set_defaults(f=cmd_init)
    p = sub.add_parser("pick", help="let the network choose the articles you serve, see the token cost, and fetch them")
    p.add_argument("n", type=int, help="how many articles to serve"); p.add_argument("--yes", action="store_true", help="don't ask")
    p.set_defaults(f=cmd_pick)
    p = sub.add_parser("add", help="fetch Wikipedia articles to turn into facts"); p.add_argument("titles", nargs="+"); p.set_defaults(f=cmd_add)
    p = sub.add_parser("check", help="check every facts file"); p.set_defaults(f=cmd_check)
    p = sub.add_parser("import-openaristotle", help="start from OpenAristotle's facts")
    p.add_argument("--topic", action="append"); p.add_argument("--all", action="store_true"); p.set_defaults(f=cmd_import)
    p = sub.add_parser("serve", help="serve your facts"); p.add_argument("--host", default="0.0.0.0"); p.add_argument("--port", type=int); p.set_defaults(f=cmd_serve)
    p = sub.add_parser("register", help="join the network"); p.add_argument("--url"); p.add_argument("--engine"); p.set_defaults(f=cmd_register)
    p = sub.add_parser("page", help="the page on your site that citations send users to")
    p.add_argument("page", nargs="?", help="an https page on your own domain, or none"); p.add_argument("--topic", help="only for this topic, e.g. w1525")
    p.set_defaults(f=cmd_page)
    p = sub.add_parser("status", help="how your provider is doing"); p.set_defaults(f=cmd_status)
    p = sub.add_parser("dashboard", help="your private dashboard, on this machine only")
    p.add_argument("--port", type=int, default=8410); p.add_argument("--no-browser", action="store_true"); p.set_defaults(f=cmd_dashboard)
    a = ap.parse_args(argv)
    a.f(a)


if __name__ == "__main__":
    main()
