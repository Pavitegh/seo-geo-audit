"""Turn findings and AI answers into pillar scores, an overall grade and AI share of voice.

    python3 score.py <audit_dir>

Method (also in references/scoring.md):
  * SEO, AEO, GEO, Presence: each scorable check carries its severity weight
    (critical 10, high 6, medium 3, low 1). pass earns the full weight, warn half, fail none.
    Pillar score = earned / possible x 100. unknown, n/a and info checks don't count.
  * AI visibility: unbranded questions (discovery, problem) are worth 70%:
    named in the top 3 (or in a non-list answer) = 1, named lower = 0.6, not named = 0.
    Branded questions (comparison, brand, facts) are worth 30%: known and correct = 1, partly wrong = 0.5,
    wrong or unknown to the engine = 0.
  * Overall: SEO 25, AEO 15, GEO 20, Presence 20, AI 20. With no website, SEO/AEO/GEO count
    as 0; that is the honest picture. A pillar that wasn't measured is left out and the
    result is marked partial.
"""

import os
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from checks import SEVERITY_WEIGHT, UNBRANDED, effective  # noqa: E402
from common import load_json, save_json, today  # noqa: E402

WEIGHTS = {"SEO": 25, "AEO": 15, "GEO": 20, "PRESENCE": 20, "AI": 20}
LABELS = {"SEO": "Search (SEO)", "AEO": "Answers (AEO)", "GEO": "AI readiness (GEO)",
          "PRESENCE": "Off-site presence", "AI": "AI visibility"}
CREDIT = {"pass": 1.0, "warn": 0.5, "fail": 0.0}


def grade(score):
    if score is None:
        return None, "Not measured"
    for cut, g, label in ((90, "A", "Excellent"), (75, "B", "Good"), (60, "C", "Needs work"), (40, "D", "Poor")):
        if score >= cut:
            return g, label
    return "F", "Critical"


def pillar_scores(findings, has_website):
    out = {}
    for p in ("SEO", "AEO", "GEO", "PRESENCE"):
        fs = [f for f in findings if f["pillar"] == p and f["status"] in CREDIT and SEVERITY_WEIGHT[f["severity"]]]
        counts = Counter(f["status"] for f in findings if f["pillar"] == p)
        if p != "PRESENCE" and not has_website:
            out[p] = {"score": 0, "status": "no website", "counts": dict(counts)}
            continue
        possible = sum(SEVERITY_WEIGHT[f["severity"]] for f in fs)
        if not possible:
            out[p] = {"score": None, "status": "not measured", "counts": dict(counts)}
            continue
        earned = sum(SEVERITY_WEIGHT[f["severity"]] * CREDIT[f["status"]] for f in fs)
        out[p] = {"score": round(100 * earned / possible), "status": "scored", "counts": dict(counts)}
    return out


def ai_score(mentions, review):
    if not mentions or not mentions.get("answers"):
        return {"score": None, "status": "not measured"}
    rv = {(r["engine"], r["qid"]): r for r in (review or {}).get("answers", [])}
    per = defaultdict(lambda: {"unb": [], "brand": [], "named": 0, "asked": 0, "cited": 0})
    comp = Counter()
    for a in (effective(x, rv) for x in mentions["answers"]):
        e = per[a["engine"]]
        e["asked"] += 1
        e["named"] += 1 if a["mentioned"] else 0
        e["cited"] += 1 if a["domain_cited"] else 0
        r = rv.get((a["engine"], a["qid"]), {})
        if a["kind"] in UNBRANDED:
            pts = 0.0
            if a["mentioned"]:
                pts = 1.0 if (a["rank"] is None or a["rank"] <= 3) else 0.6
            e["unb"].append(pts)
            for c in r.get("competitors", []) or []:
                comp[c.strip()] += 1
        else:
            acc = r.get("accuracy")
            if not a["mentioned"] or acc == "doesn't know":
                pts = 0.0  # repeating the name from the question isn't knowing the business
            elif acc in (None, "n/a"):
                pts = 0.7  # known, accuracy not reviewed yet
            else:
                pts = {"correct": 1.0, "partly wrong": 0.5, "wrong": 0.0}.get(acc, 0.7)
            e["brand"].append(pts)

    def combine(unb, brand):
        parts = []
        if unb:
            parts.append((0.7, sum(unb) / len(unb)))
        if brand:
            parts.append((0.3, sum(brand) / len(brand)))
        if not parts:
            return None
        w = sum(x for x, _ in parts)
        return round(100 * sum(x * v for x, v in parts) / w)

    engines = {}
    all_unb, all_brand = [], []
    for name, e in per.items():
        all_unb += e["unb"]
        all_brand += e["brand"]
        engines[name] = {"score": combine(e["unb"], e["brand"]), "named": e["named"], "asked": e["asked"],
                         "cited": e["cited"], "unbranded_named": sum(1 for x in e["unb"] if x > 0), "unbranded": len(e["unb"])}
    score = combine(all_unb, all_brand)
    biz_mentions = sum(1 for x in all_unb if x > 0)
    total = biz_mentions + sum(comp.values())
    return {"score": score, "status": "scored", "engines": engines,
            "unbranded_named": biz_mentions, "unbranded_total": len(all_unb),
            "share_of_voice": round(100 * biz_mentions / total) if total and comp else None,
            "top_competitors": comp.most_common(10), "reviewed": bool(review and any(r.get("accuracy") for r in review.get("answers", [])))}


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    d = sys.argv[1]
    f = load_json(os.path.join(d, "findings.json"))
    if not f:
        sys.exit("Run checks.py first.")
    pillars = pillar_scores(f["findings"], f["has_website"])
    ai = ai_score(load_json(os.path.join(d, "ai_mentions.json")), load_json(os.path.join(d, "ai_review.json")))
    pillars["AI"] = {"score": ai["score"], "status": ai["status"]}

    num = den = 0
    partial = []
    for p, w in WEIGHTS.items():
        s = pillars[p]["score"]
        if s is None:
            partial.append(p)
            continue
        num += w * s
        den += w
    overall = round(num / den) if den else None
    for p in pillars:
        pillars[p]["grade"], pillars[p]["label"] = grade(pillars[p]["score"])
        pillars[p]["name"] = LABELS[p]
        pillars[p]["weight"] = WEIGHTS[p]
    g, label = grade(overall)
    out = {"generated": today(), "overall": {"score": overall, "grade": g, "label": label, "partial": partial},
           "pillars": pillars, "ai": ai}
    save_json(os.path.join(d, "scores.json"), out)
    print(f"Overall {overall} ({g}, {label})" + (f" — partial, not measured: {', '.join(partial)}" if partial else ""))
    for p in WEIGHTS:
        x = pillars[p]
        print(f"  {x['name']:22} {x['score'] if x['score'] is not None else '—':>4}  {x['status']}")
    if ai.get("engines"):
        for e, v in ai["engines"].items():
            print(f"    {e:8} named in {v['unbranded_named']}/{v['unbranded']} unbranded answers, site cited {v['cited']}x")


if __name__ == "__main__":
    main()
