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
        trimmed = ImageEnhance.Brightness(trimmed).enhance(1.10)
        trimmed = ImageEnhance.Color(trimmed).enhance(1.06)
        trimmed = ImageEnhance.Contrast(trimmed).enhance(1.14)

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

        # Movie-poster hero layout: keep hero fully visible with soft edge glow (no thick opaque box/oval)
        scrim = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        s_px = scrim.load()
        left_span = int(width * 0.44)
        for x in range(left_span):
            alpha = int(170 * (1.0 - (x / float(left_span)) ** 1.6))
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
            raise RuntimeError(
                "Thumbnail text rendering failed (Playwright Chromium and FFmpeg libass both unavailable); "
                "refusing to emit blank/tofu fallback thumbnail."
            )
    finally:
        for tmp in (bg_tmp, out_tmp):
            if tmp.exists():
                tmp.unlink(missing_ok=True)

    return output_path


_DEITY_VISUAL_MAP = (
    (("अश्वत्थामा", "ashwatthama"), "fierce immortal Mahabharata warrior Ashwatthama with glowing cracked forehead gem socket, long wind-swept dark hair, rudraksha beads, battle-scarred tattered royal armor on misty Kurukshetra battlefield ruins"),
    (("चाणक्य", "चंद्रगुप्त", "chanakya", "chandragupta"), "ancient royal strategist Chanakya in golden Mauryan palace court"),
    (("वैतरणी", "vaitarani"), "Garuda Purana churning boiling crimson-amber Vaitarani river between dark volcanic sandstone cliffs with a clothed soul in white dhoti gazing across toward sunlit golden gates (NO bird, NO eagle)"),
    (("रुद्राक्ष", "rudraksha"), "glowing sacred brown Rudraksha mala around a peaceful elderly Indian devotee radiating golden Shiva shield light pushing back horned Yamdoot messengers in amber smoke (NO bird, NO eagle)"),
    (("यमदूत", "नरक", "यमलोक", "yamdoot", "yamalok", "narak"), "fearsome regal Lord Yamraj and dark-armored horned Yamdoot guards holding blazing golden paash noose inside glowing ember-lit sandstone court of Yamalok facing a fully clothed white-dhoti soul (NO bird, NO eagle)"),
    (("गरुड़", "यमराज", "मृत्यु", "garud", "yama"), "dramatic Garuda Purana Yamalok afterlife court with regal Lord Yamraj holding golden danda mace amidst warm glowing amber mist and ancient sandstone temple gates facing a luminous clothed soul (NO generic soaring bird)"),
    (("परशुराम", "parashuram"), "sage-warrior Lord Parashurama holding shining divine axe on Himalayan peak"),
    (("कर्ण", "कवच", "सूर्यदेव", "karna", "surya"), "radiant warrior Karna wearing golden solar armor and glowing earrings at dawn"),
    (("केदारनाथ", "भैंसे", "kedarnath"), "snow-crowned Kedarnath temple in Himalayan valley under radiant sunrise"),
    (("महाकाल", "भस्म", "उज्जैन", "mahakal", "ujjain"), "sacred Ujjain Mahakaleshwar temple with glowing golden lamps and Shiva Trishul"),
    (("शिव", "महादेव", "ज्योतिर्लिंग", "कैलाश", "shiva", "mahadev", "jyotirlinga", "kailash"), "Hindu God Lord Shiva Mahadev with two arms, trident trishul and crescent moon"),
    (("हनुमान", "बजरंगबली", "hanuman", "bajrangbali"), "Hindu God Lord Hanuman with two arms holding golden gada mace (NO trident, NO trishul)"),
    (("कृष्ण", "गीता", "द्वारका", "krishna", "gita"), "Hindu God Lord Shri Krishna with two arms, peacock feather and flute (NO trident, NO trishul)"),
    (("राम", "रामायण", "अयोध्या", "लक्ष्मण", "उर्मिला", "rama", "ramayan", "lakshman"), "Hindu God Lord Shri Ram with two arms holding golden bow (NO trident, NO trishul)"),
    (("विष्णु", "नारायण", "एकादशी", "द्वादशी", "vishnu", "narayana", "ekadashi", "dwadashi"), "Hindu God Lord Vishnu with exactly four arms holding Sudarshana Chakra, conch shell, lotus and golden gada mace (NO trident, NO trishul, NOT six arms)"),
    (("गणेश", "गणपति", "ganesh", "ganesha"), "Hindu God Lord Ganesha with elephant head and four arms holding laddu and lotus"),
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
        ("A", headline_a, headline_b, "#FFE600", "HERO_LEFT"),
        ("B", headline_b, headline_c, "#FFBE0B", "TOP_LEFT_STORY"),
        ("C", headline_c, headline_a, "#FF5A36", "HERO_RIGHT_BADGE"),
    ]
    badge_guess = ""
    low_t = f"{topic or ''} {headline_a or ''}".lower()
    for tokens, bname in (
        (("गरुड़", "garud", "मृत्यु"), "गरुड़ पुराण"),
        (("शिव", "महादेव", "महाकाल", "कैलाश", "ज्योतिर्लिंग", "shiva", "kailash"), "शिव पुराण"),
        (("गीता", "gita"), "श्रीमद्भगवद्गीता"),
        (("महाभारत", "अर्जुन", "कर्ण", "अश्वत्थामा", "इन्द्रप्रस्थ", "mahabharat"), "महाभारत"),
        (("हनुमान", "रामायण", "अयोध्या", "राम", "hanuman", "ramayan"), "वाल्मीकि रामायण"),
        (("विष्णु", "एकादशी", "सुदर्शन", "vishnu", "ekadashi"), "विष्णु पुराण"),
        (("गणेश", "वेदव्यास", "ganesh"), "गणेश पुराण"),
        (("जगन्नाथ", "jagannath"), "स्कंद पुराण"),
    ):
        if any(tok in low_t for tok in tokens):
            badge_guess = bname
            break

    outputs: List[Path] = []
    for variant, hl_pri, hl_sec, pri_hex, arch in specs:
        raw_p = work_dir / f"{prefix}_thumb_{variant}_raw.png"
        out_p = work_dir / f"{prefix}_thumb_{variant}.jpg"
        image_gen_fn(prompts[variant], raw_p, "16:9")
        render_viral_long_thumbnail(
            raw_p,
            primary_hook=hl_pri,
            secondary_question=hl_sec if hl_sec != hl_pri else "",
            output_path=out_p,
            scripture_badge=badge_guess,
            accent_pill="असली सच!" if variant == "C" else "",
            archetype=arch,
            width=1280,
            height=720,
            primary_hex=pri_hex,
        )
        ok, mean_b, std_c = validate_thumbnail_quality(out_p)
        if not ok or mean_b < 58.0 or std_c < 40.0:
            with Image.open(out_p) as im:
                if mean_b < 58.0:
                    boost = min(1.55, max(1.18, 66.0 / max(18.0, mean_b)))
                elif mean_b > 215.0:
                    boost = 0.90
                else:
                    boost = 1.0
                boosted = ImageEnhance.Brightness(im).enhance(boost)
                boosted = ImageEnhance.Contrast(boosted).enhance(1.18)
                boosted = ImageEnhance.Color(boosted).enhance(1.10)
                _save_jpeg_under_limit(boosted, out_p)
                _, mean_b, std_c = validate_thumbnail_quality(out_p)
        print(
            f"[thumbnail] Variant {variant} ({arch}): {out_p.name} "
            f"({out_p.stat().st_size / 1024:.1f} KB, bright={mean_b:.1f}, contrast={std_c:.1f})"
        )
        outputs.append(out_p)
    return outputs[0], outputs[1], outputs[2]


