"""Scan saved AI answers for the business and prepare the review sheet.

    python3 mentions.py <audit_dir>

Reads queries.json, business.json and ai_answers/<engine>/<qid>.md (format in
references/llm-queries.md). Writes:
    ai_mentions.json   per answer: mentioned?, rank in any list, domain cited?, links,
                       candidate competitor names pulled from list items
    ai_review.json     created (or extended) with one row per answer for Claude to fill in:
                       competitors, accuracy, errors, sentiment, excerpt. Rows already
                       filled in are kept as they are.
"""

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import host_of, load_json, save_json, today  # noqa: E402

ENGINES = ["chatgpt", "gemini", "claude"]
URL_RE = re.compile(r"https?://[^\s)\]>\"'`]+")
LIST_ITEM = re.compile(r"^\s*(?:\d{1,2}[.)]|[-*•▪●◦]|#{2,4})\s+(.+)")


def norm(t):
    t = (t or "").lower().replace("’", "'").replace("‘", "'").replace("&", "and")
    t = re.sub(r"'s\b", "s", t)
    t = re.sub(r"[^\w\s]", " ", t)
    return " ".join(t.split())


def read_answer(path):
    with open(path, encoding="utf-8") as f:
        raw = f.read()
    meta, body = {}, raw
    if raw.startswith("---"):
        end = raw.find("\n---", 3)
        if end != -1:
            for line in raw[3:end].strip().splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    meta[k.strip()] = v.strip()
            body = raw[end + 4:]
    links_part = ""
    m = re.search(r"\n#+\s*Links in answer\s*\n", body, re.I)
    if m:
        body, links_part = body[:m.start()], body[m.end():]
    links = sorted({u.rstrip(".,;") for u in URL_RE.findall(links_part + "\n" + body)})
    return meta, body.strip(), links


def list_items(body):
    items, in_list, prev_colon = [], False, False
    for line in body.splitlines():
        line = line.strip()
        m = LIST_ITEM.match(line)
        if m:
            items.append(m.group(1).strip())
            in_list = True
        elif (in_list or (items == [] and prev_colon)) and re.match(r"^[A-Z][\w'’&.\- ]{1,49}[\w'’)]$", line) and len(line.split()) <= 6:
            # copied web answers often lose their bullets, leaving one short name per line
            items.append(line)
            in_list = True
        elif line:
            in_list = False
        if line:
            prev_colon = line.endswith(":")
    return items


def candidate_name(item):
    head = re.split(r"\s[–—-]\s|:\s|\s\(|\.\s", item, maxsplit=1)[0]
    head = head.strip("*_ ").strip()
    return head if 2 <= len(head) <= 60 and len(head.split()) <= 7 else None


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    d = sys.argv[1]
    business = load_json(os.path.join(d, "business.json"))
    queries = load_json(os.path.join(d, "queries.json"))
    if not business or not queries:
        sys.exit("Need business.json and queries.json in the audit folder.")
    variants = sorted({norm(v) for v in [business["name"]] + business.get("aliases", []) if v}, key=len, reverse=True)
    domain = host_of(business["website"]) if business.get("website") else None
    qmap = {q["id"]: q for q in queries}

    rows, missing = [], []
    for engine in ENGINES:
        for q in queries:
            path = os.path.join(d, "ai_answers", engine, f"{q['id']}.md")
            if not os.path.exists(path):
                missing.append(f"{engine}/{q['id']}")
                continue
            meta, body, links = read_answer(path)
            nb = norm(body)
            mentioned = any(v and re.search(r"\b" + re.escape(v) + r"\b", nb) for v in variants)
            domain_cited = bool(domain and any(host_of(u) == domain for u in links))
            domain_in_text = bool(domain and domain in body.lower())
            items = list_items(body)
            rank = None
            for i, it in enumerate(items, 1):
                if any(v and v in norm(it) for v in variants):
                    rank = i
                    break
            first = min((nb.find(v) for v in variants if v and v in nb), default=-1)
            cands = []
            for it in items:
                c = candidate_name(it)
                if c and not any(v in norm(c) for v in variants) and c not in cands:
                    cands.append(c)
            rows.append({"engine": engine, "qid": q["id"], "kind": q["kind"], "question": q["text"],
                         "asked_at": meta.get("asked_at"), "mode": meta.get("mode"),
                         "mentioned": mentioned, "rank": rank, "list_size": len(items) or None,
                         "first_mention_at": round(first / max(1, len(nb)), 2) if first >= 0 else None,
                         "domain_cited": domain_cited, "domain_in_text": domain_in_text,
                         "links": links[:25], "cited_domains": sorted({host_of(u) for u in links})[:25],
                         "candidates": cands[:12], "words": len(body.split()), "file": os.path.relpath(path, d)})

    save_json(os.path.join(d, "ai_mentions.json"), {"generated": today(), "business": business["name"],
                                                     "variants": variants, "domain": domain, "answers": rows,
                                                     "missing": missing})

    # review sheet for Claude: keep anything already filled in, add rows for new answers
    rpath = os.path.join(d, "ai_review.json")
    review = load_json(rpath, {"instructions": "Fill each row after reading the answer file. accuracy: correct | partly wrong | wrong | n/a. "
                                               "sentiment: positive | neutral | negative | n/a. competitors: businesses the answer recommends, "
                                               "in the order given. excerpt: 1-3 sentences quoted verbatim for the client report.",
                               "answers": []})
    have = {(r["engine"], r["qid"]) for r in review["answers"]}
    for r in rows:
        if (r["engine"], r["qid"]) not in have:
            review["answers"].append({"engine": r["engine"], "qid": r["qid"], "question": r["question"],
                                      "mentioned": r["mentioned"], "competitors": [], "candidates": r["candidates"],
                                      "accuracy": None, "errors": [], "sentiment": None, "excerpt": "", "note": ""})
    save_json(rpath, review)

    hit = [r for r in rows if r["mentioned"]]
    print(f"ai_mentions.json: {len(rows)} answers, business named in {len(hit)}"
          + (f"; missing files: {', '.join(missing)}" if missing else ""))
    for e in ENGINES:
        er = [r for r in rows if r["engine"] == e]
        if er:
            print(f"  {e:8} named {sum(r['mentioned'] for r in er)}/{len(er)}, site cited {sum(r['domain_cited'] for r in er)}")
    todo = sum(1 for r in review["answers"] if r.get("accuracy") is None)
    if todo:
        print(f"ai_review.json: {todo} row(s) to fill in")


if __name__ == "__main__":
    main()
