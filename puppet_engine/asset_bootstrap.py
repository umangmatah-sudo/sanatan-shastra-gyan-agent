"""
Zero-API 2D Cutout Puppet Asset Bootstrapper.
Generates clean, high-contrast SVG source files and renders modular transparent PNGs
(torso/dhoti, left/right arms, heads, open/closed mouths, expressions, sunburst,
and 6 flat 2D 1080x1920 backgrounds) using cairosvg when available or Pillow fallback.
"""

from pathlib import Path
from typing import Dict, Tuple
import math
from PIL import Image, ImageDraw

OUTLINE = (22, 14, 18, 255)
OUTLINE_W = 8

ARCHETYPE_PALETTES: Dict[str, Dict[str, Tuple[int, int, int, int]]] = {
    "rishi_guru": {
        "skin": (218, 165, 125, 255),
        "robe": (244, 132, 34, 255),
        "accent": (255, 215, 70, 255),
        "hair": (235, 235, 240, 255),
    },
    "king": {
        "skin": (212, 158, 118, 255),
        "robe": (168, 32, 48, 255),
        "accent": (255, 205, 55, 255),
        "hair": (35, 24, 24, 255),
    },
    "queen": {
        "skin": (228, 178, 142, 255),
        "robe": (196, 36, 98, 255),
        "accent": (255, 215, 80, 255),
        "hair": (28, 20, 24, 255),
    },
    "cook_villager": {
        "skin": (198, 145, 108, 255),
        "robe": (232, 214, 178, 255),
        "accent": (160, 96, 48, 255),
        "hair": (42, 30, 24, 255),
    },
    "spy_villain": {
        "skin": (178, 132, 106, 255),
        "robe": (52, 38, 78, 255),
        "accent": (210, 58, 72, 255),
        "hair": (24, 20, 30, 255),
    },
    "warrior": {
        "skin": (205, 148, 108, 255),
        "robe": (48, 92, 148, 255),
        "accent": (238, 182, 52, 255),
        "hair": (30, 22, 20, 255),
    },
}

BACKGROUND_PALETTES: Dict[str, Tuple[Tuple[int, int, int], Tuple[int, int, int], Tuple[int, int, int]]] = {
    "palace": ((52, 24, 68), (118, 52, 84), (225, 168, 72)),
    "kitchen": ((58, 36, 24), (114, 68, 38), (218, 138, 58)),
    "battlefield": ((48, 18, 22), (124, 42, 28), (235, 128, 44)),
    "court": ((26, 38, 72), (62, 82, 134), (232, 188, 78)),
    "forest": ((18, 46, 36), (38, 86, 58), (142, 198, 96)),
    "temple": ((42, 20, 56), (96, 46, 78), (255, 188, 64)),
}


def _try_render_svg(svg_text: str, out_png: Path, w: int, h: int) -> bool:
    try:
        import cairosvg
        out_png.parent.mkdir(parents=True, exist_ok=True)
        cairosvg.svg2png(bytestring=svg_text.encode("utf-8"), write_to=str(out_png), output_width=w, output_height=h)
        return out_png.exists() and out_png.stat().st_size > 100
    except Exception:
        return False


def _draw_sunburst(out_png: Path, size: int = 1600) -> None:
    if out_png.exists():
        return
    svg_rays = []
    cx = cy = size // 2
    r = size // 2
    for i in range(18):
        a1 = math.radians(i * 20)
        a2 = math.radians(i * 20 + 10)
        x1, y1 = cx + r * math.cos(a1), cy + r * math.sin(a1)
        x2, y2 = cx + r * math.cos(a2), cy + r * math.sin(a2)
        svg_rays.append(f'<polygon points="{cx},{cy} {x1:.1f},{y1:.1f} {x2:.1f},{y2:.1f}" fill="#FFD54F" fill-opacity="0.34"/>')
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}">{"".join(svg_rays)}</svg>'
    svg_path = out_png.with_suffix(".svg")
    svg_path.write_text(svg, encoding="utf-8")
    if _try_render_svg(svg, out_png, size, size):
        return

    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    for i in range(18):
        a1 = math.radians(i * 20)
        a2 = math.radians(i * 20 + 10)
        p1 = (cx + int(r * math.cos(a1)), cy + int(r * math.sin(a1)))
        p2 = (cx + int(r * math.cos(a2)), cy + int(r * math.sin(a2)))
        draw.polygon([(cx, cy), p1, p2], fill=(255, 215, 75, 92))
    img.save(out_png, format="PNG")