def render_viral_long_thumbnail(
    bg_path: Path,
    primary_hook: str,
    secondary_question: str,
    output_path: Path,
    scripture_badge: str = "",
    accent_pill: str = "",
    archetype: str = "HERO_LEFT",
    width: int = 1280,
    height: int = 720,
    primary_hex: str = "#FFE600",
    pill_bg_hex: str = "#C81D25",
    crop_anchor: str = "center",
) -> Path:
    """
    High-CTR YouTube mythology thumbnail compositor modeled on top viral channels
    (The Divine Tales / Hyper Quest):
    - Real cinematic artwork cropped to fill 16:9 cleanly.
    - Localized soft dark gradient scrim strictly behind text (never muddies hero art).
    - 2-tier Devanagari typography: HUGE electric yellow hook + crisp white question.
    - Compact scripture authority badge (e.g. 'गरुड़ पुराण', 'शिव पुराण').
    - Optional tilted curiosity pill badge (e.g. '99% नहीं जानते!').
    - 4 layout archetypes: HERO_LEFT, TOP_LEFT_STORY, HERO_RIGHT_BADGE, CENTER_CINEMATIC.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(bg_path) as raw:
        im = ImageOps.exif_transpose(raw).convert("RGB")
        # Smart focal crop to exact 16:9 keeping hero face/subject framed
        centering = {
            "top": (0.5, 0.22),
            "bottom": (0.5, 0.78),
            "left": (0.28, 0.45),
            "right": (0.72, 0.45),
            "center": (0.5, 0.38),
        }.get(crop_anchor, (0.5, 0.38))
        fitted = ImageOps.fit(im, (width, height), method=Image.Resampling.LANCZOS, centering=centering)
        fitted = ImageEnhance.Brightness(fitted).enhance(1.08)
        fitted = ImageEnhance.Color(fitted).enhance(1.08)
        fitted = ImageEnhance.Contrast(fitted).enhance(1.12)
        fitted = ImageEnhance.Sharpness(fitted).enhance(1.12)
        bg_tmp = output_path.with_suffix(".viral_bg.png")
        fitted.save(bg_tmp, format="PNG")

    b64_bg = base64.b64encode(bg_tmp.read_bytes()).decode("ascii")
    p_txt = html_lib.escape((primary_hook or "").strip())
    s_txt = html_lib.escape((secondary_question or "").strip())
    b_txt = html_lib.escape((scripture_badge or "").strip())
    a_txt = html_lib.escape((accent_pill or "").strip())

    # Dynamic font sizing so Hindi matras stay huge yet never overflow
    p_len = len((primary_hook or "").strip())
    s_len = len((secondary_question or "").strip())
    p_size = 114 if p_len <= 11 else (98 if p_len <= 15 else (84 if p_len <= 20 else 72))
    s_size = 58 if s_len <= 20 else (50 if s_len <= 26 else 44)

    if archetype == "HERO_LEFT":
        scrim = "linear-gradient(270deg, rgba(4,4,10,0.88) 0%, rgba(4,4,10,0.68) 46%, rgba(4,4,10,0.0) 76%)"
        box_css = "right:52px; top:112px; width:650px; text-align:right;"
        badge_css = "right:52px; top:42px;"
        pill_css = "right:56px; top:445px; transform:rotate(-3deg);"
    elif archetype == "TOP_LEFT_STORY":
        scrim = "radial-gradient(ellipse 72% 68% at 24% 26%, rgba(4,4,10,0.84) 0%, rgba(4,4,10,0.45) 58%, rgba(4,4,10,0.0) 88%)"
        box_css = "left:54px; top:48px; width:760px; text-align:left;"
        badge_css = "right:48px; top:40px;"
        pill_css = "left:58px; top:325px; transform:rotate(-2deg);"
    elif archetype == "HERO_RIGHT_BADGE":
        scrim = "linear-gradient(90deg, rgba(4,4,10,0.90) 0%, rgba(4,4,10,0.68) 46%, rgba(4,4,10,0.0) 78%)"
        box_css = "left:54px; bottom:92px; width:660px; text-align:left;"
        badge_css = "left:54px; top:44px;"
        pill_css = "left:56px; top:158px; transform:rotate(-4deg);"
    else:  # CENTER_CINEMATIC
        scrim = "linear-gradient(180deg, rgba(4,4,10,0.88) 0%, rgba(4,4,10,0.52) 42%, rgba(4,4,10,0.0) 68%)"
        box_css = "left:64px; right:64px; top:38px; text-align:center;"
        badge_css = "left:50%; transform:translateX(-50%); bottom:40px;"
        pill_css = "left:54px; top:42px; transform:rotate(-4deg);"

    badge_html = (
        f'<div class="badge" style="{badge_css}">{b_txt}</div>' if b_txt else ""
    )
    pill_html = (
        f'<div class="pill" style="{pill_css}">{a_txt}</div>' if a_txt else ""
    )
    sec_html = f'<div class="sec">{s_txt}</div>' if s_txt else ""

    doc = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><style>
* {{ margin:0; padding:0; box-sizing:border-box; }}
body {{
  width:{width}px; height:{height}px; overflow:hidden; position:relative;
  background:#05050a url('data:image/png;base64,{b64_bg}') center/cover no-repeat;
  font-family:'Noto Sans Devanagari','Nirmala UI','Khand','Lohit Devanagari',sans-serif;
}}
.scrim {{
  position:absolute; inset:0;
  background:{scrim};
}}
.frame {{
  position:absolute; inset:0;
  box-shadow: inset 0 0 90px rgba(0,0,0,0.45);
}}
.tbox {{
  position:absolute; {box_css}
  z-index:4;
}}
.pri {{
  font-size:{p_size}px; font-weight:900; line-height:1.12;
  color:{primary_hex};
  -webkit-text-stroke: {max(8, p_size // 12)}px #05050A;
  paint-order: stroke fill;
  text-shadow: 0 10px 24px rgba(0,0,0,0.96), 0 4px 8px rgba(0,0,0,1);
  letter-spacing:-0.5px;
}}
.sec {{
  margin-top:12px;
  font-size:{s_size}px; font-weight:800; line-height:1.18;
  color:#FFFFFF;
  -webkit-text-stroke: {max(6, s_size // 10)}px #05050A;
  paint-order: stroke fill;
  text-shadow: 0 8px 20px rgba(0,0,0,0.95), 0 3px 6px rgba(0,0,0,1);
}}
.badge {{
  position:absolute; z-index:5;
  padding:8px 22px; border-radius:10px;
  background:rgba(12,10,18,0.86);
  border:3px solid {primary_hex};
  color:{primary_hex};
  font-size:30px; font-weight:800;
  box-shadow:0 6px 16px rgba(0,0,0,0.85);
  white-space:nowrap;
}}
.pill {{
  position:absolute; z-index:6;
  padding:10px 24px; border-radius:12px;
  background:{pill_bg_hex};
  border:3px solid #FFFFFF;
  color:#FFFFFF;
  font-size:32px; font-weight:900;
  box-shadow:0 8px 22px rgba(0,0,0,0.9);
  white-space:nowrap;
}}
</style></head><body>
<div class="scrim"></div>
<div class="frame"></div>
{badge_html}
<div class="tbox">
  <div class="pri">{p_txt}</div>
  {sec_html}
</div>
{pill_html}
</body></html>"""

    out_tmp = output_path.with_suffix(".viral_out.png")
    rendered = False
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": width, "height": height})
            page.set_content(doc, wait_until="load")
            page.screenshot(path=str(out_tmp), type="png")
            browser.close()
        rendered = out_tmp.exists() and out_tmp.stat().st_size > 10_000
    except Exception as exc:
        print(f"[thumbnail] Playwright viral render fallback: {exc}")

    try:
        if rendered:
            with Image.open(out_tmp) as final_im:
                _save_jpeg_under_limit(final_im, output_path)
        else:
            # Clean FFmpeg libass fallback if Playwright unavailable (never silently emit broken boxes)
            print("[thumbnail] WARN: Playwright failed for viral long thumb; attempting libass compose.")
            compose_thumbnail(bg_tmp, f"{primary_hook} {secondary_question}".strip(), output_path, width=width, height=height, is_short=False)
    finally:
        for tmp in (bg_tmp, out_tmp):
            if tmp.exists():
                tmp.unlink(missing_ok=True)
    return output_path


