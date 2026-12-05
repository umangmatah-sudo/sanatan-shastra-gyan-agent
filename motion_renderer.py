"""
Programmatic 30fps Data-Driven Motion Graphics Renderer for AutoStack Lab v6.0.
Renders animated dollar counters, bar comparison races, sequential node-flow diagrams,
and live terminal proof cards directly to MP4 via Pillow + FFmpeg rawvideo pipe.
"""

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
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "DejaVuSans-Bold.ttf",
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
    }
    render_fn = renderer_map.get(shot_type, _render_motion_counter)

    try:
        for f_idx in range(total_frames):
            progress = f_idx / max(1, total_frames - 1)
            frame = backdrop.copy()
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