def _draw_shared_parts(shared_dir: Path) -> None:
    shared_dir.mkdir(parents=True, exist_ok=True)
    _draw_sunburst(shared_dir / "sunburst.png")

    # Base torso/dhoti (420x520)
    torso_p = shared_dir / "torso_dhoti.png"
    if not torso_p.exists():
        img = Image.new("RGBA", (420, 520), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        # Upper angavastra / tunic
        d.rounded_rectangle([105, 30, 315, 260], radius=48, fill=(244, 132, 34, 255), outline=OUTLINE, width=OUTLINE_W)
        # Sacred sash
        d.polygon([(125, 34), (295, 245), (260, 260), (105, 65)], fill=(255, 215, 70, 255), outline=OUTLINE)
        # Lower dhoti
        d.polygon([(110, 245), (310, 245), (345, 495), (75, 495)], fill=(250, 242, 224, 255), outline=OUTLINE, width=OUTLINE_W)
        d.line([(210, 250), (210, 490)], fill=OUTLINE, width=6)
        img.save(torso_p, format="PNG")

    # Left & Right hinged arms (160x320, shoulder pivot near top-center (80, 36))
    for side in ("arm_left.png", "arm_right.png"):
        ap = shared_dir / side
        if not ap.exists():
            img = Image.new("RGBA", (160, 320), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            d.rounded_rectangle([54, 18, 106, 235], radius=24, fill=(218, 165, 125, 255), outline=OUTLINE, width=OUTLINE_W)
            d.ellipse([48, 220, 112, 285], fill=(218, 165, 125, 255), outline=OUTLINE, width=OUTLINE_W)
            d.rectangle([50, 195, 110, 222], fill=(255, 205, 55, 255), outline=OUTLINE, width=5)
            img.save(ap, format="PNG")

    # Flag prop (140x360)
    flag_p = shared_dir / "prop_flag.png"
    if not flag_p.exists():
        img = Image.new("RGBA", (180, 360), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rectangle([28, 20, 44, 345], fill=(138, 86, 38, 255), outline=OUTLINE, width=5)
        d.polygon([(44, 24), (168, 72), (44, 124)], fill=(255, 128, 16, 255), outline=OUTLINE, width=6)
        img.save(flag_p, format="PNG")


def _draw_character(char_dir: Path, archetype: str) -> None:
    char_dir.mkdir(parents=True, exist_ok=True)
    pal = ARCHETYPE_PALETTES[archetype]

    # Character-tinted torso override so each archetype has distinct clothes
    torso_p = char_dir / "torso.png"
    if not torso_p.exists():
        img = Image.new("RGBA", (420, 520), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([105, 30, 315, 260], radius=48, fill=pal["robe"], outline=OUTLINE, width=OUTLINE_W)
        d.polygon([(125, 34), (295, 245), (260, 260), (105, 65)], fill=pal["accent"], outline=OUTLINE)
        d.polygon([(110, 245), (310, 245), (345, 495), (75, 495)], fill=(248, 240, 222, 255), outline=OUTLINE, width=OUTLINE_W)
        d.line([(210, 250), (210, 490)], fill=OUTLINE, width=6)
        img.save(torso_p, format="PNG")

    # Head base (280x280)
    def _base_head() -> Tuple[Image.Image, ImageDraw.ImageDraw]:
        im = Image.new("RGBA", (280, 280), (0, 0, 0, 0))
        dr = ImageDraw.Draw(im)
        # Hair / crown / turban
        if archetype in ("king", "queen"):
            dr.polygon([(70, 88), (95, 22), (140, 55), (185, 22), (210, 88)], fill=pal["accent"], outline=OUTLINE, width=OUTLINE_W)
        elif archetype == "rishi_guru":
            dr.ellipse([85, 18, 195, 105], fill=pal["hair"], outline=OUTLINE, width=OUTLINE_W)
        elif archetype == "cook_villager":
            dr.chord([62, 28, 218, 140], start=180, end=360, fill=pal["robe"], outline=OUTLINE, width=OUTLINE_W)
        elif archetype == "spy_villain":
            dr.polygon([(55, 105), (140, 18), (225, 105)], fill=pal["robe"], outline=OUTLINE, width=OUTLINE_W)
        else:
            dr.rounded_rectangle([72, 34, 208, 94], radius=22, fill=pal["accent"], outline=OUTLINE, width=OUTLINE_W)
        # Face circle
        dr.ellipse([60, 68, 220, 242], fill=pal["skin"], outline=OUTLINE, width=OUTLINE_W)
        # Tilak
        dr.rectangle([134, 92, 146, 124], fill=(220, 38, 38, 255))
        # Beard for rishi/king
        if archetype == "rishi_guru":
            dr.polygon([(82, 196), (198, 196), (140, 274)], fill=pal["hair"], outline=OUTLINE, width=6)
        return im, dr

    def _draw_eyes(dr: ImageDraw.ImageDraw, expr: str) -> None:
        if expr == "closed_eyes":
            dr.arc([88, 128, 126, 152], 0, 180, fill=OUTLINE, width=6)
            dr.arc([154, 128, 192, 152], 0, 180, fill=OUTLINE, width=6)
        elif expr == "shocked":
            dr.ellipse([86, 118, 126, 158], fill=(255, 255, 255, 255), outline=OUTLINE, width=5)
            dr.ellipse([154, 118, 194, 158], fill=(255, 255, 255, 255), outline=OUTLINE, width=5)
            dr.ellipse([101, 133, 113, 145], fill=OUTLINE)
            dr.ellipse([169, 133, 181, 145], fill=OUTLINE)
        else:
            dr.ellipse([90, 126, 124, 154], fill=(255, 255, 255, 255), outline=OUTLINE, width=5)
            dr.ellipse([156, 126, 190, 154], fill=(255, 255, 255, 255), outline=OUTLINE, width=5)
            dr.ellipse([102, 135, 114, 147], fill=OUTLINE)
            dr.ellipse([168, 135, 180, 147], fill=OUTLINE)
            if expr == "smirk":
                dr.line([(86, 116), (126, 124)], fill=OUTLINE, width=6)
                dr.line([(154, 124), (194, 114)], fill=OUTLINE, width=6)

    for fname, expr in (
        ("head.png", "neutral"),
        ("expr_smirk.png", "smirk"),
        ("expr_shocked.png", "shocked"),
        ("expr_closed_eyes.png", "closed_eyes"),
    ):
        p = char_dir / fname
        if not p.exists():
            im, dr = _base_head()
            _draw_eyes(dr, expr)
            im.save(p, format="PNG")

    # Mouth overlays (120x80)
    m_closed = char_dir / "mouth_closed.png"
    if not m_closed.exists():
        im = Image.new("RGBA", (120, 80), (0, 0, 0, 0))
        dr = ImageDraw.Draw(im)
        dr.arc([25, 22, 95, 56], 10, 170, fill=OUTLINE, width=7)
        im.save(m_closed, format="PNG")

    m_open = char_dir / "mouth_open.png"
    if not m_open.exists():
        im = Image.new("RGBA", (120, 80), (0, 0, 0, 0))
        dr = ImageDraw.Draw(im)
        dr.ellipse([32, 14, 88, 64], fill=(135, 24, 34, 255), outline=OUTLINE, width=7)
        dr.chord([40, 38, 80, 62], 180, 360, fill=(235, 105, 115, 255))
        im.save(m_open, format="PNG")


def _draw_background(bg_path: Path, name: str) -> None:
    if bg_path.exists():
        return
    bg_path.parent.mkdir(parents=True, exist_ok=True)
    top_c, mid_c, acc_c = BACKGROUND_PALETTES.get(name, BACKGROUND_PALETTES["palace"])
    w, h = 1080, 1920
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}">'
        f'<defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0%" stop-color="rgb{top_c}"/><stop offset="60%" stop-color="rgb{mid_c}"/>'
        f'<stop offset="100%" stop-color="rgb(24,14,20)"/></linearGradient></defs>'
        f'<rect width="{w}" height="{h}" fill="url(#g)"/>'
        f'<circle cx="{w//2}" cy="520" r="240" fill="rgb{acc_c}" fill-opacity="0.28"/>'
        f'<rect x="70" y="340" width="90" height="1180" fill="rgb{top_c}" stroke="#160E12" stroke-width="8"/>'
        f'<rect x="{w-160}" y="340" width="90" height="1180" fill="rgb{top_c}" stroke="#160E12" stroke-width="8"/>'
        f'<rect x="0" y="1480" width="{w}" height="440" fill="rgb(32,18,22)" stroke="#160E12" stroke-width="8"/>'
        f'</svg>'
    )
    bg_path.with_suffix(".svg").write_text(svg, encoding="utf-8")
    if _try_render_svg(svg, bg_path, w, h):
        return

    img = Image.new("RGB", (w, h), top_c)
    d = ImageDraw.Draw(img)
    for y in range(h):
        t = y / h
        col = (
            int(top_c[0] * (1 - t) + mid_c[0] * t),
            int(top_c[1] * (1 - t) + mid_c[1] * t),
            int(top_c[2] * (1 - t) + mid_c[2] * t),
        )
        d.line([(0, y), (w, y)], fill=col)
    # Architectural pillars / arch silhouette
    d.ellipse([w // 2 - 260, 260, w // 2 + 260, 780], fill=acc_c)
    d.rectangle([70, 340, 165, 1500], fill=top_c, outline=(22, 14, 18), width=8)
    d.rectangle([w - 165, 340, w - 70, 1500], fill=top_c, outline=(22, 14, 18), width=8)
    d.rectangle([0, 1480, w, h], fill=(32, 18, 22), outline=(22, 14, 18), width=8)
    img.save(bg_path, format="PNG")


def bootstrap_puppet_assets(assets_root: Path = Path("assets")) -> None:
    """Ensure all 6 puppet archetypes, shared rig parts, and 6 flat 2D backgrounds exist locally."""
    puppets_dir = assets_root / "puppets"
    _draw_shared_parts(puppets_dir / "shared")
    for archetype in ARCHETYPE_PALETTES:
        _draw_character(puppets_dir / "characters" / archetype, archetype)

    bg_dir = assets_root / "backgrounds"
    for bg_name in BACKGROUND_PALETTES:
        _draw_background(bg_dir / f"{bg_name}.png", bg_name)


if __name__ == "__main__":
    bootstrap_puppet_assets()
    print("[ok] Bootstrapped 2D puppet archetypes and backgrounds under assets/")
