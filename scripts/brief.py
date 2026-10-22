"""The client brief: a short, branded PDF built around the strongest findings.

Rendered by report.py. It doesn't sell anything; the analysis is the pitch. Every page makes
one point and backs it with something the business can check: real AI answers, the
competitors named instead, the errors AI repeats, the causes, and where to focus. Contact
details come from config/brand.json.

Narrative fields it uses (all optional; each has an automatic fallback):
  cover_stat         {"value": "0/15", "caption": "..."}
  key_points         [{"title": "...", "detail": "..."}]          three takeaways
  featured_answers   [{"engine": "gemini", "qid": "q6", "note": "..."}]   2-4 chat cards
  root_causes        [{"title": "...", "evidence": "..."}]        3-5 causes
  strengths          ["..."]
  top_actions        [{"title", "why", "impact", "effort"}]       first five are shown
  closing_quote      {"engine": "gemini", "qid": "q6", "text": "..."}   the line left on the back page
"""

import html
import os
import re
from datetime import date

from checks import UNBRANDED, effective

E = html.escape
ENGINES = {"chatgpt": ("ChatGPT", "#10A37F"), "gemini": ("Gemini", "#4285F4"), "claude": ("Claude", "#D97757")}
# Plain-English labels: the brief is read by business owners, not marketers.
PILLAR_SHORT = {"SEO": "Found on Google", "AEO": "Answers customers' questions", "GEO": "Easy for AI to understand",
                "PRESENCE": "Listings & reviews", "AI": "Recommended by AI"}

# Words a business owner shouldn't have to decode. The check runs on everything except the
# quoted AI answers, which stay exactly as the assistants wrote them.
JARGON = [
    ("javascript", "say what the problem means: 'parts of the site are invisible to Google and AI'"),
    ("crawl", "'read' or 'reviewed'"), ("crawler", "'Google and AI assistants'"), ("bot", "'Google and AI assistants'"),
    ("schema", "'business details written for Google and AI'"), ("structured", "'business details written for Google and AI'"),
    ("json-ld", "'business details written for Google and AI'"), ("markup", "'business details written for Google and AI'"),
    ("robots.txt", "'the file that tells Google and AI what they may read'"), ("sitemap", "'the list of pages for Google'"),
    ("canonical", "describe the effect instead"), ("meta description", "'the summary shown under your link on Google'"),
    ("meta", "describe the effect instead"), ("h1", "'the main heading'"), ("headings", "'questions written the way customers ask them'"),
    ("seo", "'Google search'"), ("aeo", "'answering customers' questions'"), ("geo", "'AI visibility'"),
    ("nap", "'name, address and phone'"), ("core web vitals", "'page speed'"), ("lcp", "'page speed'"), ("cls", "'page speed'"),
    ("index", "'shows up on Google'"), ("html", "'the website'"), ("cdn", "'your website host'"), ("firewall", "'your website host's security settings'"),
    ("user-agent", "describe the effect instead"), ("noindex", "'hidden from Google'"), ("snippet", "'the preview Google shows'"),
    ("llms.txt", "leave it out of the brief"), ("sameas", "'links between your website and profiles'"), ("e-e-a-t", "'trust signals'"),
    ("domain", "'web address'"), ("parked", "'no longer works'"), ("ai overviews", "'Google's AI summaries'"),
    ("readiness", "plain words, e.g. 'easy for AI to understand'"), ("algorithm", "describe what happens instead"),
    ("serp", "'Google results'"), ("backlink", "'links from other websites'"), ("redirect", "describe the effect instead"),
    ("404", "'broken page'"), ("ssl", "'secure connection'"), ("https", "'secure connection'"), ("api", "leave it out"),
]
_JARGON_RE = re.compile(r"\b(" + "|".join(re.escape(t) for t, _ in sorted(JARGON, key=lambda j: -len(j[0])))
                        + r")(?:s|es|ed|ing|er|ers)?\b", re.I)


def jargon_report(body):
    """Return (term, suggestion, context) for technical words outside quoted AI answers."""
    s = re.sub(r'<div class="bubble-a">.*?</div>', " ", body, flags=re.S)
    s = re.sub(r'<div class="q">.*?</div>', " ", s, flags=re.S)
    s = re.sub(r'<div class="src">.*?</div>', " ", s, flags=re.S)
    s = re.sub(r'<div class="bubble-q">.*?</div>', " ", s, flags=re.S)
    text = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", s)).split())
    text = re.sub(r"\S+@\S+|\b[\w-]+\.(com|ca|org|net|io)\b\S*", " ", text)  # emails and web addresses are fine
    hits = []
    tips = {t: tip for t, tip in JARGON}
    for m in _JARGON_RE.finditer(text):
        key = m.group(1).lower()
        a = max(0, m.start() - 50)
        hits.append((m.group(0), tips.get(key, ""), "…" + text[a:m.end() + 40] + "…"))
    return hits
