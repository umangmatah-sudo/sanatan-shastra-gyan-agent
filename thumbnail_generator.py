"""
Dedicated Devanagari Thumbnail Engine for Sanatan Shastra Gyan.
Generates:
- 3 distinct 1280x720 Long-Form A/B/C variants (thumb_A.jpg, thumb_B.jpg, thumb_C.jpg)
- 1080x1920 9:16 Shorts custom thumbnails (short_thumb.jpg)
Uses Playwright Chromium HTML-to-PNG (when available) or FFmpeg libass (HarfBuzz)
for flawless Devanagari ligature/matra shaping, enforces bottom-right safe zone,
brightness/contrast validation, and <2 MB JPEG compression.
"""

import base64
import html as html_lib
import platform
import subprocess
import textwrap
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageEnhance, ImageOps, ImageStat

MAX_THUMB_BYTES = 1_950_000


def _ass_font_name() -> str:
    if platform.system() == "Windows":
        return "Nirmala UI"
    try:
        out = subprocess.check_output(
            ["fc-list", ":lang=hi", "family"], text=True, stderr=subprocess.DEVNULL
        )
        families = [f.split(",")[0].strip() for f in out.splitlines() if f.strip()]
        for preferred in ("Noto Sans Devanagari", "Khand", "Lohit Devanagari", "Noto Serif Devanagari"):
            if preferred in families:
                return preferred
        if families:
            return families[0]
    except Exception:
        pass
    return "Noto Sans Devanagari"


def _clamp_headline(headline: str, max_words: int = 4) -> str:
    words = [w for w in str(headline or "").split() if w.strip()]
    if not words:
        return "असली रहस्य!"
    # Keep complete 2-4 word phrases intact; only trim if longer than max_words
    return " ".join(words[:max_words])


def validate_thumbnail_quality(image_path: Path) -> Tuple[bool, float, float]:
    """Validate brightness & contrast (reject pitch-black or washed-out thumbnails)."""
    with Image.open(image_path) as img:
        gray = img.convert("L")
        stat = ImageStat.Stat(gray)
        mean_b = float(stat.mean[0])
        std_c = float(stat.stddev[0])
    ok = (20.0 <= mean_b <= 238.0) and (std_c >= 16.0)
    return ok, mean_b, std_c


def _save_jpeg_under_limit(img: Image.Image, output_path: Path) -> Path:
    rgb = img.convert("RGB")
    for quality in (92, 86, 80, 72, 65):
        rgb.save(output_path, format="JPEG", quality=quality, optimize=True)
        if output_path.stat().st_size <= MAX_THUMB_BYTES:
            break
    return output_path


def _render_html_overlay(
    bg_path: Path,
    lines: List[str],
    output_png: Path,
    width: int,
    height: int,
    font_size: int,
    y_start: int,
    x_pos: int,
    accent_hex: str,
    centered: bool = False,
) -> bool:
    """Render crisp Devanagari HTML-to-PNG via Playwright Chromium when installed."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return False

    b64_bg = base64.b64encode(bg_path.read_bytes()).decode("ascii")
    line_html = []
    for idx, ln in enumerate(lines):
        col = accent_hex if idx == len(lines) - 1 else "#FFFFFF"
        line_html.append(
            f'<div class="tline" style="color:{col}">{html_lib.escape(ln)}</div>'
        )

    # Strict safe-zone: keep bottom-right 22% width x 18% height clear on 16:9
    if centered:
        box_style = (
            f"left:72px; right:72px; top:{y_start}px; text-align:center;"
        )
    else:
        max_w = int(width * 0.72)  # strictly avoids bottom-right 22% safe zone
        box_style = (
            f"left:{x_pos}px; top:{y_start}px; max-width:{max_w}px; text-align:left;"
        )

    doc = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><style>
* {{ margin:0; padding:0; box-sizing:border-box; }}
body {{
  width:{width}px; height:{height}px; overflow:hidden; position:relative;
  background:#000 url('data:image/png;base64,{b64_bg}') center/cover no-repeat;
  font-family:'Noto Sans Devanagari','Khand','Nirmala UI','Lohit Devanagari',sans-serif;
}}
.tbox {{
  position:absolute; {box_style}
  line-height:1.18; font-weight:900; font-size:{font_size}px;
}}
.tline {{
  -webkit-text-stroke: {max(4, font_size // 18)}px #05050A;
  paint-order: stroke fill;
  text-shadow: 0 6px 18px rgba(0,0,0,0.95), 0 2px 4px rgba(0,0,0,1);
}}
</style></head><body>
<div class="tbox">{"".join(line_html)}</div>
</body></html>"""

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": width, "height": height})
            page.set_content(doc, wait_until="load")
            page.screenshot(path=str(output_png), type="png")
            browser.close()
        return output_png.exists() and output_png.stat().st_size > 5000
    except Exception:
        return False


