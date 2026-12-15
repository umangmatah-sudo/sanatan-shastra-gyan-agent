"""
Zero-API 2D Cutout Puppet Asset Bootstrapper (v2 — High-Detail Cartoon Rigs).
Generates clean, high-contrast SVG source files and renders modular transparent PNGs
(torso/dhoti with legs & jewelry, hinged arms with hands, sculpted heads with ears/attire,
open/closed mouths, eye-blink & expression layers, sunburst, and 6 rich 2D backgrounds).
"""

from pathlib import Path
from typing import Dict, Tuple
import math
from PIL import Image, ImageDraw

OUTLINE = (22, 14, 18, 255)
OUTLINE_W = 7

ARCHETYPE_PALETTES: Dict[str, Dict[str, Tuple[int, int, int, int]]] = {
    "rishi_guru": {
        "skin": (222, 168, 128, 255),
        "skin_shade": (196, 140, 102, 255),
        "robe": (244, 128, 30, 255),
        "robe_shade": (204, 96, 18, 255),
        "accent": (255, 215, 70, 255),
        "hair": (236, 236, 242, 255),
    },
    "king": {
        "skin": (214, 158, 120, 255),
        "skin_shade": (188, 132, 96, 255),
        "robe": (176, 28, 46, 255),
        "robe_shade": (132, 18, 34, 255),
        "accent": (255, 208, 58, 255),
        "hair": (32, 22, 24, 255),
    },
    "queen": {
        "skin": (232, 182, 148, 255),
        "skin_shade": (204, 154, 122, 255),
        "robe": (202, 34, 98, 255),
        "robe_shade": (154, 22, 74, 255),
        "accent": (255, 215, 82, 255),
        "hair": (28, 20, 24, 255),
    },
    "cook_villager": {
        "skin": (200, 146, 108, 255),
        "skin_shade": (174, 122, 86, 255),
        "robe": (232, 212, 174, 255),
        "robe_shade": (196, 176, 138, 255),
        "accent": (168, 98, 44, 255),
        "hair": (42, 30, 24, 255),
    },
    "spy_villain": {
        "skin": (182, 134, 108, 255),
        "skin_shade": (154, 108, 84, 255),
        "robe": (54, 36, 82, 255),
        "robe_shade": (36, 22, 58, 255),
        "accent": (214, 52, 68, 255),
        "hair": (22, 18, 28, 255),
    },
    "warrior": {
        "skin": (206, 150, 110, 255),
        "skin_shade": (178, 124, 88, 255),
        "robe": (44, 88, 152, 255),
        "robe_shade": (28, 62, 118, 255),
        "accent": (244, 188, 52, 255),
        "hair": (28, 20, 20, 255),
    },
    "krishna": {
        "skin": (118, 178, 232, 255),
        "skin_shade": (88, 146, 204, 255),
        "robe": (246, 194, 42, 255),
        "robe_shade": (212, 154, 24, 255),
        "accent": (255, 224, 72, 255),
        "hair": (24, 22, 34, 255),
    },
    "shiva": {
        "skin": (182, 204, 224, 255),
        "skin_shade": (148, 172, 196, 255),
        "robe": (224, 122, 36, 255),
        "robe_shade": (178, 86, 22, 255),
        "accent": (242, 246, 255, 255),
        "hair": (38, 30, 32, 255),
    },
    "hanuman": {
        "skin": (236, 146, 68, 255),
        "skin_shade": (204, 116, 48, 255),
        "robe": (228, 64, 34, 255),
        "robe_shade": (182, 42, 22, 255),
        "accent": (255, 212, 56, 255),
        "hair": (64, 34, 20, 255),
    },
    "devi": {
        "skin": (244, 206, 174, 255),
        "skin_shade": (222, 176, 142, 255),
        "robe": (212, 28, 58, 255),
        "robe_shade": (166, 18, 42, 255),
        "accent": (255, 215, 70, 255),
        "hair": (26, 20, 24, 255),
    },
}

BACKGROUND_PALETTES: Dict[str, Tuple[Tuple[int, int, int], Tuple[int, int, int], Tuple[int, int, int]]] = {
    "palace": ((52, 22, 68), (122, 48, 82), (242, 184, 74)),
    "kitchen": ((56, 32, 22), (118, 64, 34), (235, 146, 56)),
    "battlefield": ((48, 16, 22), (132, 42, 28), (244, 132, 48)),
    "court": ((24, 36, 74), (62, 84, 138), (240, 194, 76)),
    "forest": ((16, 44, 34), (36, 88, 56), (156, 212, 102)),
    "temple": ((42, 18, 58), (98, 44, 78), (255, 194, 68)),
}


