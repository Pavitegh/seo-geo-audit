"""Build the technical report (markdown) and the client report (HTML -> PDF).

    python3 report.py <audit_dir> [--no-pdf]

Reads business.json, scores.json, findings.json and, when present, narrative.json,
presence.json, queries.json, ai_mentions.json, ai_review.json, crawl.json, speed.json,
plus config/brand.json from the skill. Writes report.md, report.html and report.pdf.

narrative.json is Claude's plain-English layer (headline, summary, strengths, top actions,
roadmap). Without it the report falls back to an automatic ranking of the findings, which is
serviceable but generic, so write the narrative for anything a client will see.
"""

import html
import math
import os
import re
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from checks import SEVERITY_WEIGHT, UNBRANDED, effective  # noqa: E402
from common import digits, html_to_pdf, known_phones, load_json, today  # noqa: E402
from mentions import norm  # noqa: E402

SKILL = os.path.dirname(HERE)
E = html.escape
ENGINE_NAMES = {"chatgpt": "ChatGPT", "gemini": "Gemini", "claude": "Claude"}
KIND_NAMES = {"discovery": "Finding a business", "problem": "Solving a problem", "comparison": "Comparing options",
              "brand": "About the business", "facts": "Business facts"}
STATUS_WORD = {"fail": "Problem", "warn": "Needs attention", "pass": "Good", "unknown": "Not checked", "na": "n/a", "info": "Note"}
PILLAR_DESC = {
    "SEO": "Can Google and Bing find, crawl and rank the site?",
    "AEO": "Is the content shaped so answer boxes and voice assistants can lift a direct answer?",
    "GEO": "Can AI assistants read the site and understand exactly who the business is?",
    "PRESENCE": "Do the listings, reviews and mentions AI relies on exist and agree?",
    "AI": "When people ask ChatGPT, Gemini and Claude, is the business actually named?",
}
EFFORT_COST = {"low": 1, "medium": 2, "high": 3}
# For questions that name the business, being mentioned proves nothing; what matters is whether
# the answer got the business right. These labels replace the tick for those rows.
ACCURACY_CELL = {"correct": ("yes", "✓ correct"), "partly wrong": ("partial", "~ partly wrong"),
                 "wrong": ("no", "✗ wrong"), "doesn't know": ("no", "✗ didn't know")}
GLOSSARY = [
    ("SEO, search engine optimisation", "Making a site easy for Google and Bing to find, understand and rank in normal search results."),
    ("AEO, answer engine optimisation", "Shaping content into clear questions and direct answers so featured snippets, voice assistants and AI Overviews can quote it."),
    ("GEO, generative engine optimisation", "Making sure AI assistants like ChatGPT, Gemini and Claude can read the site, trust it, and recommend the business by name."),
    ("Structured data (schema)", "Hidden code that states facts (name, address, hours, services, FAQs) in a format machines read without guessing."),
    ("Google Business Profile", "The free listing that powers the business's appearance on Google Maps and in local results."),
    ("NAP", "Name, address and phone. They must match everywhere so engines are sure they're looking at one business."),
    ("Crawler / bot", "Software that reads web pages for a search engine or AI company. robots.txt tells each one what it may read."),
    ("Core Web Vitals", "Google's measures of loading speed (LCP), responsiveness (INP) and visual stability (CLS)."),
]


def color_for(score):
    if score is None:
        return "var(--unknown)"
    return "var(--pass)" if score >= 75 else ("var(--warn)" if score >= 50 else "var(--fail)")


