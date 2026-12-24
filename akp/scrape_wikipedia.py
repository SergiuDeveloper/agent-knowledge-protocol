"""Build a medical text corpus from English Wikipedia.

    python scrape_wikipedia.py fetch [--limit N]   download wikitext (resumable)
    python scrape_wikipedia.py clean               wikitext -> plain text corpus

Which articles: those tagged by WikiProjects Medicine, Pharmacology or Anatomy.

Outputs in data/:
    wikipedia_raw.sqlite          page list + original wikitext
    medicine_wikipedia.txt        the corpus; articles start with `## [w<pageid>] Title`
    medicine_wikipedia.jsonl      the same text plus url, revision, quality, projects

Wikipedia text is CC BY-SA 4.0: redistribution needs attribution (url + revid are kept).
Needs: pip install mwparserfromhell
"""
import argparse, collections, html, json, multiprocessing, re, sqlite3, sys, time
import urllib.error, urllib.parse, urllib.request, gzip
from pathlib import Path

API = "https://en.wikipedia.org/w/api.php"
UA = "AKPProvider/0.1 (https://github.com/SergiuDeveloper/agent-knowledge-protocol)"
PROJECTS = ["Medicine", "Pharmacology", "Anatomy"]
SKIP_CLASSES = {"Redirect", "Disambig", "SIA", "Category", "Template", "File", "Portal",
                "Project", "Draft", "Book"}
DATA = Path(__file__).parent / "data"
RAW = DATA / "wikipedia_raw.sqlite"


# ---------------------------------------------------------------- fetch

PACE = 6.5          # seconds between requests; Wikipedia limits anonymous clients per minute
last_request = 0.0
ok_since_limit = 0


