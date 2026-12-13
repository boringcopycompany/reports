"""BCCo report builder. Runs on GitHub Actions every few minutes:
asks the portal for work, builds / revises / publishes reports, commits the pages."""
import base64, copy, glob, json, os, re, secrets, shutil, subprocess, sys, time, traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from services import Portal, Claude

if __name__ == "__main__" and "--peek" in sys.argv:  # quick check before the heavy tools are installed
    n = Portal().call("bPeek")["count"]
    print("work waiting:", n, flush=True)
    with open(os.environ.get("GITHUB_OUTPUT", "/dev/null"), "a") as f: f.write(f"work={'yes' if n else 'no'}\n")
    sys.exit(0)

import cv2, numpy as np
import sheetdata as sd
import screens as sc
import writer
from render import render, SITE, fm
from og import make_og

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
ASSETS = os.path.join(ROOT, "assets", "v1")
DEFAULT_OPTIONS = {"top_n": 20, "show_mix": True, "show_gallery": True, "show_tracker": True, "show_paid_foc_split": True}


def log(*a): print(time.strftime("%H:%M:%S"), *a, flush=True)
def jload(p, d=None):
    try: return json.load(open(p))
    except Exception: return d
def jsave(p, o):
    os.makedirs(os.path.dirname(p), exist_ok=True); json.dump(o, open(p, "w"), indent=1, ensure_ascii=False)
def ddir(rid): return os.path.join(ROOT, "data", rid)
def keyname(name): return re.sub(r"[^a-z0-9]+", "-", re.sub(r"\.[a-z0-9]+$", "", name.lower())).strip("-")[:40] or "img"


def git(*args):
    return subprocess.run(["git", "-C", ROOT] + list(args), capture_output=True, text=True)


def commit(msg):
    git("add", "-A")
    if git("diff", "--cached", "--quiet").returncode == 0: return
    git("-c", "user.name=BCCo Report Builder", "-c", "user.email=connect@boringcopycompany.com", "commit", "-qm", msg)
    for _ in range(3):
        if git("push", "-q", "origin", "HEAD:main").returncode == 0: break
        git("pull", "-q", "--rebase", "origin", "main"); time.sleep(3)
    # ask GitHub Pages to publish the new commit
    subprocess.run(["gh", "api", "-X", "POST", f"repos/{os.environ.get('GITHUB_REPOSITORY','boringcopycompany/reports')}/pages/builds"],
                   capture_output=True, text=True)


def sync_assets():
    os.makedirs(ASSETS, exist_ok=True)
    src = os.path.join(ROOT, "builder", "assets")
    for f in os.listdir(src):
        if f == "bcco_og.png": continue
        shutil.copy(os.path.join(src, f), os.path.join(ASSETS, f))


# ---------------- reading the sources ----------------
def fetch_file(portal, f):
    r = portal.call("bFile", id=f["id"])
    return base64.b64decode(r["b64"])