VERDICT = {"correct": ("good", "Accurate"), "partly wrong": ("mid", "Partly wrong"), "wrong": ("bad", "Wrong"),
           "doesn't know": ("bad", "Doesn't know you")}


def score_color(s):
    if s is None:
        return "var(--faint)"
    return "var(--good)" if s >= 75 else ("var(--warn)" if s >= 50 else "var(--accent)")


def month_year(iso):
    try:
        return date.fromisoformat(iso).strftime("%B %Y")
    except ValueError:
        return iso


def wordmark(brand, skill_dir):
    logo = brand.get("logo")
    if logo:
        path = logo if os.path.isabs(logo) else os.path.join(skill_dir, "config", logo)
        if os.path.exists(path):
            return f'<div class="mark"><img src="file://{E(path)}" alt=""></div>'
    name = (brand.get("agency_name") or "").strip()
    if not name:
        return ""
    first, _, rest = name.partition(" ")
    return (f'<div class="mark"><div class="glyph">{E(first[:1].upper())}</div>'
            f'<div class="word"><b>{E(first.upper())}</b><span>{E(rest.upper())}</span></div></div>')


def highlight(text, competitors, variants):
    """Escape the excerpt and mark competitor names (yellow) and the client's name (green)."""
    out = E(text)
    terms = [(c, "") for c in competitors if c and len(c) > 2] + [(v, "you") for v in variants if v and len(v) > 2]
    terms.sort(key=lambda t: len(t[0]), reverse=True)
    if not terms:
        return out
    pattern = re.compile("|".join(re.escape(E(t)) for t, _ in terms), re.I)
    kinds = {E(t).lower(): k for t, k in terms}

    def repl(m):
        k = kinds.get(m.group(0).lower(), "")
        return f'<mark class="{k}">{m.group(0)}</mark>' if k else f"<mark>{m.group(0)}</mark>"
    return pattern.sub(repl, out)