def _render_ass_overlay(
    bg_path: Path,
    lines: List[str],
    output_png: Path,
    width: int,
    height: int,
    font_size: int,
    line_spacing: int,
    y_start: int,
    x_pos: int,
    accent_rgb: Tuple[int, int, int],
    centered: bool = False,
) -> bool:
    """Render HarfBuzz-shaped Devanagari text onto PNG via FFmpeg libass."""
    font_name = _ass_font_name()
    accent_ass = f"&H00{accent_rgb[2]:02X}{accent_rgb[1]:02X}{accent_rgb[0]:02X}&"
    white_ass = "&H00FFFFFF&"
    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        f"PlayResX: {width}\n"
        f"PlayResY: {height}\n"
        "ScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Head,{font_name},{font_size},&H00FFFFFF,&H00FFFFFF,&H0005050A,&HC0000000,"
        "-1,0,0,0,100,100,0,0,1,6.0,4.0,7,20,20,20,1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    events = [header]
    # Enforce bottom-right 22% x 18% safe zone on 16:9
    safe_y_limit = int(height * 0.80)
    for idx, line in enumerate(lines):
        clean_line = line.replace("{", "").replace("}", "").replace("\n", " ")
        col = accent_ass if (idx == len(lines) - 1) else white_ass
        y = min(safe_y_limit - line_spacing, y_start + idx * line_spacing)
        if centered:
            tag = f"{{\\an8\\pos({width // 2},{y})\\c{col}}}"
        else:
            tag = f"{{\\an7\\pos({x_pos},{y})\\c{col}}}"
        events.append(f"Dialogue: 0,0:00:00.00,0:00:05.00,Head,,0,0,0,,{tag}{clean_line}\n")

    ass_tmp = output_png.with_suffix(".thumb.ass")
    try:
        ass_tmp.write_text("".join(events), encoding="utf-8")
        escaped_ass = str(ass_tmp.resolve()).replace("\\", "/").replace(":", "\\:")
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(bg_path),
                "-vf", f"ass='{escaped_ass}'",
                "-frames:v", "1", str(output_png),
            ],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        return output_png.exists() and output_png.stat().st_size > 5000
    except Exception:
        return False
    finally:
        if ass_tmp.exists():
            ass_tmp.unlink(missing_ok=True)


