"""Claude writes the report copy, and turns team comments into concrete edits."""
import json
from render import fm

HOUSE = """You write client-facing campaign performance reports for Boring Copy Company (BCCo), an Indian creative and social-media agency.
Voice: confident, crisp, factual, premium. Short sentences. No hype words (no 'massive', 'insane', 'phenomenal'), no emojis, no exclamation marks.
Use ONLY the numbers given to you; round like 58.25M / 3.9M / 390K. Never invent results, audiences or outcomes.
Fields marked HTML may use <b>...</b> for 1-3 key figures and &mdash; / &rsquo; entities; nothing else."""

COPY_FIELDS = {
    "title": "Browser/link title, e.g. 'Dhai Chaal — Advocacy Campaign Report'",
    "kicker": "2-3 word tag next to the logos, e.g. 'Advocacy Report'",
    "h1": "Big headline line 1 — usually the campaign/property name",
    "h1_em": "Headline line 2 in italics — the campaign type, e.g. 'Advocacy Campaign'",
    "sub": "HTML. One sentence (max 40 words): what the push was, for which brand, posts and tiers",
    "cpv_h3": "One line, e.g. '58.25M views across the advocacy push.'",
    "cpv_p": "HTML. 1-2 sentences summarising scale: posts, tiers, engagements, reach, shares",
    "tier_desc": "1-2 sentences on which tiers drove views and which engaged best (use the tier table)",
    "mix_desc": "HTML. 1-2 sentences on the likes/shares/saves/comments mix",
    "top_desc": "One sentence introducing the top posts",
    "gallery_desc": "One short sentence introducing the gallery of top creative",
    "footer_note": "One sentence, e.g. '<Campaign> campaign report — prepared for <Brand>. All figures from live post tracking.'",
    "og_desc": "Plain text, max 160 chars, for link previews: views, posts, engagements, reach, 'By Boring Copy Company × <Brand>.'",
    "headline": "Plain text for the reports list card, e.g. '58.25M views · 415 posts · 3.9M engagements'",
}
COPY_TOOL = {"name": "write_copy", "description": "Write the report copy.",
             "schema": {"type": "object", "properties": {k: {"type": "string", "description": v} for k, v in COPY_FIELDS.items()},
                        "required": list(COPY_FIELDS)}}


def facts(spec, tot, tiers, top):
    lines = [f"Brand: {spec['brand']}", f"Campaign: {spec['campaign']} ({spec.get('campaign_type','')})",
             f"Totals: views {tot['views']:,} ({fm(tot['views'])}), reach {tot['reach']:,}, engagements {tot['eng']:,} "
             f"(likes {tot['likes']:,}, comments {tot['comments']:,}, shares {tot['shares']:,}, saves {tot['saves']:,}), "
             f"posts {tot['posts']} (paid {tot['paid']}, FOC {tot['foc']}), overall ER {tot['er']}%",
             "Tiers (by views):"]
    for c in tiers:
        lines.append(f"- {c['label']}: {c['deliv']} posts (FOC {c['foc']}), views {c['views']:,}, eng {c['eng']:,}, ER {c['er']}%")
    lines.append("Top posts:")
    for i, p in enumerate(top[:8]):
        lines.append(f"{i+1}. {p['name']} ({p['cat']}): {p['views']:,} views, ER {p['er']}%")
    return "\n".join(lines)


def write_copy(claude, spec, tot, tiers, top, notes=""):
    prompt = facts(spec, tot, tiers, top) + ("\n\nNotes from the BCCo team: " + notes if notes else "") + \
        "\n\nWrite every field of the report copy."
    return claude.ask(prompt, system=HOUSE, tool=COPY_TOOL, max_tokens=3000)