def render_viral_short_thumbnail(
    bg_path: Path,
    primary_hook: str,
    secondary_question: str,
    output_path: Path,
    scripture_badge: str = "",
    width: int = 1080,
    height: int = 1920,
    primary_hex: str = "#FFE600",
    crop_anchor: str = "center",
) -> Path:
    """
    High-CTR 9:16 vertical YouTube Short thumbnail (1080x1920) using real artwork:
    - Vivid color-graded deity/story focal art filling the entire 9:16 canvas.
    - Localized soft bottom & top scrims (never muddies the central deity face).
    - Compact scripture badge at top + bold 2-tier electric-yellow & white hook
      in the lower safe band (above YouTube Shorts UI chrome).
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(bg_path) as raw:
        im = ImageOps.exif_transpose(raw).convert("RGB")
        centering = {
            "top": (0.5, 0.25),
            "bottom": (0.5, 0.72),
            "left": (0.28, 0.45),
            "right": (0.72, 0.45),
            "center": (0.5, 0.40),
        }.get(crop_anchor, (0.5, 0.40))
        fitted = ImageOps.fit(im, (width, height), method=Image.Resampling.LANCZOS, centering=centering)
        fitted = ImageEnhance.Brightness(fitted).enhance(1.08)
        fitted = ImageEnhance.Color(fitted).enhance(1.08)
        fitted = ImageEnhance.Contrast(fitted).enhance(1.12)
        fitted = ImageEnhance.Sharpness(fitted).enhance(1.10)
        bg_tmp = output_path.with_suffix(".s_bg.png")
        fitted.save(bg_tmp, format="PNG")

    b64_bg = base64.b64encode(bg_tmp.read_bytes()).decode("ascii")
    p_txt = html_lib.escape((primary_hook or "").strip())
    s_txt = html_lib.escape((secondary_question or "").strip())
    b_txt = html_lib.escape((scripture_badge or "").strip())

    p_len = len((primary_hook or "").strip())
    s_len = len((secondary_question or "").strip())
    p_size = 112 if p_len <= 11 else (96 if p_len <= 15 else (82 if p_len <= 20 else 72))
    s_size = 60 if s_len <= 20 else (52 if s_len <= 28 else 46)

    badge_html = f'<div class="badge">{b_txt}</div>' if b_txt else ""
    sec_html = f'<div class="sec">{s_txt}</div>' if s_txt else ""

    doc = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><style>
* {{ margin:0; padding:0; box-sizing:border-box; }}
body {{
  width:{width}px; height:{height}px; overflow:hidden; position:relative;
  background:#05050a url('data:image/png;base64,{b64_bg}') center/cover no-repeat;
  font-family:'Noto Sans Devanagari','Nirmala UI','Khand','Lohit Devanagari',sans-serif;
}}
.scrim-top {{
  position:absolute; left:0; right:0; top:0; height:320px;
  background:linear-gradient(180deg, rgba(4,4,10,0.72) 0%, rgba(4,4,10,0.0) 100%);
}}
.scrim-bot {{
  position:absolute; left:0; right:0; bottom:0; height:860px;
  background:linear-gradient(0deg, rgba(4,4,10,0.92) 0%, rgba(4,4,10,0.76) 48%, rgba(4,4,10,0.0) 100%);
}}
.badge {{
  position:absolute; left:50%; top:96px; transform:translateX(-50%);
  padding:12px 32px; border-radius:14px;
  background:rgba(12,10,18,0.86);
  border:4px solid {primary_hex};
  color:{primary_hex};
  font-size:38px; font-weight:900;
  box-shadow:0 8px 22px rgba(0,0,0,0.9);
  white-space:nowrap; z-index:5;
}}
.tbox {{
  position:absolute; left:56px; right:56px; bottom:240px;
  text-align:center; z-index:4;
}}
.pri {{
  font-size:{p_size}px; font-weight:900; line-height:1.12;
  color:{primary_hex};
  -webkit-text-stroke:{max(10, p_size // 10)}px #05050A;
  paint-order:stroke fill;
  text-shadow:0 12px 26px rgba(0,0,0,0.96), 0 4px 10px rgba(0,0,0,1);
}}
.sec {{
  margin-top:18px;
  font-size:{s_size}px; font-weight:800; line-height:1.20;
  color:#FFFFFF;
  -webkit-text-stroke:{max(7, s_size // 9)}px #05050A;
  paint-order:stroke fill;
  text-shadow:0 10px 22px rgba(0,0,0,0.96), 0 4px 8px rgba(0,0,0,1);
}}
</style></head><body>
<div class="scrim-top"></div>
<div class="scrim-bot"></div>
{badge_html}
<div class="tbox">
  <div class="pri">{p_txt}</div>
  {sec_html}
</div>
</body></html>"""

    out_tmp = output_path.with_suffix(".s_out.png")
    rendered = False
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": width, "height": height})
            page.set_content(doc, wait_until="load")
            page.screenshot(path=str(out_tmp), type="png")
            browser.close()
        rendered = out_tmp.exists() and out_tmp.stat().st_size > 10_000
    except Exception as exc:
        print(f"[thumbnail] Playwright Short render fallback: {exc}")

    try:
        if rendered:
            with Image.open(out_tmp) as final_im:
                _save_jpeg_under_limit(final_im, output_path)
        else:
            compose_thumbnail(bg_tmp, f"{primary_hook} {secondary_question}".strip(), output_path, width=width, height=height, is_short=True)
    finally:
        for tmp in (bg_tmp, out_tmp):
            if tmp.exists():
                tmp.unlink(missing_ok=True)
    return output_path


