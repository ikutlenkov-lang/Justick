"""Графика Liquid Glass на Pillow: сглаженные формы, стеклянные градиенты, блики, свечение, тени."""
import math
from PIL import Image, ImageDraw, ImageFilter, ImageChops

SS = 3
BG = (11, 11, 22)
PADB = 10  # поля вокруг пузырей/кнопок под тень и свечение
LITE = False  # упрощённый режим: без матовой текстуры, с меньшим сглаживанием


def set_lite(on):
    """Упрощённые эффекты для слабых компьютеров (меньше сглаживание, нет зернистости стекла)."""
    global LITE, SS
    LITE, SS = bool(on), (2 if on else 3)


_NOISE = None


def _frost(w, h, mask, strength):
    """Едва заметное матовое зерно стекла (плитка 192×192 создаётся один раз)."""
    global _NOISE
    if LITE or strength <= 0:
        return None
    if _NOISE is None:
        n = Image.effect_noise((192, 192), 34)
        _NOISE = n.point(lambda v: int(max(0, v - 120) * 1.1))
    tile = Image.new("L", (w, h), 0)
    for yy in range(0, h, 192):
        for xx in range(0, w, 192):
            tile.paste(_NOISE, (xx, yy))
    return scale_alpha(ImageChops.multiply(tile, mask), strength)


def rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def mix(a, b, t):
    t = max(0.0, min(1.0, t))
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _layer(size, color, mask):
    im = Image.new("RGBA", size, tuple(color[:3]) + (0,))
    im.putalpha(mask)
    return im


def rr_mask(w, h, r):
    w, h = max(2, int(w)), max(2, int(h))
    m = Image.new("L", (w * SS, h * SS), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w * SS - 1, h * SS - 1), radius=max(1, r) * SS, fill=255)
    return m.resize((w, h), Image.LANCZOS)


def vgrad(w, h, top, bot):
    g = Image.linear_gradient("L").resize((max(1, w), max(1, h)))
    return Image.composite(Image.new("RGB", (w, h), tuple(bot)), Image.new("RGB", (w, h), tuple(top)), g)


def avgrad(w, h, a0, a1):
    g = Image.linear_gradient("L").resize((max(1, w), max(1, h)))
    return g.point(lambda v: int(a0 + (a1 - a0) * v / 255))


def scale_alpha(m, f):
    return m.point(lambda v: int(v * f))


def glass_body(w, h, r, top, bot, alpha=255, gloss=0.4, edge=(200, 200, 255), edge_a=(220, 70), glow=None, glow_a=0.0, sheen=None, frost=0.0):
    mask = rr_mask(w, h, r)
    out = vgrad(w, h, top, bot).convert("RGBA")
    out.putalpha(scale_alpha(mask, alpha / 255) if alpha < 255 else mask)
    if glow is not None and glow_a > 0:
        gh = max(2, int(h * 0.45))
        ga = Image.new("L", (w, h), 0)
        ga.paste(avgrad(w, gh, 0, int(255 * glow_a)), (0, h - gh))
        out = Image.alpha_composite(out, _layer((w, h), glow, ImageChops.multiply(ga, mask)))
    if gloss > 0:
        iw, ih = max(2, w - 4), max(2, h - 4)
        inner = rr_mask(iw, ih, max(1, r - 2))
        ga = Image.new("L", (iw, ih), 0)
        ga.paste(avgrad(iw, max(2, int(h * 0.5)), int(255 * gloss), 0), (0, 0))
        full = Image.new("L", (w, h), 0)
        full.paste(ImageChops.multiply(ga, inner), (2, 2))
        out = Image.alpha_composite(out, _layer((w, h), (255, 255, 255), full))
    fr = _frost(w, h, mask, frost)
    if fr is not None:
        out = Image.alpha_composite(out, _layer((w, h), (255, 255, 255), fr))
    if sheen is not None:
        band = Image.new("L", (w, h), 0)
        cx = -h + sheen * (w + 2 * h)
        ImageDraw.Draw(band).polygon([(cx + h * 0.5, 0), (cx + h * 0.5 + 26, 0), (cx + 26, h), (cx, h)], fill=255)
        band = ImageChops.multiply(scale_alpha(band.filter(ImageFilter.GaussianBlur(5)), 0.5), mask)
        out = Image.alpha_composite(out, _layer((w, h), (255, 255, 255), band))
    inner = Image.new("L", (w, h), 0)
    inner.paste(rr_mask(w - 2, h - 2, max(1, r - 1)), (1, 1))
    ring = ImageChops.multiply(ImageChops.subtract(mask, inner), avgrad(w, h, edge_a[0], edge_a[1]))
    return Image.alpha_composite(out, _layer((w, h), edge, ring))