class Brief:
    def __init__(self, r):
        self.r = r
        self.biz = r.biz
        self.name = r.biz["name"]
        self.city = r.biz.get("city") or "local"
        self.ai = r.scores.get("ai", {})
        self.by = {}
        if r.ment:
            self.by = {(a["engine"], a["qid"]): effective(a, r.review) for a in r.ment["answers"]}
        self.qtext = {q["id"]: q for q in r.queries}
        self.variants = [self.name] + list(self.biz.get("aliases", []))

    # ------------------------------------------------------------------ pages
    def cover(self):
        r, n = self.r, self.r.narr
        if n.get("cover_stat"):
            value, cap = n["cover_stat"]["value"], n["cover_stat"]["caption"]
            m = re.match(r"^\s*(\d+)\s*/\s*(\d+)\s*$", value)
            value = f"{m.group(1)}<small>/{m.group(2)}</small>" if m else E(value)
        elif self.ai.get("unbranded_total"):
            value = f'{self.ai["unbranded_named"]}<small>/{self.ai["unbranded_total"]}</small>'
            cap = (f"times ChatGPT, Gemini and Claude recommended {self.name} when we asked the questions "
                   f"{self.city} customers ask.")
        else:
            value = f'{r.scores["overall"]["score"]}<small>/100</small>'
            cap = "overall search and AI visibility score."
        loc = ", ".join(x for x in (self.biz.get("city"), self.biz.get("region")) if x)
        site = (self.biz.get("website") or "").replace("https://", "").replace("http://", "").rstrip("/")
        where = " · ".join(x for x in (site or "No website", loc) if x)
        return f"""<section class="cover">
  {wordmark(r.brand, r.skill_dir)}
  <div class="eyebrow">AI visibility brief · {E(month_year(r.find["generated"]))}</div>
  <h1>{E(self.name)}</h1>
  <div class="where">{E(where)}</div>
  <div class="stat"><div class="num">{value}</div><div class="cap">{E(cap)}</div></div>
  <div class="foot"><span>{("Prepared by " + E(r.brand["agency_name"])) if r.brand.get("agency_name") else ""}</span><span>Confidential · {E(r.find["generated"])}</span></div>
</section>"""

    def short(self):
        r, n = self.r, self.r.narr
        pts = n.get("key_points") or []
        if not pts:
            pts = [{"title": n.get("headline") or "Summary", "detail": (n.get("summary") or [""])[0]}]
        def point(i, p):
            detail = f'<div class="d">{E(p["detail"])}</div>' if p.get("detail") else ""
            return f'<div class="point"><div class="n">{i}</div><div><div class="t">{E(p["title"])}</div>{detail}</div></div>'
        items = "".join(point(i, p) for i, p in enumerate(pts[:3], 1))
        tiles = []
        for key in ("AI", "PRESENCE", "GEO", "AEO", "SEO"):
            p = r.scores["pillars"][key]
            s = p["score"]
            if p["status"] == "no website":
                v = '<div class="v na">No website</div>'
            elif s is None:
                v = '<div class="v na">Not measured</div>'
            else:
                v = f'<div class="v" style="color:{score_color(s)}">{s}</div>'
            tiles.append(f'<div class="score">{v}<div class="l">{PILLAR_SHORT[key]}</div>'
                         f'<div class="bar"><i style="width:{s or 0}%;background:{score_color(s)}"></i></div></div>')
        ov = r.scores["overall"]
        return f"""<section class="page">
  <div class="kicker">The short version</div>
  <h2 class="title">{E(n.get("headline") or "What we found")}</h2>
  <div class="points">{items}</div>
  <div class="scores">{''.join(tiles)}</div>
  <div class="overall">Overall <b>{ov["score"]}/100</b> · grade {E(ov["grade"] or "—")}{" · partial: " + E(", ".join(PILLAR_SHORT[p] for p in ov["partial"])) + " not measured" if ov["partial"] else ""}</div>
</section>"""

    def pick_featured(self):
        n = self.r.narr
        if n.get("featured_answers"):
            return n["featured_answers"][:4]
        rv = self.r.review
        misses = [a for a in self.by.values() if a["kind"] in UNBRANDED and not a["mentioned"]]
        misses.sort(key=lambda a: -len(rv.get((a["engine"], a["qid"]), {}).get("competitors") or []))
        picked, engines = [], set()
        for a in misses:
            if a["engine"] not in engines:
                picked.append({"engine": a["engine"], "qid": a["qid"]})
                engines.add(a["engine"])
            if len(picked) == 2:
                break
        wrong = [k for k, v in rv.items() if v.get("accuracy") in ("wrong", "doesn't know")]
        if wrong:
            picked.append({"engine": wrong[0][0], "qid": wrong[0][1]})
        wins = [a for a in self.by.values() if a["kind"] in UNBRANDED and a["mentioned"]]
        if wins and len(picked) < 4:
            picked.append({"engine": wins[0]["engine"], "qid": wins[0]["qid"]})
        return picked

    def chat_card(self, f):
        a = self.by.get((f["engine"], f["qid"]))
        q = self.qtext.get(f["qid"])
        if not a or not q:
            return ""
        rv = self.r.review.get((f["engine"], f["qid"]), {})
        label, color = ENGINES.get(f["engine"], (f["engine"], "#888"))
        if q["kind"] in UNBRANDED:
            if not a["mentioned"]:
                cls, verdict = "bad", "Not mentioned"
            elif a.get("rank") in (1, None):
                cls, verdict = "good", "Recommended first" if a.get("rank") == 1 else "Recommended"
            else:
                cls, verdict = "mid", f"Mentioned #{a['rank']}"
        else:
            cls, verdict = VERDICT.get(rv.get("accuracy"), ("mid", "Mentioned"))
        comps = rv.get("competitors") or []
        text = f.get("text") or rv.get("excerpt") or self.r.answer_excerpt(f["engine"], f["qid"])
        body = highlight(text, comps, self.variants)
        also = ""
        if q["kind"] in UNBRANDED and comps:
            others = [c for c in comps if c.lower() not in text.lower()][:4]
            if others:
                also = f'<div class="also">Also recommended: <b>{E(", ".join(others))}</b></div>'
        note_text = f.get("note") or "; ".join(rv.get("errors") or [])
        note = f'<div class="note">{E(note_text)}</div>' if note_text else ""
        return f"""<div class="chat">
  <div class="head"><span class="eng"><i style="background:{color}"></i>{E(label)}</span><span class="verdict {cls}">{E(verdict)}</span></div>
  <div class="bubble-q">{E(q["text"])}</div>
  <div class="bubble-a">“{body}”</div>{also}{note}
</div>"""

    def conversations(self):
        if not self.by:
            return ""
        cards = "".join(self.chat_card(f) for f in self.pick_featured())
        total = len(self.by)
        return f"""<section class="page">
  <div class="kicker">What your customers hear</div>
  <h2 class="title">We asked the questions {E(self.city)} customers ask.</h2>
  <p class="lede">{total} answers from ChatGPT, Gemini and Claude, each in a fresh private chat with web search on. These are the ones that matter most, quoted as written.</p>
  <div class="chats">{cards}</div>
</section>"""

    def competitors(self):
        if not self.by:
            return ""
        eng = self.ai.get("engines", {})
        tiles = "".join(f"""<div class="engine"><div class="e"><i style="background:{ENGINES[e][1]}"></i>{ENGINES[e][0]}</div>
  <div class="v">{v["unbranded_named"]}<small>/{v["unbranded"]}</small></div><div class="c">recommendation questions where {E(self.name)} was named</div></div>"""
                        for e, v in eng.items() if e in ENGINES)
        comp = self.ai.get("top_competitors") or []
        you = self.ai.get("unbranded_named", 0)
        rows = comp[:8]
        top = max([c for _, c in rows] + [you, 1])
        bars = "".join(f'<div class="row"><span>{E(nm)}</span><div class="track"><i style="width:{100 * c / top:.0f}%"></i></div><span class="n">{c}</span></div>'
                       for nm, c in rows)
        you_bar = (f'<div class="row you"><span>{E(self.name)}</span><div class="track"><i style="width:{100 * you / top:.0f}%"></i></div>'
                   f'<span class="n">{you if you else "<span class=zero>0</span>"}</span></div>')
        chart = f'<div class="chart">{you_bar}{bars}</div>' if rows else ""
        wrongs = []
        for (e, qid), rv in self.r.review.items():
            if e not in ENGINES:
                continue
            if rv.get("accuracy") == "doesn't know":
                wrongs.append((e, f"Asked about {self.name} by name, it said it had no information."))
            for err in rv.get("errors") or []:
                wrongs.append((e, err))
        wrong_html = ""
        if wrongs:
            wrong_html = ('<div class="rule"></div><div class="kicker">What AI gets wrong about you</div>'
                          '<div class="wrongs">' + "".join(f'<div class="wrong"><span class="who">{ENGINES[e][0]}</span><span>{E(t)}</span></div>'
                                                           for e, t in wrongs[:9]) + "</div>")
        title = "Who AI recommends instead" if you == 0 else "Who else AI recommends"
        return f"""<section class="page">
  <div class="kicker">The competition</div>
  <h2 class="title">{title}</h2>
  <div class="engines">{tiles}</div>
  <p class="muted small" style="margin-bottom:3mm">Times each business was recommended across the {self.ai.get("unbranded_total", 0)} recommendation answers.</p>
  {chart}
  {wrong_html}
</section>"""

    def causes(self):
        n, r = self.r.narr, self.r
        causes = n.get("root_causes")
        if not causes:
            fails = [f for f in r.findings if f["status"] == "fail" and f["severity"] in ("critical", "high")][:4]
            causes = [{"title": f["title"], "evidence": f["evidence"]} for f in fails]
        items = "".join(f'<div class="cause"><div class="n">{i}</div><div><div class="t">{E(c["title"])}</div>'
                        f'<div class="d">{E(c.get("evidence", ""))}</div></div></div>' for i, c in enumerate(causes[:5], 1))
        strengths = n.get("strengths") or []
        working = ("<div class=\"working\"><h3>What's already working</h3><ul>" + "".join(f"<li>{E(s)}</li>" for s in strengths[:4])
                   + "</ul></div>") if strengths else ""
        return f"""<section class="page">
  <div class="kicker">Why it's happening</div>
  <h2 class="title">{len(causes[:5])} reasons AI doesn't see {E(self.name)} clearly</h2>
  <div class="causes">{items}</div>
  {working}
</section>"""

    def focus(self):
        acts = self.r.actions[:5]
        if not acts:
            return ""
        chip = lambda kind, v: f'<span class="chip{" hi" if kind == "impact" and v == "high" else ""}">{E(v)} {kind}</span>'  # noqa: E731
        rows = "".join(f'<div class="prio"><div class="n">{i:02d}</div><div><div class="t">{E(a["title"])}</div><div class="d">{E(a.get("why", ""))}</div></div>'
                       f'<div class="chips">{chip("impact", a.get("impact", ""))}{chip("effort", a.get("effort", ""))}</div></div>'
                       for i, a in enumerate(acts, 1))
        return f"""<section class="page">
  <div class="kicker">Where to focus</div>
  <h2 class="title">The {len(acts)} changes that would move the needle most</h2>
  <p class="lede">Ranked by how much each would change what search engines and AI assistants say about {E(self.name)}, against the effort involved.</p>
  <div class="prios">{rows}</div>
</section>"""

    def closing(self):
        """The single most telling AI line, left on the back page. Chosen in narrative, or the worst wrong answer."""
        c = self.r.narr.get("closing_quote")
        if not c:
            ranked = sorted(self.r.review.items(), key=lambda kv: {"wrong": 0, "doesn't know": 1, "partly wrong": 2}.get(kv[1].get("accuracy"), 9))
            if not ranked or ranked[0][1].get("accuracy") not in ("wrong", "doesn't know", "partly wrong"):
                return ""
            (e, qid), rv = ranked[0]
            c = {"engine": e, "qid": qid, "text": rv.get("excerpt")}
        q = self.qtext.get(c["qid"], {})
        text = c.get("text") or self.r.review.get((c["engine"], c["qid"]), {}).get("excerpt")
        if not text:
            return ""
        label = ENGINES.get(c["engine"], (c["engine"],))[0]
        return (f'<div class="closing"><div class="q">{E(text)}</div>'
                f'<div class="src">{E(label)}, asked “{E(q.get("text", ""))}”</div></div>')

    def back(self):
        r = self.r
        br = r.brand
        stats = []
        if self.by:
            stats.append((str(len(self.by)), "AI answers collected from ChatGPT, Gemini and Claude"))
        if r.crawl:
            stats.append((str(len(r.crawl["pages"])), "website pages read the way Google and AI assistants read them"))
        else:
            stats.append(("0", "website pages (there's no website yet)"))
        if r.pres:
            stats.append((str(len(r.pres.get("sources", []))), "listings and profiles checked"))
        stats.append((str(len([f for f in r.findings if f["status"] not in ("unknown", "na")])), "checks across the website, Google, listings and reviews"))
        method = "".join(f'<div class="m"><div class="v">{E(v)}</div><div class="l">{E(l)}</div></div>' for v, l in stats)
        contact = "".join(f"<div>{E(x)}</div>" for x in (br.get("website"), br.get("email"), br.get("phone"), br.get("address")) if x)
        about = br.get("about") or ""
        return f"""<section class="back">
  <div class="kicker">How we measured</div>
  <h2>A snapshot of what customers see today</h2>
  <div class="method">{method}</div>
  <p class="fine">Collected {E(r.find["generated"])}. Each question was asked in a fresh private chat with web search on, so the answers reflect what a new customer would see rather than our own history. AI answers change from day to day and by location; treat them as a snapshot. The AI summaries Google shows above search results were not part of this review.</p>
  {self.closing()}
  <div class="about">
    <div>{wordmark(br, r.skill_dir)}{f"<p>{E(about)}</p>" if about else ""}</div>
    <div class="contact">{f"<b>{E(br['agency_name'])}</b>" if br.get("agency_name") else ""}{contact}</div>
  </div>
</section>"""

    def render(self, css):
        body = "\n".join(x for x in (self.cover(), self.short(), self.conversations(), self.competitors(),
                                     self.causes(), self.focus(), self.back()) if x)
        return css, body


def render(r, template, css):
    br = r.brand
    agency = br.get("agency_name") or ""
    footer = "  ·  ".join(x for x in (agency, "AI visibility brief", r.biz["name"]) if x).upper().replace('"', "'")
    css = css.replace("__PAGE_SIZE__", br.get("page_size") or "Letter").replace("__FOOTER__", footer)
    if br.get("ink"):
        css = css.replace("--ink: #0E1726;", f"--ink: {br['ink']};")
    if br.get("accent"):
        css = css.replace("--accent: #F04E23;", f"--accent: {br['accent']};")
    css, body = Brief(r).render(css)
    r.jargon = jargon_report(body)
    return (template.replace("{{title}}", E(f"{r.biz['name']} · AI visibility brief"))
                    .replace("{{css}}", css).replace("{{body}}", body))
