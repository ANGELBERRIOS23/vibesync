"""Animación profesional de VibeSync (multi-escena) con Pillow → MP4 + GIF."""
import math
import os
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W, H, FPS = 1280, 720, 24
DUR = 15.0
N = int(DUR * FPS)
OUT = "/Users/angelberrios/vibesync/docs/assets"
FR = "/tmp/promo2_frames"
os.makedirs(OUT, exist_ok=True); os.makedirs(FR, exist_ok=True)

ARI = "/System/Library/Fonts/Supplemental/Arial.ttf"
ARB = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
MEN = "/System/Library/Fonts/Menlo.ttc"
def F(p, s, i=0): return ImageFont.truetype(p, s, index=i)
f_logo, f_h1, f_h2 = F(ARB, 26), F(ARB, 17), F(ARB, 14)
f_body, f_small, f_mono, f_mono_s = F(ARI, 15), F(ARI, 12), F(MEN, 13), F(MEN, 11)
f_big, f_tag = F(ARB, 46), F(ARB, 22)

BG = (11, 14, 20, 255)
PANEL, PANEL2, BD = (22, 27, 34, 255), (28, 33, 40, 255), (48, 54, 61, 255)
TXT, MUT = (230, 237, 243, 255), (139, 148, 158, 255)
TEAL, BLUE, PURPLE, AMBER = (45, 212, 191, 255), (88, 166, 255, 255), (163, 113, 247, 255), (245, 166, 35, 255)
GREEN, RED, PINK = (63, 185, 80, 255), (248, 81, 73, 255), (247, 120, 186, 255)
KW, NAME, STR, NUM, TYPE = PURPLE, BLUE, GREEN, AMBER, TEAL

def clamp(x, a=0.0, b=1.0): return max(a, min(b, x))
def lerp(a, b, t): return a + (b - a) * t
def ease(t): t = clamp(t); return t * t * (3 - 2 * t)
def easeout(t): t = clamp(t); return 1 - (1 - t) * (1 - t)
def seg(t, a, b): return clamp((t - a) / (b - a)) if b > a else (1.0 if t >= a else 0.0)
def pulse01(t, period): return 0.5 + 0.5 * math.sin(t * 2 * math.pi / period)
def with_alpha(c, a): return (c[0], c[1], c[2], int(c[3] * clamp(a)))

# glow suave detrás del hub (se compone una vez por frame)
_glow = Image.new("RGBA", (460, 460), (0, 0, 0, 0))
_gd = ImageDraw.Draw(_glow)
_gd.ellipse([90, 90, 370, 370], fill=(45, 212, 191, 70))
_glow = _glow.filter(ImageFilter.GaussianBlur(60))

# ── Mini-IDE: ventana con código que se "escribe" ──────────────────────────
IDES = [
    {"x": 96,  "y": 96,  "name": "Ana",  "ide": "Cursor",      "file": "auth.py",   "c": BLUE,
     "anchor": (392, 268), "key": "A"},
    {"x": 884, "y": 96,  "name": "Beto", "ide": "Claude Code", "file": "api.py",    "c": PURPLE,
     "anchor": (884, 268), "key": "B"},
    {"x": 96,  "y": 432, "name": "Dani", "ide": "Windsurf",    "file": "auth.py",   "c": AMBER,
     "anchor": (392, 452), "key": "D"},
    {"x": 884, "y": 432, "name": "Cleo", "ide": "VS Code",     "file": "Home.tsx",  "c": TEAL,
     "anchor": (884, 452), "key": "C"},
]
WIN_W, WIN_H = 300, 176
CODE = [
    [(0, [(26, KW), (58, NAME)]), (18, [(20, KW), (66, BLUE), (10, MUT), (44, STR)]),
     (18, [(120, STR)]), (0, [(24, KW), (54, TYPE)]), (18, [(18, KW), (78, BLUE), (30, NUM)])],
    [(0, [(30, KW), (70, NAME), (12, MUT)]), (18, [(22, TYPE), (60, BLUE)]),
     (18, [(90, STR), (24, NUM)]), (0, [(26, KW), (50, NAME)]), (18, [(20, KW), (70, BLUE)])],
    [(0, [(24, KW), (62, TYPE)]), (18, [(18, KW), (80, BLUE), (10, MUT), (40, NUM)]),
     (18, [(100, STR)]), (18, [(60, NAME), (20, MUT)]), (0, [(28, KW), (48, BLUE)])],
    [(0, [(28, PINK), (66, TYPE)]), (18, [(20, KW), (74, BLUE)]), (18, [(110, STR)]),
     (18, [(40, NUM), (50, NAME)]), (0, [(26, KW), (60, TYPE)])],
]