def read_sources(portal, claude, job, prev_source=None):
    rid = job["id"]; d = ddir(rid)
    log("reading sheet"); sheet = portal.call("bSheet", url=job["sheetUrl"])
    mapping = sd.map_sheet(claude, sheet, job.get("notes", ""))
    posts = sd.extract_posts(sheet, mapping)
    if not posts: raise RuntimeError("Couldn't find any posts in the sheet. Check the tabs have a header row with creator, link and views columns.")
    for tm in mapping["tabs"]:
        tm["has_followers"] = any(p["followers"] for p in posts if p["tab"] == tm["name"])
    src = {"sheet_title": sheet.get("title"), "mapping": mapping, "posts": posts, "shots": [], "matches": {},
           "has_bg": False, "has_logo": False}
    folder = job.get("folderUrl")
    if folder:
        log("reading folder"); files = portal.call("bFolder", url=folder)
        bg, logo, shots = sc.classify(files)
        if bg:
            img = sc.decode(fetch_file(portal, bg))
            if img is not None:
                cv2.imwrite(os.path.join(d, "bg.jpg"), cv2.imdecode(np.frombuffer(sc.to_jpeg(img, 1920, 84), np.uint8), 1)); src["has_bg"] = True
        if logo:
            raw = fetch_file(portal, logo); img = sc.decode(raw)
            if img is not None:
                cv2.imwrite(os.path.join(d, "logo.png"), img); src["has_logo"] = True
        shots = shots[:40]; imgs = []
        for f in shots:
            try:
                img = sc.decode(fetch_file(portal, f))
                if img is not None: imgs.append((f["name"], img))
            except Exception as e: log("skip", f["name"], e)
        if imgs:
            log("reading", len(imgs), "screenshots")
            readings = sc.read_screens(claude, imgs)
            os.makedirs(os.path.join(d, "img"), exist_ok=True)
            for (name, img), r in zip(imgs, readings):
                if not r.get("is_post"): continue
                k = keyname(name); n = 2
                while any(s["key"] == k for s in src["shots"]): k = keyname(name) + f"-{n}"; n += 1
                cv2.imwrite(os.path.join(d, "img", k + ".jpg"), sc.crop_thumb(img, r.get("media_box")), [cv2.IMWRITE_JPEG_QUALITY, 82])
                src["shots"].append({"key": k, "name": name, "reading": {x: r.get(x) for x in ["handle", "caption", "views", "likes", "comments"]}})
            # candidates: the top 40 posts by views
            sd.compute(posts, sd.default_rules(mapping))
            cands = sd.top_posts(posts, 40)
            if src["shots"]:
                log("matching screenshots")
                m = sc.match(claude, [dict(s["reading"], is_post=True) for s in src["shots"]], [s["name"] for s in src["shots"]], cands)
                for img_i, post_i in m.items():
                    src["matches"][sd.norm_link(cands[post_i]["link"]) or cands[post_i]["name"]] = src["shots"][img_i]["key"]
    return src


# ---------------- computing + rendering ----------------
def build_data(spec, src):
    rules = spec.get("tier_rules") or sd.default_rules(src["mapping"])
    tot, tiers = sd.compute(src["posts"], rules, spec.get("exclude_links") or [])
    top = sd.top_posts(src["posts"], int(spec.get("options", {}).get("top_n", 20)), spec.get("exclude_links") or [])
    by_name = {s["name"]: s["key"] for s in src.get("shots", [])}
    ov = {sd.norm_link(k): v for k, v in (spec.get("thumb_overrides") or {}).items()}
    thumbs = {}
    for p in top:
        nl = sd.norm_link(p["link"]) or p["name"]
        key = None
        if nl in ov: key = by_name.get(ov[nl]) or (ov[nl] if ov[nl] in by_name.values() else None)
        else: key = src.get("matches", {}).get(nl)
        if key and os.path.exists(os.path.join(ddir(spec["id"]), "img", key + ".jpg")) and key not in thumbs:
            p["thumb"] = key; thumbs[key] = p["link"]
        else: p["thumb"] = None
    return {"tot": tot, "tiers": tiers, "top": top, "thumbs": thumbs}


def write_site(spec, src, data, outdir, url, draft):
    if os.path.exists(outdir): shutil.rmtree(outdir)
    os.makedirs(os.path.join(outdir, "thumbs"))
    d = ddir(spec["id"])
    for k in data["thumbs"]: shutil.copy(os.path.join(d, "img", k + ".jpg"), os.path.join(outdir, "thumbs", k + ".jpg"))
    for f in ["bg.jpg", "logo.png"]:
        if os.path.exists(os.path.join(d, f)): shutil.copy(os.path.join(d, f), os.path.join(outdir, f))
    spec["has_bg"] = src.get("has_bg"); spec["has_logo"] = src.get("has_logo")
    open(os.path.join(outdir, "index.html"), "w").write(render(spec, data, url, draft))
    make_og(spec, data["tot"], len(data["tiers"]), os.path.join(d, "bg.jpg") if spec["has_bg"] else None,
            os.path.join(d, "logo.png") if spec["has_logo"] else None, os.path.join(outdir, "og.jpg"))