def _try_render_svg(svg_text: str, out_png: Path, w: int, h: int) -> bool:
    try:
        import cairosvg
        out_png.parent.mkdir(parents=True, exist_ok=True)
        cairosvg.svg2png(bytestring=svg_text.encode("utf-8"), write_to=str(out_png), output_width=w, output_height=h)
        return out_png.exists() and out_png.stat().st_size > 100
    except Exception:
        return False


def _draw_sunburst(out_png: Path, size: int = 1600, force: bool = False) -> None:
    if out_png.exists() and not force:
        return
    svg_rays = []
    cx = cy = size // 2
    r = size // 2
    for i in range(20):
        a1 = math.radians(i * 18)
        a2 = math.radians(i * 18 + 9)
        x1, y1 = cx + r * math.cos(a1), cy + r * math.sin(a1)
        x2, y2 = cx + r * math.cos(a2), cy + r * math.sin(a2)
        svg_rays.append(f'<polygon points="{cx},{cy} {x1:.1f},{y1:.1f} {x2:.1f},{y2:.1f}" fill="#FFD54F" fill-opacity="0.32"/>')
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}">{"".join(svg_rays)}</svg>'
    out_png.with_suffix(".svg").write_text(svg, encoding="utf-8")
    if _try_render_svg(svg, out_png, size, size):
        return

    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    for i in range(20):
        a1 = math.radians(i * 18)
        a2 = math.radians(i * 18 + 9)
        p1 = (cx + int(r * math.cos(a1)), cy + int(r * math.sin(a1)))
        p2 = (cx + int(r * math.cos(a2)), cy + int(r * math.sin(a2)))
        draw.polygon([(cx, cy), p1, p2], fill=(255, 215, 75, 86))
    img.save(out_png, format="PNG")


