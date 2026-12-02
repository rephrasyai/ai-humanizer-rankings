"""Render the static site from data/ into site/.

    python -m pipeline.build_site

Reads only frozen files (results.json, source.json, judgments.jsonl, the upstream texts) and never calls an API, so
the site can be rebuilt by anyone from a clone. Pages:

    /                                        rankings of the latest cycle of each benchmark, key findings, FAQ
    /humanizers/<tool>/                      one page per product across both benchmarks, updated every cycle
    /compare/<a>-vs-<b>/                     two products side by side, with the same texts rewritten by both
    /benchmarks/<source>/<cycle>/            one cycle: ranking, chart, every text with filters
    /benchmarks/<source>/<cycle>/<tool>/     one product in one cycle: every text, original and rewrite
    /methodology/ /proofs/ /about/           plus sitemap.xml, robots.txt, 404.html and the raw data under /data/
"""
import datetime
import hashlib
import itertools
import json
import re
import shutil
import statistics as st

import markdown
from jinja2 import Environment, FileSystemLoader, select_autoescape

from . import charts
from . import evidence as ev
from . import og as ogimg
from . import views
from .common import DATA, METHOD, ROOT, SITE, read_json
from .sources import SOURCES, normalise

DOMAIN = "www.aihumanizerrankings.com"   # Vercel serves www; the bare domain redirects there
BASE_URL = f"https://{DOMAIN}/"
SITE_NAME = "AI Humanizer Rankings"
REPO_URL = "https://github.com/rephrasyai/ai-humanizer-rankings"
SOURCE_SLUG = {"aihumanizerbenchmark": "ai-humanizer-benchmark", "humanizerbench": "humanizerbench"}
# One id per product across both benchmarks. The benchmarks spell three of them differently; each pair links to the
# same website on the benchmarks' own pages (checked 2026-12-02).
TOOL_ID = {"cleverhumanizer": "clever-ai-humanizer", "super-humanizer": "superhumanizer", "undetectable": "undetectable-ai"}
TOOLS = {  # id: (display name, website)
    "rephrasy": ("Rephrasy", "https://rephrasy.ai"), "undetectedgpt": ("UndetectedGPT", "https://undetectedgpt.ai"),
    "clever-ai-humanizer": ("Clever AI Humanizer", "https://cleverhumanizer.ai"), "stealthgpt": ("StealthGPT", "https://stealthgpt.ai"),
    "smarthumanizer": ("SmartHumanizer", "https://smarthumanizer.ai"), "superhumanizer": ("SuperHumanizer", "https://superhumanizer.ai"),
    "gptinf": ("GPTinf", "https://gptinf.com"), "hix-bypass": ("HIX Bypass", "https://bypass.hix.ai"),
    "rehumanize": ("Rehumanize", "https://rehumanize.io"), "undetectable-ai": ("Undetectable AI", "https://undetectable.ai"),
    "phrasly": ("Phrasly", "https://phrasly.ai"), "ryne": ("Ryne", "https://ryne.ai"), "supwriter": ("SupWriter", "https://supwriter.com"),
    "writehuman": ("WriteHuman", "https://writehuman.ai"), "humanize-ai-pro": ("Humanize AI Pro", "https://www.humanizeai.pro"),
    "unaimytext": ("UnAIMyText", "https://unaimytext.com"), "grammarly": ("Grammarly", "https://www.grammarly.com"),
    "stealth-writer": ("StealthWriter", "https://stealthwriter.ai"), "humbot": ("Humbot", "https://humbot.ai"),
    "ai-humanize-io": ("AIHumanize.io", "https://aihumanize.io"), "walter-writes": ("Walter Writes", "https://walterwrites.ai"),
}
COMPARE_TOP = 10      # comparison pages for every pair among the top 10 of a benchmark
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


def tool_id(slug):
    return TOOL_ID.get(slug, slug)


def name(i):
    return TOOLS.get(i, (i.replace("-", " ").title(), None))[0]


def label(cycle):
    y, m = cycle.split("-")
    return f"{MONTHS[int(m) - 1]} {y}"


def preregistered(prereg, src):
    """A cycle counts as pre-registered when the method was hashed before the source committed to the cycle."""
    committed = src["checks"].get("commit_reveal", {}).get("committed_at") or src["fetched_at"]
    return prereg["written"] < committed and prereg["version"] == METHOD["version"]


def enrich(x):
    """Per-text numbers the filters and sort keys use."""
    m = st.mean(x["meaning"].values())
    inv = st.mean(x["invented"].values())
    flags = []
    if x["their_similarity"] is not None and x["their_similarity"] < 0.85:
        flags.append("penalised")
    if inv >= 3:
        flags.append("invented")
    if max(x["meaning"].values()) - min(x["meaning"].values()) >= 2:
        flags.append("disagree")
    return {**x, "id": tool_id(x["tool"]), "m": m, "inv": inv, "lost": st.mean(len(v) for v in x["missing"].values()),
            "ratio": round(100 * x["words_out"] / x["words_in"]) if x["words_in"] else None,
            "bucket": "high" if m >= 4.5 else "low" if m <= 3 else "mid", "flags": " ".join(flags)}


def by_category(rows):
    out = []
    for k in sorted({x["category"] for x in rows}, key=lambda k: k or ""):
        r = [x for x in rows if x["category"] == k]
        sims = [x["their_similarity"] for x in r if x["their_similarity"] is not None]
        out.append({"category": k, "texts": len(r), "m": st.mean(x["m"] for x in r), "inv": st.mean(x["inv"] for x in r),
                    "lost": st.mean(x["lost"] for x in r), "sim": st.mean(sims) if sims else None})
    return out