def _blur_rect(size, box, r, color, alpha, blur):
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).rounded_rectangle(box, radius=r, fill=int(max(0, min(255, alpha))))
    return _layer(size, color, m.filter(ImageFilter.GaussianBlur(blur)))


VARIANTS = {
    "primary": dict(top="#8472f2", bot="#5847dc", htop="#9484f6", hbot="#6857ea", edge="#cdc4ff", glow="#7c5cf2"),
    "glass": dict(top="#2e2e5c", bot="#222248", htop="#3a3a70", hbot="#2b2b58", edge="#8a8ad0", glow="#6d6df0"),
    "rec": dict(top="#ff6f82", bot="#d02c4a", htop="#ff8798", hbot="#dc3d58", edge="#ffd0d6", glow="#ff4d6a"),
    "chip": dict(top="#2b2b58", bot="#20204a", htop="#37376e", hbot="#2a2a58", edge="#7676c0", glow="#7b6cf6"),
}
BTN_R = 15  # наибольший радиус скругления кнопок


def corner(w, h, k=0.28, lo=7, hi=BTN_R):
    """Радиус скругления ~28% меньшей стороны: у квадратных кнопок получается «квадрат с мягкими углами», а не круг и не овал."""
    return int(max(lo, min(hi, round(k * min(w, h)))))


def button(w, h, variant="primary", hover=0.0, press=0.0, sheen=None, pulse=None, pad=PADB):
    """Современная плоская стеклянная кнопка: ровный градиент, тонкая светлая рамка, едва заметная тень. Без «выпуклого» глянца."""
    v = VARIANTS[variant]
    W, H = w + 2 * pad, h + 2 * pad
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ins = press * 1.0
    bw, bh = max(8, int(round(w - 2 * ins))), max(8, int(round(h - 2 * ins)))
    bx, by = int(round(pad + ins)), int(round(pad + ins))
    r = corner(bw, bh)
    top, bot = mix(rgb(v["top"]), rgb(v["htop"]), hover), mix(rgb(v["bot"]), rgb(v["hbot"]), hover)
    if press:
        top, bot = mix(top, (0, 0, 0), 0.14 * press), mix(bot, (0, 0, 0), 0.14 * press)
    strong = variant in ("primary", "rec")
    if strong and hover > 0.02:  # мягкое свечение активной кнопки
        out = Image.alpha_composite(out, _blur_rect((W, H), (bx - 1, by, bx + bw + 1, by + bh + 3), r + 2, rgb(v["glow"]), 90 * hover * (1 - press), 7))
    out = Image.alpha_composite(out, _blur_rect((W, H), (bx + 2, by + 3, bx + bw - 2, by + bh + 2), r, (0, 0, 0), (80 if strong else 46) * (1 - 0.5 * press), 5))
    body = glass_body(bw, bh, r, top, bot, 255 if strong else 244, 0.10 + 0.05 * hover, mix(rgb(v["edge"]), (255, 255, 255), 0.25 * hover),
                      (150 + 40 * hover, 36), frost=0.0)
    out.alpha_composite(body, (bx, by))
    return out


