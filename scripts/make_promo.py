"""Genera el GIF/MP4 promo de VibeSync Mission Control con Pillow (sin navegador)."""
import os
from PIL import Image, ImageDraw, ImageFont

W, H, N, FPS = 900, 506, 76, 14
OUT = "/Users/angelberrios/vibesync/docs/assets"
FRAMES = "/tmp/promo_frames"
os.makedirs(OUT, exist_ok=True); os.makedirs(FRAMES, exist_ok=True)

ARI = "/System/Library/Fonts/Supplemental/Arial.ttf"
ARB = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
MEN = "/System/Library/Fonts/Menlo.ttc"
def F(p, s, i=0): return ImageFont.truetype(p, s, index=i)
title, h1, body = F(ARB, 21), F(ARB, 13), F(ARI, 13)
small, smallb, mono, mono_s = F(ARI, 11), F(ARB, 11), F(MEN, 12), F(MEN, 11)
big, med = F(ARB, 30), F(ARB, 15)

BG, PANEL, PANEL2, BORDER = (13, 17, 23), (22, 27, 34), (28, 33, 40), (48, 54, 61)
TXT, MUT = (230, 237, 243), (139, 148, 158)
TEAL, AMBER, RED = (45, 212, 191), (245, 166, 35), (248, 81, 73)
GREEN, PURPLE, BLUE = (63, 185, 80), (163, 113, 247), (88, 166, 255)

def clamp(x, a=0.0, b=1.0): return max(a, min(b, x))
def lerp(a, b, t): return a + (b - a) * t
def ease(t): t = clamp(t); return t * t * (3 - 2 * t)
def clerp(c1, c2, t): return tuple(int(lerp(c1[i], c2[i], t)) for i in range(3))
def appear(t, t0, dur=0.05): return ease((t - t0) / dur)

AGENTS = [
    ("Ana", "Cursor", "src/auth.py", BLUE),
    ("Beto", "Claude Code", "src/api.py", PURPLE),
    ("Cleo", "VS Code", "ui/Home.tsx", TEAL),
    ("Dani", "Windsurf", "src/auth.py", AMBER),
]
FEED = [
    (0.06, "Ana · reservó src/auth.py", BLUE),
    (0.15, "Beto · propose src/api.py  ok", PURPLE),
    (0.26, "Cleo · commit ui/Home.tsx  ·  trunk v42", TEAL),
    (0.38, "Dani · propose src/auth.py", AMBER),
    (0.45, "colisión: src/auth.py  (Ana / Dani)", RED),
    (0.53, "router · deepseek · severidad simple", MUT),
    (0.61, "fusionado por IA  ·  trunk v43", GREEN),
    (0.72, "Beto · commit src/api.py  ·  trunk v44", GREEN),
    (0.80, "sostenido: editas auth.py  -  tú decides", AMBER),
    (0.89, "PR #128  ·  checks verdes", GREEN),
]

def trunk_version(t):
    return 41 + sum(1 for b in (0.26, 0.61, 0.72) if t >= b)

def diamond(d, cx, cy, r, color):
    d.polygon([(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)], fill=color)

def chip(d, x, y, text, color, font=smallb):
    w = d.textlength(text, font=font) + 14
    d.rounded_rectangle([x, y, x + w, y + 18], radius=9, fill=clerp(BG, color, 0.22),
                        outline=color, width=1)
    d.text((x + 7, y + 3), text, font=font, fill=color)
    return w

def agent_state(name, t):
    auth = name in ("Ana", "Dani")
    if auth and 0.44 <= t < 0.61:
        return "WARN", RED
    if auth and t >= 0.61:
        return "MERGE", GREEN
    if name == "Cleo" and t >= 0.26:
        return "PUSH", GREEN
    if name == "Beto" and t >= 0.72:
        return "PUSH", GREEN
    return "EDIT", clerp(MUT, TEAL, 0.6)

