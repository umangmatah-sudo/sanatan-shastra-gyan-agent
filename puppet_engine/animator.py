"""
30 FPS 5-Layer 2D Cutout Puppet Animator (1080x1920 -> FFmpeg H.264/AAC pipe).
Zero external API calls: maps any LLM character name via ARCHETYPE_MAP to local rigs.
"""

import math
import subprocess
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .asset_bootstrap import bootstrap_puppet_assets
from .schema import PuppetBeat, PuppetCharacterPlacement
from .voice_engine import BeatAudioInfo

ARCHETYPE_MAP: Dict[str, str] = {
    "rishi_guru": "rishi_guru",
    "rishi": "rishi_guru",
    "guru": "rishi_guru",
    "chanakya": "rishi_guru",
    "vishwamitra": "rishi_guru",
    "vasishtha": "rishi_guru",
    "durvasa": "rishi_guru",
    "parashurama": "rishi_guru",
    "narada": "rishi_guru",
    "sage": "rishi_guru",
    "king": "king",
    "raja": "king",
    "chandragupta": "king",
    "dasharatha": "king",
    "janaka": "king",
    "indradev": "king",
    "maharaja": "king",
    "queen": "queen",
    "rani": "queen",
    "sita": "queen",
    "draupadi": "queen",
    "kunti": "queen",
    "kaikeyi": "queen",
    "ghushma": "queen",
    "krishna": "krishna",
    "kanha": "krishna",
    "govinda": "krishna",
    "shri krishna": "krishna",
    "vishnu": "krishna",
    "rama": "krishna",
    "ram": "krishna",
    "shiva": "shiva",
    "mahadev": "shiva",
    "shankar": "shiva",
    "bholenath": "shiva",
    "rudra": "shiva",
    "hanuman": "hanuman",
    "bajrangbali": "hanuman",
    "pawanputra": "hanuman",
    "devi": "devi",
    "durga": "devi",
    "lakshmi": "devi",
    "saraswati": "devi",
    "parvati": "devi",
    "kali": "devi",
    "mata": "devi",
    "cook_villager": "cook_villager",
    "cook": "cook_villager",
    "rasoiya": "cook_villager",
    "villager": "cook_villager",
    "kisan": "cook_villager",
    "servant": "cook_villager",
    "spy_villain": "spy_villain",
    "spy": "spy_villain",
    "villain": "spy_villain",
    "jasoos": "spy_villain",
    "rakshasa": "spy_villain",
    "asura": "spy_villain",
    "shukracharya": "spy_villain",
    "warrior": "warrior",
    "senapati": "warrior",
    "hanuman": "warrior",
    "arjuna": "warrior",
    "arjun": "warrior",
    "karna": "warrior",
    "bheem": "warrior",
    "rama": "warrior",
}

POSE_ANGLES: Dict[str, Tuple[float, float]] = {
    "idle": (8.0, -8.0),
    "raise_hand": (8.0, 128.0),
    "namaste": (-42.0, 42.0),
    "hold_flag": (10.0, 108.0),
    "point": (12.0, 82.0),
}