def bubble(w, h, kind):
    pad = PADB
    out = Image.new("RGBA", (w + 2 * pad, h + 2 * pad), (0, 0, 0, 0))
    r = 22
    if kind == "user":
        out = Image.alpha_composite(out, _blur_rect(out.size, (pad + 3, pad + 7, pad + w - 3, pad + h + 5), r, (91, 70, 240), 70, 7))
    out = Image.alpha_composite(out, _blur_rect(out.size, (pad + 2, pad + 5, pad + w - 2, pad + h + 3), r, (0, 0, 0), 120, 6))
    if kind == "user":
        body = glass_body(w, h, r, (146, 124, 255), (80, 66, 226), 250, 0.34, (230, 224, 255), (215, 60), (139, 92, 246), 0.38, frost=0.55)
    elif kind == "tool":
        body = glass_body(w, h, r, (36, 92, 100), (17, 50, 60), 232, 0.20, (130, 226, 236), (150, 40), (60, 200, 210), 0.12, frost=0.7)
    else:
        body = glass_body(w, h, r, (52, 52, 108), (24, 24, 58), 226, 0.19, (186, 186, 255), (140, 36), (110, 100, 240), 0.10, frost=0.8)
    out.alpha_composite(body, (pad, pad))
    return out


def fade_image(im, a):
    """Копия RGBA-картинки с прозрачностью, умноженной на a (0..1) — для плавного появления."""
    if a >= 0.999:
        return im
    r, g, b, al = im.split()
    return Image.merge("RGBA", (r, g, b, al.point(lambda v: int(v * a))))