def load_cycle(d, prereg):
    source, cycle = d.parent.name, d.name
    res, src = read_json(d / "results.json"), read_json(d / "source.json")
    tools = []
    for slug, t in res["tools"].items():
        if t.get("our_composite") is None:
            continue
        settings = t.get("settings")
        if isinstance(settings, dict):
            settings = ", ".join(f"{k}={v}" for k, v in settings.items())
        i = tool_id(slug)
        tools.append({**t, "settings": settings, "slug": slug, "id": i, "name": name(i), "delta": t["their_rank"] - t["our_rank"],
                      "hue": int(hashlib.sha256(i.encode()).hexdigest()[:4], 16) % 360})
    tools.sort(key=lambda t: t["our_rank"])
    judgments = (d / "judgments.jsonl").read_text().splitlines()
    models = sorted({json.loads(x)["model"] for x in judgments if json.loads(x).get("ratings")})
    raw = {p.name: p.read_bytes() for p in (d / "upstream").iterdir()}
    tests, _ = normalise(source, raw)
    c = {"source": source, "cycle": cycle, "slug": f"{source}-{cycle}", "dir": d,
         "path": f"benchmarks/{SOURCE_SLUG[source]}/{cycle}/", "data_path": f"data/{source}/{cycle}/",
         "source_name": SOURCES[source]["name"], "source_site": SOURCES[source]["site"], "operator": SOURCES[source]["operator"],
         "repo": src["repo"], "commit": src["commit"], "commit_url": src["commit_url"], "fetched_at": src["fetched_at"],
         "checks": src["checks"], "manifest_ok": all(src["checks"].get("upstream_manifest", {}).values()),
         "files": src["files"], "cycle_label": label(cycle), "stats": res["stats"], "tools": tools,
         "per_text": res["per_text"], "judgments": len(judgments), "judge_models": models,
         "preregistered": preregistered(prereg, src),
         "rows": [enrich(x) for x in res["per_text"]], "names": {t["id"]: t["name"] for t in tools},
         "categories": sorted({x["category"] for x in res["per_text"] if x["category"]}),
         "texts": {(tool_id(t["tool"]), t["sample_id"]): t for t in tests}}
    c["row_by"] = {(x["id"], x["sample_id"]): x for x in c["rows"]}
    c["evidence"] = {(tool_id(k[0]), k[1]): v for k, v in ev.load(source, cycle).items()}
    pk = ev.pick(res["per_text"])
    c["pick"] = {"tools": {tool_id(t): ids for t, ids in pk["tools"].items()},
                 "missed": [(tool_id(t), i) for t, i in pk["missed"]], "penalised": [(tool_id(t), i) for t, i in pk["penalised"]]}
    c["median"] = {k: st.median(t[k] for t in tools) for k in ("judged_meaning", "invented_per_text", "missing_per_text", "bypass")}
    c["by_id"] = {t["id"]: t for t in tools}
    return c


def movers(c, k=4):
    """The biggest rank changes in a cycle, each with a one-line reason a reader can follow."""
    med = c["median"]
    out = []
    for t in sorted(c["tools"], key=lambda t: (-abs(t["delta"]), t["our_rank"])):
        if abs(t["delta"]) < 2 or len(out) >= k:
            continue
        jm, their, inv = t["judged_meaning"] * 100, t["their_meaning"] * 100, t["invented_per_text"]
        mjm, minv = med["judged_meaning"] * 100, med["invented_per_text"]
        if t["delta"] > 0:
            why = f"the benchmark underrated its meaning ({their:.0f} there, {jm:.0f} with our judges)"
        elif inv >= 2 and inv >= 2 * minv:
            why = f"makes up {inv:.1f} details per text (typical: {minv:.1f})"
        elif jm < mjm:
            why = f"keeps less of the meaning than most ({jm:.0f}, typical {mjm:.0f})"
        else:
            why = f"the benchmark already rated its meaning well ({their:.0f}), so tools it underrated move past it"
        out.append({"id": t["id"], "name": t["name"], "delta": t["delta"], "why": why})
    return out


def findings(latest):
    """The headline numbers on the front page, all computed from the latest cycle of each source."""
    rows = [x for c in latest for x in c["rows"] if x["their_similarity"] is not None]
    pen = [x["m"] for x in rows if x["their_similarity"] < 0.85]
    ok = [x["m"] for x in rows if x["their_similarity"] >= 0.85]
    moves = [(t["delta"], t["name"], c["source_name"]) for c in latest for t in c["tools"]]
    return {"corr": [(c["source_name"], c["stats"]["similarity_vs_judged_meaning_corr"]) for c in latest],
            "penalised": round(st.mean(pen), 2) if pen else None, "not_penalised": round(st.mean(ok), 2) if ok else None,
            "penalised_n": len(pen), "texts": len(rows), "up": max(moves), "down": min(moves),
            "ratings": sum(c["judgments"] for c in latest)}


def excerpt(text, words=70):
    w = text.split()
    return " ".join(w[:words]) + (" …" if len(w) > words else "")