def qa(rel_dir):
    """Open the page in a real browser and make sure it renders without errors."""
    from playwright.sync_api import sync_playwright
    errs = []
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1280, "height": 900})
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(f"http://127.0.0.1:8765/{rel_dir}/index.html", wait_until="load"); pg.wait_for_timeout(800)
        for y in range(0, 9000, 700): pg.evaluate(f"window.scrollTo(0,{y})"); pg.wait_for_timeout(60)
        rows = pg.evaluate("document.querySelectorAll('#tCat tbody tr').length")
        pg.screenshot(path=os.path.join(ROOT, rel_dir, "_qa.png"), full_page=False)
        b.close()
    os.remove(os.path.join(ROOT, rel_dir, "_qa.png"))
    if errs: raise RuntimeError("Page error: " + errs[0][:200])
    if rows < 2: raise RuntimeError("Tier table came out empty.")


def draft_url(spec): return f"{SITE}/drafts/{spec['slug']}-{spec['draft_key']}/"
def draft_dir(spec): return f"drafts/{spec['slug']}-{spec['draft_key']}"


def save_version(spec, note):
    d = ddir(spec["id"])
    spec["version"] = int(spec.get("version", 0)) + 1
    spec.setdefault("history", []).append({"v": spec["version"], "note": note, "at": time.strftime("%Y-%m-%d %H:%M")})
    jsave(os.path.join(d, "spec.json"), spec)
    snap = {k: v for k, v in spec.items() if k != "history"}
    jsave(os.path.join(d, "versions", f"v{spec['version']}.json"), snap)


def publish_draft(spec, src, note):
    data = build_data(spec, src)
    save_version(spec, note)
    write_site(spec, src, data, os.path.join(ROOT, draft_dir(spec)), draft_url(spec), True)
    qa(draft_dir(spec))
    return data


# ---------------- jobs ----------------
def job_build(portal, claude, job, refresh=False):
    rid = job["id"]; d = ddir(rid); os.makedirs(d, exist_ok=True)
    old = jload(os.path.join(d, "spec.json"))
    portal.call("bStatus", id=rid, status="building", message="Reading the sheet and screenshots…")
    src = read_sources(portal, claude, job)
    jsave(os.path.join(d, "source.json"), src)
    m = src["mapping"]
    if old and refresh:
        spec = old
    else:
        spec = {"id": rid, "slug": job["slug"], "brand": job.get("brand") or m["brand"], "campaign": job.get("campaign") or m["campaign"],
                "campaign_type": m.get("campaign_type", "Campaign"), "tracker_url": job.get("sheetUrl"),
                "options": dict(DEFAULT_OPTIONS), "tier_rules": sd.default_rules(m), "short_names": {},
                "exclude_links": [], "thumb_overrides": {}, "custom_css": "", "client_word": job.get("brand") or m["brand"],
                "draft_key": (old or {}).get("draft_key") or secrets.token_hex(4), "version": (old or {}).get("version", 0),
                "history": (old or {}).get("history", [])}
    data = build_data(spec, src)
    portal.call("bStatus", id=rid, status="building", message="Writing the report…")
    if not (old and refresh):
        spec["copy"] = writer.write_copy(claude, spec, data["tot"], data["tiers"], data["top"], job.get("notes", ""))
    warn = sd.crosscheck(data["tot"], m.get("overview_totals"))
    data = publish_draft(spec, src, "Rebuilt from the sheet" if refresh else "First draft")
    commit(f"{spec['slug']}: v{spec['version']} ({'refresh' if refresh else 'first draft'})")
    t = data["tot"]
    msg = (f"{len(data['thumbs'])} of {len(data['top'])} top posts have thumbnails." +
           (" Check: " + "; ".join(warn) if warn else "") + (" Sheet notes: " + m["notes"] if m.get("notes") else ""))
    portal.call("bDone", id=rid, status="draft", draftUrl=draft_url(spec), version=spec["version"],
                headline=spec["copy"].get("headline") or f"{fm(t['views'])} views · {t['posts']} posts · {fm(t['eng'])} engagements",
                brand=spec["brand"], campaign=spec["campaign"], message=msg)


