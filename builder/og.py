"""1200x630 link-preview image: report card on the left, campaign key art fading in on the right."""
import cairocffi as cairo, cv2, numpy as np, os
from render import fm

W, H = 1200, 630
HERE = os.path.dirname(os.path.abspath(__file__))


def cairo_img(bgra):
    a = bgra[:, :, 3:4].astype(np.float32) / 255.0
    pm = bgra.copy()
    for ch in range(3): pm[:, :, ch] = (bgra[:, :, ch] * a[:, :, 0]).astype("uint8")
    buf = bytearray(np.ascontiguousarray(pm).tobytes())
    return cairo.ImageSurface.create_for_data(buf, cairo.FORMAT_ARGB32, bgra.shape[1], bgra.shape[0])


def with_alpha(img):
    if img.ndim == 2: img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGRA)
    elif img.shape[2] == 3: img = cv2.cvtColor(img, cv2.COLOR_BGR2BGRA)
    return img


def trim(img):
    a = img[:, :, 3] > 20
    ys, xs = np.where(a)
    return img[ys.min():ys.max() + 1, xs.min():xs.max() + 1] if len(xs) else img


def make_og(spec, tot, n_tiers, bg_path, logo_path, out_path):
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H); cx = cairo.Context(surf)
    g = cairo.LinearGradient(0, 0, W, H)
    g.add_color_stop_rgb(0, 0.035, 0.045, 0.085); g.add_color_stop_rgb(1, 0.06, 0.075, 0.14)
    cx.set_source(g); cx.paint()
    rg = cairo.RadialGradient(260, 210, 0, 260, 210, 620)
    rg.add_color_stop_rgba(0, 0.90, 0.66, 0.20, 0.14); rg.add_color_stop_rgba(1, 0, 0, 0, 0)
    cx.set_source(rg); cx.paint()

    if bg_path and os.path.exists(bg_path):
        po = cv2.imread(bg_path)
        sc = H / po.shape[0]; po = cv2.resize(po, (max(W - 700, int(po.shape[1] * sc)), H), interpolation=cv2.INTER_AREA)
        cw = W - 700; x0 = max(0, (po.shape[1] - cw) // 2); crop = po[:, x0:x0 + cw]
        a = np.ones((H, crop.shape[1]), np.float32); ramp = 170
        a[:, :ramp] = np.linspace(0, 1, ramp)[None, :]; a *= 0.92
        cx.set_source_surface(cairo_img(np.dstack([crop, (a * 255).astype("uint8")])), 700, 0); cx.paint()
        vg = cairo.LinearGradient(0, 0, 0, H)
        vg.add_color_stop_rgba(0, 0.035, 0.045, 0.085, 0.35); vg.add_color_stop_rgba(0.25, 0, 0, 0, 0)
        vg.add_color_stop_rgba(0.8, 0, 0, 0, 0); vg.add_color_stop_rgba(1, 0.035, 0.045, 0.085, 0.45)
        cx.set_source(vg); cx.rectangle(700, 0, W - 700, H); cx.fill()
    cx.set_source_rgb(0.91, 0.66, 0.21); cx.rectangle(0, 0, 6, H); cx.fill()

    def text(s, x, y, size, rgb, bold=False, font="Inter"):
        cx.select_font_face(font, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
        cx.set_font_size(size); cx.set_source_rgb(*rgb); cx.move_to(x, y); cx.show_text(s)
        return cx.text_extents(s)[4]

    M = 84; ly = 72; cy = ly + 30  # lockup centre line
    x = M
    if logo_path and os.path.exists(logo_path):
        lg = trim(with_alpha(cv2.imread(logo_path, cv2.IMREAD_UNCHANGED)))
        lh = 52; lw = int(lg.shape[1] * lh / lg.shape[0])
        if lw > 300: lw = 300; lh = int(lg.shape[0] * lw / lg.shape[1])
        lg = cv2.resize(lg, (lw, lh), interpolation=cv2.INTER_AREA)
        cx.set_source_surface(cairo_img(lg), x, cy - lh // 2); cx.paint(); x += lw
    else:
        x += text(spec.get("client_word") or spec["brand"], x, ly + 44, 40, (1, 1, 1), True)
    x += 30
    text("×", x, ly + 40, 30, (0.55, 0.57, 0.63)); x += 40
    bc = cv2.imread(os.path.join(HERE, "assets", "bcco_og.png"), cv2.IMREAD_UNCHANGED)
    bh = 48; bw = int(bc.shape[1] * bh / bc.shape[0]); bc = cv2.resize(bc, (bw, bh), interpolation=cv2.INTER_AREA)
    cx.set_source_surface(cairo_img(bc), x, cy - bh // 2); cx.paint()

    eyebrow = (spec["campaign"] + "  ·  " + spec.get("campaign_type", "Campaign")).upper()
    text(eyebrow[:44], M, 186, 24, (0.86, 0.73, 0.43), True)
    text("Performance Report", M, 268, 66, (0.97, 0.97, 0.98), False, "Fraunces")
    big = fm(tot["views"]); nw = text(big, M, 420, 120, (0.98, 0.80, 0.35), True)
    text("views", M + nw + 26, 420, 34, (0.72, 0.75, 0.82))
    stats = [(fm(tot["eng"]), "Engagements")] + ([(fm(tot["reach"]), "Reach")] if tot.get("reach") else []) + \
            [(str(tot["posts"]), "Posts"), (str(n_tiers), "Creator tiers")]
    x = M
    for v, l in stats:
        vw = text(v, x, 516, 44, (0.97, 0.97, 0.98), True)
        lw = text(l, x, 546, 21, (0.6, 0.63, 0.7))
        x += max(vw, lw) + 56
    text(f"Boring Copy Company  ×  {spec['brand']}  —  prepared for {spec['brand']}", M, 590, 21, (0.6, 0.63, 0.72))
    tmp = out_path + ".png"; surf.write_to_png(tmp)
    cv2.imwrite(out_path, cv2.imread(tmp), [cv2.IMWRITE_JPEG_QUALITY, 88]); os.remove(tmp)
