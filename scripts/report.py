"""Build the technical report (markdown, for you) and the client brief (HTML -> PDF).

    python3 report.py <audit_dir> [--no-pdf]

Reads business.json, scores.json, findings.json and, when present, narrative.json,
presence.json, queries.json, ai_mentions.json, ai_review.json, crawl.json, speed.json,
plus config/brand.json from the skill. Writes report.md, report.html and report.pdf.

report.md is the full technical record: every check, affected URLs, raw AI results.
report.pdf is the short client brief laid out by brief.py, branded from config/brand.json.
narrative.json supplies the judgement for both (see references/report-client.md). Without it
the brief falls back to automatic choices, which work but read generic.
"""

import html
import os
import re
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from checks import SEVERITY_WEIGHT, UNBRANDED, effective  # noqa: E402
from common import digits, html_to_pdf, known_phones, load_json, today  # noqa: E402
from mentions import norm  # noqa: E402
import brief  # noqa: E402

SKILL = os.path.dirname(HERE)
E = html.escape
ENGINE_NAMES = {"chatgpt": "ChatGPT", "gemini": "Gemini", "claude": "Claude"}
KIND_NAMES = {"discovery": "Finding a business", "problem": "Solving a problem", "comparison": "Comparing options",
              "brand": "About the business", "facts": "Business facts"}
EFFORT_COST = {"low": 1, "medium": 2, "high": 3}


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
        self.brand = load_json(os.path.join(SKILL, "config", "brand.json")) or {}
        self.skill_dir = SKILL
        self.jargon = []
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
    def answer_excerpt(self, engine, qid):
        """The sentence that names the business, or the opening of the answer."""
        a = next((x for x in (self.ment or {}).get("answers", []) if x["engine"] == engine and x["qid"] == qid), None)
        if not a:
            return ""
        return excerpt_for(load_answer_body(self.d, a["file"]), (self.ment or {}).get("variants", []))

    def html(self):
        tpl = open(os.path.join(HERE, "templates", "client.html"), encoding="utf-8").read()
        css = open(os.path.join(HERE, "templates", "brief.css"), encoding="utf-8").read()
        return brief.render(self, tpl, css)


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
    if not r.brand.get("agency_name"):
        print("No config/brand.json (or no agency_name in it): the client brief is unbranded. See SKILL.md step 0.")
    elif not any(r.brand.get(k) for k in ("website", "email", "phone")):
        print("config/brand.json has no website, email or phone: the brief's back page shows no contact details.")
    if r.jargon:
        print(f"\nPlain-language check: {len(r.jargon)} technical term(s) in the client brief. Rewrite them in narrative.json "
              "(quoted AI answers are exempt):")
        for term, tip, ctx in r.jargon:
            print(f"  '{term}' → {tip}\n      {ctx}")
    else:
        print("Plain-language check: no technical terms in the client brief.")
    print(f"Wrote {os.path.join(d, 'report.md')} and {hp}")
    if "--no-pdf" not in sys.argv:
        pdf = html_to_pdf(hp, os.path.join(d, "report.pdf"))
        print(f"Wrote {pdf}")


if __name__ == "__main__":
    main()