def resolve_archetype(char_id: str) -> str:
    key = (char_id or "").strip().lower().replace(" ", "_")
    if key in ARCHETYPE_MAP:
        return ARCHETYPE_MAP[key]
    for token, arch in ARCHETYPE_MAP.items():
        if token in key:
            return arch
    return "rishi_guru"


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for p in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
        "C:/Windows/Fonts/NirmalaB.ttf",
    ):
        try:
            return ImageFont.truetype(p, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def _elastic_pop(t: float) -> float:
    t = max(0.0, min(1.0, t))
    if t < 0.7:
        return 0.84 + 0.23 * _ease_out(t / 0.7)
    return 1.07 - 0.07 * ((t - 0.7) / 0.3)


def _rotate_around_pivot(
    part: Image.Image,
    angle_deg: float,
    pivot_in_part: Tuple[int, int],
    target_canvas_pos: Tuple[int, int],
    canvas: Image.Image,
) -> None:
    """Rotate `part` around `pivot_in_part` and paste onto `canvas` at `target_canvas_pos`."""
    w, h = part.size
    px, py = pivot_in_part
    # Embed part in padded square centered on pivot so rotation never clips
    pad = max(w, h) * 2
    sq = Image.new("RGBA", (pad, pad), (0, 0, 0, 0))
    sq.paste(part, (pad // 2 - px, pad // 2 - py), part)
    rot = sq.rotate(angle_deg, resample=Image.Resampling.BICUBIC, expand=False)
    cx, cy = target_canvas_pos
    canvas.alpha_composite(rot, (cx - pad // 2, cy - pad // 2))


def _add_white_sticker_outline(puppet_rgba: Image.Image, stroke_px: int = 5) -> Image.Image:
    """Add a 5px solid white outer sticker stroke around the composited character alpha mask."""
    alpha = puppet_rgba.getchannel("A")
    expanded = alpha.filter(ImageFilter.MaxFilter(stroke_px * 2 + 1))
    outline = Image.new("RGBA", puppet_rgba.size, (255, 255, 255, 255))
    outline.putalpha(expanded)
    outline.alpha_composite(puppet_rgba)
    return outline


def _ease_out(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


def _build_puppet_frame(
    archetype: str,
    pose: str,
    expression: str,
    mouth_open: bool,
    t_beat: float,
    frame_in_beat: int,
    assets_root: Path,
    blink: bool = False,
    speaker_scale: float = 1.0,
    rms_energy: float = 0.0,
) -> Image.Image:
    """Composite a 680x900 puppet rig with breathing bob, blink, head tilt, lip-sync & white outline."""
    shared = assets_root / "puppets" / "shared"
    cdir = assets_root / "puppets" / "characters" / archetype

    torso_p = cdir / "torso.png"
    if not torso_p.exists():
        torso_p = shared / "torso_dhoti.png"
    torso = Image.open(torso_p).convert("RGBA")

    expr_map = {
        "neutral": "head.png",
        "smirk": "expr_smirk.png",
        "shocked": "expr_shocked.png",
        "closed_eyes": "expr_closed_eyes.png",
    }
    eff_expr = "closed_eyes" if blink else expression
    head_p = cdir / expr_map.get(eff_expr, "head.png")
    if not head_p.exists():
        head_p = cdir / "head.png"
    head = Image.open(head_p).convert("RGBA")

    mouth_p = cdir / ("mouth_open.png" if mouth_open else "mouth_closed.png")
    mouth = Image.open(mouth_p).convert("RGBA")
    head_with_mouth = head.copy()
    head_with_mouth.alpha_composite(mouth, (80, 162))

    arm_l = Image.open(shared / "arm_left.png").convert("RGBA")
    arm_r = Image.open(shared / "arm_right.png").convert("RGBA")

    rig_w, rig_h = 680, 900
    rig = Image.new("RGBA", (rig_w, rig_h), (0, 0, 0, 0))

    bob_y = int(round(3.5 * math.sin(t_beat * 2.0 * math.pi * 0.75)))
    head_tilt = 2.4 * math.sin(t_beat * 2.0 * math.pi * 0.45)

    torso_x, torso_y = 130, 310 + bob_y
    rig.alpha_composite(torso, (torso_x, torso_y))

    # Smooth ease-out arm pose transition + speech-reactive hand gestures
    ease = _ease_out(min(1.0, t_beat / 0.35))
    sway = (3.5 + 14.0 * rms_energy) * math.sin(t_beat * 2.0 * math.pi * 1.15)
    tgt_l, tgt_r = POSE_ANGLES.get(pose, (8.0, -8.0))
    ang_l = 8.0 + (tgt_l - 8.0) * ease + sway
    ang_r = -8.0 + (tgt_r + 8.0) * ease - sway * 0.85

    _rotate_around_pivot(arm_l, ang_l, (80, 36), (torso_x + 114, torso_y + 58), rig)
    _rotate_around_pivot(arm_r, ang_r, (80, 36), (torso_x + 306, torso_y + 58), rig)

    if pose == "hold_flag" and (shared / "prop_flag.png").exists():
        flag = Image.open(shared / "prop_flag.png").convert("RGBA")
        rig.alpha_composite(flag, (torso_x + 355, torso_y - 170))

    # Head around neck pivot
    _rotate_around_pivot(head_with_mouth, head_tilt, (140, 236), (rig_w // 2, torso_y + 42), rig)

    sticker = _add_white_sticker_outline(rig, stroke_px=5)

    # Elastic entry pop (0.84 -> 1.07 -> 1.0 over first 7 frames) * speaker_scale
    pop_s = _elastic_pop(frame_in_beat / 6.0) if frame_in_beat < 7 else 1.0
    total_s = pop_s * speaker_scale
    if abs(total_s - 1.0) > 0.005:
        nw, nh = max(1, int(rig_w * total_s)), max(1, int(rig_h * total_s))
        scaled = sticker.resize((nw, nh), Image.Resampling.BILINEAR)
        out = Image.new("RGBA", (rig_w, rig_h), (0, 0, 0, 0))
        out.alpha_composite(scaled, ((rig_w - nw) // 2, rig_h - nh))
        return out
    return sticker


def render_puppet_short(
    beats: List[PuppetBeat],
    beat_infos: List[BeatAudioInfo],
    rms_30fps: List[float],
    audio_m4a: Path,
    ass_path: Path,
    output_mp4: Path,
    width: int = 1080,
    height: int = 1920,
    fps: int = 30,
    assets_root: Path = Path("assets"),
) -> Path:
    """Render 5-layer 1080x1920 @ 30 FPS 2D cutout puppet video directly into FFmpeg."""
    bootstrap_puppet_assets(assets_root)
    output_mp4.parent.mkdir(parents=True, exist_ok=True)

    # Pre-cache blurred backgrounds and sunburst
    bg_cache: Dict[str, Image.Image] = {}
    for bg_p in (assets_root / "backgrounds").glob("*.png"):
        with Image.open(bg_p) as im:
            rgb = im.convert("RGB").resize((width, height), Image.Resampling.LANCZOS)
            bg_cache[bg_p.stem] = rgb.filter(ImageFilter.GaussianBlur(radius=6))

    sunburst_img = Image.open(assets_root / "puppets" / "shared" / "sunburst.png").convert("RGBA")
    callout_font_sm = _load_font(44)
    callout_font_lg = _load_font(76)

    escaped_ass = str(ass_path.resolve()).replace("\\", "/").replace(":", "\\:")
    cmd = [
        "ffmpeg", "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-s", f"{width}x{height}", "-pix_fmt", "rgb24", "-r", str(fps), "-i", "-",
        "-i", str(audio_m4a),
        "-vf", f"vignette=PI/5,ass='{escaped_ass}'",
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-pix_fmt", "yuv420p",
        "-c:a", "copy", "-shortest", str(output_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    assert proc.stdin is not None

    global_frame = 0
    prev_char_ids: set[str] = set()
    prev_bg_key: Optional[str] = None
    prev_frame_rgba: Optional[Image.Image] = None
    try:
        for beat, info in zip(beats, beat_infos):
            n_frames = max(1, int(round(info.duration_sec * fps)))
            bg_key = (beat.background or "palace").strip().lower()
            bg_base = bg_cache.get(bg_key) or next(iter(bg_cache.values()))
            bg_changed = prev_bg_key is not None and bg_key != prev_bg_key
            cur_char_ids = {c.id for c in beat.characters}

            for f_idx in range(n_frames):
                t_beat = f_idx / fps
                frac = f_idx / max(1, n_frames - 1)

                # Layer 1: Blurred background + smooth Ken Burns zoom (1.00 -> 1.08) + reveal camera shake
                zoom = 1.0 + 0.08 * frac
                cw, ch = int(width / zoom), int(height / zoom)
                shake_x = int(round(8 * math.sin(f_idx * 1.9))) if (beat.sunburst and f_idx < 8) else 0
                shake_y = int(round(6 * math.cos(f_idx * 2.3))) if (beat.sunburst and f_idx < 8) else 0
                x0 = max(0, min(width - cw, (width - cw) // 2 + shake_x))
                y0 = max(0, min(height - ch, (height - ch) // 2 + shake_y))
                frame_rgb = bg_base.crop((x0, y0, x0 + cw, y0 + ch)).resize(
                    (width, height), Image.Resampling.BILINEAR
                )
                canvas = frame_rgb.convert("RGBA")

                # Subtle floating golden dust motes
                dr_fx = ImageDraw.Draw(canvas)
                for p_i in range(14):
                    px_f = int((p_i * 97 + global_frame * 2.2) % width)
                    py_f = int((height - (p_i * 137 + global_frame * 3.1)) % height)
                    pr = 3 + (p_i % 3)
                    dr_fx.ellipse([px_f - pr, py_f - pr, px_f + pr, py_f + pr], fill=(255, 225, 130, 115))

                # Layer 2: Rotating sunburst (12 deg/sec)
                if beat.sunburst:
                    sb_rot = sunburst_img.rotate(
                        (global_frame / fps) * 12.0, resample=Image.Resampling.BILINEAR
                    )
                    sb_x = (width - sb_rot.width) // 2
                    sb_y = int(height * 0.40) - sb_rot.height // 2
                    canvas.alpha_composite(sb_rot, (sb_x, sb_y))

                # Layer 3: Puppet rig(s) standing cleanly above captions (feet at y=69%) + contact shadow
                rms = rms_30fps[global_frame] if global_frame < len(rms_30fps) else 0.0
                prev_rms = rms_30fps[global_frame - 1] if global_frame > 0 and global_frame - 1 < len(rms_30fps) else rms
                smooth_rms = 0.7 * rms + 0.3 * prev_rms
                mouth_open = smooth_rms > 0.11
                is_blink = (global_frame % 88) in (84, 85, 86)
                chars = beat.characters or [PuppetCharacterPlacement(id="rishi_guru", position="center")]
                feet_y = int(height * 0.69)
                for c_idx, ch_cfg in enumerate(chars[:2]):
                    arch = resolve_archetype(ch_cfg.id)
                    entering = ch_cfg.id not in prev_char_ids
                    pop_frame = f_idx if entering else 99
                    c_mouth = mouth_open and (c_idx == 0)
                    sp_scale = (1.04 if c_idx == 0 else 0.93) if len(chars) > 1 else 1.0
                    puppet = _build_puppet_frame(
                        arch, ch_cfg.pose, ch_cfg.expression, c_mouth, t_beat, pop_frame, assets_root,
                        blink=is_blink, speaker_scale=sp_scale, rms_energy=smooth_rms if c_mouth else 0.0,
                    )
                    if ch_cfg.position == "left":
                        cx_p = int(width * 0.28)
                    elif ch_cfg.position == "right":
                        cx_p = int(width * 0.72)
                    else:
                        cx_p = width // 2
                    px = cx_p - puppet.width // 2
                    py = feet_y - puppet.height
                    # Ground contact shadow under feet
                    sh_dr = ImageDraw.Draw(canvas)
                    sh_dr.ellipse([cx_p - 135, feet_y - 34, cx_p + 135, feet_y + 12], fill=(12, 8, 16, 125))
                    canvas.alpha_composite(puppet, (px, py))

                # Layer 4: Animated Pop-In Top Callout Badge (upper-left safe zone y=12%)
                if beat.top_callout:
                    dr = ImageDraw.Draw(canvas)
                    slide = _ease_out(min(1.0, f_idx / 8.0))
                    cx_off = int((1.0 - slide) * -140)
                    cy = int(height * 0.12)
                    line1 = str(beat.top_callout[0])[:32] if len(beat.top_callout) >= 1 else ""
                    line2 = str(beat.top_callout[1])[:24] if len(beat.top_callout) >= 2 else ""
                    dr.rounded_rectangle(
                        [48 + cx_off, cy - 16, 680 + cx_off, cy + 148],
                        radius=22,
                        fill=(18, 10, 28, 210),
                        outline=(255, 215, 0, 255),
                        width=4,
                    )
                    if line1:
                        dr.text((74 + cx_off, cy + 3), line1, font=callout_font_sm, fill=(0, 0, 0, 230))
                        dr.text((70 + cx_off, cy), line1, font=callout_font_sm, fill=(255, 255, 255, 255))
                    if line2:
                        dr.text((74 + cx_off, cy + 56), line2, font=callout_font_lg, fill=(0, 0, 0, 240))
                        dr.text((70 + cx_off, cy + 52), line2, font=callout_font_lg, fill=(255, 215, 0, 255))

                # 4-frame smooth cross-dissolve when backdrop changes
                out_frame = canvas
                if bg_changed and prev_frame_rgba is not None and f_idx < 4:
                    out_frame = Image.blend(prev_frame_rgba, canvas, (f_idx + 1) / 4.0)
                prev_frame_rgba = canvas

                proc.stdin.write(out_frame.convert("RGB").tobytes())
                global_frame += 1

            prev_bg_key = bg_key
            prev_char_ids = cur_char_ids
    finally:
        proc.stdin.close()
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f"FFmpeg puppet render failed with exit code {ret}")
    return output_mp4