def compose_thumbnail(
    raw_image_path: Path,
    headline: str,
    output_path: Path,
    width: int = 1280,
    height: int = 720,
    accent_rgb: Tuple[int, int, int] = (255, 215, 0),
    style_mode: str = "A",
    is_short: bool = False,
) -> Path:
    """Compose a high-CTR, safe-zone-compliant JPEG thumbnail with Devanagari shaping."""
    import math
    from PIL import ImageFilter

    with Image.open(raw_image_path) as src:
        rgb_src = src.convert("RGB")
        sw, sh = rgb_src.size
        # Trim outer 3% margins to strip archival print borders / corner watermarks
        trimmed = rgb_src.crop((int(sw * 0.03), int(sh * 0.02), int(sw * 0.97), int(sh * 0.93)))
        trimmed = ImageEnhance.Brightness(trimmed).enhance(1.12)
        trimmed = ImageEnhance.Color(trimmed).enhance(1.36)
        trimmed = ImageEnhance.Contrast(trimmed).enhance(1.20)

    if is_short:
        fitted = ImageOps.fit(trimmed, (width, height), method=Image.Resampling.LANCZOS)
        base = fitted.convert("RGBA")
        # Bright golden outer border + vibrant saffron-crimson gradient banner (never dark/gloomy)
        scrim = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        s_draw = ImageDraw.Draw(scrim)
        s_draw.rounded_rectangle(
            [16, 16, width - 16, height - 16],
            radius=32,
            outline=(255, 215, 0, 255),
            width=10,
        )
        bx1, by1, bx2, by2 = 36, int(height * 0.72), width - 36, int(height * 0.94)
        banner_h = max(1, by2 - by1)
        grad = Image.new("RGBA", (bx2 - bx1, banner_h), (0, 0, 0, 0))
        g_px = grad.load()
        for gy in range(banner_h):
            t = gy / float(banner_h)
            r_col = int(255 * (1 - t) + 220 * t)
            g_col = int(95 * (1 - t) + 15 * t)
            b_col = int(0 * (1 - t) + 75 * t)
            for gx in range(bx2 - bx1):
                g_px[gx, gy] = (r_col, g_col, b_col, 245)
        mask_b = Image.new("L", (bx2 - bx1, banner_h), 0)
        ImageDraw.Draw(mask_b).rounded_rectangle(
            [0, 0, bx2 - bx1 - 1, banner_h - 1], radius=40, fill=255
        )
        scrim.paste(grad, (bx1, by1), mask_b)
        s_draw.rounded_rectangle(
            [bx1, by1, bx2, by2],
            radius=40,
            outline=(255, 232, 77, 255),
            width=8,
        )
        composed = Image.alpha_composite(base, scrim)
    else:
        # High-CTR Hero-Right + Deep Radial Aura + Left Typography Zone
        hero_w = int(trimmed.width * (height / max(1, trimmed.height)))
        hero_w = max(int(width * 0.52), min(width, hero_w))
        hero = ImageOps.fit(trimmed, (hero_w, height), method=Image.Resampling.LANCZOS).convert("RGBA")

        bg_tint = (14, 6, 26) if style_mode != "C" else (26, 6, 14)
        canvas = Image.new("RGBA", (width, height), (*bg_tint, 255))
        c_draw = ImageDraw.Draw(canvas)
        for r in range(500, 20, -15):
            alpha = int(10 * (1 - r / 500))
            c_draw.ellipse([930 - r, 350 - r, 930 + r, 350 + r], fill=(*accent_rgb, alpha))

        mask = Image.new("L", (hero_w, height), 255)
        m_px = mask.load()
        fade_px = int(hero_w * 0.30)
        for x in range(fade_px):
            val = int(255 * (x / max(1, fade_px)) ** 1.45)
            for y in range(height):
                m_px[x, y] = val
        canvas.paste(hero, (width - hero_w, 0), mask)

        scrim = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        s_px = scrim.load()
        left_span = int(width * 0.58)
        for x in range(left_span):
            alpha = int(232 * (1.0 - (x / float(left_span)) ** 1.5))
            for y in range(height):
                s_px[x, y] = (*bg_tint, alpha)
        composed = Image.alpha_composite(canvas, scrim)

        # Subtle glowing energy orbs arcing around hero (staying clear of bottom-right 22%x18%)
        orb_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        o_draw = ImageDraw.Draw(orb_layer)
        for idx in range(6):
            ang = math.radians(-150 + idx * 28)
            ox = int(930 + 245 * math.cos(ang))
            oy = int(350 + 245 * math.sin(ang))
            if oy < int(height * 0.78) and ox < int(width * 0.95):
                o_draw.ellipse([ox - 16, oy - 16, ox + 16, oy + 16], fill=(*accent_rgb, 110))
                o_draw.ellipse([ox - 7, oy - 7, ox + 7, oy + 7], fill=(255, 250, 220, 230))
        orb_layer = orb_layer.filter(ImageFilter.GaussianBlur(radius=3))
        composed = Image.alpha_composite(composed, orb_layer)

    draw = ImageDraw.Draw(composed)
    draw.rectangle([0, 0, width, 9], fill=(*accent_rgb, 255))
    draw.rectangle([0, height - 9, width, height], fill=(*accent_rgb, 255))

    clean = _clamp_headline(headline, max_words=7 if is_short else 4)
    if is_short:
        lines = textwrap.wrap(clean, width=15)[:3]
        font_sz = 104 if len(lines) <= 2 else 84
        line_spacing = int(font_sz * 1.18)
        y_cursor = int(height * 0.75) if len(lines) <= 2 else int(height * 0.735)
        x_pos = width // 2
        centered = True
    else:
        words = clean.split()
        if len(words) <= 2 and len(clean) <= 13:
            lines = [clean]
        elif len(words) >= 2:
            split_idx = max(1, len(words) // 2)
            lines = [" ".join(words[:split_idx]), " ".join(words[split_idx:])]
        else:
            lines = textwrap.wrap(clean, width=14)[:2]
        max_len = max(len(ln) for ln in lines) if lines else 10
        font_sz = 114 if len(lines) == 1 else (98 if max_len <= 12 else 86)
        line_spacing = int(font_sz * 1.22)
        y_cursor = 185 if len(lines) == 1 else 135
        x_pos = 58
        centered = False

    bg_tmp = output_path.with_suffix(".bg_tmp.png")
    out_tmp = output_path.with_suffix(".out_tmp.png")
    composed.convert("RGB").save(bg_tmp, format="PNG")
    accent_hex = f"#{accent_rgb[0]:02X}{accent_rgb[1]:02X}{accent_rgb[2]:02X}"

    try:
        rendered = _render_html_overlay(
            bg_tmp, lines, out_tmp, width, height, font_sz, y_cursor, x_pos, accent_hex, centered=centered
        )
        if not rendered:
            rendered = _render_ass_overlay(
                bg_tmp, lines, out_tmp, width, height, font_sz, line_spacing, y_cursor, x_pos, accent_rgb, centered=centered
            )
        if rendered and out_tmp.exists():
            with Image.open(out_tmp) as final_im:
                _save_jpeg_under_limit(final_im, output_path)
        else:
            _save_jpeg_under_limit(composed, output_path)
    finally:
        for tmp in (bg_tmp, out_tmp):
            if tmp.exists():
                tmp.unlink(missing_ok=True)

    return output_path


_DEITY_VISUAL_MAP = (
    (("अश्वत्थामा", "ashwatthama"), "immortal warrior Ashwatthama with glowing forehead gem on misty battlefield"),
    (("चाणक्य", "चंद्रगुप्त", "chanakya", "chandragupta"), "ancient royal strategist Chanakya in golden Mauryan palace court"),
    (("गरुड़", "यमराज", "मृत्यु", "garud", "yama"), "mighty golden Garuda soaring over celestial clouds and glowing gates"),
    (("परशुराम", "parashuram"), "sage-warrior Lord Parashurama holding shining divine axe on Himalayan peak"),
    (("कर्ण", "कवच", "सूर्यदेव", "karna", "surya"), "radiant warrior Karna wearing golden solar armor and glowing earrings at dawn"),
    (("केदारनाथ", "भैंसे", "kedarnath"), "snow-crowned Kedarnath temple in Himalayan valley under radiant sunrise"),
    (("महाकाल", "भस्म", "उज्जैन", "mahakal", "ujjain"), "sacred Ujjain Mahakaleshwar temple with glowing golden lamps and Shiva Trishul"),
    (("शिव", "महादेव", "ज्योतिर्लिंग", "कैलाश", "shiva", "mahadev", "jyotirlinga", "kailash"), "Hindu God Lord Shiva Mahadev with trident trishul and crescent moon"),
    (("हनुमान", "बजरंगबली", "hanuman", "bajrangbali"), "Hindu God Lord Hanuman with golden gada mace"),
    (("कृष्ण", "गीता", "द्वारका", "krishna", "gita"), "Hindu God Lord Shri Krishna with peacock feather and flute"),
    (("राम", "रामायण", "अयोध्या", "लक्ष्मण", "उर्मिला", "rama", "ramayan", "lakshman"), "Hindu God Lord Shri Ram with golden bow"),
    (("विष्णु", "नारायण", "एकादशी", "सुदर्शन", "vishnu", "narayana", "ekadashi", "sudarshan"), "Hindu God Lord Vishnu with glowing Sudarshana Chakra and conch"),
    (("गणेश", "गणपति", "ganesh", "ganesha"), "Hindu God Lord Ganesha"),
    (("दुर्गा", "काली", "लक्ष्मी", "सती", "शक्तिपीठ", "durga", "kali", "lakshmi", "devi"), "Hindu Goddess Maa Devi in crimson and gold saree"),
)

_LONG_PALETTE_THEMES = (
    ("radiant royal blue, cyan lightning and bright gold", (255, 224, 65)),
    ("vibrant crimson, vermilion sunrise and molten gold", (255, 195, 45)),
    ("luminous turquoise sky, saffron sunlight and ivory highlights", (255, 230, 80)),
    ("emerald forest aura, sunlit amber rays and warm gold", (255, 210, 60)),
)


def _extract_english_visual_subject(topic: str, headline: str = "", thumbnail_prompt: str = "") -> str:
    """Build a crisp ASCII/English visual description using thumbnail_prompt + Hindi deity mapping."""
    combined_ctx = f"{topic or ''} {headline or ''} {thumbnail_prompt or ''}".lower()
    deity_prefix = ""
    for tokens, desc in _DEITY_VISUAL_MAP:
        if any(tok in combined_ctx for tok in tokens):
            deity_prefix = desc
            break
    ascii_prompt = " ".join("".join(ch if ord(ch) < 128 else " " for ch in (thumbnail_prompt or "")).split())
    ascii_topic = " ".join("".join(ch if ord(ch) < 128 else " " for ch in (topic or "")).split())
    base = ascii_prompt if len(ascii_prompt) >= 24 else (ascii_topic if len(ascii_topic) >= 12 else "")
    if deity_prefix and base:
        if deity_prefix.split()[0].lower() not in base.lower():
            return f"{deity_prefix}, {base}"
        return base
    return deity_prefix or base or "grand sunlit ancient Indian temple in the Himalayas"


def build_long_thumbnail_prompts(topic: str, thumbnail_prompt: str = "", headline: str = "") -> Dict[str, str]:
    """Return 3 distinct visual concept prompts using exact English subject & rotated palettes."""
    subject = _extract_english_visual_subject(topic, headline=headline, thumbnail_prompt=thumbnail_prompt)
    theme_idx = sum(ord(c) for c in f"{topic}{headline}") % len(_LONG_PALETTE_THEMES)
    palette, _ = _LONG_PALETTE_THEMES[theme_idx]
    return {
        "A": (
            f"Vibrant sunlit 16:9 Raja Ravi Varma cinematic 3D mythological illustration of {subject}, "
            f"colourful {palette} palette, bright dramatic focal lighting, crisp subject separation, "
            "NO dark gloomy shadows, strictly NO text, NO letters, NO Devanagari, NO watermark"
        ),
        "B": (
            f"Epic wide-angle mystery composition of {subject}, ancient glowing Sanskrit palm-leaf manuscript "
            f"floating in foreground, {palette}, volumetric sunbeams, vibrant sky, strictly NO text, NO watermark"
        ),
        "C": (
            f"High-tension close-up focal artifact and divine aura for {subject}, "
            "bright crimson-gold and electric cyan contrast, dramatic sky rays, crisp 3D art, strictly NO text, NO watermark"
        ),
    }


def generate_long_ab_thumbnails(
    image_gen_fn: Callable[[str, Path, str], Path],
    topic: str,
    headline_a: str,
    headline_b: str,
    headline_c: str,
    work_dir: Path,
    prefix: str = "long",
    thumbnail_prompt: str = "",
) -> Tuple[Path, Path, Path]:
    """Generate 3 distinct 1280x720 A/B/C thumbnail variants with unique subject, palette & brightness checks."""
    work_dir.mkdir(parents=True, exist_ok=True)
    prompts = build_long_thumbnail_prompts(topic, thumbnail_prompt=thumbnail_prompt, headline=headline_a)
    theme_idx = sum(ord(c) for c in f"{topic}{headline_a}") % len(_LONG_PALETTE_THEMES)
    _, accent_a = _LONG_PALETTE_THEMES[theme_idx]
    specs = [
        ("A", headline_a, accent_a),         # Rotated vivid accent per video
        ("B", headline_b, (255, 145, 0)),    # Saffron Amber
        ("C", headline_c, (255, 69, 58)),    # High-Tension Red-Gold
    ]
    outputs: List[Path] = []
    for variant, hl, accent in specs:
        raw_p = work_dir / f"{prefix}_thumb_{variant}_raw.png"
        out_p = work_dir / f"{prefix}_thumb_{variant}.jpg"
        image_gen_fn(prompts[variant], raw_p, "16:9")
        compose_thumbnail(
            raw_p, hl, out_p, width=1280, height=720,
            accent_rgb=accent, style_mode=variant, is_short=False,
        )
        ok, mean_b, std_c = validate_thumbnail_quality(out_p)
        if not ok or mean_b < 48.0 or std_c < 35.0:
            with Image.open(out_p) as im:
                boost = 1.32 if mean_b < 40 else (1.18 if mean_b < 48 else 0.94)
                boosted = ImageEnhance.Brightness(im).enhance(boost)
                boosted = ImageEnhance.Contrast(boosted).enhance(1.22)
                _save_jpeg_under_limit(boosted, out_p)
        print(
            f"[thumbnail] Variant {variant}: {out_p.name} "
            f"({out_p.stat().st_size / 1024:.1f} KB, bright={mean_b:.1f}, contrast={std_c:.1f})"
        )
        outputs.append(out_p)
    return outputs[0], outputs[1], outputs[2]


def generate_short_thumbnail(
    image_gen_fn: Callable[[str, Path, str], Path],
    topic: str,
    headline: str,
    output_path: Path,
    accent_rgb: Tuple[int, int, int] = (255, 215, 0),
) -> Path:
    """Generate a vertical 1080x1920 9:16 custom thumbnail for Shorts."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    raw_p = output_path.with_suffix(".raw.png")
    combined_ctx = f"{topic or ''} {headline or ''}".lower()
    deity_prefix = ""
    for tokens, desc in (
        (("शिव", "महादेव", "ज्योतिर्लिंग", "कैलाश", "shiva", "mahadev", "jyotirlinga", "kailash"), "Hindu God Lord Shiva Mahadev with trident trishul and crescent moon"),
        (("हनुमान", "बजरंगबली", "hanuman", "bajrangbali"), "Hindu God Lord Hanuman with golden gada mace"),
        (("कृष्ण", "गीता", "द्वारका", "krishna", "gita"), "Hindu God Lord Shri Krishna with peacock feather and flute"),
        (("राम", "रामायण", "अयोध्या", "rama", "ramayan"), "Hindu God Lord Shri Ram with golden bow"),
        (("विष्णु", "नारायण", "एकादशी", "vishnu", "narayana", "ekadashi"), "Hindu God Lord Vishnu with Sudarshana Chakra and conch"),
        (("गणेश", "गणपति", "ganesh", "ganesha"), "Hindu God Lord Ganesha"),
        (("दुर्गा", "काली", "लक्ष्मी", "सती", "शक्तिपीठ", "durga", "kali", "lakshmi", "devi"), "Hindu Goddess Maa Devi in crimson and gold saree"),
    ):
        if any(tok in combined_ctx for tok in tokens):
            deity_prefix = desc
            break
    safe_topic = "".join(ch for ch in (topic or "") if ord(ch) < 128).strip() or "sacred Hindu temple"
    if deity_prefix and deity_prefix.split()[2].lower() not in safe_topic.lower():
        safe_topic = f"{deity_prefix}, {safe_topic}"
    prompt = (
        f"Bright sunlit colourful vertical 9:16 Raja Ravi Varma style Indian mythological artwork of {safe_topic}, "
        "vibrant saffron gold red and turquoise palette, luminous divine glow, NO dark or gloomy shadows, "
        "pure illustration with strictly NO text, NO letters, NO Devanagari, NO words, NO watermark"
    )
    image_gen_fn(prompt, raw_p, "9:16")
    return compose_thumbnail(
        raw_p, headline, output_path, width=1080, height=1920,
        accent_rgb=accent_rgb, style_mode="A", is_short=True,
    )