def ring(score, size=150, stroke=13):
    r = (size - stroke) / 2
    circ = 2 * math.pi * r
    frac = (score or 0) / 100
    label = "—" if score is None else str(score)
    return (f'<svg class="ring" width="{size}" height="{size}" viewBox="0 0 {size} {size}">'
            f'<circle cx="{size/2}" cy="{size/2}" r="{r}" fill="none" stroke="#e3e7ec" stroke-width="{stroke}"/>'
            f'<circle cx="{size/2}" cy="{size/2}" r="{r}" fill="none" stroke="{color_for(score)}" stroke-width="{stroke}" '
            f'stroke-linecap="round" stroke-dasharray="{circ * frac:.1f} {circ:.1f}" transform="rotate(-90 {size/2} {size/2})"/>'
            f'<text x="50%" y="50%" text-anchor="middle" dominant-baseline="central" font-size="{size*0.3:.0f}" '
            f'font-weight="750" fill="#1F3A5F">{label}</text>'
            f'<text x="50%" y="{size*0.72:.0f}" text-anchor="middle" font-size="{size*0.075:.0f}" fill="#5b6573">out of 100</text></svg>')


def auto_actions(findings, n=10):
    cands = [f for f in findings if f["status"] in ("fail", "warn") and SEVERITY_WEIGHT[f["severity"]] > 0]
    def value(f):
        return SEVERITY_WEIGHT[f["severity"]] * (1 if f["status"] == "fail" else 0.5) / EFFORT_COST[f["effort"]]
    out = []
    for f in sorted(cands, key=value, reverse=True)[:n]:
        out.append({"title": f["fix"].split(". ")[0].rstrip("."), "why": f["why"],
                    "impact": "high" if SEVERITY_WEIGHT[f["severity"]] >= 6 else ("medium" if SEVERITY_WEIGHT[f["severity"]] >= 3 else "low"),
                    "effort": f["effort"], "owner": f["owner"], "finding_ids": [f["id"]]})
    return out


def auto_roadmap(actions):
    road = {"30": [], "60": [], "90": []}
    for a in actions:
        road["30" if a["effort"] == "low" else ("60" if a["effort"] == "medium" else "90")].append(a["title"])
    return road


def clean_md(text):
    text = re.sub(r"\*\*|__|`|^#+\s*", "", text, flags=re.M)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    return text


def excerpt_for(answer_text, variants, limit=320):
    # split on sentence ends, but not after list numbers like "1."
    sentences = re.split(r"(?<=[a-z\)\]'’\"][.!?])\s+(?=[A-Z“\"])", " ".join(clean_md(answer_text).split()))
    low = [norm(s) for s in sentences]
    for i, s in enumerate(low):
        if any(v in s for v in variants if v):
            return sentences[i][:limit]
    return " ".join(sentences[:2])[:limit]


def load_answer_body(d, rel):
    try:
        with open(os.path.join(d, rel), encoding="utf-8") as f:
            raw = f.read()
    except OSError:
        return ""
    if raw.startswith("---"):
        end = raw.find("\n---", 3)
        raw = raw[end + 4:] if end != -1 else raw
    return re.split(r"\n#+\s*Links in answer", raw, flags=re.I)[0].strip()