REVISE_TOOL = {
    "name": "revise_report",
    "description": "Apply a teammate's comment to the report.",
    "schema": {"type": "object", "properties": {
        "reply": {"type": "string", "description": "Short reply to the teammate (1-3 sentences): what you changed, or why you could not. Plain text."},
        "copy": {"type": "object", "description": "Only the copy fields to change, with their full new text",
                 "properties": {k: {"type": "string"} for k in COPY_FIELDS}},
        "options": {"type": "object", "description": "Only options to change", "properties": {
            "top_n": {"type": "integer"}, "show_mix": {"type": "boolean"}, "show_gallery": {"type": "boolean"},
            "show_tracker": {"type": "boolean"}, "show_paid_foc_split": {"type": "boolean"}}},
        "tier_rules": {"type": "array", "description": "FULL replacement list of tier rules (omit to keep). Checked top to bottom; first match wins. Each: {tab, tier, min?, max?} where min/max are follower counts (min inclusive, max exclusive).",
                       "items": {"type": "object", "properties": {"tab": {"type": "string"}, "tier": {"type": "string"},
                                                                  "min": {"type": "number"}, "max": {"type": "number"}}, "required": ["tab", "tier"]}},
        "short_names": {"type": "object", "description": "FULL replacement map of tier label -> shorter label for the chart axis and post captions (omit to keep)"},
        "exclude_links": {"type": "array", "items": {"type": "string"}, "description": "FULL replacement list of post links to leave out of the report (omit to keep)"},
        "thumb_overrides": {"type": "object", "description": "FULL replacement map of post link -> screenshot file name to use as its thumbnail; use '' to remove a thumbnail (omit to keep)"},
        "tracker_url": {"type": "string"},
        "client_word": {"type": "string", "description": "Text used for the client's name in the logo lockup when there is no logo image"},
        "custom_css": {"type": "string", "description": "FULL replacement of extra CSS (omit to keep). Use for visual tweaks: sizes, spacing, colours, hiding elements."},
        "rescan_screens": {"type": "boolean", "description": "True to re-read the Drive folder (e.g. new screenshots, a new logo or background were added)"},
    }, "required": ["reply"]},
}

CSS_GUIDE = """Page structure for custom_css:
.hero (top section) > .herobg (background image) .herofade (dark overlay) .wrap > .lockup (logos row: .brandlogo.client / .clientword (client), .lx (×), .brandlogo.bcco (BCCo logo, height 58px), .lkr (kicker)) h1 (em = line 2) .sub .meta .trkrow
#summary .kpis > .kpi (.num .lab .note .split) ; .cpv (.big .side h3 p)
#category .sdesc #cViews(chart) #tCat(table)  ; #mix ; #top #tViews (.pthumb img = thumbnails 38x50) ; #gallery .ggrid .gcell
.foot .flock (footer logos: .brandlogo.bccofull height 66px) .fbrand
Colours: --gold #E7A935, --gold-soft #F5C76A, --ink #0A0B12 background, --cream text."""


def revise(claude, spec, tot, tiers, top, tabs, comment, history, screens):
    state = {k: spec.get(k) for k in ["copy", "options", "tier_rules", "short_names", "exclude_links", "thumb_overrides",
                                      "tracker_url", "client_word", "custom_css"]}
    prompt = (
        "CURRENT REPORT\n" + facts(spec, tot, tiers, top) +
        "\n\nTop posts on the page (rank, creator, tier, link, views, has thumbnail):\n" +
        "\n".join(f"{i+1}. {p['name']} | {p['cat']} | {p['link']} | {p['views']:,} | {'yes' if p.get('thumb') else 'no'}" for i, p in enumerate(top)) +
        "\n\nSheet tabs (name, default tier, FOC?, has follower counts):\n" +
        "\n".join(f"- {t['name']} | {t.get('tier')} | {'FOC' if t.get('foc') else 'paid'} | {'yes' if t.get('has_followers') else 'no'}" for t in tabs) +
        "\n\nScreenshots in the Drive folder: " + ", ".join(screens or []) +
        "\n\nEDITABLE STATE\n" + json.dumps(state, ensure_ascii=False, indent=1) +
        "\n\n" + CSS_GUIDE +
        ("\n\nEARLIER COMMENTS\n" + "\n".join(f"- {h['text']} -> {h.get('reply','')}" for h in history[-8:]) if history else "") +
        "\n\nNEW COMMENT FROM THE BCCo TEAM\n" + comment +
        "\n\nMake exactly the change asked, nothing more. Numbers come from the sheet and cannot be typed in by hand: "
        "if the comment asks for a number change, explain that the sheet must be corrected (the report can then be rebuilt). "
        "When tiers change, also update any copy that mentions tier names or the number of tiers.")
    return claude.ask(prompt, system=HOUSE, tool=REVISE_TOOL, max_tokens=6000)