def job_comment(portal, claude, c):
    rid = c["reportId"]; d = ddir(rid)
    spec = jload(os.path.join(d, "spec.json")); src = jload(os.path.join(d, "source.json"))
    if not spec: raise RuntimeError("This report hasn't been built yet.")
    portal.call("bComment", id=c["id"], status="working", reply="")
    data = build_data(spec, src)
    tabs = [t for t in src["mapping"]["tabs"] if t.get("kind") == "posts"]
    res = writer.revise(claude, spec, data["tot"], data["tiers"], data["top"], tabs, c["text"],
                        c.get("history", []), [s["name"] for s in src.get("shots", [])])
    changed = False
    if res.get("rescan_screens"):
        job = dict(c["report"], id=rid)
        src = read_sources(portal, claude, job); jsave(os.path.join(d, "source.json"), src); changed = True
    for k in ["tier_rules", "short_names", "exclude_links", "thumb_overrides", "tracker_url", "client_word", "custom_css"]:
        if k in res and res[k] is not None and res[k] != spec.get(k): spec[k] = res[k]; changed = True
    for k in ["copy", "options"]:
        if res.get(k):
            spec.setdefault(k, {}).update(res[k]); changed = True
    if changed:
        publish_draft(spec, src, "Comment: " + c["text"][:80])
        commit(f"{spec['slug']}: v{spec['version']} (comment)")
    portal.call("bComment", id=c["id"], status="done", reply=res.get("reply", "Done."),
                version=spec["version"] if changed else 0, draftUrl=draft_url(spec), reportId=rid,
                headline=spec["copy"].get("headline", ""))


def job_restore(portal, a):
    rid = a["id"]; d = ddir(rid)
    spec = jload(os.path.join(d, "spec.json")); src = jload(os.path.join(d, "source.json"))
    old = jload(os.path.join(d, "versions", f"v{int(a['version'])}.json"))
    if not old: raise RuntimeError(f"Version {a['version']} not found.")
    hist = spec.get("history", []); cur = spec["version"]
    spec = dict(old, history=hist, version=cur, draft_key=spec["draft_key"], slug=spec["slug"])
    publish_draft(spec, src, f"Restored version {a['version']}")
    commit(f"{spec['slug']}: v{spec['version']} (restore v{a['version']})")
    portal.call("bDone", id=rid, status=a.get("returnStatus") or "draft", draftUrl=draft_url(spec), version=spec["version"],
                headline=spec["copy"].get("headline", ""), message=f"Restored version {a['version']} as v{spec['version']}.")


def job_publish(portal, a):
    rid = a["id"]; d = ddir(rid)
    spec = jload(os.path.join(d, "spec.json")); src = jload(os.path.join(d, "source.json"))
    slug = spec["slug"]; url = f"{SITE}/{slug}/"
    data = build_data(spec, src)
    write_site(spec, src, data, os.path.join(ROOT, slug), url, False)
    qa(slug)
    commit(f"{slug}: publish v{spec['version']}")
    portal.call("bPublished", id=rid, liveUrl=url, liveVersion=spec["version"], headline=spec["copy"].get("headline", ""))


def main():
    portal = Portal()
    q = portal.call("bQueue")
    n = sum(len(q.get(k, [])) for k in ["builds", "actions", "comments"])
    if not n: log("nothing to do"); return
    sync_assets()
    srv = subprocess.Popen([sys.executable, "-m", "http.server", "8765", "-d", ROOT], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    claude = Claude()
    try:
        for job in q.get("builds", []):
            try: log("build", job["slug"]); job_build(portal, claude, job, refresh=bool(job.get("refresh")))
            except Exception as e:
                traceback.print_exc(); portal.call("bStatus", id=job["id"], status="error", message=str(e)[:400])
        for a in q.get("actions", []):
            try:
                log(a["type"], a["id"])
                if a["type"] == "publish": job_publish(portal, a)
                elif a["type"] == "restore": job_restore(portal, a)
            except Exception as e:
                traceback.print_exc(); portal.call("bStatus", id=a["id"], status=a.get("returnStatus") or "draft", message="Couldn't " + a["type"] + ": " + str(e)[:300])
        for c in q.get("comments", []):
            try: log("comment", c["id"]); job_comment(portal, claude, c)
            except Exception as e:
                traceback.print_exc(); portal.call("bComment", id=c["id"], status="error", reply="Couldn't apply this: " + str(e)[:300])
    finally:
        srv.terminate()
        commit("builder: housekeeping")
        log("Claude usage (tokens):", claude.usage)


if __name__ == "__main__":
    main()