def api(**params):
    global last_request, ok_since_limit, PACE
    params |= {"action": "query", "format": "json", "formatversion": 2, "maxlag": 5}
    body = urllib.parse.urlencode(params)
    for attempt in range(10):
        wait = min(5 * 2 ** attempt, 120)
        time.sleep(max(0, last_request + PACE - time.time()))
        last_request = time.time()
        try:
            req = urllib.request.Request(f"{API}?{body}", headers={"User-Agent": UA, "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(req, timeout=120) as r:
                raw = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
            out = json.loads(raw)
            if "error" not in out:
                ok_since_limit += 1
                return out
            if out["error"]["code"] not in ("maxlag", "ratelimited", "readonly") and \
                    not out["error"]["code"].startswith("internal_api_error"):
                sys.exit(f"API error: {out['error']}")
            why = out["error"]["code"]
        except urllib.error.HTTPError as e:
            if e.code != 429 and e.code < 500:
                raise
            why = f"HTTP {e.code} after {ok_since_limit} requests"
            if e.code == 429:
                ok_since_limit = 0
                PACE = min(PACE * 1.25, 15)
            retry = e.headers.get("Retry-After", "")
            wait = max(wait, int(retry)) if retry.isdigit() else wait
        except (OSError, EOFError, ValueError) as e:   # network drop, truncated reply
            why = repr(e)
        print(f"  {why}; retrying in {wait}s", flush=True)
        time.sleep(wait)
    sys.exit("giving up after 10 attempts; rerun to resume")


def query_all(**params):
    """Yield each reply of a continued query."""
    cont = {}
    while True:
        out = api(**params, **cont)
        yield out
        if "continue" not in out:
            return
        cont = out["continue"]


def open_db():
    DATA.mkdir(exist_ok=True)
    db = sqlite3.connect(RAW)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS wanted(pageid, project, title, class, importance,
                                          PRIMARY KEY(pageid, project));
        CREATE TABLE IF NOT EXISTS listed(project PRIMARY KEY, cont);
        CREATE TABLE IF NOT EXISTS page(pageid INTEGER PRIMARY KEY, title, revid, timestamp, wikitext);
    """)
    return db


def fetch(limit):
    db = open_db()
    for project in PROJECTS:
        saved = db.execute("SELECT cont FROM listed WHERE project=?", (project,)).fetchone()
        if saved and saved[0] is None:              # list already complete
            continue
        cont = json.loads(saved[0]) if saved else {}
        while cont is not None:
            out = api(list="projectpages", wppprojects=project, wpplimit="max",
                      wppassessments=1, **cont)
            rows = {}
            for p in out["query"]["projects"].get(project, []):
                a = p.get("assessment", {})
                if p["ns"] == 0 and a.get("class") not in SKIP_CLASSES:
                    rows[p["pageid"]] = (p["pageid"], project, p["title"],
                                         a.get("class"), a.get("importance"))
            cont = out.get("continue")
            with db:
                db.executemany("INSERT OR REPLACE INTO wanted VALUES(?,?,?,?,?)", rows.values())
                db.execute("INSERT OR REPLACE INTO listed VALUES(?,?)",
                           (project, json.dumps(cont) if cont else None))
        n = db.execute("SELECT count(*) FROM wanted WHERE project=?", (project,)).fetchone()[0]
        if not n:
            sys.exit(f"WikiProject {project} returned no articles")
        print(f"{project}: {n} articles", flush=True)

    todo = [r[0] for r in db.execute(
        "SELECT DISTINCT pageid FROM wanted WHERE pageid NOT IN (SELECT pageid FROM page) "
        "ORDER BY pageid")][:limit]
    print(f"to download: {len(todo)}", flush=True)
    start = time.time()
    for i in range(0, len(todo), 50):
        batch = todo[i:i + 50]
        got = {}
        for out in query_all(prop="revisions", rvprop="content|ids|timestamp", rvslots="main",
                             pageids="|".join(map(str, batch))):
            for p in out["query"]["pages"]:
                if p.get("revisions"):
                    rev = p["revisions"][0]
                    got[p["pageid"]] = (p["pageid"], p["title"], rev["revid"], rev["timestamp"],
                                        rev["slots"]["main"].get("content", ""))
        with db:
            db.executemany("INSERT OR REPLACE INTO page VALUES(?,?,?,?,?)", got.values())
        done = i + len(batch)
        if done % 1000 == 0 or done == len(todo):
            eta = (time.time() - start) / done * (len(todo) - done) / 60
            print(f"{done}/{len(todo)}  ~{eta:.0f} min left", flush=True)


# ---------------------------------------------------------------- clean

DROP_SECTIONS = {"references", "external links", "further reading", "see also", "notes",
                 "bibliography", "sources", "footnotes", "citations", "notes and references",
                 "references and notes", "gallery", "works cited", "explanatory notes"}
FIRST_ARG = {"nowrap", "nobr", "abbrlink", "block indent", "nbs", "trim", "small", "smaller", "big", "larger", "em", "strong", "abbr", "tooltip",
             "visible anchor", "vanchor", "ill", "interlanguage link", "math", "mvar", "mono",
             "chem name", "not a typo", "as written", "plainlist", "plain list", "flatlist",
             "quote", "blockquote", "cquote", "text", "nobold", "no bold", "nowraplinks", "underline",
             "sic", "dfn", "keypress", "center", "proper name", "linktext", "lang-la", "lang-grc",
             "lang-el", "lang-fr", "lang-de", "noitalic", "gene", "sclass", "allow wrap", "nbsp",
             "age", "bold", "strikethrough", "var", "code", "section link", "quotation", "vs",
             "gli", "defn", "ghat", "term", "circa", "c.", "ca.", "tmath", "okina", "start date",
             "shy", "longitem", "normal", "unicode", "script", "serif", "poem quote", "color"}
JOIN_ARGS = {"ubl": "; ", "unbulleted list": "; ", "ublist": "; ", "hlist": "; ", "bulleted list": "; ",
             "blist": "; ", "collapsible list": "; ", "enum": ", ", "chem": "", "chem2": "", "gaps": "",
             "ordered list": "; ", "tree list": "; ", "flat list": "; ", "su": " ", "csv": ", ",
             "flowlist": "; ", "bulletlist": "; ", "gloss": "", "hydrogen ion": ""}
LITERAL = {"ndash": "–", "en dash": "–", "spaced ndash": " – ", "snd": " – ", "mdash": "—",
           "emdash": "—", "spaces": " ", "nbsp": " ", "nbs": " ", "tsp": " ", "thinsp": " ", "hairsp": " ", "pipe": "|", "!": "|", "=": "=", "'": "'",
           "'s": "'s", "dot": "·", "middot": "·", "bullet": "•", "·": " · ", "•": " • ", "\\": " / ",
           "approx": "≈", "±": "±", "pm": "±", "times": "×", "e": "×10^", "yes": "Yes", "ya": "Yes",
           "no": "No", "na": "No", "n/a": "N/A", "dunno": "?", "maybe": "Maybe", "partial": "Partial",
           "tick": "Yes", "cross": "No", "aye": "Yes", "nay": "No", "alpha": "α", "beta": "β",
           "gamma": "γ", "increase": "increase", "decrease": "decrease", "up": "up", "down": "down",
           "male": "male", "female": "female", "check mark": "Yes", "x mark": "No", "cross mark": "No",
           "clear": "", "-": "", "okay": "Yes"}
BOX_SKIP = re.compile(r"image|caption|width|^alt|alt$|_alt$|imgsize|logo|colou?r|style$|signature|audio|video|^map|"
                      r"smiles|inchi|jmol|_ref|verified|watched|module|embed|website|chemspider|"
                      r"pubchem|unii|kegg|chebi|chembl|drugbank|iuphar|cas_|^cas|niaid|pdb|comptox|"
                      r"meshid|^ta98|^ta2|^th$|^fma|dorlands|graysubject|graypage|pronounce|"
                      r"position|^state$|^name_?list|melting.*notes|index\d*_label", re.I)
RANGE = {"-", "–", "to", "and", "or", "by", "x", "×", "to(-)", "and(-)", "+/-", "±", "xx", "/", "&ndash;"}

mw = None
dropped = collections.Counter()


def tname(t):
    return re.sub(r"[\s_]+", " ", str(t.name)).strip().lower()


def args_of(t):
    """Positional arguments, rendered."""
    return [render(p.value).strip() for p in t.params
            if not p.showkey and not re.match(r"\s*$", str(p.value))]


def named(t, *keys):
    for k in keys:
        if t.has(k):
            return render(t.get(k).value).strip()
    return ""


def infobox(t):
    lines = []
    for p in t.params:
        key = str(p.name).strip()
        if not p.showkey:
            lines.append(render(p.value).strip())
        elif not BOX_SKIP.search(key):
            val = re.sub(r"\s*\n\s*(- )?", "; ", render(p.value).strip()).strip("; ")
            if val:
                lines.append(f"- {key.replace('_', ' ')}: {val}")
    return "\n" + "\n".join(x for x in lines if x) + "\n"


def convert(t):
    a = args_of(t)
    out, i = [], 0
    while i < len(a):
        out.append(a[i])
        if i + 1 < len(a) and a[i + 1] in RANGE:
            out.append(a[i + 1].replace("(-)", ""))
            i += 2
        else:
            break
    if i + 1 < len(a):
        out.append(a[i + 1])
    return " ".join(out)


def template(t):
    n = tname(t)
    if n.startswith(("infobox", "chembox", "drugbox", "medical resources sub")) or n.endswith(" infobox"):
        return infobox(t) if "mapframe" not in n else ""
    if n in ("as of", "asof"):
        y = args_of(t)
        months = ["", "January", "February", "March", "April", "May", "June", "July", "August",
                  "September", "October", "November", "December"]
        if len(y) > 1 and y[1].isdigit() and 1 <= int(y[1]) <= 12:
            y[1] = months[int(y[1])]
        return named(t, "alt") or ("as of " if named(t, "lc") else "As of ") + " ".join(reversed(y[:3]))
    if n in ("atc", "atcvet"):
        return " ".join(args_of(t))
    if n in ("convert", "cvt"):
        return convert(t)
    if n in LITERAL and not t.params:
        return LITERAL[n]
    a = args_of(t)
    if n in JOIN_ARGS:
        return JOIN_ARGS[n].join(a)
    if n in ("val",):
        s = a[0] if a else ""
        if len(a) > 1:
            s += f" ± {a[1]}"
        if e := named(t, "e"):
            s += f"×10^{e}"
        u = named(t, "u", "ul")
        return s + (f" {u}" if u else "")
    if n in ("frac", "fraction", "sfrac"):
        return {0: "1/2", 1: f"1/{a[0]}" if a else "", 2: "/".join(a)}.get(len(a), " ".join(a[:1]) + " " + "/".join(a[1:]))
    if n in ("sub",):
        return "".join(a)
    if n in ("sup",):
        return "^" + "".join(a)
    if n in ("e", "10^"):
        return "×10^" + (a[0] if a else "")
    if n in ("lang", "transl", "transliteration", "langx", "wt", "wikt-lang"):
        return a[-1] if n.startswith("trans") and a else a[1] if len(a) > 1 else ""
    if n in ("circa", "c.", "ca."):
        return "c. " + (a[0] if a else "")
    if n in ("birth date", "birth date and age", "death date", "death date and age", "start date",
             "end date", "start date and age"):
        return "-".join(a[:3])
    if n in ("us$", "usd"):
        return "US$" + (a[0] if a else "")
    if n in ("inr", "indian rupee"):
        return "₹" + (a[0] if a else "")
    if n in ("gbp", "£"):
        return "£" + (a[0] if a else "")
    if n in FIRST_ARG:
        return a[0] if a else named(t, "1", "text", "quote", "content")
    if n in LITERAL:
        return LITERAL[n]
    if n in ("div col", "col div", "columns-list", "colbegin"):
        return a[0] if a else named(t, "1")
    if n in ("formatnum", "nts", "number table sorting", "sort", "hs", "sortname", "dts", "ntsh"):
        return " ".join(a[:2]) if n == "sortname" else a[-1] if a else ""
    dropped[n] += 1
    return ""


def table(tag):
    rows, row = [], []
    caption = ""

    def cell(node):
        return re.sub(r"\s*\n\s*(- )?", "; ", render(node.contents).strip()).strip("; ")

    def walk(code):
        nonlocal row, caption
        for node in code.nodes:
            if not isinstance(node, mw.nodes.Tag):
                continue
            k = str(node.tag).strip().lower()
            if k == "tr":
                rows.append(row)
                row = []
                walk(node.contents)
            elif k in ("td", "th"):
                row.append(cell(node))
            elif k in ("tbody", "thead", "tfoot"):
                walk(node.contents)
            elif k == "caption":
                caption = cell(node)
    walk(tag.contents)
    rows.append(row)
    lines = [" | ".join(r) for r in rows if any(r)]
    return "\n" + "\n".join(([f"Table: {caption}"] if caption else []) + lines) + "\n" if lines else ""


def render(code):
    N = mw.nodes
    out = []
    for node in code.nodes:
        if isinstance(node, N.Text):
            out.append(str(node.value))
        elif isinstance(node, N.Wikilink):
            title = str(node.title).strip()
            if re.match(r"(file|image|category)\s*:", title, re.I):
                continue
            out.append(render(node.text) if node.text is not None else title.lstrip(":"))
        elif isinstance(node, N.ExternalLink):
            out.append(render(node.title) if node.title is not None else "")
        elif isinstance(node, N.HTMLEntity):
            out.append(html.unescape(str(node)))
        elif isinstance(node, N.Heading):
            out.append(f"\n{'#' * (node.level + 1)} {render(node.title).strip()}\n")
        elif isinstance(node, N.Template):
            out.append(template(node))
        elif isinstance(node, N.Tag):
            k = str(node.tag).strip().lower()
            if k in ("ref", "references", "gallery", "timeline", "imagemap", "style", "score",
                     "mapframe", "templatestyles", "graph"):
                continue
            if k == "table":
                out.append(table(node))
            elif k == "br":
                out.append("\n")
            elif k == "li" and node.wiki_markup:
                out.append("- ")
            elif k in ("dd", "dt", "hr") and node.wiki_markup:
                continue
            elif k == "sup":
                inner = render(node.contents) if node.contents else ""
                out.append(("^" if re.match(r"[\d−+–-]+$", inner) else "") + inner)
            elif k in ("math", "chem", "nowiki", "ce"):
                out.append(str(node.contents))
            elif node.contents is not None:
                out.append(render(node.contents))
    return "".join(out)


def tidy(text):
    text = re.sub(r"__[A-Z]+__", "", text).replace("\xa0", " ").replace("​", "")
    text = re.sub(r"\(\s*[,;:]\s*", "(", text)
    text = re.sub(r"\s*\(\s*[,;]?\s*\)", "", text)
    text = re.sub(r"(- )+(?=- )", "", text)
    lines, skip = [], 0
    for line in text.split("\n"):
        line = re.sub(r"[ \t]+", " ", line).strip()
        if m := re.match(r"(#{2,7}) (.*)", line):
            level = len(m[1])
            if skip and level <= skip:
                skip = 0
            if not skip and m[2].strip().lower() in DROP_SECTIONS:
                skip = level
            if not skip:                            # drop headings whose section is empty
                while lines and (p := re.match(r"(#{2,7}) ", lines[-1])) and len(p[1]) >= level:
                    lines.pop()
        if skip or not line or line in ("-", "|", ";"):
            continue
        lines.append(line)
    while lines and re.match(r"#{2,7} ", lines[-1]):
        lines.pop()
    return "\n".join(lines)


def init_worker():
    global mw
    import mwparserfromhell
    mw = mwparserfromhell
    sys.setrecursionlimit(10000)


def clean_one(row):
    pageid, title, revid, ts, wikitext = row
    dropped.clear()
    if re.match(r"\s*#redirect", wikitext, re.I):
        return row[:4], "", {}, "redirect"
    if re.search(r"\{\{\s*(disambiguation|disambig|hndis|set index article|SIA)\b", wikitext, re.I):
        return row[:4], "", {}, "disambiguation"
    try:
        text = tidy(render(mw.parse(wikitext)))
    except Exception as e:
        return row[:4], "", {}, f"failed: {e!r}"
    return row[:4], text, dict(dropped), "ok" if len(text) >= 100 else "too short"


def clean():
    db = open_db()
    meta = collections.defaultdict(dict)
    for pid, project, cls, imp in db.execute("SELECT pageid, project, class, importance FROM wanted"):
        meta[pid][project] = {"class": cls, "importance": imp}
    status, tmpl = collections.Counter(), collections.Counter()
    words = 0
    rows = db.execute("SELECT pageid, title, revid, timestamp, wikitext FROM page ORDER BY pageid")
    with multiprocessing.Pool(initializer=init_worker) as pool, \
            open(DATA / "medicine_wikipedia.txt", "w", encoding="utf-8", newline="\n") as txt, \
            open(DATA / "medicine_wikipedia.jsonl", "w", encoding="utf-8", newline="\n") as jl:
        for (pid, title, revid, ts), text, drops, st in (
                r for batch in iter(lambda: rows.fetchmany(2000), [])
                for r in pool.map(clean_one, batch, chunksize=20)):
            status[st] += 1
            tmpl.update(drops)
            if st.startswith("failed"):
                print(f"{title}: {st}")
            if st != "ok":
                continue
            words += len(text.split())
            txt.write(f"## [w{pid}] {title}\n{text}\n\n")
            jl.write(json.dumps({
                "id": f"w{pid}", "title": title,
                "url": f"https://en.wikipedia.org/w/index.php?curid={pid}&oldid={revid}",
                "revid": revid, "timestamp": ts, "projects": meta[pid], "text": text},
                ensure_ascii=False) + "\n")
    (DATA / "dropped_templates.txt").write_text(
        "\n".join(f"{c}\t{n}" for n, c in tmpl.most_common()), encoding="utf-8")
    print(dict(status), f"{words:,} words")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["fetch", "clean"])
    ap.add_argument("--limit", type=int, help="download at most N more articles")
    a = ap.parse_args()
    fetch(a.limit) if a.step == "fetch" else clean()
