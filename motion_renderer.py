"""
Programmatic 30fps Data-Driven Motion Graphics Renderer for AutoStack Lab v6.0.
Renders animated dollar counters, bar comparison races, sequential node-flow diagrams,
and live terminal proof cards directly to MP4 via Pillow + FFmpeg rawvideo pipe.
"""

import json
import math
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from PIL import Image, ImageDraw, ImageFont


def _font(size: int, mono: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
            "DejaVuSansMono-Bold.ttf",
            "C:/Windows/Fonts/consolab.ttf",
        ]
        if mono
        else [
            "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf",
            "/usr/share/fonts/opentype/noto/NotoSansDevanagari-Bold.ttf",
            "/usr/share/fonts/truetype/lohit-devanagari/Lohit-Devanagari.ttf",
            "C:/Windows/Fonts/NirmalaB.ttf",
            "C:/Windows/Fonts/mangalb.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
        ]
    )
    for path in candidates:
        try:
            return ImageFont.truetype(path, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def _ease_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


def _draw_cosmic_backdrop(width: int, height: int) -> Image.Image:
    img = Image.new("RGB", (width, height), (12, 6, 24))
    draw = ImageDraw.Draw(img)
    cx, cy = width // 2, int(height * 0.44)
    for r in range(min(width, height) // 2, 40, -60):
        shade = max(14, 40 - r // 22)
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(shade + 22, shade + 6, shade + 34), width=2)
    draw.rectangle([width // 5, 0, (width * 4) // 5, 6], fill=(255, 153, 51))
    return img


def _render_sacred_mandala(
    draw: ImageDraw.ImageDraw,
    w: int,
    h: int,
    progress: float,
    data: Dict[str, Any],
) -> None:
    title = str(data.get("title", "SANATAN SHASTRA GYAN"))[:44]
    subtitle = str(data.get("subtitle", "सनातन धर्म एवं पुराण रहस्य"))[:50]
    cx, cy = w // 2, int(h * 0.42)
    base_r = 250 if w >= 1920 else 230
    eased = _ease_out_cubic(min(1.0, progress * 1.4))

    # Rotating outer & inner sacred geometry rings
    for ring_idx, (radius, spokes, speed, color) in enumerate(
        [
            (base_r, 12, 1.0, (255, 153, 51)),
            (int(base_r * 0.76), 8, -1.5, (255, 215, 0)),
            (int(base_r * 0.50), 6, 2.2, (255, 180, 70)),
        ]
    ):
        r_now = int(radius * (0.7 + 0.3 * eased))
        draw.ellipse([cx - r_now, cy - r_now, cx + r_now, cy + r_now], outline=color, width=4)
        angle_offset = progress * math.pi * 2 * speed
        for k in range(spokes):
            ang = angle_offset + (2 * math.pi * k / spokes)
            px = cx + int(r_now * math.cos(ang))
            py = cy + int(r_now * math.sin(ang))
            draw.line([(cx, cy), (px, py)], fill=(90, 48, 22), width=2)
            draw.ellipse([px - 8, py - 8, px + 8, py + 8], fill=color)

    # Pulsing central divine core
    pulse = 1.0 + 0.12 * math.sin(progress * math.pi * 4)
    core_r = int(46 * pulse)
    draw.ellipse([cx - core_r, cy - core_r, cx + core_r, cy + core_r], fill=(255, 215, 0), outline=(255, 153, 51), width=6)

    # Floating golden embers
    for i in range(18):
        ex = int(((i * 97 + progress * 140) % w))
        ey = int(h - ((i * 113 + progress * h * 0.85) % h))
        er = 3 + (i % 4)
        draw.ellipse([ex - er, ey - er, ex + er, ey + er], fill=(255, 200, 80))

    f_title = _font(50 if w >= 1920 else 44)
    f_sub = _font(32 if w >= 1920 else 28)
    tb = draw.textbbox((0, 0), title, font=f_title)
    draw.text((cx - (tb[2] - tb[0]) // 2, cy + base_r + 56), title, font=f_title, fill=(255, 235, 180))
    sb = draw.textbbox((0, 0), subtitle, font=f_sub)
    draw.text((cx - (sb[2] - sb[0]) // 2, cy + base_r + 124), subtitle, font=f_sub, fill=(255, 153, 51))


def _render_shloka_reveal(
    draw: ImageDraw.ImageDraw,
    w: int,
    h: int,
    progress: float,
    data: Dict[str, Any],
) -> None:
    title = str(data.get("title", "शास्त्र वचन"))[:42]
    lines: List[str] = data.get("lines") or [title]
    pad_x = 120 if w >= 1920 else 72
    box_y = int(h * 0.24)
    box_h = int(h * 0.44)
    eased = _ease_out_cubic(min(1.0, progress * 1.5))
    cur_w = int((w - pad_x * 2) * eased)

    draw.rounded_rectangle([pad_x, box_y, pad_x + max(40, cur_w), box_y + box_h], radius=24, fill=(24, 14, 44), outline=(255, 180, 60), width=4)
    f_hdr = _font(36 if w >= 1920 else 32)
    f_body = _font(44 if w >= 1920 else 36)
    draw.text((pad_x + 42, box_y + 34), title, font=f_hdr, fill=(255, 153, 51))

    visible_count = max(1, int(len(lines) * min(1.0, progress * 1.4)) + 1)
    for idx, line in enumerate(lines[:visible_count]):
        ly = box_y + 112 + idx * (64 if w >= 1920 else 56)
        if ly < box_y + box_h - 40:
            draw.text((pad_x + 42, ly), str(line)[:42], font=f_body, fill=(255, 244, 214))

    for i in range(14):
        ex = int(((i * 131 + progress * 110) % w))
        ey = int(h - ((i * 89 + progress * h * 0.7) % h))
        draw.ellipse([ex - 3, ey - 3, ex + 3, ey + 3], fill=(255, 215, 0))


def _render_cosmic_timeline(
    draw: ImageDraw.ImageDraw,
    w: int,
    h: int,
    progress: float,
    data: Dict[str, Any],
) -> None:
    title = str(data.get("title", "कथा क्रम"))[:40]
    steps: List[str] = (data.get("steps") or ["प्रारंभ", "रहस्य", "परीक्षा", "सत्य"])[:4]
    f_title = _font(44 if w >= 1920 else 36)
    f_step = _font(28 if w >= 1920 else 24)
    tb = draw.textbbox((0, 0), title, font=f_title)
    draw.text((w // 2 - (tb[2] - tb[0]) // 2, int(h * 0.16)), title, font=f_title, fill=(255, 225, 160))

    n = max(1, len(steps))
    vertical = h > w
    eased = _ease_out_cubic(min(1.0, progress * 1.3))
    for i, step in enumerate(steps):
        active = eased >= (i / n)
        fill_c = (255, 153, 51) if active else (45, 28, 74)
        txt_c = (255, 245, 220) if active else (150, 130, 175)
        if vertical:
            cx, cy = w // 2, int(h * (0.30 + i * 0.13))
            bw, bh = w - 180, 96
            if i > 0:
                prev_cy = int(h * (0.30 + (i - 1) * 0.13))
                draw.line([(cx, prev_cy + 48), (cx, cy - 48)], fill=fill_c, width=6)
        else:
            cx = int(w * (0.16 + i * 0.22))
            cy = int(h * 0.50)
            bw, bh = 300, 110
            if i > 0:
                prev_cx = int(w * (0.16 + (i - 1) * 0.22))
                draw.line([(prev_cx + 150, cy), (cx - 150, cy)], fill=fill_c, width=6)
        draw.rounded_rectangle([cx - bw // 2, cy - bh // 2, cx + bw // 2, cy + bh // 2], radius=18, fill=(26, 14, 48), outline=fill_c, width=4)
        sb = draw.textbbox((0, 0), str(step)[:24], font=f_step)
        draw.text((cx - (sb[2] - sb[0]) // 2, cy - (sb[3] - sb[1]) // 2), str(step)[:24], font=f_step, fill=txt_c)


def render_ember_overlay(
    output_path: Path,
    width: int,
    height: int,
    duration: float = 4.0,
    fps: int = 30,
) -> Path:
    """Generates a seamless looping 30fps golden divine-dust/ember overlay on black."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    total_frames = max(1, int(round(duration * fps)))
    cmd = [
        "ffmpeg", "-y", "-f", "rawvideo", "-vcodec", "rawvideo",
        "-s", f"{width}x{height}", "-pix_fmt", "rgb24", "-r", str(fps),
        "-i", "-", "-an", "-c:v", "libx264", "-preset", "ultrafast",
        "-crf", "22", "-pix_fmt", "yuv420p", "-t", f"{duration:.3f}", str(output_path),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    assert proc.stdin is not None
    particles = [
        ((i * 73) % width, (i * 137) % height, 2 + (i % 4), 1 + (i % 3), (255, 190 + (i % 55), 60 + (i % 50)))
        for i in range(36)
    ]
    try:
        for f_idx in range(total_frames):
            t = f_idx / total_frames
            frame = Image.new("RGB", (width, height), (0, 0, 0))
            draw = ImageDraw.Draw(frame)
            for idx, (x0, y0, r, speed, col) in enumerate(particles):
                px = int((x0 + math.sin(t * 2 * math.pi + idx) * 28) % width)
                py = int((y0 - t * height * speed * 0.5) % height)
                draw.ellipse([px - r, py - r, px + r, py + r], fill=col)
            proc.stdin.write(frame.tobytes())
    finally:
        proc.stdin.close()
        proc.wait()
    return output_path


def _draw_backdrop(width: int, height: int) -> Image.Image:
    img = Image.new("RGB", (width, height), (11, 18, 32))
    draw = ImageDraw.Draw(img)
    step = 72
    for x in range(0, width, step):
        draw.line([(x, 0), (x, height)], fill=(22, 36, 60), width=1)
    for y in range(0, height, step):
        draw.line([(0, y), (width, y)], fill=(22, 36, 60), width=1)
    # Soft top-center glow bar
    draw.rectangle([width // 4, 0, (width * 3) // 4, 6], fill=(0, 245, 212))
    return img


def _render_motion_counter(
    draw: ImageDraw.ImageDraw,
    w: int,
    h: int,
    progress: float,
    data: Dict[str, Any],
) -> None:
    title = str(data.get("title", "MONTHLY COST IMPACT")).upper()[:42]
    start_val = float(data.get("start_value", 2400))
    end_val = float(data.get("end_value", 5))
    prefix = str(data.get("prefix", "$"))
    suffix = str(data.get("suffix", "/MO"))
    badge = str(data.get("badge", "VERIFIED SAVINGS")).upper()[:28]

    eased = _ease_out_cubic(min(1.0, progress * 1.45))
    current = start_val + (end_val - start_val) * eased
    is_drop = end_val < start_val
    accent = (0, 245, 212) if (not is_drop or eased > 0.6) else (239, 68, 68)

    f_title = _font(36 if w >= 1920 else 32)
    f_num = _font(148 if w >= 1920 else 108)
    f_badge = _font(30 if w >= 1920 else 26)

    cx, cy = w // 2, int(h * 0.44)
    # Outer progress ring
    r = 260 if w >= 1920 else 210
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(30, 50, 82), width=12)
    end_angle = -90 + int(360 * eased)
    draw.arc([cx - r, cy - r, cx + r, cy + r], start=-90, end=end_angle, fill=accent, width=14)

    tb = draw.textbbox((0, 0), title, font=f_title)
    draw.text((cx - (tb[2] - tb[0]) // 2, cy - r - 72), title, font=f_title, fill=(148, 163, 184))

    val_str = f"{prefix}{int(round(current)):,}{suffix}"
    nb = draw.textbbox((0, 0), val_str, font=f_num)
    draw.text((cx - (nb[2] - nb[0]) // 2, cy - (nb[3] - nb[1]) // 2 - 12), val_str, font=f_num, fill=accent)

    bb = draw.textbbox((0, 0), badge, font=f_badge)
    bw, bh = bb[2] - bb[0] + 44, bb[3] - bb[1] + 24
    bx, by = cx - bw // 2, cy + r + 32
    draw.rounded_rectangle([bx, by, bx + bw, by + bh], radius=16, fill=(16, 185, 129))
    draw.text((bx + 22, by + 10), badge, font=f_badge, fill=(10, 15, 26))


def _render_bar_comparison(
    draw: ImageDraw.ImageDraw,
    w: int,
    h: int,
    progress: float,
    data: Dict[str, Any],
) -> None:
    title = str(data.get("title", "COST & SPEED COMPARISON")).upper()[:42]
    items: List[Dict[str, Any]] = data.get("items") or [
        {"label": "Legacy SaaS", "value": 2400, "display": "$2,400", "color": "red"},
        {"label": "Mid-Tier Tool", "value": 450, "display": "$450", "color": "amber"},
        {"label": "AutoStack", "value": 15, "display": "$15", "color": "cyan"},
    ]
    items = items[:4]
    max_val = max(1.0, max(float(it.get("value", 1)) for it in items))
    eased = _ease_out_cubic(min(1.0, progress * 1.5))

    f_title = _font(42 if w >= 1920 else 34)
    f_lbl = _font(32 if w >= 1920 else 26)
    f_val = _font(32 if w >= 1920 else 26)

    margin_x = 140 if w >= 1920 else 72
    draw.text((margin_x, int(h * 0.16)), title, font=f_title, fill=(255, 255, 255))

    palette = {
        "red": (239, 68, 68),
        "amber": (245, 158, 11),
        "cyan": (0, 245, 212),
        "emerald": (16, 185, 129),
    }

    start_y = int(h * 0.28)
    row_gap = 125 if w >= 1920 else 150
    max_bar_w = w - margin_x * 2 - 220

    for idx, it in enumerate(items):
        y = start_y + idx * row_gap
        lbl = str(it.get("label", f"Option {idx + 1}"))[:22]
        val = float(it.get("value", 10))
        disp = str(it.get("display", f"{int(val)}"))[:16]
        col = palette.get(str(it.get("color", "cyan")).lower(), (0, 245, 212))

        draw.text((margin_x, y), lbl, font=f_lbl, fill=(203, 213, 225))
        bar_y = y + 46
        bar_h = 44
        draw.rounded_rectangle(
            [margin_x, bar_y, margin_x + max_bar_w, bar_y + bar_h],
            radius=12,
            fill=(24, 38, 62),
        )
        fill_w = max(24, int(max_bar_w * (val / max_val) * eased))
        draw.rounded_rectangle(
            [margin_x, bar_y, margin_x + fill_w, bar_y + bar_h],
            radius=12,
            fill=col,
        )
        draw.text((margin_x + fill_w + 20, bar_y + 4), disp, font=f_val, fill=col)


def _render_node_flow(
    draw: ImageDraw.ImageDraw,
    w: int,
    h: int,
    progress: float,
    data: Dict[str, Any],
) -> None:
    title = str(data.get("title", "AUTOMATION PIPELINE")).upper()[:42]
    steps: List[str] = data.get("steps") or ["TRIGGER", "AI ROUTER", "PROCESS", "OUTPUT"]
    steps = [str(s).upper()[:16] for s in steps[:4]]

    f_title = _font(40 if w >= 1920 else 34)
    f_node = _font(28 if w >= 1920 else 24)
    draw.text((w // 2 - 260, int(h * 0.16)), title, font=f_title, fill=(255, 255, 255))

    n = len(steps)
    vertical = w < 1920
    active_idx = min(n - 1, int(progress * n * 1.25))

    coords = []
    if not vertical:
        span = w - 360
        for i in range(n):
            nx = 180 + int(span * (i / max(1, n - 1)))
            ny = int(h * 0.48)
            coords.append((nx, ny))
    else:
        span = int(h * 0.48)
        for i in range(n):
            nx = w // 2
            ny = int(h * 0.28) + int(span * (i / max(1, n - 1)))
            coords.append((nx, ny))

    for i in range(n - 1):
        x1, y1 = coords[i]
        x2, y2 = coords[i + 1]
        lit = i < active_idx
        line_col = (0, 245, 212) if lit else (45, 65, 98)
        draw.line([(x1, y1), (x2, y2)], fill=line_col, width=8)
        if i == active_idx - 1:
            t_pulse = (progress * n * 1.25) % 1.0
            px = int(x1 + (x2 - x1) * t_pulse)
            py = int(y1 + (y2 - y1) * t_pulse)
            draw.ellipse([px - 14, py - 14, px + 14, py + 14], fill=(255, 255, 255))

    box_w, box_h = (280, 100) if not vertical else (460, 88)
    for i, label in enumerate(steps):
        nx, ny = coords[i]
        active = i <= active_idx
        border = (0, 245, 212) if active else (60, 85, 120)
        bg = (18, 42, 68) if active else (16, 26, 44)
        draw.rounded_rectangle(
            [nx - box_w // 2, ny - box_h // 2, nx + box_w // 2, ny + box_h // 2],
            radius=18,
            fill=bg,
            outline=border,
            width=4,
        )
        tb = draw.textbbox((0, 0), label, font=f_node)
        draw.text(
            (nx - (tb[2] - tb[0]) // 2, ny - (tb[3] - tb[1]) // 2),
            label,
            font=f_node,
            fill=(255, 255, 255) if active else (148, 163, 184),
        )


def _render_terminal_proof(
    draw: ImageDraw.ImageDraw,
    w: int,
    h: int,
    progress: float,
    data: Dict[str, Any],
) -> None:
    lines: List[str] = data.get("lines") or [
        "$ ./run_stack.py --verify",
        "[ok] Connected to self-hosted worker",
        "[ok] Processed 10,000 tasks -> $0.42",
        "[done] Replaced $1,400/mo SaaS bill",
    ]
    lines = [str(l)[:56] for l in lines[:6]]

    pad_x = 140 if w >= 1920 else 64
    top_y = int(h * 0.20)
    win_h = int(h * 0.52)
    draw.rounded_rectangle(
        [pad_x, top_y, w - pad_x, top_y + win_h],
        radius=20,
        fill=(13, 19, 30),
        outline=(45, 70, 105),
        width=3,
    )
    # Window dots
    for idx, col in enumerate([(239, 68, 68), (245, 158, 11), (16, 185, 129)]):
        dx = pad_x + 32 + idx * 28
        dy = top_y + 26
        draw.ellipse([dx - 8, dy - 8, dx + 8, dy + 8], fill=col)

    f_mono = _font(28 if w >= 1920 else 22, mono=True)
    visible_lines = max(1, int(math.ceil(progress * len(lines) * 1.15)))
    for i, line in enumerate(lines[:visible_lines]):
        ly = top_y + 78 + i * (58 if w >= 1920 else 52)
        col = (0, 245, 212) if "[ok]" in line.lower() or "[done]" in line.lower() else (226, 232, 240)
        draw.text((pad_x + 36, ly), line, font=f_mono, fill=col)


def render_motion_shot(
    shot_type: str,
    visual_data: Dict[str, Any],
    output_path: Path,
    width: int,
    height: int,
    duration: float,
    fps: int = 30,
) -> Path:
    """Render a programmatic 30fps motion-graphics clip directly into output_path."""
    html_clip = render_html_animation_shot(
        shot_type=shot_type,
        visual_data=visual_data,
        output_path=output_path,
        width=width,
        height=height,
        duration=duration,
        fps=fps,
    )
    if html_clip is not None:
        return html_clip

    total_frames = max(1, int(round(duration * fps)))
    backdrop = _draw_backdrop(width, height)

    cmd = [
        "ffmpeg",
        "-y",
        "-f",
        "rawvideo",
        "-vcodec",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{width}x{height}",
        "-r",
        str(fps),
        "-i",
        "-",
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        "-t",
        f"{duration:.3f}",
        str(output_path),
    ]

    proc = subprocess.Popen(
        cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    assert proc.stdin is not None

    renderer_map = {
        "motion_counter": _render_motion_counter,
        "bar_comparison": _render_bar_comparison,
        "node_flow": _render_node_flow,
        "terminal_proof": _render_terminal_proof,
        "sacred_mandala": _render_sacred_mandala,
        "shloka_reveal": _render_shloka_reveal,
        "shloka_card": _render_shloka_reveal,
        "cosmic_timeline": _render_cosmic_timeline,
    }
    render_fn = renderer_map.get(shot_type, _render_sacred_mandala)
    is_sanatan = shot_type in ("sacred_mandala", "shloka_reveal", "shloka_card", "cosmic_timeline")
    active_backdrop = _draw_cosmic_backdrop(width, height) if is_sanatan else backdrop

    try:
        for f_idx in range(total_frames):
            progress = f_idx / max(1, total_frames - 1)
            frame = active_backdrop.copy()
            draw = ImageDraw.Draw(frame)
            render_fn(draw, width, height, progress, visual_data)
            proc.stdin.write(frame.tobytes())
    finally:
        proc.stdin.close()
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f"FFmpeg motion renderer failed with exit code {ret}")

    return output_path


def render_live_capture_shot(
    url: str,
    output_path: Path,
    width: int,
    height: int,
    duration: float,
    fps: int = 30,
) -> Optional[Path]:
    """Record a live headless Chromium scroll capture via Playwright and convert to MP4."""
    parsed = urlparse(url or "")
    if parsed.scheme != "https" or not parsed.netloc:
        return None
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return None

    raw_video_dir = output_path.parent / "_pw_rec"
    raw_video_dir.mkdir(parents=True, exist_ok=True)
    recorded_webm: Optional[Path] = None

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                viewport={"width": width, "height": height},
                color_scheme="dark",
                record_video_dir=str(raw_video_dir),
                record_video_size={"width": width, "height": height},
            )
            page = context.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=15000)
            page.wait_for_timeout(800)
            steps = max(3, int(duration))
            step_ms = int((max(1.5, duration - 0.8) * 1000) / steps)
            for _ in range(steps):
                page.mouse.wheel(0, int(height * 0.35))
                page.wait_for_timeout(step_ms)
            video_obj = page.video
            context.close()
            browser.close()
            if video_obj:
                recorded_webm = Path(video_obj.path())
    except Exception as exc:
        print(f"[motion_renderer] Live browser capture skipped ({exc})")
        return None

    if not recorded_webm or not recorded_webm.exists():
        return None

    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-stream_loop",
            "-1",
            "-i",
            str(recorded_webm),
            "-vf",
            f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},fps={fps},format=yuv420p",
            "-an",
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "20",
            "-t",
            f"{duration:.3f}",
            str(output_path),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return output_path


def render_html_animation_shot(
    shot_type: str,
    visual_data: Dict[str, Any],
    output_path: Path,
    width: int,
    height: int,
    duration: float,
    fps: int = 30,
) -> Optional[Path]:
    """Renders smooth Sanatan cosmic HTML5 Canvas + CSS3 animations via Playwright."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return None

    raw_video_dir = output_path.parent / "_pw_anim"
    raw_video_dir.mkdir(parents=True, exist_ok=True)
    payload_json = json.dumps({"type": shot_type, "data": visual_data, "duration": duration}, ensure_ascii=False)

    html_doc = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    width: {width}px; height: {height}px; overflow: hidden;
    background: radial-gradient(circle at 50% 40%, #241042 0%, #0B0516 78%);
    color: #FFF7E6; font-family: 'Noto Sans Devanagari', 'Lohit Devanagari', 'Nirmala UI', sans-serif;
    display: flex; align-items: center; justify-content: center;
  }}
  canvas#bg {{ position: fixed; inset: 0; z-index: 0; }}
  .stage {{ position: relative; z-index: 2; width: 84%; max-width: 1400px; text-align: center; }}
  .title {{ font-size: {50 if width >= 1920 else 44}px; font-weight: 800; color: #FFE8B3; text-shadow: 0 0 28px rgba(255,153,51,0.55); margin-top: {360 if width >= 1920 else 340}px; }}
  .sub {{ font-size: {32 if width >= 1920 else 28}px; color: #FF9933; margin-top: 16px; font-weight: 700; }}
  .scroll-card {{ background: rgba(24,12,44,0.9); border: 3px solid #FFB43C; border-radius: 24px; padding: 44px; box-shadow: 0 0 50px rgba(255,153,51,0.28); text-align: left; }}
  .scroll-hdr {{ color: #FF9933; font-size: {36 if width >= 1920 else 32}px; font-weight: 800; margin-bottom: 24px; }}
  .scroll-line {{ font-size: {42 if width >= 1920 else 34}px; line-height: 1.6; opacity: 0; transform: translateY(12px); transition: all 0.5s ease; }}
  .scroll-line.show {{ opacity: 1; transform: translateY(0); }}
  .tl-wrap {{ display: flex; flex-direction: {'row' if width >= height else 'column'}; gap: 26px; justify-content: center; align-items: center; margin-top: 32px; }}
  .tl-node {{ padding: 24px 30px; border-radius: 18px; background: rgba(26,14,48,0.92); border: 3px solid #4A2C7A; font-size: {30 if width >= 1920 else 28}px; font-weight: 700; opacity: 0.3; transform: scale(0.95); transition: all 0.45s ease; min-width: 220px; }}
  .tl-node.active {{ opacity: 1; transform: scale(1); border-color: #FF9933; box-shadow: 0 0 32px rgba(255,153,51,0.45); color: #FFE8B3; }}
</style>
</head>
<body>
<canvas id="bg" width="{width}" height="{height}"></canvas>
<div class="stage" id="stage"></div>
<script>
const CFG = {payload_json};
const canvas = document.getElementById('bg');
const ctx = canvas.getContext('2d');
const stars = Array.from({{length: 70}}, (_, i) => ({{
  x: (i * 157) % {width}, y: (i * 223) % {height}, r: 1.5 + (i % 3), phase: i * 0.7
}}));
const embers = Array.from({{length: 36}}, (_, i) => ({{
  x: (i * 97) % {width}, y: (i * 173) % {height}, vy: -1.1 - (i % 4) * 0.45, r: 2 + (i % 4), a: 0.4 + (i % 5) * 0.12
}}));
let t = 0;
function loop() {{
  t += 0.025;
  ctx.clearRect(0, 0, {width}, {height});
  for (const s of stars) {{
    const alpha = 0.25 + 0.55 * Math.abs(Math.sin(t + s.phase));
    ctx.fillStyle = `rgba(255, 235, 180, ${{alpha}})`;
    ctx.beginPath(); ctx.arc(s.x, s.y, s.r, 0, Math.PI * 2); ctx.fill();
  }}
  if (CFG.type === 'sacred_mandala' || !['shloka_reveal','cosmic_timeline'].includes(CFG.type)) {{
    const cx = {width} / 2, cy = {height} * 0.40, baseR = {240 if width >= 1920 else 220};
    const rings = [[baseR, 12, 0.45, '#FF9933'], [baseR * 0.74, 8, -0.7, '#FFD700'], [baseR * 0.48, 6, 1.0, '#FFB446']];
    for (const [rad, spokes, spd, col] of rings) {{
      ctx.strokeStyle = col; ctx.lineWidth = 3;
      ctx.beginPath(); ctx.arc(cx, cy, rad, 0, Math.PI * 2); ctx.stroke();
      for (let k = 0; k < spokes; k++) {{
        const ang = t * spd + (Math.PI * 2 * k / spokes);
        const px = cx + rad * Math.cos(ang), py = cy + rad * Math.sin(ang);
        ctx.strokeStyle = 'rgba(255,153,51,0.35)'; ctx.lineWidth = 1.5;
        ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(px, py); ctx.stroke();
        ctx.fillStyle = col; ctx.beginPath(); ctx.arc(px, py, 7, 0, Math.PI * 2); ctx.fill();
      }}
    }}
    const pulse = 44 + 7 * Math.sin(t * 2.5);
    const g = ctx.createRadialGradient(cx, cy, 4, cx, cy, pulse * 2.2);
    g.addColorStop(0, '#FFF7CC'); g.addColorStop(0.4, '#FFD700'); g.addColorStop(1, 'rgba(255,153,51,0)');
    ctx.fillStyle = g; ctx.beginPath(); ctx.arc(cx, cy, pulse * 2.2, 0, Math.PI * 2); ctx.fill();
  }}
  for (const e of embers) {{
    e.y = (e.y + e.vy + {height}) % {height};
    e.x = (e.x + Math.sin(t + e.y * 0.01) * 0.6 + {width}) % {width};
    ctx.fillStyle = `rgba(255, 200, 80, ${{e.a}})`;
    ctx.beginPath(); ctx.arc(e.x, e.y, e.r, 0, Math.PI * 2); ctx.fill();
  }}
  requestAnimationFrame(loop);
}}
requestAnimationFrame(loop);

const stage = document.getElementById('stage');
const d = CFG.data || {{}};
if (CFG.type === 'shloka_reveal') {{
  const lines = (d.lines || [d.title || 'सनातन धर्म']).slice(0, 4);
  stage.innerHTML = `<div class="scroll-card"><div class="scroll-hdr">${{d.title || 'शास्त्र वचन'}}</div>` +
    lines.map((l, i) => `<div class="scroll-line" id="sl_${{i}}">${{l}}</div>`).join('') + `</div>`;
  lines.forEach((_, i) => setTimeout(() => document.getElementById('sl_' + i)?.classList.add('show'), 180 + i * 420));
}} else if (CFG.type === 'cosmic_timeline') {{
  const steps = (d.steps || ['प्रारंभ', 'रहस्य', 'परीक्षा', 'सत्य']).slice(0, 4);
  stage.innerHTML = `<div style="font-size:{44 if width >= 1920 else 38}px;font-weight:800;color:#FFE8B3;">${{d.title || 'कथा क्रम'}}</div><div class="tl-wrap">` +
    steps.map((s, i) => `<div class="tl-node" id="tn_${{i}}">${{s}}</div>`).join('') + `</div>`;
  steps.forEach((_, i) => setTimeout(() => document.getElementById('tn_' + i)?.classList.add('active'), 180 + i * 380));
}} else {{
  stage.innerHTML = `<div class="title">${{d.title || 'SANATAN SHASTRA GYAN'}}</div><div class="sub">${{d.subtitle || 'सनातन धर्म एवं पुराण रहस्य'}}</div>`;
}}
</script>
</body>
</html>"""

    recorded_webm: Optional[Path] = None
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                viewport={"width": width, "height": height},
                color_scheme="dark",
                record_video_dir=str(raw_video_dir),
                record_video_size={"width": width, "height": height},
            )
            page = context.new_page()
            page.set_content(html_doc, wait_until="load")
            page.wait_for_timeout(int(max(1.2, duration) * 1000))
            video_obj = page.video
            context.close()
            browser.close()
            if video_obj:
                recorded_webm = Path(video_obj.path())
    except Exception as exc:
        print(f"[motion_renderer] HTML animation fallback to Pillow ({exc})")
        return None

    if not recorded_webm or not recorded_webm.exists():
        return None

    output_path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg", "-y", "-stream_loop", "-1", "-i", str(recorded_webm),
            "-vf", f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},fps={fps},format=yuv420p",
            "-an", "-c:v", "libx264", "-preset", "fast", "-crf", "20",
            "-t", f"{duration:.3f}", str(output_path),
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    return output_path