def avatar(d, kind, pad=5):
    S = d + 2 * pad
    out = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    col = (40, 160, 170) if kind == "tool" else (139, 92, 246)
    ring = Image.new("L", (S, S), 0)
    ImageDraw.Draw(ring).ellipse((pad - 2, pad - 2, pad + d + 2, pad + d + 2), fill=150)
    out = Image.alpha_composite(out, _layer((S, S), col, ring.filter(ImageFilter.GaussianBlur(3))))
    m = Image.new("L", (d * SS, d * SS), 0)
    ImageDraw.Draw(m).ellipse((0, 0, d * SS - 1, d * SS - 1), fill=255)
    m = m.resize((d, d), Image.LANCZOS)
    top, bot = (mix(col, (255, 255, 255), 0.35), mix(col, (20, 20, 80), 0.45))
    body = vgrad(d, d, top, bot).convert("RGBA"); body.putalpha(m)
    gl = Image.new("L", (d, d), 0); gl.paste(avgrad(d, d // 2, 120, 0), (0, 1))
    body = Image.alpha_composite(body, _layer((d, d), (255, 255, 255), ImageChops.multiply(gl, m)))
    out.alpha_composite(body, (pad, pad))
    return out


def pill(w, h, state, t=1.0):
    """Плашка чата: sel — выбранный, hover — наведение (t 0..1 — плавное проявление)."""
    if state == "sel":
        return glass_body(w, h, 12, (70, 64, 168), (40, 38, 114), 255, 0.18, (160, 150, 255), (190, 55), (139, 92, 246), 0.26, frost=0.2)
    t = max(0.0, min(1.0, t))
    return glass_body(w, h, 12, (60, 60, 120), (40, 40, 90), int(14 + 62 * t), 0.08 * t, (190, 190, 255), (int(14 + 48 * t), int(4 + 16 * t)))


def card(w, h, hover=False, pad=8):
    out = Image.new("RGBA", (w + 2 * pad, h + 2 * pad), (0, 0, 0, 0))
    if hover:
        out = Image.alpha_composite(out, _blur_rect(out.size, (pad - 1, pad - 1, pad + w + 1, pad + h + 2), 22, (139, 92, 246), 170, 6))
    out = Image.alpha_composite(out, _blur_rect(out.size, (pad + 2, pad + 4, pad + w - 2, pad + h + 2), 20, (0, 0, 0), 100, 5))
    if hover:
        body = glass_body(w, h, 20, (64, 60, 142), (34, 32, 88), 245, 0.26, (190, 180, 255), (220, 80), (139, 92, 246), 0.35)
    else:
        body = glass_body(w, h, 20, (44, 44, 92), (24, 24, 58), 238, 0.16, (160, 160, 240), (130, 40))
    out.alpha_composite(body, (pad, pad))
    return out


def panel(w, h, focus=0.0, pad=8):
    """Поле ввода. focus — число 0..1 (плавная подсветка при фокусе); True/False тоже подходят."""
    f = max(0.0, min(1.0, float(focus)))
    out = Image.new("RGBA", (w + 2 * pad, h + 2 * pad), (0, 0, 0, 0))
    r = corner(w, h, 0.3, 12, 18)
    out = Image.alpha_composite(out, _blur_rect(out.size, (pad + 2, pad + 4, pad + w - 2, pad + h + 3), r, (0, 0, 0), 90, 5))
    if f > 0.01:
        out = Image.alpha_composite(out, _blur_rect(out.size, (pad - 1, pad - 1, pad + w + 1, pad + h + 1), r, (139, 92, 246), 150 * f, 5))
    edge = mix((110, 110, 190), (170, 140, 255), f)
    body = glass_body(w, h, r, (26, 26, 56), (20, 20, 46), 255, 0.06 + 0.03 * f, edge, (int(120 + 110 * f), int(50 + 40 * f)), frost=0.25)
    out.alpha_composite(body, (pad, pad))
    return out


def header(W, h=64):
    W = max(W, 50)
    g = Image.linear_gradient("L").transpose(Image.ROTATE_90).resize((W, h))
    im = Image.composite(Image.new("RGB", (W, h), (44, 22, 104)), Image.new("RGB", (W, h), (14, 16, 50)), g)
    b = Image.new("L", (W, h), 0)
    d = ImageDraw.Draw(b)
    d.ellipse((W * 0.62, -h, W * 0.9, h * 1.6), fill=110)
    d.ellipse((W * 0.05, h * 0.3, W * 0.25, h * 2), fill=70)
    b = b.filter(ImageFilter.GaussianBlur(22))
    im = Image.composite(Image.new("RGB", (W, h), (110, 80, 235)), im, b)
    sh = Image.new("L", (W, h), 0)  # мягкий верхний блик «стекла»
    sh.paste(avgrad(W, max(2, h // 2), 46, 0), (0, 0))
    im = Image.composite(Image.new("RGB", (W, h), (255, 255, 255)), im, sh)
    d = ImageDraw.Draw(im)
    d.line((0, 0, W, 0), fill=(92, 92, 170))
    for x in range(0, W, 2):  # нижняя граница плавно гаснет к краям
        k = 1 - abs((x / max(W - 1, 1)) - 0.5) * 1.4
        d.point((x, h - 1), fill=mix((20, 20, 60), (90, 80, 190), max(0.0, k)))
        d.point((x + 1, h - 1), fill=mix((20, 20, 60), (90, 80, 190), max(0.0, k)))
    return im


def badge(w, h, color=(74, 222, 128)):
    return glass_body(w, h, h // 2, mix(color, (0, 0, 0), 0.65), mix(color, (0, 0, 0), 0.8), 255, 0.12, color, (160, 50))


def backdrop(W, H):
    sw, sh = max(8, W // 4), max(8, H // 4)
    im = Image.new("RGB", (sw, sh), BG)
    d = ImageDraw.Draw(im)
    d.ellipse((sw * 0.88 - sw * 0.30, sh * 0.05 - sw * 0.30, sw * 0.88 + sw * 0.30, sh * 0.05 + sw * 0.30), fill=mix(BG, (139, 92, 246), 0.36))
    d.ellipse((sw * 0.05 - sw * 0.32, sh * 0.95 - sw * 0.28, sw * 0.05 + sw * 0.32, sh * 0.95 + sw * 0.28), fill=mix(BG, (79, 109, 245), 0.32))
    d.ellipse((sw * 0.55 - sw * 0.22, sh * 0.55 - sw * 0.18, sw * 0.55 + sw * 0.22, sh * 0.55 + sw * 0.18), fill=mix(BG, (192, 38, 211), 0.10))
    d.ellipse((sw * 0.30 - sw * 0.16, sh * 0.30 - sw * 0.12, sw * 0.30 + sw * 0.16, sh * 0.30 + sw * 0.12), fill=mix(BG, (60, 170, 230), 0.07))
    im = im.filter(ImageFilter.GaussianBlur(max(6, sw * 0.12))).resize((W, H), Image.BICUBIC)
    fh = min(70, max(2, H // 3))
    fade = Image.new("L", (W, H), 0)
    fade.paste(avgrad(W, fh, 0, 255), (0, H - fh))
    return Image.composite(Image.new("RGB", (W, H), BG), im, fade)


def aurora(W, H, m=48):
    """Фон чата чуть больше окна (поля m): его медленно сдвигают — это почти бесплатно, пересчёта картинки нет."""
    return backdrop_raw(W + 2 * m, H + 2 * m)


def backdrop_raw(W, H):
    sw, sh = max(8, W // 4), max(8, H // 4)
    im = Image.new("RGB", (sw, sh), BG)
    d = ImageDraw.Draw(im)
    for cx, cy, rx, ry, col, k in ((0.88, 0.05, 0.30, 0.30, (139, 92, 246), 0.36), (0.05, 0.95, 0.32, 0.28, (79, 109, 245), 0.32),
                                   (0.55, 0.55, 0.22, 0.18, (192, 38, 211), 0.10), (0.30, 0.30, 0.16, 0.12, (60, 170, 230), 0.07)):
        d.ellipse((sw * cx - sw * rx, sh * cy - sw * ry, sw * cx + sw * rx, sh * cy + sw * ry), fill=mix(BG, col, k))
    return im.filter(ImageFilter.GaussianBlur(max(6, sw * 0.12))).resize((W, H), Image.BICUBIC)


def fade_overlay(W, h):
    """Прозрачный → цвет фона, снизу области чата (плавно скрывает сообщения у поля ввода)."""
    a = avgrad(W, max(2, h), 0, 255)
    return _layer((max(1, W), max(2, h)), BG, a)


def vline(h, w=2):
    """Тонкий светящийся разделитель между боковой панелью и чатом."""
    h = max(8, h)
    a = Image.linear_gradient("L").resize((w, h)).point(lambda v: int(90 * math.sin(math.pi * v / 255)))
    return _layer((w, h), (150, 130, 255), a)


def code_block(w, h, head_h=0, r=12):
    """Скруглённая стеклянная плашка под блок кода: тёмное стекло, тонкая рамка и более светлая шапка."""
    w, h = max(8, int(w)), max(8, int(h))
    body = glass_body(w, h, r, (15, 14, 34), (12, 11, 28), 245, 0.0, (120, 110, 210), (110, 40), frost=0.0)
    if head_h > 0:
        head = Image.new("L", (w, h), 0)
        head.paste(Image.new("L", (w, min(head_h, h)), 255), (0, 0))
        m = ImageChops.multiply(head, rr_mask(w, h, r))
        body = Image.alpha_composite(body, _layer((w, h), (130, 120, 255), scale_alpha(m, 0.16)))
    return body


def input_box(w, h, r=14):
    """Скруглённая рамка под стандартные виджеты Tk (списки, текстовые поля): у них самих углы квадратные."""
    return glass_body(max(8, int(w)), max(8, int(h)), r, (24, 24, 52), (19, 19, 44), 255, 0.04, (120, 120, 200), (130, 44), frost=0.2)


def chip_pill(w, h, hover=0.0):
    """Маленькая стеклянная кнопка (например «копировать» в блоке кода)."""
    return glass_body(w, h, min(8, h // 2), mix((48, 46, 110), (86, 76, 190), hover), mix((30, 30, 78), (54, 48, 130), hover), 235, 0.12, (170, 160, 255), (170, 50))