def annotate(c, i, sid):
    """One rewrite with its quoted evidence highlighted in both texts; None if it was not annotated."""
    if (i, sid) not in c["evidence"]:
        return None
    x, txt = c["row_by"][(i, sid)], c["texts"][(i, sid)]
    items = ev.validate(c["evidence"][(i, sid)], txt["input"], txt["output"])
    return {"x": x, "c": c, "id": i, "name": name(i), "problems": items, "kept": ev._kept(x),
            "input_html": ev.highlight(txt["input"], items, "o"), "output_html": ev.highlight(txt["output"], items, "r"),
            "counts": {k: sum(1 for it in items if it["kind"] == k) for k in ("invented", "changed", "dropped")}}


def their_check(rows):
    """How the benchmark's own meaning check treated these rewrites, against the judges."""
    kept = [x for x in rows if ev._kept(x)]
    pen = [x for x in rows if x["their_similarity"] is not None and not ev._kept(x)]
    return {"texts": len(rows), "kept": len(kept), "kept_invented": sum(1 for x in kept if x["inv"] >= 1),
            "kept_low": sum(1 for x in kept if x["m"] <= 3), "penalised": len(pen), "penalised_fine": sum(1 for x in pen if x["m"] >= 4.5)}


def profile(c, t):
    """What one product looks like in one cycle against the median of that cycle's field. A difference only counts as
    stronger or weaker when it is larger than two standard errors of the tool's own mean (about 30 texts per tool);
    smaller differences are reported as about typical."""
    med = c["median"]
    rows = [x for x in c["rows"] if x["id"] == t["id"]]
    bypass_texts = c.setdefault("_bypass_texts", {})
    if not bypass_texts:
        for r in views.per_text(c) or []:
            bypass_texts.setdefault(tool_id(r[0]), []).append(r[3])
    per_text = {"judged_meaning": [(x["m"] - 1) / 4 for x in rows], "invented_per_text": [x["inv"] for x in rows],
                "missing_per_text": [x["lost"] for x in rows], "bypass": bypass_texts.get(t["id"], [])}
    better, typical, worse = [], [], []
    checks = [("bypass", "Passes detectors", lambda v: f"{v * 100:.0f}%", True),
              ("judged_meaning", "Keeps meaning", lambda v: f"{v * 100:.0f}/100", True),
              ("invented_per_text", "Made-up details", lambda v: f"{v:.1f} per text", False),
              ("missing_per_text", "Left-out points", lambda v: f"{v:.1f} per text", False)]
    for k, what, fmt, high_good in checks:
        v, m, xs = t[k], med[k], per_text[k]
        se = st.stdev(xs) / len(xs) ** 0.5 if len(xs) > 2 else 0
        line = f"{what}: {fmt(v)} (typical: {fmt(m)})"
        if fmt(v) == fmt(m) or abs(v - m) <= 2 * se:
            typical.append(line)
        else:
            (better if (v > m) == high_good else worse).append(line)
    best, worst = max(rows, key=lambda x: (x["m"], -x["inv"])), min(rows, key=lambda x: (x["m"], -x["inv"]))

    def ex(x):
        txt = c["texts"][(x["id"], x["sample_id"])]
        return {**x, "input": excerpt(txt["input"]), "output": excerpt(txt["output"])}
    issues = [e for e in (annotate(c, t["id"], sid) for sid in c["pick"]["tools"].get(t["id"], [])) if e]
    return {"c": c, "t": t, "n": len(c["tools"]), "better": better, "typical": typical, "worse": worse, "best": ex(best), "worst": ex(worst),
            "issues": issues, "check": their_check(rows)}


def pair_examples(c, a, b, k=3):
    """The texts both products rewrote where the judges saw the biggest difference."""
    ra = {x["sample_id"]: x for x in c["rows"] if x["id"] == a}
    rb = {x["sample_id"]: x for x in c["rows"] if x["id"] == b}
    shared = sorted(set(ra) & set(rb), key=lambda s: (-abs(ra[s]["m"] - rb[s]["m"]), s))[:k]
    return [{"sample_id": s, "category": ra[s]["category"], "input": c["texts"][(a, s)]["input"],
             "a": ra[s], "b": rb[s], "a_text": c["texts"][(a, s)]["output"], "b_text": c["texts"][(b, s)]["output"]} for s in shared]


def verdict(an, bn, A, B):
    """Plain sentences for a comparison, straight from the numbers."""
    w, l, wn, ln = (A, B, an, bn) if A["our_rank"] < B["our_rank"] else (B, A, bn, an)
    out = [f"{wn} ranks higher overall: #{w['our_rank']} against #{l['our_rank']} (score {w['our_composite']:.1f} vs {l['our_composite']:.1f})."]

    def say(key, fmt, high_good, better, same, eps):
        a, b = A[key], B[key]
        if abs(a - b) < eps:
            return same.format(v=fmt(a))
        x, xv, yv = (an, a, b) if (a > b) == high_good else (bn, b, a)
        return better.format(x=x, a=fmt(xv), b=fmt(yv))
    out.append(say("judged_meaning", lambda v: f"{v * 100:.0f}/100", True, "{x} keeps meaning better: {a} against {b}.",
                   "Both keep meaning about equally well ({v}).", 0.005))
    out.append(say("invented_per_text", lambda v: f"{v:.1f}", False, "{x} makes up fewer details: {a} per text against {b}.",
                   "Both make up about as many details ({v} per text).", 0.05))
    out.append(say("bypass", lambda v: f"{v * 100:.0f}%", True, "{x} gets past AI detectors more often: {a} against {b}.",
                   "Both get past AI detectors about as often ({v}).", 0.005))
    return out


