"""Facts on disk -> an in-memory store that answers AKP fact patterns.

Facts are Prolog lines, the OpenAristotle way (https://open-aristotle.com):

    stmt(w1525_s3, aspirin, treats, pain).
    meta(w1525_s3, population, adults).

Files are facts/<article>_<n>.pl, e.g. facts/w1525_1.pl; the article is described in articles.json:
    {"w1525": {"title": "Aspirin", "url": "https://en.wikipedia.org/w/index.php?curid=1525&oldid=..."}}
"""
import collections, hashlib, json, re
from pathlib import Path

A = r"[a-z][a-z0-9_]*"
S = r'"(?:[^"\\]|\\.)*"'
V = rf"(?:{A}|-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?|{S})"
STMT = re.compile(rf"stmt\(({A}), ({A}), ({A}), ({V})\)\.$")
META = re.compile(rf"meta\(({A}), ({A}), ({V})\)\.$")
ATOM = re.compile(rf"{A}$")
NUM = re.compile(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?$")


def value(text):
    """Prolog value text -> (kind, value): concept atom, text string or number"""
    if text.startswith('"'):
        return "text", json.loads(text) if "\\" in text else text[1:-1]
    if NUM.match(text):
        n = float(text)
        return "number", int(n) if n.is_integer() and "." not in text and "e" not in text.lower() else n
    return "concept", text


def prolog(kind, v):
    """(kind, value) -> Prolog value text"""
    if kind == "text": return json.dumps(v, ensure_ascii=False)
    if kind == "number": return repr(v)
    return v


def files_of(folder):
    """facts/*.pl in a stable order: by article, then part number"""
    def key(p):
        m = re.match(r"(.*)_(\d+)\.pl$", p.name)
        return (m[1], int(m[2])) if m else (p.stem, 0)
    return sorted(Path(folder).glob("*.pl"), key=key)


def check(folder):
    """Validate every facts file -> (facts, details, errors). Each error names the file and line."""
    errs, stmts, metas, seen = [], 0, 0, set()
    for f in files_of(folder):
        art = re.match(r"(.*)_\d+\.pl$", f.name)
        if not art:
            errs.append(f"{f.name}: name must be <article>_<n>.pl, e.g. w1525_1.pl"); continue
        art = art[1]
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            line = line.strip()
            if not line or line.startswith("%"): continue
            if m := STMT.match(line):
                if not re.match(rf"{re.escape(art)}_s\d+$", m[1]): errs.append(f"{f.name}:{n} id must be {art}_s<n>: {m[1]}")
                if m[1] in seen: errs.append(f"{f.name}:{n} duplicate id {m[1]}")
                seen.add(m[1]); stmts += 1
            elif m := META.match(line):
                if m[1] not in seen: errs.append(f"{f.name}:{n} detail for unknown id {m[1]}")
                metas += 1
            else:
                errs.append(f"{f.name}:{n} not a stmt/4 or meta/3 fact: {line[:120]}")
    return stmts, metas, errs


class Store:
    """All facts, indexed by subject, relation and object, so a pattern is answered without a scan."""

    def __init__(self, root):
        self.root = Path(root)
        self.load()

    def load(self):
        folder = self.root / "facts"
        cfg = self.root / "akp.json"                # the page on your site citations send users to, if you chose one
        self.page = json.loads(cfg.read_text(encoding="utf-8")).get("page", "") if cfg.exists() else ""
        arts = self.root / "articles.json"
        self.articles = json.loads(arts.read_text(encoding="utf-8")) if arts.exists() else {}
        self.facts, self.by_id = [], {}
        self.by_s, self.by_r, self.by_o = (collections.defaultdict(list) for _ in range(3))
        self.names, self.wikidata = {}, {}
        files = files_of(folder) if folder.exists() else []
        h = hashlib.sha256()
        for f in files:
            st = f.stat(); h.update(f"{f.name}:{st.st_size}:{st.st_mtime_ns}".encode())
            for line in f.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if m := STMT.match(line):
                    kind, o = value(m[4])
                    fact = {"id": m[1], "s": m[2], "r": m[3], "o": o, "type": kind, "details": []}
                    i = len(self.facts)
                    self.facts.append(fact); self.by_id[m[1]] = fact
                    self.by_s[m[2]].append(i); self.by_r[m[3]].append(i); self.by_o[(kind, o)].append(i)
                    if m[3] == "name" and kind == "text": self.names.setdefault(m[2], o)
                    if m[3] == "wikidata_id" and kind == "text": self.wikidata.setdefault(m[2], o)
                elif m := META.match(line):
                    if m[1] in self.by_id:
                        kind, v = value(m[3])
                        self.by_id[m[1]]["details"].append([m[2], kind, v])
        wd = self.root / "wikidata.json"           # optional: {"aspirin": "Q18216", ...}
        if wd.exists(): self.wikidata.update(json.loads(wd.read_text(encoding="utf-8")))
        h.update(str(arts.stat().st_mtime_ns if arts.exists() else 0).encode())
        self.version = h.hexdigest()[:16]

    def source(self, fact):
        art = fact["id"].rsplit("_s", 1)[0]
        a = self.articles.get(art)
        if not a: return None
        out = {"title": a["title"], "url": a.get("url", "")}
        page = a.get("page") or self.page
        if page: out["page"] = page
        return out

    def match(self, s=None, r=None, o=None, otype=None, limit=5000):
        """Facts matching a pattern; None means any. -> (facts, truncated)"""
        lists = []
        if s is not None: lists.append(self.by_s.get(s, []))
        if r is not None: lists.append(self.by_r.get(r, []))
        if o is not None:
            kinds = [otype] if otype else ["concept", "text", "number"]
            lists.append([i for k in kinds for i in self.by_o.get((k, o), [])])
        if not lists: raise ValueError("A pattern needs a subject, a relation or an object.")
        lists.sort(key=len)
        out, first = [], lists[0]
        for i in first:
            f = self.facts[i]
            if (s is None or f["s"] == s) and (r is None or f["r"] == r) and (o is None or (f["o"] == o and (not otype or f["type"] == otype))):
                out.append(f)
                if len(out) > limit: return out[:limit], True
        return out, False

    def coverage(self, domains=()):
        """What this provider can answer, without any fact: domains, topics, relations, concepts."""
        rel = collections.Counter(f["r"] for f in self.facts)
        con = collections.Counter()
        for f in self.facts:
            con[f["s"]] += 1
            if f["type"] == "concept": con[f["o"]] += 1
        per_art = collections.Counter(f["id"].rsplit("_s", 1)[0] for f in self.facts)
        # a fingerprint of each topic's facts: the engine re-checks a topic whose content changed, even if its count did not
        digs = collections.defaultdict(hashlib.sha256)
        for f in self.facts: digs[f["id"].rsplit("_s", 1)[0]].update(f'{f["id"]}|{f["s"]}|{f["r"]}|{f["o"]}\n'.encode())
        topics = [{"id": a, "title": self.articles.get(a, {}).get("title", a), "url": self.articles.get(a, {}).get("url", ""), "facts": n,
                   "digest": digs[a].hexdigest()[:16]} for a, n in per_art.most_common()]
        return {"version": self.version, "facts": len(self.facts), "domains": list(domains), "topics": topics,
                "relations": dict(rel), "concepts": {c: [n, self.names.get(c, "")] for c, n in con.items()},
                "wikidata": self.wikidata}