class Report:
    def __init__(self, d):
        self.d = d
        j = lambda n, default=None: load_json(os.path.join(d, n), default)  # noqa: E731
        self.biz = j("business.json")
        self.scores = j("scores.json")
        self.find = j("findings.json")
        if not (self.biz and self.scores and self.find):
            sys.exit("Need business.json, findings.json and scores.json (run checks.py and score.py).")
        self.findings = self.find["findings"]
        self.narr = j("narrative.json", {}) or {}
        self.pres = j("presence.json")
        self.queries = j("queries.json", []) or []
        self.ment = j("ai_mentions.json")
        self.review = {(r["engine"], r["qid"]): r for r in (j("ai_review.json", {}) or {}).get("answers", [])}
        self.crawl = j("crawl.json")
        self.speed = j("speed.json")
        self.brand = load_json(os.path.join(SKILL, "config", "brand.json")) or load_json(os.path.join(SKILL, "config", "brand.example.json"), {})
        self.actions = self.narr.get("top_actions") or auto_actions(self.findings)
        self.road = self.narr.get("roadmap") or auto_roadmap(self.actions)

    # ------------------------------------------------------------------ markdown
    def markdown(self):
        b, s = self.biz, self.scores
        L = [f"# Search & AI visibility audit: {b['name']}", "",
             f"Date: {self.find['generated']}  ·  Website: {b.get('website') or 'none'}  ·  Location: {', '.join(x for x in (b.get('city'), b.get('region'), b.get('country')) if x)}", "",
             f"**Overall: {s['overall']['score']} / 100 ({s['overall']['grade']}, {s['overall']['label']})**"
             + (f"  · partial, not measured: {', '.join(s['overall']['partial'])}" if s["overall"]["partial"] else ""), "",
             "| Pillar | Score | Status | pass / warn / fail / unknown |", "|---|---|---|---|"]
        for p, x in s["pillars"].items():
            c = x.get("counts", {})
            L.append(f"| {x['name']} | {x['score'] if x['score'] is not None else '—'} | {x['status']} | "
                     f"{c.get('pass', 0)} / {c.get('warn', 0)} / {c.get('fail', 0)} / {c.get('unknown', 0)} |")
        if self.narr.get("headline"):
            L += ["", "## Summary", "", self.narr["headline"], ""] + self.narr.get("summary", [])
        L += ["", "## Priority actions", "", "| # | Action | Impact | Effort | Owner | Checks |", "|---|---|---|---|---|---|"]
        for i, a in enumerate(self.actions, 1):
            L.append(f"| {i} | {a['title']} | {a['impact']} | {a['effort']} | {a.get('owner', '')} | {', '.join(a.get('finding_ids', []))} |")

        L += ["", "## Findings", ""]
        for pillar in ("SEO", "AEO", "GEO", "PRESENCE", "AI"):
            fs = [f for f in self.findings if f["pillar"] == pillar]
            if not fs:
                continue
            L += [f"### {s['pillars'][pillar]['name']}", ""]
            for f in fs:
                mark = {"pass": "✅", "warn": "⚠️", "fail": "❌", "unknown": "❔", "na": "➖", "info": "ℹ️"}[f["status"]]
                L.append(f"- {mark} **{f['id']} {f['title']}** · {f['status']} · {f['severity']} · owner `{f['owner']}` · effort {f['effort']}")
                if f["evidence"]:
                    L.append(f"  - Found: {f['evidence']}")
                if f["status"] in ("fail", "warn"):
                    L.append(f"  - Fix: {f['fix']}")
                for pg in f.get("pages", [])[:15]:
                    L.append(f"    - {pg}")
            L.append("")

        if self.ment:
            ai = s["ai"]
            L += ["## AI answers", "", f"Named in {ai.get('unbranded_named')} of {ai.get('unbranded_total')} unbranded answers."
                  + (f" Share of voice {ai['share_of_voice']}%." if ai.get("share_of_voice") is not None else ""), "",
                  "| Question | Kind | " + " | ".join(ENGINE_NAMES.get(e, e) for e in ai.get("engines", {})) + " |",
                  "|---|---|" + "---|" * len(ai.get("engines", {}))]
            by = {(a["engine"], a["qid"]): effective(a, self.review) for a in self.ment["answers"]}
            for q in self.queries:
                cells = []
                for e in ai.get("engines", {}):
                    a = by.get((e, q["id"]))
                    cells.append("—" if not a else (f"✅ #{a['rank']}" if a["mentioned"] and a["rank"] else ("✅" if a["mentioned"] else "❌"))
                                 + (" 🔗" if a and a["domain_cited"] else ""))
                L.append(f"| {q['text']} | {q['kind']} | " + " | ".join(cells) + " |")
            if ai.get("top_competitors"):
                L += ["", "Recommended instead: " + ", ".join(f"{n} ({c})" for n, c in ai["top_competitors"])]
            L += ["", "Answer files: `ai_answers/<engine>/<qid>.md`. Review notes: `ai_review.json`.", ""]

        if self.pres:
            L += ["## Listings found", "", "| Source | Found | Name | Address | Phone | Rating | Reviews | URL |", "|---|---|---|---|---|---|---|---|"]
            for x in self.pres.get("sources", []):
                L.append(f"| {x['source']} | {'yes' if x.get('found') else 'no'} | {x.get('name') or ''} | {x.get('address') or ''} | "
                         f"{x.get('phone') or ''} | {x.get('rating') or ''} | {x.get('reviews') or ''} | {x.get('url') or ''} |")
            for m in self.pres.get("mentions", []):
                L.append(f"- Mention: {m.get('where')}: {m.get('url')} {('— ' + m['summary']) if m.get('summary') else ''}")
            L.append("")

        if self.crawl:
            c = self.crawl
            L += ["## Crawl facts", "", f"- Pages crawled: {len(c['pages'])} (limit {c['limits']['max_pages']}{', hit' if c['limits']['hit_limit'] else ''})",
                  f"- Sitemap URLs: {c['sitemaps']['url_count']}; robots.txt: {'yes' if c['robots']['present'] else 'no'}; llms.txt: {'yes' if c['llms_txt']['present'] else 'no'}",
                  f"- Bot user-agent test: {c.get('ua_test_mode')}", f"- Server headers: {c.get('home_headers')}", ""]
            L += ["| Bot | Vendor | Kind | Homepage allowed | Blocked paths |", "|---|---|---|---|---|"]
            for bt in c["bots"]:
                L.append(f"| {bt['token']} | {bt['vendor']} | {bt['kind']} | {'yes' if bt['allowed_home'] else 'NO'} | "
                         f"{'; '.join(x['path'] + ' (' + (x['rule'] or '') + ')' for x in bt['blocked_paths']) or ''} |")
            L.append("")
        if self.speed:
            L += ["## Speed (mobile)", ""]
            for p in self.speed["pages"]:
                if "error" in p:
                    L.append(f"- {p['url']}: not measured ({p['error'][:120]})")
                else:
                    L.append(f"- {p['url']}: performance {p['categories'].get('performance')}, SEO {p['categories'].get('seo')}, "
                             f"accessibility {p['categories'].get('accessibility')}; field: "
                             + (", ".join(f"{k} {v['p75']} {v['category']}" for k, v in p['field']['metrics'].items()) or "no real-user data"))
            L.append("")
        L += ["## Method and limits", "",
              "- AI answers were collected once, in temporary/incognito chats with web search on. Answers vary between runs and by location; treat them as a snapshot.",
              "- robots.txt is read with Google's rules (longest match wins). The bot user-agent fetch test can't prove a firewall block, because firewalls verify real bots by IP.",
              "- Google AI Overviews were not tested. Scores use the weights in references/scoring.md.", ""]
        return "\n".join(L)

    # ------------------------------------------------------------------ html
    def html(self):
        b, s, br = self.biz, self.scores, self.brand
        css = open(os.path.join(HERE, "templates", "client.css"), encoding="utf-8").read()
        css = css.replace("var(--page-size, Letter)", br.get("page_size") or "Letter")
        footer = f"{br.get('agency_name') or ''}  ·  {b['name']} audit  ·  {self.find['generated']}".strip(" ·")
        css = css.replace('var(--footer-left, "")', '"' + footer.replace('"', "'") + '"')
        if br.get("primary"):
            css = css.replace("--primary: #1F3A5F;", f"--primary: {br['primary']};")
        if br.get("accent"):
            css = css.replace("--accent: #2F80ED;", f"--accent: {br['accent']};")
        parts = [self.cover(), self.summary(), self.scorecards()]
        if self.ment:
            parts.append(self.ai_section())
        if self.pres:
            parts.append(self.presence_section())
        parts += [self.findings_section(), self.plan_section(), self.glossary()]
        tpl = open(os.path.join(HERE, "templates", "client.html"), encoding="utf-8").read()
        return (tpl.replace("{{title}}", E(f"{b['name']} · Search & AI visibility audit"))
                   .replace("{{css}}", css).replace("{{body}}", "\n".join(parts)))

    def cover(self):
        b, s, br = self.biz, self.scores, self.brand
        logo = ""
        if br.get("logo"):
            lp = br["logo"] if os.path.isabs(br["logo"]) else os.path.join(SKILL, "config", br["logo"])
            if os.path.exists(lp):
                logo = f'<img src="file://{E(lp)}" alt="">'
        pills = "".join(f'<div class="pill"><div class="n" style="color:{color_for(x["score"])}">'
                        f'{x["score"] if x["score"] is not None else "—"}</div><div class="l">{E(x["name"])}</div></div>'
                        for x in s["pillars"].values())
        loc = ", ".join(x for x in (b.get("city"), b.get("region")) if x)
        fails = sum(1 for f in self.findings if f["status"] == "fail")
        warns = sum(1 for f in self.findings if f["status"] == "warn")
        verdict = self.narr.get("headline") or f"{fails} problems and {warns} items needing attention across search, answers, AI readiness, listings and live AI answers."
        prepared = " · ".join(x for x in (br.get("agency_name"), br.get("website"), br.get("email")) if x)
        return f"""<section class="cover">
  <div class="brand">{logo}<span>{E(br.get('agency_name') or '')}</span></div>
  <div class="title"><div class="eyebrow">Search &amp; AI visibility audit</div>
    <h1>{E(b['name'])}</h1>
    <div class="biz">{E(b.get('website') or 'No website yet')}{(' · ' + E(loc)) if loc else ''}</div></div>
  <div class="scorebox">{ring(s['overall']['score'])}
    <div class="verdict"><b>Grade {E(s['overall']['grade'] or '—')} · {E(s['overall']['label'])}</b>{E(verdict)}</div></div>
  <div class="pills">{pills}</div>
  <div class="meta"><span>Prepared {E(self.find['generated'])}{(' by ' + E(prepared)) if prepared else ''}</span>
    <span>{E(br.get('phone') or '')}</span></div>
</section>"""

    def summary(self):
        n = self.narr
        paras = "".join(f"<p>{E(p)}</p>" for p in n.get("summary", []))
        if not paras:
            fails = sum(1 for f in self.findings if f["status"] == "fail")
            warns = sum(1 for f in self.findings if f["status"] == "warn")
            paras = f"<p>We ran {len(self.findings)} checks across search, answers, AI readiness, off-site presence and real AI answers. {fails} are problems and {warns} need attention.</p>"
        strengths = n.get("strengths") or [f["title"] for f in self.findings if f["status"] == "pass" and SEVERITY_WEIGHT[f["severity"]] >= 6][:4]
        top = self.actions[:4]
        return f"""<section><h2>Summary</h2>
  {f'<div class="headline">{E(n["headline"])}</div>' if n.get('headline') else ''}
  {paras}
  <div class="cols">
    <div class="card"><h4>What's working</h4><ul>{''.join(f'<li>{E(x)}</li>' for x in strengths) or '<li>Too early to say.</li>'}</ul></div>
    <div class="card"><h4>Biggest opportunities</h4><ul>{''.join(f'<li><b>{E(a["title"])}</b><br><span class="muted small">{E(a["why"])}</span></li>' for a in top)}</ul></div>
  </div>
  {f'<p class="muted small" style="margin-top:6mm">{E(n["notes_for_owner"])}</p>' if n.get('notes_for_owner') else ''}
</section>"""

    def scorecards(self):
        rows = []
        for p, x in self.scores["pillars"].items():
            c = x.get("counts", {})
            sc = x["score"]
            status = {"no website": "No website yet", "not measured": "Not measured"}.get(x["status"], "")
            rows.append(f"""<div class="pillar avoid"><div><div class="name">{E(x['name'])}</div><div class="desc">{E(PILLAR_DESC[p])}</div></div>
  <div><div class="bar"><i style="width:{sc or 0}%;background:{color_for(sc)}"></i></div>
  <div class="counts">{E(status) if status else f"{c.get('pass', 0)} good · {c.get('warn', 0)} need attention · {c.get('fail', 0)} problems" + (f" · {c.get('unknown')} not checked" if c.get('unknown') else '')}</div></div>
  <div class="sc" style="color:{color_for(sc)}">{sc if sc is not None else '—'}</div></div>""")
        ov = self.scores["overall"]
        note = f'<p class="muted small" style="margin-top:4mm">Not measured in this audit: {", ".join(self.scores["pillars"][p]["name"] for p in ov["partial"])}. The overall score uses the rest.</p>' if ov["partial"] else ""
        return f"""<section class="flow"><h2>Scorecard</h2>
  <p class="muted">Each area is scored 0-100 from weighted checks: serious problems count more than minor ones. The overall score weights search 25%, answers 15%, AI readiness 20%, off-site presence 20% and measured AI visibility 20%.</p>
  {''.join(rows)}{note}</section>"""

    def ai_section(self):
        ai = self.scores["ai"]
        by = {(a["engine"], a["qid"]): effective(a, self.review) for a in self.ment["answers"]}
        engines = list(ai.get("engines", {}).keys())
        cards = "".join(f"""<div class="engine"><div class="e">{ENGINE_NAMES.get(e, e)}</div>
  <div class="big">{v['unbranded_named']}/{v['unbranded']}</div><div class="small muted">recommendation questions where you were named</div>
  <div class="small" style="margin-top:2mm">Your site cited: <b>{v['cited']}×</b></div></div>""" for e, v in ai.get("engines", {}).items())
        head = "".join(f'<th class="c">{ENGINE_NAMES.get(e, e)}</th>' for e in engines)
        rows = []
        for q in self.queries:
            cells = []
            for e in engines:
                a = by.get((e, q["id"]))
                acc = self.review.get((e, q["id"]), {}).get("accuracy")
                if not a:
                    cells.append('<td class="c muted">—</td>')
                elif q["kind"] not in UNBRANDED and acc in ACCURACY_CELL:
                    cls, label = ACCURACY_CELL[acc]
                    cells.append(f'<td class="c"><span class="{cls} small">{label}</span></td>')
                elif a["mentioned"]:
                    rank = f" #{a['rank']}" if a["rank"] and q["kind"] in UNBRANDED else ""
                    cells.append(f'<td class="c"><span class="yes">✓{rank}</span></td>')
                else:
                    cells.append('<td class="c"><span class="no">✗</span></td>')
            rows.append(f'<tr><td>{E(q["text"])}</td><td><span class="tag kind">{E(KIND_NAMES.get(q["kind"], q["kind"]))}</span></td>{"".join(cells)}</tr>')

        # quoted answers: prefer the excerpts chosen during review; otherwise the sentence that names the business
        variants = self.ment.get("variants", [])
        blocks = []
        for q in self.queries:
            quotes = []
            for e in engines:
                a = by.get((e, q["id"]))
                if not a:
                    continue
                rv = self.review.get((e, q["id"]), {})
                text = clean_md(rv.get("excerpt") or "") or excerpt_for(load_answer_body(self.d, a["file"]), variants)
                if not text:
                    continue
                comp = rv.get("competitors") or []
                acc = rv.get("accuracy")
                if q["kind"] not in UNBRANDED and acc in ACCURACY_CELL:
                    verdict = ACCURACY_CELL[acc][1][2:]
                elif a["mentioned"]:
                    verdict = "named you" + (f" #{a['rank']}" if a["rank"] else "")
                else:
                    verdict = "did not name you"
                errs = "".join(f"<li>{E(x)}</li>" for x in rv.get("errors") or [])
                quotes.append(f'<div class="quote">“{E(text)}”<span class="src">{ENGINE_NAMES.get(e, e)} · {E(verdict)}'
                              f'{" · recommended: " + E(", ".join(comp[:4])) if comp and q["kind"] in UNBRANDED else ""}</span>'
                              f'{f"<ul class=errs>{errs}</ul>" if errs else ""}</div>')
            if quotes:
                blocks.append(f'<div class="qblock"><div class="q">“{E(q["text"])}” <span class="tag kind">{E(KIND_NAMES.get(q["kind"], q["kind"]))}</span></div>{"".join(quotes)}</div>')
        comp = ai.get("top_competitors") or []
        comp_html = ""
        if comp:
            comp_html = ('<h3>Who AI recommends instead</h3><table><tr><th>Business</th><th class="c">Times recommended</th></tr>'
                         + "".join(f'<tr><td>{E(n)}</td><td class="c">{c}</td></tr>' for n, c in comp[:8]) + "</table>")
        take = f'<div class="headline">{E(self.narr["ai_takeaway"])}</div>' if self.narr.get("ai_takeaway") else ""
        sov = f' Share of voice against the competitors they named: <b>{ai["share_of_voice"]}%</b>.' if ai.get("share_of_voice") is not None else ""
        return f"""<section><h2>What AI says about you</h2>
  {take}
  <p>We asked ChatGPT, Gemini and Claude the questions a real customer would ask, each in a fresh private chat with web search on, and recorded every answer.
  You were named in <b>{ai.get('unbranded_named')} of {ai.get('unbranded_total')}</b> answers to recommendation-style questions.{sov}</p>
  <div class="engine-cards">{cards}</div>
  <table><tr><th>Question asked</th><th>Type</th>{head}</tr>{''.join(rows)}</table>
  <p class="muted small" style="margin-top:2mm">Recommendation questions: ✓ named (#position in the list) · ✗ not named. Questions that name you: whether the answer got your facts right. AI answers change from day to day and by location; this is a snapshot from {E(self.find['generated'])}.</p>
  {comp_html}
  <h3>In their own words</h3>{''.join(blocks)}
</section>"""

    def match_cell(self, x, ok_phone):
        if not x.get("found"):
            return ""
        if x.get("mismatch") or not ok_phone:
            return "<span class=no>" + E(x.get("mismatch") or "phone differs") + "</span>"
        if not any(x.get(k) for k in ("name", "address", "phone")):
            return '<span class="muted">not checked</span>'  # nothing recorded to compare
        return "<span class=yes>matches</span>"

    def presence_section(self):
        rows = []
        phones = known_phones(self.biz)
        for x in self.pres.get("sources", []):
            ok_phone = (not x.get("phone")) or not phones or digits(x["phone"]) in phones
            rows.append(f'<tr><td>{E(x["source"])}</td><td class="c">{"<span class=yes>✓</span>" if x.get("found") else "<span class=no>✗</span>"}</td>'
                        f'<td>{E(str(x.get("rating") or ""))}{"★" if x.get("rating") else ""}</td><td class="c">{E(str(x.get("reviews") or ""))}</td>'
                        f'<td>{self.match_cell(x, ok_phone)}</td></tr>')
        ments = self.pres.get("mentions", [])
        mhtml = ("<h3>Mentioned elsewhere</h3><ul>" + "".join(f'<li><b>{E(m.get("where", ""))}</b>: {E(m.get("summary") or m.get("url") or "")}</li>' for m in ments) + "</ul>") if ments else \
            "<h3>Mentioned elsewhere</h3><p>We found no third-party articles, roundups or discussions mentioning the business. AI engines lean on exactly these sources.</p>"
        return f"""<section><h2>Off-site presence</h2>
  <p>AI assistants and Google build their picture of a business from listings, reviews and mentions across the web, not only from its website. Here's what we found.</p>
  <table><tr><th>Where</th><th class="c">Listed</th><th>Rating</th><th class="c">Reviews</th><th>Details match</th></tr>{''.join(rows)}</table>
  {mhtml}</section>"""

    def findings_section(self):
        out = ["<section><h2>What we found</h2><p class=\"muted\">Problems and items that need attention, most important first. Checks that passed are listed in the technical report.</p>"]
        for pillar in ("SEO", "AEO", "GEO", "PRESENCE", "AI"):
            fs = [f for f in self.findings if f["pillar"] == pillar and f["status"] in ("fail", "warn") and SEVERITY_WEIGHT[f["severity"]] > 0]
            if not fs:
                continue
            out.append(f'<h3>{E(self.scores["pillars"][pillar]["name"])}</h3>')
            for f in fs:
                out.append(f"""<div class="finding"><div class="t"><span class="tag {f['status']}">{STATUS_WORD[f['status']]}</span> {E(f['title'])}</div>
  <div class="row"><b>Found</b><span>{E(f['evidence'])}</span></div>
  <div class="row"><b>Why</b><span>{E(f['why'])}</span></div>
  <div class="row"><b>Fix</b><span>{E(f['fix'])}</span></div></div>""")
        unk = [f for f in self.findings if f["status"] == "unknown"]
        if unk:
            out.append(f'<p class="muted small" style="margin-top:4mm">Not checked this time: {E(", ".join(f["title"] for f in unk))}.</p>')
        out.append("</section>")
        return "".join(out)

    def plan_section(self):
        rows = "".join(f'<tr><td>{i}</td><td><b>{E(a["title"])}</b><br><span class="muted small">{E(a.get("why", ""))}</span></td>'
                       f'<td>{E(a["impact"])}</td><td>{E(a["effort"])}</td></tr>' for i, a in enumerate(self.actions, 1))
        road = "".join(f'<div class="card"><h4>{label}</h4><ul>{"".join(f"<li>{E(x)}</li>" for x in self.road.get(k, [])) or "<li>—</li>"}</ul></div>'
                       for k, label in (("30", "First 30 days"), ("60", "Days 31-60"), ("90", "Days 61-90")))
        return f"""<section><h2>Action plan</h2>
  <table><tr><th>#</th><th>Action</th><th>Impact</th><th>Effort</th></tr>{rows}</table>
  <h3 style="margin-top:8mm">Roadmap</h3><div class="road">{road}</div></section>"""

    def glossary(self):
        br = self.brand
        contact = " · ".join(x for x in (br.get("agency_name"), br.get("email"), br.get("phone"), br.get("website")) if x)
        return f"""<section><h2>Glossary &amp; method</h2><dl class="gloss">{''.join(f'<dt>{E(t)}</dt><dd>{E(d)}</dd>' for t, d in GLOSSARY)}</dl>
  <h3 style="margin-top:7mm">How this audit was done</h3>
  <p>The website was crawled the way search engines and AI crawlers see it, with and without JavaScript, and checked against {len(self.findings)} rules covering technical SEO, content structure, structured data and AI crawler access. Listings and mentions were looked up by hand. AI answers were collected from ChatGPT, Gemini and Claude in private chats with web search on.</p>
  <p class="muted small">AI answers vary between runs, days and locations. Google AI Overviews were not part of this audit. Findings reflect the site on {E(self.find['generated'])}.</p>
  {f'<p style="margin-top:8mm"><b>Questions about this report?</b> {E(contact)}</p>' if contact else ''}</section>"""


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 1:
        sys.exit(__doc__)
    d = args[0]
    r = Report(d)
    with open(os.path.join(d, "report.md"), "w", encoding="utf-8") as f:
        f.write(r.markdown())
    hp = os.path.join(d, "report.html")
    with open(hp, "w", encoding="utf-8") as f:
        f.write(r.html())
    print(f"Wrote {os.path.join(d, 'report.md')} and {hp}")
    if "--no-pdf" not in sys.argv:
        pdf = html_to_pdf(hp, os.path.join(d, "report.pdf"))
        print(f"Wrote {pdf}")


if __name__ == "__main__":
    main()
