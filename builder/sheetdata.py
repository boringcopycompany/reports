"""Turn a campaign Google Sheet into posts, tiers and totals.
Claude only decides which columns mean what; every number is computed here in code."""
import json, re

MAP_TOOL = {
    "name": "map_sheet",
    "description": "Describe how to read each tab of a campaign tracking sheet.",
    "schema": {
        "type": "object",
        "properties": {
            "brand": {"type": "string", "description": "Client brand as it should appear on the report, e.g. JioHotstar"},
            "campaign": {"type": "string", "description": "Campaign / property name, e.g. Dhai Chaal"},
            "campaign_type": {"type": "string", "description": "Short label like 'Advocacy Campaign', 'Influencer Campaign', 'Launch Campaign'"},
            "tabs": {"type": "array", "items": {"type": "object", "properties": {
                "name": {"type": "string"},
                "kind": {"type": "string", "enum": ["posts", "overview", "ignore"]},
                "tier": {"type": "string", "description": "Creator tier these posts count towards on the report. FOC tabs use the SAME tier name as their paid equivalent (e.g. 'Gen Z Edit Pages (FOC)' -> 'Gen Z Culture & Edit Pages'). Plural, title case, e.g. 'Micro Creators'."},
                "foc": {"type": "boolean", "description": "True if this tab lists free-of-cost (FOC / barter / bonus) deliverables"},
                "header_row": {"type": "integer", "description": "0-based index of the header row"},
                "columns": {"type": "object", "description": "0-based column index for each field, or -1 if absent",
                    "properties": {k: {"type": "integer"} for k in
                        ["creator", "profile_link", "followers", "post_link", "date", "likes", "comments", "shares", "saves", "views", "reach"]},
                    "required": ["creator", "post_link", "views"]},
                "followers_split": {"type": "array", "description": "Only for tabs that mix tiers (e.g. a combined 'Micro & Nano' tab): send each post to a tier by follower count. Use the same tier names as the dedicated tabs. Use [] otherwise.",
                    "items": {"type": "object", "properties": {"min": {"type": "number"}, "max": {"type": "number"}, "tier": {"type": "string"}}, "required": ["tier"]}},
            }, "required": ["name", "kind"]}},
            "overview_totals": {"type": "object", "description": "Campaign totals as printed on an overview tab, if one exists (numbers, 0 if absent). Used only to cross-check.",
                "properties": {k: {"type": "number"} for k in ["posts", "views", "reach", "likes", "comments", "shares", "saves"]}},
            "notes": {"type": "string", "description": "Anything odd about the sheet worth flagging to the team (merged cells, missing metrics, duplicate rows)."},
        },
        "required": ["brand", "campaign", "campaign_type", "tabs"],
    },
}

SYSTEM = """You read influencer-campaign tracking sheets for Boring Copy Company (BCCo), an Indian creative & social agency.
House rules for tiers on reports:
- Free-of-cost (FOC) deliverables are merged into their real tier, never shown as a separate tier. Mark the tab foc=true and give it the paid tier's name.
- A combined tab such as 'Micro & Nano' is split by follower count: Nano = under 10,000 followers, Micro = 10,000 to 99,999, Macro = 100,000 to 999,999 (use whatever tier names the dedicated tabs use).
- Keep KOL / celebrity, review & recommendation pages, meme pages, edit pages etc. as their own tiers.
Map columns precisely. If a metric column is missing, use -1."""


def num(v):
    """'1,088,730' / '8.6M' / '601K' / '1.2 L' / '' -> float"""
    if v is None: return 0.0
    if isinstance(v, (int, float)): return float(v)
    s = str(v).strip().lower().replace(",", "").replace("₹", "")
    if not s or s in ("-", "—", "na", "n/a", "nil"): return 0.0
    m = re.match(r"^(-?\d+(?:\.\d+)?)\s*(k|m|mn|l|lac|lakh|lakhs|cr|crore|b)?\b", s)
    if not m: return 0.0
    n = float(m.group(1)); u = m.group(2) or ""
    mult = {"k": 1e3, "m": 1e6, "mn": 1e6, "l": 1e5, "lac": 1e5, "lakh": 1e5, "lakhs": 1e5, "cr": 1e7, "crore": 1e7, "b": 1e9}.get(u, 1)
    return n * mult


def norm_link(u):
    u = (u or "").strip()
    u = re.sub(r"\?.*$", "", u)
    return u.rstrip("/").lower()