def draw_window(idx, reveal, state, blink, t):
    w = IDES[idx]
    tile = Image.new("RGBA", (WIN_W, WIN_H), (0, 0, 0, 0))
    d = ImageDraw.Draw(tile)
    border = RED if state == "warn" else (GREEN if state == "ok" else BD)
    bw = 3 if state in ("warn", "ok") else 1
    d.rounded_rectangle([0, 0, WIN_W, WIN_H], 12, fill=PANEL, outline=border, width=bw)
    d.rectangle([1, 28, WIN_W - 1, 40], fill=PANEL2)
    d.rounded_rectangle([0, 0, WIN_W, 40], 12, outline=None)
    for i, c in enumerate([(255, 95, 86, 255), (255, 189, 46, 255), (39, 201, 63, 255)]):
        d.ellipse([14 + i * 16, 12, 24 + i * 16, 22], fill=c)
    d.text((70, 11), w["file"], font=f_mono_s, fill=MUT)
    d.ellipse([14, 50, 26, 62], fill=w["c"])
    d.text((32, 48), w["name"], font=f_h2, fill=TXT)
    d.text((32 + d.textlength(w["name"], font=f_h2) + 8, 50), "· " + w["ide"], font=f_small, fill=MUT)
    # estado chip
    if state in ("warn", "ok"):
        col = RED if state == "warn" else GREEN
        label = "CONFLICTO" if state == "warn" else "FUSIONADO"
        tw = d.textlength(label, font=f_small) + 14
        d.rounded_rectangle([WIN_W - tw - 14, 48, WIN_W - 14, 66], 9,
                            fill=with_alpha(col, 0.20), outline=col)
        d.text((WIN_W - tw - 7, 50), label, font=f_small, fill=col)
    # código
    lines = CODE[idx]
    shown = reveal * len(lines)
    ly = 80
    for i, (indent, toks) in enumerate(lines):
        if i >= shown and i > 0:
            if i >= math.ceil(shown):
                break
        frac = 1.0 if (i + 1) <= shown else max(0.0, shown - i)
        if frac <= 0:
            break
        total = sum(t_[0] for t_ in toks) + 6 * (len(toks) - 1)
        target = total * frac
        cx = 18 + indent; drawn = 0
        for (bw_, col) in toks:
            if drawn >= target:
                break
            ww = min(bw_, target - drawn)
            d.rounded_rectangle([cx, ly, cx + ww, ly + 6], 3, fill=with_alpha(col, 0.92))
            cx += bw_ + 6; drawn += bw_ + 6
        if i < shown <= i + 1 and blink:
            d.rectangle([18 + indent + target + 2, ly - 2, 18 + indent + target + 4, ly + 8], fill=w["c"])
        ly += 16
    return tile

def hub_status(t):
    if t < 6.6: return ("coordinando…", TEAL)
    if t < 7.4: return ("router → deepseek", AMBER)
    if t < 8.4: return ("fusionando por IA", PURPLE)
    return ("verificado · tests OK", GREEN)

def trunk_version(t):
    return 41 + (t >= 5.0) + (t >= 7.6) + (t >= 9.2)

def draw_hub(base, t, appear):
    cx, cy = 640, 360
    # glow
    g = _glow.copy()
    if appear < 1:
        g.putalpha(g.getchannel("A").point(lambda a: int(a * appear)))
    base.alpha_composite(g, (cx - 230, cy - 230))
    tile = Image.new("RGBA", (220, 150), (0, 0, 0, 0))
    d = ImageDraw.Draw(tile)
    d.rounded_rectangle([0, 0, 220, 150], 16, fill=(18, 24, 32, 255), outline=TEAL, width=2)
    # diamante
    pcx = 110
    d.polygon([(pcx, 22), (pcx + 16, 38), (pcx, 54), (pcx - 16, 38)], fill=TEAL)
    d.text((pcx - d.textlength("VibeSync", font=f_h1) / 2, 60), "VibeSync", font=f_h1, fill=TXT)
    label, col = hub_status(t)
    d.text((pcx - d.textlength(label, font=f_small) / 2, 88), label, font=f_small, fill=col)
    d.text((pcx - d.textlength(f"trunk v{trunk_version(t)}", font=f_mono_s) / 2, 110),
           f"trunk v{trunk_version(t)}", font=f_mono_s, fill=MUT)
    cost = clamp((t - 4.5) / 5.0) * 0.17
    cline = f"${cost:0.2f} · multi-modelo"
    d.text((pcx - d.textlength(cline, font=f_mono_s) / 2, 126), cline, font=f_mono_s, fill=AMBER)
    if appear < 1:
        tile.putalpha(tile.getchannel("A").point(lambda a: int(a * appear)))
    base.alpha_composite(tile, (cx - 110, cy - 75))

def draw_links(base, t):
    cx, cy = 640, 360
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    la = seg(t, 3.4, 4.4)
    if la <= 0:
        return
    for w in IDES:
        ax, ay = w["anchor"]
        col = w["c"]
        # colisión auth.py (Ana/Dani) en rojo entre 5.0 y 7.6
        if w["key"] in ("A", "D") and 5.0 <= t < 7.6:
            col = RED
        d.line([(ax, ay), (cx, cy)], fill=with_alpha(col, 0.28 * la), width=2)
        # pulsos viajando IDE→hub
        for k in range(2):
            p = ((t * 0.6 + k * 0.5 + (0.13 * IDES.index(w))) % 1.0)
            px, py = lerp(ax, cx, p), lerp(ay, cy, p)
            r = 4
            d.ellipse([px - r, py - r, px + r, py + r], fill=with_alpha(col, la))
    base.alpha_composite(overlay)

