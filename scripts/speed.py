"""Core Web Vitals and Lighthouse scores from Google PageSpeed Insights (mobile).

    python3 speed.py <audit_dir> [--pages 3]

Uses the key pages crawl.py chose. Order of preference:
  1. PageSpeed Insights with PAGESPEED_API_KEY (free key; gives real-user field data too)
  2. PageSpeed Insights without a key (Google's shared keyless quota is often used up)
  3. A local `lighthouse` CLI if one is installed (lab data only)
If none works the page is recorded as unmeasured and the audit carries on. Each page takes
20-60 seconds. Writes speed.json.
Field data (real Chrome users, the numbers Google ranks on) is used when the site has
enough traffic; otherwise only the lab test is available, and the report says which.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CHROME, fetch, load_json, save_json  # noqa: E402

API = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"
FIELD = {"LARGEST_CONTENTFUL_PAINT_MS": "LCP", "INTERACTION_TO_NEXT_PAINT": "INP",
         "CUMULATIVE_LAYOUT_SHIFT_SCORE": "CLS", "FIRST_CONTENTFUL_PAINT_MS": "FCP",
         "EXPERIMENTAL_TIME_TO_FIRST_BYTE": "TTFB"}
LAB = {"largest-contentful-paint": "LCP", "cumulative-layout-shift": "CLS", "total-blocking-time": "TBT",
       "first-contentful-paint": "FCP", "speed-index": "SI", "interactive": "TTI"}


def run(url, key=None):
    params = [("url", url), ("strategy", "mobile")]
    params += [("category", c) for c in ("performance", "seo", "accessibility", "best-practices")]
    if key:
        params.append(("key", key))
    for attempt in range(3):
        r = fetch(API + "?" + urllib.parse.urlencode(params), timeout=120, delay=1.0, max_bytes=30_000_000,
                  ua="seo-geo-audit")
        if r["status"] == 200:
            return json.loads(r["body"]), None
        if r["status"] == 429 and attempt < 2:
            time.sleep(20 * (attempt + 1))
            continue
        msg = r["error"] or f"HTTP {r['status']}"
        try:
            msg = json.loads(r["body"])["error"]["message"]
        except Exception:
            pass
        return None, msg
    return None, "rate limited"


def run_local(url):
    exe = shutil.which("lighthouse")
    if not exe:
        return None, "no local lighthouse"
    cmd = [exe, url, "--output=json", "--output-path=stdout", "--quiet", "--form-factor=mobile",
           "--only-categories=performance,seo,accessibility,best-practices",
           "--chrome-flags=--headless=new --no-first-run"]
    try:
        out = subprocess.run(cmd, capture_output=True, timeout=180, env={**os.environ, "CHROME_PATH": CHROME})
        return {"lighthouseResult": json.loads(out.stdout)}, None
    except (subprocess.TimeoutExpired, json.JSONDecodeError) as e:
        return None, f"local lighthouse failed: {type(e).__name__}"


def summarize(data):
    lh = data.get("lighthouseResult", {})
    cats = {k: round((v.get("score") or 0) * 100) for k, v in lh.get("categories", {}).items()}
    audits = lh.get("audits", {})
    lab = {}
    for aid, name in LAB.items():
        a = audits.get(aid)
        if a:
            lab[name] = {"value": a.get("numericValue"), "display": a.get("displayValue")}
    field = {}
    le = data.get("loadingExperience", {})
    if le.get("metrics") and le.get("origin_fallback") is not True:
        scope = "page"
    else:
        le = data.get("originLoadingExperience", {})
        scope = "origin"
    for mid, name in FIELD.items():
        m = le.get("metrics", {}).get(mid)
        if m:
            val = m.get("percentile")
            if name == "CLS" and val is not None:
                val = val / 100
            field[name] = {"p75": val, "category": m.get("category")}
    opps = []
    for aid, a in audits.items():
        details = a.get("details") or {}
        if details.get("type") == "opportunity" and (a.get("score") is not None and a["score"] < 0.9):
            opps.append({"id": aid, "title": a.get("title"), "savings_ms": details.get("overallSavingsMs")})
    opps.sort(key=lambda o: -(o["savings_ms"] or 0))
    return {"categories": cats, "lab": lab,
            "field": {"scope": scope if field else None, "overall": le.get("overall_category"), "metrics": field},
            "opportunities": opps[:6]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("audit_dir")
    ap.add_argument("--pages", type=int, default=3)
    args = ap.parse_args()
    crawl = load_json(os.path.join(args.audit_dir, "crawl.json"))
    if not crawl:
        sys.exit("Run crawl.py first.")
    key = os.environ.get("PAGESPEED_API_KEY")
    results = []
    for url in crawl["key_pages"][:args.pages]:
        print(f"PageSpeed (mobile): {url}")
        data, err = run(url, key)
        source = "pagespeed-insights"
        if err:
            local, lerr = run_local(url)
            if local:
                data, source = local, "local-lighthouse"
            else:
                print(f"  unavailable: {err}")
                results.append({"url": url, "error": err})
                continue
        s = summarize(data)
        s["url"], s["source"] = url, source
        f = s["field"]["metrics"]
        print(f"  performance {s['categories'].get('performance')}  field: "
              + (", ".join(f"{k} {v['category']}" for k, v in f.items() if k in ("LCP", "INP", "CLS")) or "none"))
        results.append(s)
    save_json(os.path.join(args.audit_dir, "speed.json"), {"strategy": "mobile", "pages": results})


if __name__ == "__main__":
    main()