def map_sheet(claude, sheet, request_notes=""):
    parts = []
    for t in sheet["tabs"]:
        vals = t["values"]
        head = vals[:8]
        parts.append(f"### Tab: {t['name']}  ({len(vals)} rows)\n" +
                     "\n".join(f"r{i}: " + json.dumps([str(c)[:60] for c in row]) for i, row in enumerate(head)))
    prompt = ("Sheet title: " + sheet.get("title", "") + "\n\n" + "\n\n".join(parts) +
              ("\n\nNotes from the BCCo team: " + request_notes if request_notes else ""))
    return claude.ask(prompt, system=SYSTEM, tool=MAP_TOOL, max_tokens=6000)


def extract_posts(sheet, mapping):
    tabs = {t["name"]: t["values"] for t in sheet["tabs"]}
    posts = []
    for tm in mapping["tabs"]:
        if tm.get("kind") != "posts" or tm["name"] not in tabs: continue
        cols = tm.get("columns", {}); hr = int(tm.get("header_row", 0))
        def g(row, key):
            i = cols.get(key, -1)
            return row[i] if (i is not None and 0 <= i < len(row)) else ""
        for row in tabs[tm["name"]][hr + 1:]:
            creator = str(g(row, "creator")).strip(); link = str(g(row, "post_link")).strip()
            if not creator and not link: continue
            if re.search(r"\btotal\b", creator.lower()): continue
            p = {"tab": tm["name"], "foc": bool(tm.get("foc")), "creator": creator, "link": link,
                 "profile": str(g(row, "profile_link")).strip(), "followers": num(g(row, "followers")),
                 "date": str(g(row, "date")).strip()}
            for k in ["likes", "comments", "shares", "saves", "views", "reach"]:
                p[k] = num(g(row, k))
            posts.append(p)
    return posts


def default_rules(mapping):
    """Tier rules, checked top to bottom: {tab, min?, max?, tier}."""
    rules = []
    for tm in mapping["tabs"]:
        if tm.get("kind") != "posts": continue
        for s in tm.get("followers_split") or []:
            r = {"tab": tm["name"], "tier": s["tier"]}
            if s.get("min") is not None: r["min"] = s["min"]
            if s.get("max") is not None: r["max"] = s["max"]
            rules.append(r)
        rules.append({"tab": tm["name"], "tier": tm.get("tier") or tm["name"]})
    return rules


def tier_of(p, rules):
    for r in rules:
        if r.get("tab") not in (None, "*", p["tab"]): continue
        if "min" in r and p["followers"] < r["min"]: continue
        if "max" in r and p["followers"] >= r["max"]: continue
        return r["tier"]
    return p["tab"]


def compute(posts, rules, exclude_links=()):
    ex = {norm_link(l) for l in exclude_links}
    K = ["likes", "comments", "shares", "saves", "views", "reach"]
    tiers = {}; tot = {k: 0 for k in K}; tot.update(posts=0, paid=0, foc=0)
    for p in posts:
        if norm_link(p["link"]) in ex and p["link"]: continue
        t = tier_of(p, rules); p["tier"] = t
        c = tiers.setdefault(t, {"label": t, "deliv": 0, "foc": 0, **{k: 0 for k in K}})
        c["deliv"] += 1; c["foc"] += 1 if p["foc"] else 0
        tot["posts"] += 1; tot["foc" if p["foc"] else "paid"] += 1
        for k in K:
            c[k] += p[k]; tot[k] += p[k]
    for c in list(tiers.values()) + [tot]:
        c["eng"] = c["likes"] + c["comments"] + c["shares"] + c["saves"]
        c["er"] = round(100 * c["eng"] / c["views"], 2) if c["views"] else 0
        for k in K + ["eng"]: c[k] = int(round(c[k]))
    return tot, sorted(tiers.values(), key=lambda c: -c["views"])


def top_posts(posts, n=20, exclude_links=()):
    ex = {norm_link(l) for l in exclude_links}
    best = {}
    for p in posts:
        key = norm_link(p["link"]) or ("row:" + p["creator"] + str(p["views"]))
        if key in ex or not p["views"]: continue
        if key not in best or p["views"] > best[key]["views"]: best[key] = p
    out = sorted(best.values(), key=lambda p: -p["views"])[:n]
    res = []
    for p in out:
        eng = p["likes"] + p["comments"] + p["shares"] + p["saves"]
        res.append({"name": p["creator"], "cat": p.get("tier", p["tab"]), "link": p["link"], "followers": int(p["followers"]),
                    "views": int(p["views"]), "likes": int(p["likes"]), "comments": int(p["comments"]),
                    "shares": int(p["shares"]), "saves": int(p["saves"]),
                    "er": round(100 * eng / p["views"], 2) if p["views"] else 0})
    return res


def crosscheck(tot, overview):
    warn = []
    for k in ["views", "likes", "reach", "posts"]:
        o = (overview or {}).get(k) or 0
        if o and abs(tot[k] - o) / o > 0.01:
            warn.append(f"{k}: sheet overview says {int(o):,}, rows add up to {tot[k]:,}")
    return warn