def frame(i):
    t = i / (N - 1)
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)

    # Header
    d.rectangle([0, 0, W, 46], fill=PANEL)
    d.line([(0, 46), (W, 46)], fill=BORDER)
    diamond(d, 26, 23, 9, TEAL)
    d.text((42, 14), "VibeSync", font=title, fill=TXT)
    d.text((143, 17), "· Mission Control", font=body, fill=MUT)
    # live + conexiones
    pr = 3 + 1.5 * abs(((i % 14) / 14) * 2 - 1)
    d.ellipse([W - 196, 23 - pr, W - 196 + 2 * pr, 23 + pr], fill=GREEN)
    d.text((W - 182, 16), "en vivo", font=small, fill=GREEN)
    d.text((W - 120, 16), "4 agentes · 2 devs", font=small, fill=MUT)

    # ── Tarjetas de agentes (columna izquierda) ──
    cx, cw, ch, gap, top = 24, 332, 86, 10, 60
    for idx, (name, ide, fpath, color) in enumerate(AGENTS):
        y = top + idx * (ch + gap)
        st, scol = agent_state(name, t)
        border = scol if st == "WARN" else BORDER
        bw = 2 if st == "WARN" else 1
        d.rounded_rectangle([cx, y, cx + cw, y + ch], radius=10, fill=PANEL, outline=border, width=bw)
        d.ellipse([cx + 14, y + 14, cx + 26, y + 26], fill=color)
        d.text((cx + 34, y + 12), name, font=h1, fill=TXT)
        d.text((cx + 34 + d.textlength(name, font=h1) + 8, y + 14), "· " + ide, font=small, fill=MUT)
        chip(d, cx + cw - d.textlength(st, font=smallb) - 28, y + 12, st, scol)
        # archivo
        d.text((cx + 16, y + 36), fpath, font=mono_s, fill=clerp(MUT, color, 0.5))
        # barra de progreso
        bx0, bx1, by = cx + 16, cx + cw - 16, y + ch - 16
        d.rounded_rectangle([bx0, by, bx1, by + 6], radius=3, fill=PANEL2)
        prog = clamp((t - idx * 0.05) * 1.25)
        if st == "WARN":
            prog = min(prog, 0.62)
        fill_col = scol if st in ("MERGE", "PUSH") else color
        if prog > 0.02:
            d.rounded_rectangle([bx0, by, bx0 + (bx1 - bx0) * prog, by + 6], radius=3, fill=fill_col)

    # ── Panel derecho: trunk + costo ──
    px = 372
    d.rounded_rectangle([px, 60, W - 24, 132], radius=10, fill=PANEL, outline=BORDER)
    d.text((px + 16, 70), "ÁRBOL DE ESTADO", font=smallb, fill=MUT)
    d.text((px + 16, 90), f"trunk  main", font=mono_s, fill=MUT)
    d.text((px + 110, 86), f"v{trunk_version(t)}", font=big, fill=TEAL)
    # costo
    cost = clamp((t - 0.1) / 0.8) * 0.17
    d.text((W - 188, 70), "COSTO (multi-modelo)", font=smallb, fill=MUT)
    d.text((W - 188, 88), f"${cost:0.2f}", font=big, fill=AMBER)

    # ── Feed de eventos ──
    fy0 = 144
    d.rounded_rectangle([px, fy0, W - 24, H - 16], radius=10, fill=PANEL, outline=BORDER)
    d.text((px + 16, fy0 + 12), "ACTIVIDAD EN TIEMPO REAL", font=smallb, fill=MUT)
    visible = [(t0, txt, c) for (t0, txt, c) in FEED if t >= t0][-9:]
    ly = fy0 + 38
    for (t0, txt, c) in visible:
        a = appear(t, t0, 0.04)
        d.ellipse([px + 16, ly + 3, px + 23, ly + 10], fill=clerp(PANEL, c, a))
        d.text((px + 32, ly), txt, font=mono_s, fill=clerp(PANEL, clerp(MUT, TXT, 0.7), a))
        ly += 26

    # ── Tarjeta final (fade-in) ──
    if t > 0.9:
        a = ease((t - 0.9) / 0.1)
        ov = Image.new("RGBA", (W, H), (8, 11, 16, int(232 * a)))
        od = ImageDraw.Draw(ov)
        diamond(od, W // 2, 150, 18, (*TEAL, int(255 * a)))
        def ctext(y, s, f, col):
            od.text(((W - od.textlength(s, font=f)) / 2, y), s, font=f, fill=(*col, int(255 * a)))
        ctext(196, "La próxima era del vibecoding en equipo", big, TXT)
        ctext(236, "está aquí.", big, TEAL)
        ctext(292, "Multiplayer para agentes de IA · Self-hosted · MCP-native", med, MUT)
        ctext(330, "github.com/ANGELBERRIOS23/vibesync", body, clerp(MUT, TEAL, 0.6))
        img = Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB")
    return img

frames = [frame(i) for i in range(N)]
for i, fr in enumerate(frames):
    fr.save(f"{FRAMES}/f{i:03d}.png")
# GIF (reescalado para tamaño razonable)
gif = [fr.resize((760, 427), Image.LANCZOS).convert("P", palette=Image.ADAPTIVE, colors=128)
       for fr in frames]
gif[0].save(f"{OUT}/mission-control.gif", save_all=True, append_images=gif[1:],
            duration=int(1000 / FPS), loop=0, optimize=True, disposal=2)
# muestras para inspección
frames[34].save("/tmp/sample_mid.png"); frames[73].save("/tmp/sample_end.png")
print("GIF:", os.path.getsize(f"{OUT}/mission-control.gif") // 1024, "KB ·", N, "frames")