def caption(base, text, a, y=664, font=f_tag, color=TXT):
    if a <= 0:
        return
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    tw = d.textlength(text, font=font)
    d.text(((W - tw) / 2, y), text, font=font, fill=with_alpha(color, a))
    base.alpha_composite(ov)

def state_of(key, t):
    if key in ("A", "D"):
        if 5.0 <= t < 7.6:
            return "warn"
        if t >= 7.6:
            return "ok"
    if key == "C" and t >= 5.0:
        return "ok"
    return "normal"

def frame(i):
    t = i / FPS
    base = Image.new("RGBA", (W, H), BG)

    # Intro: logo central antes de que aparezca el hub
    intro = seg(t, 0.2, 1.6)
    if t < 2.4:
        a = intro * (1 - seg(t, 2.0, 2.4))
        caption(base, "VibeSync", a, y=300, font=f_big, color=TXT)
        caption(base, "La próxima era del vibecoding en equipo", a * seg(t, 0.8, 1.6),
                y=370, font=f_tag, color=TEAL)

    # Hub aparece ~2.2s
    hub_a = ease(seg(t, 2.2, 3.0))
    if hub_a > 0:
        draw_links(base, t)
        draw_hub(base, t, hub_a)

    # IDEs entran escalonadas 2.6–4.6s
    order = [0, 3, 1, 2]
    for n, idx in enumerate(order):
        start = 2.6 + n * 0.35
        a = ease(seg(t, start, start + 0.6))
        if a <= 0:
            continue
        w = IDES[idx]
        reveal = clamp((t - (start + 0.2)) / 2.2)
        st = state_of(w["key"], t)
        blink = pulse01(t, 0.9) > 0.5
        tile = draw_window(idx, reveal, st, blink, t)
        if a < 1:
            tile.putalpha(tile.getchannel("A").point(lambda v: int(v * a)))
        slide = int((1 - a) * 26)
        base.alpha_composite(tile, (w["x"], w["y"] + slide))

    # Captions por beat
    caption(base, "4 agentes · el mismo repo · en tiempo real", seg(t, 3.6, 4.2) * (1 - seg(t, 4.9, 5.3)))
    caption(base, "colisión detectada en auth.py", seg(t, 5.2, 5.6) * (1 - seg(t, 7.4, 7.8)), color=RED)
    caption(base, "fusión semántica + tests en el loop", seg(t, 7.8, 8.2) * (1 - seg(t, 9.6, 10.0)), color=GREEN)
    caption(base, "tu copia local nunca se rompe", seg(t, 9.9, 10.3) * (1 - seg(t, 11.6, 12.0)), color=TEAL)

    # CTA final
    cta = ease(seg(t, 12.0, 12.8))
    if cta > 0:
        ov = Image.new("RGBA", (W, H), (8, 11, 16, int(238 * cta)))
        d = ImageDraw.Draw(ov)
        d.polygon([(640, 232), (662, 254), (640, 276), (618, 254)], fill=with_alpha(TEAL, cta))
        def ctext(y, s, fnt, col):
            d.text(((W - d.textlength(s, font=fnt)) / 2, y), s, font=fnt, fill=with_alpha(col, cta))
        ctext(296, "La próxima era del vibecoding en equipo", f_big, TXT)
        ctext(360, "Multiplayer para agentes de IA", f_tag, TEAL)
        ctext(420, "Self-hosted · MCP-native · AGPLv3", f_body, MUT)
        ctext(452, "github.com/ANGELBERRIOS23/vibesync", f_h1, TXT)
        base.alpha_composite(ov)

    return base.convert("RGB")

print(f"render {N} frames…")
frames = []
for i in range(N):
    fr = frame(i)
    frames.append(fr)
    fr.save(f"{FR}/f{i:04d}.png")
for s in (40, 140, 200, 312):
    frames[s].save(f"/tmp/p2_{s}.png")
# GIF: tramo dinámico 4.6s–11.2s a 12fps, reescalado
a, b = int(4.6 * FPS), int(11.2 * FPS)
gif = [frames[k].resize((760, 428), Image.LANCZOS).convert("P", palette=Image.ADAPTIVE, colors=128)
       for k in range(a, b, 2)]
gif[0].save(f"{OUT}/vibesync-promo.gif", save_all=True, append_images=gif[1:],
            duration=int(1000 / 12), loop=0, optimize=True, disposal=2)
print("GIF:", os.path.getsize(f"{OUT}/vibesync-promo.gif") // 1024, "KB ·", len(gif), "frames")