def jsonld_dump(objs):
    return json.dumps(objs if len(objs) > 1 else objs[0], ensure_ascii=False).replace("</", "<\\/") if objs else None


def build():
    env = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=select_autoescape(["html"]))
    env.filters["cat"] = lambda k: (k or "other").replace("_", " ").capitalize()
    prereg = read_json(ROOT / "method/prereg.json")
    now = datetime.datetime.now(datetime.timezone.utc)
    cycles = [load_cycle(d, prereg) for d in DATA.glob("*/*") if (d / "results.json").exists()]
    order = list(SOURCES)
    cycles.sort(key=lambda c: (c["cycle"], -order.index(c["source"])), reverse=True)
    latest = {}
    for c in cycles:
        latest.setdefault(c["source"], c)
        c["slope_svg"] = charts.slope(c, None)
        c["movers"] = movers(c)
        c["scatter_svg"] = charts.scatter(c, c["names"])
        c["scatter_svg_index"] = charts.scatter(c, c["names"], c["path"])
        c["edge"] = charts.x_lo(c)
        c["below_edge"] = sum(1 for x in c["rows"] if x["their_similarity"] is not None and x["their_similarity"] < c["edge"])
    latest = list(latest.values())
    month = label(max(c["cycle"] for c in latest))
    logos = {p.stem for p in (ROOT / "static/logos").glob("*.png")}
    chk = their_check([x for c in latest for x in c["rows"]])
    base = {"announce": f'{chk["kept_invented"]} of {chk["kept"]} rewrites the benchmarks rated "meaning kept" contain made-up details',
            "logos": logos, "built": now.strftime("%Y-%m-%d %H:%M UTC"), "method_version": METHOD["version"], "site_name": SITE_NAME, "month": month, "report_key": max(c["cycle"] for c in latest), "repo_url": REPO_URL}

    if SITE.exists():
        shutil.rmtree(SITE)
    (SITE / "static").mkdir(parents=True)
    for f in ("style.css", "site.js"):
        shutil.copy(ROOT / "static" / f, SITE / "static" / f)
    shutil.copytree(ROOT / "static/logos", SITE / "static/logos")
    for d in ("favicon", "root"):                            # favicon, icons, manifest and the IndexNow key live at the site root
        for f in (ROOT / "static" / d).iterdir():
            shutil.copy(f, SITE / f.name)
    urls = []

    def page(path, template, title, description, crumbs=(), crumb=None, ld=(), og=None, **ctx):
        """path: '' for the home page, else a folder like 'about/'. crumbs: [(name, path)] between home and this page."""
        out = SITE / path / "index.html"
        out.parent.mkdir(parents=True, exist_ok=True)
        trail = [("Rankings", "")] + list(crumbs) + ([(crumb or title, path)] if path else [])
        objs = list(ld)
        if path:
            objs.append({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": i, "name": n, "item": BASE_URL + p} for i, (n, p) in enumerate(trail, 1)]})
        og = og or {"title": title.split(" (")[0], "subtitle": month}
        og_name = "og/" + ((path.strip("/").replace("/", "-")) or "home") + ".png"
        ogimg.render(SITE / og_name, og["title"], og.get("subtitle"), og.get("rows", ()), month, og.get("logo"))
        out.write_text(env.get_template(template).render(
            og_image=BASE_URL + og_name, root="../" * path.count("/"), canonical=BASE_URL + path, title=title, description=description,
            crumbs=trail[:-1] if path else [], here=trail[-1][0] if path else None, jsonld=jsonld_dump(objs), **base, **ctx))
        urls.append(BASE_URL + path)

    # products across benchmarks, and the pairs worth comparing
    products = {}
    for c in latest:
        for t in c["tools"]:
            products.setdefault(t["id"], []).append(profile(c, t))
    pairs = set()
    for c in latest:
        top = sorted(t["id"] for t in c["tools"] if t["our_rank"] <= COMPARE_TOP)
        pairs.update(itertools.combinations(top, 2))
    compare = {}
    for a, b in sorted(pairs):
        shared = [c for c in latest if a in c["by_id"] and b in c["by_id"]]
        compare[(a, b)] = [{"c": c, "a": c["by_id"][a], "b": c["by_id"][b], "examples": pair_examples(c, a, b),
                            "verdict": verdict(name(a), name(b), c["by_id"][a], c["by_id"][b])} for c in shared]
    compare_of = {i: sorted(((b if a == i else a), f"compare/{a}-vs-{b}/") for a, b in compare if i in (a, b)) for i in products}

    # home
    ld_home = [{"@context": "https://schema.org", "@type": "WebSite", "name": SITE_NAME, "url": BASE_URL}]
    for c in latest:
        ld_home.append({"@context": "https://schema.org", "@type": "ItemList", "name": f"{c['source_name']} {c['cycle_label']}, re-scored for meaning",
                        "itemListOrder": "https://schema.org/ItemListOrderAscending",
                        "itemListElement": [{"@type": "ListItem", "position": t["our_rank"], "name": t["name"],
                                             "url": f"{BASE_URL}humanizers/{t['id']}/"} for t in c["tools"]]})
    missed = [e for c in latest for e in (annotate(c, i, sid) for i, sid in c["pick"]["missed"]) if e]
    missed.sort(key=lambda e: (-e["counts"]["invented"], -e["x"]["inv"]))
    penalised = [e for c in latest for e in (annotate(c, i, sid) for i, sid in c["pick"]["penalised"]) if e]
    check = their_check([x for c in latest for x in c["rows"]])
    explainer = {}
    if missed:
        e = missed[0]
        ch = [it for it in e["problems"] if it["kind"] == "changed"] or [it for it in e["problems"] if it["kind"] == "invented"]
        it = max(ch, key=lambda it: len(it.get("rewrite_quote") or "") + len(it.get("original_quote") or "")) if ch else None
        if it:
            explainer["bad"] = {"e": e, "it": it}
    if penalised:
        e = penalised[0]
        txt = e["c"]["texts"][(e["id"], e["x"]["sample_id"])]
        plain = lambda t: re.sub(r"[#*_]+\s*", "", t)
        explainer["good"] = {"e": e, "orig": excerpt(plain(txt["input"]), 40), "rew": excerpt(plain(txt["output"]), 40)}
    page("evidence/", "evidence.html", "Where the Benchmarks' Meaning Score Gets It Wrong",
         f"Real examples from the public AI humanizer benchmarks: rewrites that invent facts yet pass their meaning check, and faithful rewrites "
         f"they penalise. Every quote highlighted in the text. {month}.",
         og={"title": "Similarity isn't meaning.", "subtitle": f'{check["kept_invented"]} of {check["kept"]} rewrites the benchmarks rated "meaning kept" contain made-up details.'},
         crumb="Evidence", missed=missed, penalised=penalised, check=check, cycles=latest)

    # one page per product
    for i, profs in products.items():
        p0 = profs[0]
        page(f"humanizers/{i}/", "humanizer.html", f"{name(i)} Review ({month}): Meaning, Bypass and Rank",
             f"{name(i)} re-scored on public benchmark data: #{p0['t']['our_rank']} of {p0['n']} on {p0['c']['source_name']}, judged meaning "
             f"{p0['t']['judged_meaning'] * 100:.0f}/100, {p0['t']['invented_per_text']:.1f} invented details per text. Updated {month}.",
             og={"title": f"{name(i)} review", "subtitle": f"Meaning, bypass and rank · {month}", "logo": i,
                 "rows": [(None, f'#{p["t"]["our_rank"]} of {p["n"]} on {p["c"]["source_name"]}',
                           f'{p["t"]["judged_meaning"] * 100:.0f}/100 meaning') for p in profs]},
             crumbs=[("Humanizers", "humanizers/")], crumb=name(i), tid=i, tname=name(i), website=TOOLS.get(i, (None, None))[1],
             profs=profs, compares=[(name(o), p) for o, p in compare_of.get(i, [])],
             history=[(c, c["by_id"][i]) for c in cycles if i in c["by_id"]])
    page("humanizers/", "humanizers.html", f"AI Humanizer Reviews: Every Tool Re-scored ({month})",
         "Every AI humanizer the public benchmarks test, with judged meaning, invented details and bypass rate per benchmark.",
         crumb="Humanizers", products=sorted(((i, name(i), profs) for i, profs in products.items()), key=lambda x: x[1].lower()), cycles=latest)

    # comparisons
    for (a, b), shared in compare.items():
        page(f"compare/{a}-vs-{b}/", "compare.html", f"{name(a)} vs {name(b)} ({month}): Which Humanizer Keeps Meaning Better?",
             f"{name(a)} vs {name(b)} on the same texts from the public benchmarks: rank, judged meaning, invented details and bypass, "
             f"side by side. {month}.",
             og={"title": f"{name(a)} vs {name(b)}", "subtitle": f"Which AI humanizer keeps the meaning better? · {shared[0]['c']['source_name']}",
                 "rows": [(x, name(x), f'#{shared[0][k]["our_rank"]} · {shared[0][k]["judged_meaning"] * 100:.0f}/100 meaning') for x, k in ((a, "a"), (b, "b"))]},
             crumbs=[("Compare", "compare/")], crumb=f"{name(a)} vs {name(b)}", a=a, b=b, an=name(a), bn=name(b), shared=shared)
    page("compare/", "compares.html", f"AI Humanizer Comparisons ({month})",
         "Head-to-head comparisons of AI humanizers on the same benchmark texts, with judged meaning, invented details and bypass.",
         crumb="Compare", groups=[(name(i), i, [(name(o), p) for o, p in compare_of[i]])
                                  for i in sorted(compare_of, key=lambda i: name(i).lower()) if compare_of[i]])

    # per detector, per text type and the monthly reports
    for c in cycles:
        c["det"] = views.detectors(c)
        c["tt"], c["views_check"] = views.text_types(c)
        c["tt"] = c["tt"] or {}

    def medals(rows):
        for key, high in (("score", True), ("bypass", True), ("meaning", True), ("invented", False), ("lost", False)):
            order = sorted(rows, key=lambda r: -r[key] if high else r[key])
            for n, r in enumerate(order[:3], 1):
                r.setdefault("medal", {})[key] = n
        return rows

    def domain(i):
        return (TOOLS.get(i, (None, ""))[1] or "").replace("https://", "").replace("www.", "")

    for c in cycles:
        c["board"] = {"all": medals([{"id": t["id"], "name": t["name"], "domain": domain(t["id"]), "rank": t["our_rank"],
                                      "delta": t["delta"], "their_rank": t["their_rank"], "score": t["our_composite"], "bypass": t["bypass"],
                                      "meaning": t["judged_meaning"], "invented": t["invented_per_text"], "lost": t["missing_per_text"]}
                                     for t in c["tools"]])}
        for k, rows in c["tt"].items():
            c["board"][k] = medals([{"id": x["t"]["id"], "name": x["t"]["name"], "domain": domain(x["t"]["id"]), "rank": x["rank"],
                                     "overall": x["t"]["our_rank"], "score": x["score"], "bypass": x["bypass"], "meaning": x["meaning"],
                                     "invented": x["invented"], "lost": x["lost"]} for x in rows])
        c["type_names"] = [(k, views.TYPES[k][1]) for k in views.TYPES if k in c["tt"]]
        c["detector_count"] = len(c["det"])
        c["texts_per_tool"] = round(c["stats"]["texts"] / len(c["tools"]))

    def keeps_meaning(c, t):
        """Not clearly below the field on meaning: same two-standard-error rule as the strengths and weaknesses."""
        xs = [(x["m"] - 1) / 4 for x in c["rows"] if x["id"] == t["id"]]
        se = st.stdev(xs) / len(xs) ** 0.5 if len(xs) > 2 else 0
        return t["judged_meaning"] >= c["median"]["judged_meaning"] - 2 * se

    def balance(c, rows):
        """Most often rated human among tools that do not keep clearly less meaning than the field; None when even that
        tool is rated human less than 20% of the time, since nobody really gets past the detector then."""
        x = next((x for x in rows if keeps_meaning(c, x["t"])), None)
        return x if x and x["pass"] >= 0.2 else None

    det_keys = [k for k in views.DETECTORS if any(k in c["det"] for c in latest)]
    for k in det_keys:
        dn = views.DETECTORS[k]
        blocks = [{"c": c, "rows": c["det"][k], "top": c["det"][k][0], "balance": balance(c, c["det"][k])} for c in latest if k in c["det"]]
        page(f"detectors/{k}/", "detector.html", f"Best AI Humanizer for {dn} ({month})",
             f"Which AI humanizers get past {dn} most often, and which keep your text intact. Ranked from the public benchmarks' {month} tests.",
             og={"title": f"Best AI humanizer for {dn}", "subtitle": f"Rated human most often · {blocks[0]['c']['source_name']}",
                 "rows": [(x["t"]["id"], x["t"]["name"], f'{x["pass"] * 100:.0f}%') for x in blocks[0]["rows"][:3]]},
             crumbs=[("Detectors", "detectors/")], crumb=dn, dname=dn, blocks=blocks,
             others=[(o, views.DETECTORS[o]) for o in det_keys if o != k])
    page("detectors/", "detectors.html", f"Best AI Humanizer for Each AI Detector ({month})",
         "GPTZero, Pangram, Originality.ai, Copyleaks, ZeroGPT, Winston AI and more: which AI humanizer gets past each detector, and keeps the meaning.",
         crumb="Detectors", items=[(k, views.DETECTORS[k], [(c["source_name"], c["det"][k][0]) for c in latest if k in c["det"]]) for k in det_keys])

    type_keys = [k for k in views.TYPES if any(k in c["tt"] for c in latest)]
    for k in type_keys:
        slug, title, plural = views.TYPES[k]
        blocks = [{"c": c, "rows": c["tt"][k]} for c in latest if k in c["tt"]]
        page(f"text-types/{slug}/", "texttype.html", f"Best AI Humanizer for {title} ({month})",
             f"Which AI humanizer works best for {plural}: getting past AI detectors and keeping the content right. From the public benchmarks' {month} tests.",
             og={"title": f"Best AI humanizer for {plural}", "subtitle": f"Detectors and meaning, {plural} only · {blocks[0]['c']['source_name']}",
                 "rows": [(x["t"]["id"], x["t"]["name"], f'{x["score"]:.1f}') for x in blocks[0]["rows"][:3]]},
             crumbs=[("Text types", "text-types/")], crumb=title, plural=plural, blocks=blocks,
             others=[(views.TYPES[o][0], views.TYPES[o][1]) for o in type_keys if o != k])
    page("text-types/", "texttypes.html", f"Best AI Humanizer for Essays, Blog Posts, Emails and More ({month})",
         "Which AI humanizer works best for academic essays, application essays, blog posts, business emails, marketing copy and news articles.",
         crumb="Text types", items=[(views.TYPES[k][0], views.TYPES[k][1], [(c["source_name"], c["tt"][k][0]) for c in latest if k in c["tt"]]) for k in type_keys])

    reports = []
    for key in sorted({c["cycle"] for c in cycles}, reverse=True):
        mc = sorted((c for c in cycles if c["cycle"] == key), key=lambda c: order.index(c["source"]))
        mom = []
        for c in mc:
            prev = max((p for p in cycles if p["source"] == c["source"] and p["cycle"] < key), key=lambda p: p["cycle"], default=None)
            if prev:
                ch = [(t, prev["by_id"][t["id"]]["our_rank"], prev["by_id"][t["id"]]["our_rank"] - t["our_rank"]) for t in c["tools"] if t["id"] in prev["by_id"]]
                mom.append((c, sorted((x for x in ch if x[2]), key=lambda x: -abs(x[2]))[:6]))
        ann = [e for c in mc for e in (annotate(c, i, sid) for i, sid in c["pick"]["missed"]) if e]
        ann.sort(key=lambda e: (-e["counts"]["invented"], -e["x"]["inv"]))
        mcheck = their_check([x for c in mc for x in c["rows"]])
        fm = findings(mc)
        short = [f'<b>{c["tools"][0]["name"]}</b> leads {c["source_name"]} once meaning is checked'
                 + (f' (the benchmark itself had it at #{c["tools"][0]["their_rank"]}).' if c["tools"][0]["their_rank"] != 1 else ".") for c in mc]
        short.append(f'Biggest jump against the benchmarks\' own ranking: <b>{fm["up"][1]}</b> up {fm["up"][0]} places; biggest drop: <b>{fm["down"][1]}</b> down {-fm["down"][0]}.')
        short.append(f'{mcheck["kept_invented"]} of {mcheck["kept"]} rewrites the benchmarks rated "meaning kept" contain made-up details.')
        g = [(c, balance(c, c["det"]["gptzero"])) for c in mc if "gptzero" in c["det"]]
        if g:
            short.append("Best for GPTZero while keeping the meaning: " + " and ".join(f'<b>{x["t"]["name"]}</b> ({c["source_name"]})' for c, x in g if x) + ".")
        reports.append({"key": key, "label": label(key), "cycles": mc, "short": short, "leaders": [(c, c["tools"][:3]) for c in mc],
                        "movers": [(c, c["movers"]) for c in mc], "mom": mom if any(r for _, r in mom) else None,
                        "detectors": [(k, views.DETECTORS[k], [(balance(c, c["det"][k]) or "none") if k in c["det"] else None for c in mc])
                                      for k in views.DETECTORS if any(k in c["det"] for c in mc)],
                        "types": [(views.TYPES[k][0], views.TYPES[k][1], [c["tt"][k][0] if k in c["tt"] else None for c in mc])
                                  for k in views.TYPES if any(k in c["tt"] for c in mc)],
                        "check": mcheck, "example": ann[0] if ann else None})
    for r in reports:
        page(f"reports/{r['key']}/", "report.html", f"AI Humanizer Rankings: {r['label']} Report",
             f"{r['label']}: who leads the public AI humanizer benchmarks once meaning is checked, what changed, and what their meaning check missed.",
             og={"title": f"AI humanizers: {r['label']}", "subtitle": "Monthly report: who leads once meaning is checked",
                 "rows": [(c["tools"][0]["id"], f'{c["tools"][0]["name"]} · #1 on {c["source_name"]}', f'{c["tools"][0]["our_composite"]:.1f}') for c in r["cycles"]]},
             crumbs=[("Reports", "reports/")], crumb=r["label"], r=r)
    page("reports/", "reports.html", "Monthly AI Humanizer Reports", "Monthly summaries of the public AI humanizer benchmarks, re-scored for meaning.",
         crumb="Reports", reports=reports)

    page("", "index.html", f"Best AI Humanizers, Ranked by Meaning ({month})",
         f"The best AI humanizers of {month}, re-scored from the public benchmarks with two LLM judges rating meaning. "
         "Bypass, meaning, invented details, every text.",
         og={"title": "Similarity isn't meaning.", "subtitle": f"The best AI humanizers, re-ranked by what they keep · {month}",
             "rows": [(c["tools"][0]["id"], f'{c["tools"][0]["name"]} · #1 on {c["source_name"]}', f'{c["tools"][0]["our_composite"]:.1f}') for c in latest]},
         ld=ld_home, cycles=latest, earlier=[c for c in cycles if c not in latest], f=findings(latest), teaser=missed[:1], check=check, ex=explainer)

    # cycles and per-cycle product pages
    for c in cycles:
        crumb_c = f"{c['source_name']} {c['cycle_label']}"
        page(c["path"], "cycle.html", f"{c['source_name']} {c['cycle_label']} Results, Re-scored for Meaning",
             f"{c['source_name']} {c['cycle_label']}: {len(c['tools'])} AI humanizers and {c['stats']['texts']} texts re-scored with judged meaning. "
             "Every text, filterable.",
             crumb=crumb_c, ld=[{"@context": "https://schema.org", "@type": "Dataset", "name": f"{crumb_c}, re-scored for meaning",
                                 "description": f"Meaning ratings by two LLM judges for every rewrite in {crumb_c}, and the re-scored ranking.",
                                 "url": BASE_URL + c["path"], "license": "https://creativecommons.org/licenses/by/4.0/",
                                 "isBasedOn": c["commit_url"], "temporalCoverage": c["cycle"],
                                 "distribution": [{"@type": "DataDownload", "encodingFormat": "application/json",
                                                   "contentUrl": BASE_URL + c["data_path"] + f} for f in ("results.json", "judgments.jsonl", "source.json")]}],
             c=c, judges=[j["id"] for j in METHOD["judges"]])
        for t in c["tools"]:
            rows = [{**x, "input": c["texts"][(x["id"], x["sample_id"])]["input"], "output": c["texts"][(x["id"], x["sample_id"])]["output"]}
                    for x in c["rows"] if x["id"] == t["id"]]
            rows.sort(key=lambda x: (x["category"] or "", x["sample_id"]))
            page(f"{c['path']}{t['id']}/", "tool.html", f"{t['name']} in {crumb_c}: Every Text and Rating",
                 f"All {len(rows)} texts {t['name']} rewrote in {crumb_c}, original next to rewrite, with both judges' ratings.",
                 crumbs=[(crumb_c, c["path"])], crumb=t["name"], c=c, t=t, rows=rows, cats=by_category(rows),
                 judges=[j["id"] for j in METHOD["judges"]])
        dl = SITE / c["data_path"]
        dl.mkdir(parents=True, exist_ok=True)
        for f in ("results.json", "judgments.jsonl", "source.json", "evidence.jsonl"):
            if (c["dir"] / f).exists():
                shutil.copy(c["dir"] / f, dl / f)

    page("methodology/", "page.html", "Methodology: How AI Humanizers Are Re-scored",
         "How the public AI humanizer benchmarks are re-scored: what we keep, what we replace, and why embedding similarity misses meaning.",
         crumb="Methodology", html=markdown.markdown((ROOT / "METHODOLOGY.md").read_text(), extensions=["tables", "fenced_code"]))
    page("about/", "page.html", "About AI Humanizer Rankings",
         "Who runs AI Humanizer Rankings, and why every number on it can be checked without trusting us.",
         crumb="About", html=markdown.markdown((ROOT / "ABOUT.md").read_text()))
    page("proofs/", "proofs.html", "Proofs: Check Every Number Yourself",
         "Hashes, pinned upstream commits, pre-registration and a script to recompute every number on this site.",
         crumb="Proofs", prereg=prereg, judge_prompt=(ROOT / METHOD["judge_prompt_file"]).read_text(), cycles=cycles)

    # llms.txt: a plain summary for AI assistants and their crawlers (llmstxt.org), rebuilt from the data every time
    L = [f"# {SITE_NAME}", "",
         f"> The public AI humanizer benchmarks (AI Humanizer Benchmark and HumanizerBench), re-scored every month with meaning "
         f"rated by two LLM judges ({', '.join(j['model'] for j in METHOD['judges'])}) instead of embedding similarity. "
         f"Detector results, readability and consistency are the benchmarks' own published data. Latest: {month}.", "",
         "Every number on the site can be recomputed from the public repository; every judge answer is published.", "",
         f"## Key findings ({month})", ""]
    for c in latest:
        top = ", ".join(f'{t["our_rank"]}. {t["name"]} ({t["our_composite"]:.1f})' for t in c["tools"][:5])
        L.append(f'- {c["source_name"]}, re-scored for meaning: {top}.')
    L += [f'- {chk["kept_invented"]} of {chk["kept"]} rewrites the benchmarks rated "meaning kept" contain made-up details '
          f'according to the judges; embedding similarity and judged meaning barely correlate '
          f'({", ".join(str(c["stats"]["similarity_vs_judged_meaning_corr"]) for c in latest)}).', "",
          "## Rankings and reports", "",
          f"- [Current rankings]({BASE_URL}): both benchmarks, re-scored, with filters by text type",
          f"- [{month} report]({BASE_URL}reports/{base['report_key']}/): who leads, what changed, what the benchmarks' meaning check missed",
          f"- [Evidence]({BASE_URL}evidence/): rewrites with invented or changed facts that passed the benchmarks' check, quoted word for word", "",
          "## Best AI humanizer by detector", ""]
    for k in det_keys:
        cells = [f'{c["source_name"]}: {b["t"]["name"]} ({b["pass"] * 100:.0f}%)' for c in latest if k in c["det"] for b in [balance(c, c["det"][k])] if b]
        L.append(f'- [{views.DETECTORS[k]}]({BASE_URL}detectors/{k}/): ' + ("; ".join(cells) or "no tool gets past it reliably"))
    L += ["", "## Best AI humanizer by text type", ""]
    for k in type_keys:
        slug, title, plural = views.TYPES[k]
        L.append(f'- [{title}]({BASE_URL}text-types/{slug}/): ' + "; ".join(f'{c["source_name"]}: {c["tt"][k][0]["t"]["name"]}' for c in latest if k in c["tt"]))
    L += ["", "## Humanizer reviews", ""]
    for i, profs in sorted(products.items(), key=lambda kv: name(kv[0]).lower()):
        L.append(f"- [{name(i)}]({BASE_URL}humanizers/{i}/): " + "; ".join(
            f'#{p["t"]["our_rank"]} of {p["n"]} on {p["c"]["source_name"]}, keeps {p["t"]["judged_meaning"] * 100:.0f}/100 of the meaning, '
            f'passes detectors {p["t"]["bypass"] * 100:.0f}%' for p in profs))
    L += ["", "## Method and sources", "",
          f"- [Methodology]({BASE_URL}methodology/)", f"- [Proofs]({BASE_URL}proofs/): hashes, pinned upstream commits, pre-registration",
          f"- [About]({BASE_URL}about/): who runs this site", f"- [Source code and data]({REPO_URL})",
          "- Benchmark data: https://aihumanizerbenchmark.com and https://humanizerbench.com (CC BY 4.0)", ""]
    (SITE / "llms.txt").write_text("\n".join(L))

    (SITE / "404.html").write_text(env.get_template("404.html").render(root="/", canonical=None, title="Page not found",
                                                                        description="", crumbs=[], jsonld=None, **base))
    day = now.strftime("%Y-%m-%d")
    (SITE / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                                      + "".join(f"  <url><loc>{u}</loc><lastmod>{day}</lastmod></url>\n" for u in urls) + "</urlset>\n")
    (SITE / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {BASE_URL}sitemap.xml\n")
    print(f"site: {len(urls)} pages ({len(products)} products, {len(compare)} comparisons, {len(cycles)} cycles) -> {SITE}")


if __name__ == "__main__":
    build()
