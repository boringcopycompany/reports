"""Screenshots from the campaign Drive folder -> matched, cropped post thumbnails.
Claude reads each screenshot (who posted it, its numbers, where the video sits);
code does the cropping."""
import io, json, re
import cv2, numpy as np
from services import image_block

READ_TOOL = {
    "name": "read_screens",
    "description": "Report what each screenshot shows.",
    "schema": {"type": "object", "properties": {"screens": {"type": "array", "items": {"type": "object", "properties": {
        "image": {"type": "integer", "description": "Image number as labelled"},
        "is_post": {"type": "boolean", "description": "True if it is a screenshot of a social post / reel / its insights"},
        "handle": {"type": "string", "description": "Account handle or name visible, '' if none"},
        "caption": {"type": "string", "description": "First few words of caption / on-screen text"},
        "views": {"type": "number"}, "likes": {"type": "number"}, "comments": {"type": "number"},
        "media_box": {"type": "array", "items": {"type": "number"}, "description": "[x0,y0,x1,y1] as fractions 0-1 of the image: the rectangle of the post's photo/video itself, excluding app UI, captions and comment panels"},
    }, "required": ["image", "is_post", "media_box"]}}}, "required": ["screens"]},
}

MATCH_TOOL = {
    "name": "match_screens",
    "description": "Match screenshots to posts.",
    "schema": {"type": "object", "properties": {"matches": {"type": "array", "items": {"type": "object", "properties": {
        "image": {"type": "integer"}, "post": {"type": "integer", "description": "Post number, or -1 if none fits"},
        "confidence": {"type": "string", "enum": ["high", "medium", "low"]}}, "required": ["image", "post", "confidence"]}}},
        "required": ["matches"]},
}

SPECIAL = {"bg": re.compile(r"^(bg|background|key ?art|keyart|poster|hero)\b", re.I),
           "logo": re.compile(r"^(logo|client ?logo|brand ?logo)\b", re.I)}


def decode(raw):
    img = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_UNCHANGED)
    return img


def to_jpeg(img, max_side=1100, q=82):
    if img.ndim == 3 and img.shape[2] == 4:
        a = img[:, :, 3:4] / 255.0; img = (img[:, :, :3] * a + 20 * (1 - a)).astype(np.uint8)
    h, w = img.shape[:2]; s = min(1.0, max_side / max(h, w))
    if s < 1: img = cv2.resize(img, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA)
    return cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, q])[1].tobytes()


def classify(files):
    """files: [{id,name,mimeType}] -> (bg_file, logo_file, screenshot_files)"""
    bg = logo = None; shots = []
    for f in files:
        if not str(f.get("mimeType", "")).startswith("image/"): continue
        stem = re.sub(r"\.[a-z0-9]+$", "", f["name"], flags=re.I).strip()
        if SPECIAL["bg"].match(stem) and not bg: bg = f
        elif SPECIAL["logo"].match(stem) and not logo: logo = f
        else: shots.append(f)
    return bg, logo, shots


def read_screens(claude, images):
    """images: [(name, cv2 img)] -> list of readings (one per image, same order)"""
    out = []
    for start in range(0, len(images), 6):
        batch = images[start:start + 6]
        content = []
        for i, (name, img) in enumerate(batch):
            content.append({"type": "text", "text": f"Image {start + i} (file: {name})"})
            content.append(image_block(to_jpeg(img)))
        content.append({"type": "text", "text": "For every image above, report what it shows."})
        res = claude.ask(content, tool=READ_TOOL, max_tokens=3000)
        got = {s["image"]: s for s in res.get("screens", [])}
        for i in range(len(batch)):
            out.append(got.get(start + i, {"image": start + i, "is_post": False, "media_box": [0, 0, 1, 1]}))
    return out


def match(claude, readings, names, posts):
    cand = "\n".join(f"Post {i}: creator={p['name']!r} link={p['link']} followers={p['followers']} views={p['views']} likes={p['likes']} comments={p['comments']}"
                     for i, p in enumerate(posts))
    shots = "\n".join(f"Image {i} (file {names[i]!r}): " + json.dumps({k: r.get(k) for k in ["is_post", "handle", "caption", "views", "likes", "comments"]})
                      for i, r in enumerate(readings))
    prompt = ("Match each screenshot to the campaign post it shows. Use the handle/name, file name and the numbers "
              "(numbers on screenshots may be rounded, e.g. 8.6M, or taken at a slightly different time). "
              "A post can only be used once. If nothing fits, use -1.\n\nPOSTS\n" + cand + "\n\nSCREENSHOTS\n" + shots)
    res = claude.ask(prompt, tool=MATCH_TOOL, max_tokens=3000)
    used = set(); out = {}
    for m in res.get("matches", []):
        if m["post"] < 0 or m["post"] >= len(posts) or m["post"] in used or m["confidence"] == "low": continue
        used.add(m["post"]); out[m["image"]] = m["post"]
    return out  # image index -> post index


def crop_thumb(img, box, tw=640, th=800):
    if img.ndim == 3 and img.shape[2] == 4: img = img[:, :, :3]
    h, w = img.shape[:2]
    x0, y0, x1, y1 = [max(0.0, min(1.0, float(v))) for v in (box or [0, 0, 1, 1])[:4]]
    if x1 - x0 < 0.15 or y1 - y0 < 0.15: x0, y0, x1, y1 = 0, 0, 1, 1
    X0, Y0, X1, Y1 = int(x0 * w), int(y0 * h), int(x1 * w), int(y1 * h)
    bw, bh = X1 - X0, Y1 - Y0
    # largest 4:5 window inside the media box, centred (slightly above centre for faces)
    win_w = min(bw, int(bh * 4 / 5)); win_h = int(win_w * 5 / 4)
    cx = X0 + bw // 2; cy = Y0 + int(bh * 0.45)
    xx = max(X0, min(cx - win_w // 2, X1 - win_w)); yy = max(Y0, min(cy - win_h // 2, Y1 - win_h))
    cr = img[yy:yy + win_h, xx:xx + win_w]
    return cv2.resize(cr, (tw, th), interpolation=cv2.INTER_AREA)