def generate_short_thumbnail(
    image_gen_fn: Callable[[str, Path, str], Path],
    topic: str,
    headline: str,
    output_path: Path,
    accent_rgb: Tuple[int, int, int] = (255, 215, 0),
    subject_hint: str = "",
) -> Path:
    """Generate a vertical 1080x1920 9:16 custom thumbnail for Shorts."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    raw_p = output_path.with_suffix(".raw.png")
    # Prioritize focal title/headline context over broad English prompt so secondary deities
    # (e.g. "Krishna cursed Ashwatthama") never hijack the hero subject.
    primary_ctx = f"{subject_hint or ''} {headline or ''} {topic or ''}".lower()
    deity_prefix = ""
    for tokens, desc in _DEITY_VISUAL_MAP:
        if any(tok in primary_ctx for tok in tokens):
            deity_prefix = desc
            break
    safe_topic = "".join(ch for ch in (topic or "") if ord(ch) < 128).strip()
    if deity_prefix:
        # If the focal subject is Ashwatthama/Chanakya/Karna/etc., lead firmly with it and
        # avoid letting a secondary "Krishna"/"flute" phrase override the artwork.
        hero_marker = deity_prefix.split()[0].lower()
        if "ashwatthama" in deity_prefix.lower():
            safe_topic = deity_prefix
        elif safe_topic and hero_marker not in safe_topic.lower():
            safe_topic = f"{deity_prefix}, {safe_topic}"
        elif not safe_topic:
            safe_topic = deity_prefix
    elif not safe_topic:
        safe_topic = "sacred ancient Hindu temple at golden sunrise"

    is_dramatic = any(
        tok in primary_ctx
        for tok in ("श्राप", "शाप", "मृत्यु", "क्रोध", "वध", "प्रलय", "नरक", "कलयुग", "भयानक", "curse", "death", "war", "battlefield", "ashwatthama", "wrath")
    )
    # Film-grade color & bright contrast (avoid neon oversaturation & muddy dark shadows)
    palette_clause = (
        "dramatic sunlit golden-amber and deep crimson twilight atmosphere with volumetric rim light, "
        "natural filmic color grading, bright readable subject faces (NOT neon oversaturated, NOT pitch black)"
        if is_dramatic
        else "warm luminous golden sunlight, natural cinematic film color grading, bright clear deity expression, "
             "rich sandstone and sky detail (NOT neon oversaturated, NOT dark shadows)"
    )
    prompt = (
        f"Ultra-detailed vertical 9:16 Raja Ravi Varma meets cinematic 3D Indian mythological artwork of {safe_topic}, "
        f"{palette_clause}, "
        "anatomically accurate face and hands, pure clean background illustration with strictly NO text, NO letters, "
        "NO Devanagari, NO Sanskrit script, NO runes, NO glyphs, NO symbols in rays, NO calligraphy, NO words, NO watermark"
    )
    image_gen_fn(prompt, raw_p, "9:16")
    # Split headline cleanly into 2-tier viral Short hook + question
    words = [w for w in str(headline or "").split() if w.strip()]
    if len(words) >= 5:
        mid = max(2, len(words) // 2)
        pri = " ".join(words[:mid])
        sec = " ".join(words[mid:])
    else:
        pri = " ".join(words) or "असली रहस्य!"
        sec = ""
    badge = ""
    low_c = f"{subject_hint or ''} {topic or ''} {headline or ''}".lower()
    for tokens, bname in (
        (("गरुड़", "garud", "यमदूत", "यमराज", "यमलोक", "वैतरणी", "नरक", "मृत्यु", "yamdoot", "yamalok", "vaitarani", "narak"), "गरुड़ पुराण"),
        (("शिव", "महादेव", "महाकाल", "कैलाश", "ज्योतिर्लिंग", "shiva"), "शिव पुराण"),
        (("गीता", "gita"), "श्रीमद्भगवद्गीता"),
        (("अश्वत्थामा", "ashwatthama"), "महाभारत रहस्य"),
        (("महाभारत", "अर्जुन", "कर्ण"), "महाभारत"),
        (("हनुमान", "रामायण", "अयोध्या", "राम", "hanuman"), "वाल्मीकि रामायण"),
        (("विष्णु", "एकादशी", "सुदर्शन", "vishnu"), "विष्णु पुराण"),
        (("गणेश", "ganesh"), "गणेश पुराण"),
    ):
        if any(tok in low_c for tok in tokens):
            badge = bname
            break
    out_p = render_viral_short_thumbnail(
        raw_p,
        primary_hook=pri,
        secondary_question=sec,
        output_path=output_path,
        scripture_badge=badge,
        width=1080,
        height=1920,
    )
    ok, mean_b, std_c = validate_thumbnail_quality(out_p)
    if not ok or mean_b < 58.0 or std_c < 40.0:
        with Image.open(out_p) as im:
            if mean_b < 58.0:
                boost = min(1.55, max(1.18, 66.0 / max(18.0, mean_b)))
            elif mean_b > 215.0:
                boost = 0.90
            else:
                boost = 1.0
            boosted = ImageEnhance.Brightness(im).enhance(boost)
            boosted = ImageEnhance.Contrast(boosted).enhance(1.18)
            boosted = ImageEnhance.Color(boosted).enhance(1.10)
            _save_jpeg_under_limit(boosted, out_p)
    return out_p