def _draw_shared_parts(shared_dir: Path, force: bool = False) -> None:
    shared_dir.mkdir(parents=True, exist_ok=True)
    _draw_sunburst(shared_dir / "sunburst.png", force=force)

    torso_p = shared_dir / "torso_dhoti.png"
    if force or not torso_p.exists():
        img = Image.new("RGBA", (420, 560), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.polygon([(118, 38), (302, 38), (324, 248), (96, 248)], fill=(244, 128, 30, 255), outline=OUTLINE, width=OUTLINE_W)
        d.polygon([(115, 244), (305, 244), (344, 480), (76, 480)], fill=(250, 242, 224, 255), outline=OUTLINE, width=OUTLINE_W)
        d.ellipse([128, 476, 190, 524], fill=(222, 168, 128, 255), outline=OUTLINE, width=6)
        d.ellipse([230, 476, 292, 524], fill=(222, 168, 128, 255), outline=OUTLINE, width=6)
        img.save(torso_p, format="PNG")

    # Left & Right hinged arms — single seamless capsule limb with cuffs & sculpted hand (160x320, pivot (80, 36))
    for side in ("arm_left.png", "arm_right.png"):
        ap = shared_dir / side
        if force or not ap.exists():
            img = Image.new("RGBA", (160, 320), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            # Single seamless arm capsule (no mid-arm seam line)
            d.rounded_rectangle([56, 20, 104, 234], radius=24, fill=(222, 168, 128, 255), outline=OUTLINE, width=OUTLINE_W)
            # Subtle inner forearm shading
            d.rounded_rectangle([78, 30, 98, 224], radius=10, fill=(204, 148, 110, 255))
            # Gold armlet & wrist kada
            d.rounded_rectangle([54, 82, 106, 102], radius=8, fill=(255, 208, 58, 255), outline=OUTLINE, width=5)
            d.rounded_rectangle([56, 206, 104, 228], radius=8, fill=(255, 208, 58, 255), outline=OUTLINE, width=5)
            # Sculpted palm + thumb
            d.ellipse([54, 226, 106, 286], fill=(222, 168, 128, 255), outline=OUTLINE, width=OUTLINE_W)
            thumb_x = 42 if side == "arm_left.png" else 96
            d.ellipse([thumb_x, 236, thumb_x + 24, 264], fill=(222, 168, 128, 255), outline=OUTLINE, width=5)
            img.save(ap, format="PNG")

    flag_p = shared_dir / "prop_flag.png"
    if force or not flag_p.exists():
        img = Image.new("RGBA", (200, 380), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rectangle([28, 18, 44, 360], fill=(138, 86, 38, 255), outline=OUTLINE, width=5)
        d.ellipse([24, 8, 48, 30], fill=(255, 215, 70, 255), outline=OUTLINE, width=4)
        d.polygon([(44, 26), (186, 64), (146, 92), (186, 124), (44, 146)], fill=(255, 124, 18, 255), outline=OUTLINE, width=6)
        img.save(flag_p, format="PNG")


def _draw_character(char_dir: Path, archetype: str, force: bool = False) -> None:
    char_dir.mkdir(parents=True, exist_ok=True)
    pal = ARCHETYPE_PALETTES[archetype]

    # Detailed torso with shaded robes, waist belt, necklace/mala, and feet (420x560)
    torso_p = char_dir / "torso.png"
    if force or not torso_p.exists():
        img = Image.new("RGBA", (420, 560), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        # Neck
        d.rectangle([182, 10, 238, 52], fill=pal["skin_shade"], outline=OUTLINE, width=6)
        # Shoulders & tapered torso
        d.polygon([(104, 42), (316, 42), (294, 246), (126, 246)], fill=pal["robe"], outline=OUTLINE, width=OUTLINE_W)
        # Shaded side fold
        d.polygon([(238, 46), (312, 46), (290, 242), (224, 242)], fill=pal["robe_shade"])
        # Angavastra sash / armor strap
        d.polygon([(122, 42), (288, 242), (254, 246), (104, 72)], fill=pal["accent"], outline=OUTLINE, width=5)
        # Rudraksha mala / royal necklace
        for k in range(7):
            ang = math.radians(25 + k * 21)
            bx = 210 + int(58 * math.cos(ang))
            by = 48 + int(42 * math.sin(ang))
            d.ellipse([bx - 8, by - 8, bx + 8, by + 8], fill=pal["accent"], outline=OUTLINE, width=3)
        # Waistband
        d.rounded_rectangle([120, 226, 300, 254], radius=10, fill=pal["accent"], outline=OUTLINE, width=5)
        # Dhoti / lower skirt with center pleat
        d.polygon([(122, 252), (298, 252), (344, 484), (76, 484)], fill=(248, 240, 222, 255), outline=OUTLINE, width=OUTLINE_W)
        d.polygon([(186, 254), (234, 254), (242, 480), (178, 480)], fill=(228, 218, 198, 255), outline=OUTLINE, width=4)
        # Feet / Paduka sandals
        d.ellipse([126, 480, 188, 524], fill=pal["skin_shade"], outline=OUTLINE, width=6)
        d.ellipse([232, 480, 294, 524], fill=pal["skin_shade"], outline=OUTLINE, width=6)
        img.save(torso_p, format="PNG")

    def _base_head() -> Tuple[Image.Image, ImageDraw.ImageDraw]:
        im = Image.new("RGBA", (280, 280), (0, 0, 0, 0))
        dr = ImageDraw.Draw(im)
        # Ears + gold kundal earrings
        dr.ellipse([44, 134, 74, 174], fill=pal["skin_shade"], outline=OUTLINE, width=5)
        dr.ellipse([206, 134, 236, 174], fill=pal["skin_shade"], outline=OUTLINE, width=5)
        dr.ellipse([48, 168, 68, 188], fill=pal["accent"], outline=OUTLINE, width=4)
        dr.ellipse([212, 168, 232, 188], fill=pal["accent"], outline=OUTLINE, width=4)

        # Back hair / hood / crown base
        if archetype in ("king", "queen", "devi", "hanuman"):
            dr.polygon([(64, 96), (88, 24), (118, 60), (140, 12), (162, 60), (192, 24), (216, 96)], fill=pal["accent"], outline=OUTLINE, width=OUTLINE_W)
            dr.ellipse([132, 44, 148, 62], fill=(220, 32, 48, 255), outline=OUTLINE, width=3)
        elif archetype == "krishna":
            dr.polygon([(68, 96), (92, 30), (120, 62), (140, 18), (160, 62), (188, 30), (212, 96)], fill=pal["accent"], outline=OUTLINE, width=OUTLINE_W)
            # Peacock feather crest
            dr.ellipse([122, 0, 158, 34], fill=(24, 156, 112, 255), outline=OUTLINE, width=4)
            dr.ellipse([132, 8, 148, 24], fill=(28, 68, 196, 255))
        elif archetype == "shiva":
            dr.ellipse([86, 12, 194, 96], fill=pal["hair"], outline=OUTLINE, width=OUTLINE_W)
            dr.ellipse([110, 4, 170, 50], fill=pal["hair"], outline=OUTLINE, width=6)
            # Crescent moon on jata
            dr.arc([152, 14, 184, 44], 290, 120, fill=(245, 248, 255, 255), width=6)
        elif archetype == "rishi_guru":
            dr.ellipse([86, 12, 194, 96], fill=pal["hair"], outline=OUTLINE, width=OUTLINE_W)
            dr.ellipse([110, 4, 170, 50], fill=pal["hair"], outline=OUTLINE, width=6)
        elif archetype == "cook_villager":
            dr.chord([58, 24, 222, 134], start=180, end=360, fill=pal["robe"], outline=OUTLINE, width=OUTLINE_W)
            dr.rounded_rectangle([58, 76, 222, 100], radius=10, fill=pal["accent"], outline=OUTLINE, width=5)
        elif archetype == "spy_villain":
            dr.polygon([(46, 124), (140, 12), (234, 124), (214, 236), (66, 236)], fill=pal["robe"], outline=OUTLINE, width=OUTLINE_W)
        else:
            dr.rounded_rectangle([68, 28, 212, 92], radius=24, fill=pal["accent"], outline=OUTLINE, width=OUTLINE_W)
            dr.polygon([(124, 28), (140, 6), (156, 28)], fill=(220, 32, 48, 255), outline=OUTLINE, width=4)

        # Sculpted cartoon head (smooth curved dome forehead + rounded jaw, never flat-top)
        dr.ellipse([66, 62, 214, 182], fill=pal["skin"], outline=OUTLINE, width=OUTLINE_W)
        dr.polygon([(70, 126), (210, 126), (202, 206), (160, 244), (120, 244), (78, 206)], fill=pal["skin"], outline=OUTLINE, width=OUTLINE_W)
        # Re-fill inner face to hide the internal seam line cleanly
        dr.ellipse([72, 68, 208, 182], fill=pal["skin"])
        dr.polygon([(74, 126), (206, 126), (198, 204), (158, 238), (122, 238), (82, 204)], fill=pal["skin"])
        # Warm cheek highlights & nose bridge
        dr.ellipse([80, 158, 106, 176], fill=pal["skin_shade"])
        dr.ellipse([174, 158, 200, 176], fill=pal["skin_shade"])
        dr.arc([128, 136, 152, 172], 290, 70, fill=pal["skin_shade"], width=5)
        # Tilak / Bindi
        if archetype in ("queen", "devi"):
            dr.ellipse([132, 106, 148, 122], fill=(220, 28, 42, 255))
        elif archetype == "shiva":
            for ty in (100, 108, 116):
                dr.line([(122, ty), (158, ty)], fill=(246, 248, 255, 255), width=4)
            dr.ellipse([135, 104, 145, 114], fill=(220, 36, 36, 255))
        else:
            dr.rectangle([134, 96, 146, 124], fill=(220, 36, 36, 255))
            dr.rectangle([137, 98, 143, 122], fill=(255, 220, 80, 255))

        # Mustache / Beard
        if archetype == "rishi_guru":
            dr.polygon([(82, 194), (198, 194), (174, 254), (140, 276), (106, 254)], fill=pal["hair"], outline=OUTLINE, width=6)
        elif archetype in ("king", "warrior"):
            dr.arc([94, 166, 140, 192], 180, 355, fill=pal["hair"], width=7)
            dr.arc([140, 166, 186, 192], 185, 360, fill=pal["hair"], width=7)
        return im, dr

    def _draw_eyes(dr: ImageDraw.ImageDraw, expr: str) -> None:
        if expr == "closed_eyes":
            dr.arc([88, 130, 126, 156], 0, 180, fill=OUTLINE, width=6)
            dr.arc([154, 130, 192, 156], 0, 180, fill=OUTLINE, width=6)
            dr.line([(86, 118), (126, 118)], fill=OUTLINE, width=6)
            dr.line([(154, 118), (194, 118)], fill=OUTLINE, width=6)
        elif expr == "shocked":
            dr.ellipse([84, 118, 126, 160], fill=(255, 255, 255, 255), outline=OUTLINE, width=5)
            dr.ellipse([154, 118, 196, 160], fill=(255, 255, 255, 255), outline=OUTLINE, width=5)
            dr.ellipse([100, 134, 112, 146], fill=OUTLINE)
            dr.ellipse([168, 134, 180, 146], fill=OUTLINE)
            dr.arc([82, 102, 128, 124], 190, 350, fill=OUTLINE, width=6)
            dr.arc([152, 102, 198, 124], 190, 350, fill=OUTLINE, width=6)
        else:
            dr.ellipse([88, 126, 126, 156], fill=(255, 255, 255, 255), outline=OUTLINE, width=5)
            dr.ellipse([154, 126, 192, 156], fill=(255, 255, 255, 255), outline=OUTLINE, width=5)
            dr.ellipse([101, 134, 115, 148], fill=OUTLINE)
            dr.ellipse([165, 134, 179, 148], fill=OUTLINE)
            dr.ellipse([104, 136, 109, 141], fill=(255, 255, 255, 255))
            dr.ellipse([168, 136, 173, 141], fill=(255, 255, 255, 255))
            if expr == "smirk" or archetype == "spy_villain":
                dr.line([(86, 114), (126, 124)], fill=OUTLINE, width=6)
                dr.line([(154, 124), (194, 112)], fill=OUTLINE, width=6)
            else:
                dr.arc([86, 112, 128, 130], 190, 350, fill=OUTLINE, width=6)
                dr.arc([152, 112, 194, 130], 190, 350, fill=OUTLINE, width=6)

    for fname, expr in (
        ("head.png", "neutral"),
        ("expr_smirk.png", "smirk"),
        ("expr_shocked.png", "shocked"),
        ("expr_closed_eyes.png", "closed_eyes"),
    ):
        p = char_dir / fname
        if force or not p.exists():
            im, dr = _base_head()
            _draw_eyes(dr, expr)
            im.save(p, format="PNG")

    m_closed = char_dir / "mouth_closed.png"
    if force or not m_closed.exists():
        im = Image.new("RGBA", (120, 80), (0, 0, 0, 0))
        dr = ImageDraw.Draw(im)
        dr.arc([28, 22, 92, 54], 12, 168, fill=OUTLINE, width=7)
        im.save(m_closed, format="PNG")

    m_open = char_dir / "mouth_open.png"
    if force or not m_open.exists():
        im = Image.new("RGBA", (120, 80), (0, 0, 0, 0))
        dr = ImageDraw.Draw(im)
        dr.ellipse([34, 14, 86, 62], fill=(135, 24, 34, 255), outline=OUTLINE, width=7)
        dr.chord([42, 38, 78, 60], 180, 360, fill=(235, 105, 115, 255))
        im.save(m_open, format="PNG")


def _draw_background(bg_path: Path, name: str, force: bool = False) -> None:
    if bg_path.exists() and not force:
        return
    bg_path.parent.mkdir(parents=True, exist_ok=True)
    top_c, mid_c, acc_c = BACKGROUND_PALETTES.get(name, BACKGROUND_PALETTES["palace"])
    w, h = 1080, 1920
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

    # Central glowing aura / arch
    d.ellipse([w // 2 - 320, 210, w // 2 + 320, 850], fill=acc_c)
    d.ellipse([w // 2 - 220, 310, w // 2 + 220, 750], fill=mid_c)
    # Ornate side pillars + hanging golden lamps
    for px in (64, w - 164):
        d.rectangle([px, 280, px + 100, 1500], fill=top_c, outline=(22, 14, 18), width=8)
        d.rectangle([px - 14, 260, px + 114, 310], fill=acc_c, outline=(22, 14, 18), width=6)
        d.rectangle([px - 14, 1450, px + 114, 1500], fill=acc_c, outline=(22, 14, 18), width=6)
    for lx in (280, w - 280):
        d.line([(lx, 0), (lx, 360)], fill=(22, 14, 18), width=6)
        d.ellipse([lx - 26, 350, lx + 26, 404], fill=acc_c, outline=(22, 14, 18), width=5)
    # Floor & ground shadow
    d.rectangle([0, 1480, w, h], fill=(32, 18, 22), outline=(22, 14, 18), width=8)
    d.ellipse([180, 1495, w - 180, 1565], fill=(18, 10, 14))
    img.save(bg_path, format="PNG")


def bootstrap_puppet_assets(assets_root: Path = Path("assets"), force: bool = False) -> None:
    """Ensure all 6 puppet archetypes, shared rig parts, and 6 flat 2D backgrounds exist locally."""
    puppets_dir = assets_root / "puppets"
    _draw_shared_parts(puppets_dir / "shared", force=force)
    for archetype in ARCHETYPE_PALETTES:
        _draw_character(puppets_dir / "characters" / archetype, archetype, force=force)

    bg_dir = assets_root / "backgrounds"
    for bg_name in BACKGROUND_PALETTES:
        _draw_background(bg_dir / f"{bg_name}.png", bg_name, force=force)


if __name__ == "__main__":
    bootstrap_puppet_assets(force=True)
    print("[ok] Bootstrapped v2 2D puppet archetypes and backgrounds under assets/")
