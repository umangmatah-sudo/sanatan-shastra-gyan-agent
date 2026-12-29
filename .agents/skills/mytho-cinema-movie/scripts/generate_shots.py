"""
Generate locked character turnaround sheets, 16:9 keyframes, and hybrid video shots
(gemini-omni-1.2-flash I2V for cold_open/climax + local 2.5D depth_parallax.py for atmosphere).
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Dict, List

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from depth_parallax import render_25d_parallax_clip
from google import genai
import autonomous_youtuber as ay


def load_dotenv_override(env_path: Path = ROOT / ".env") -> None:
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s and not s.startswith("#") and "=" in s:
            k, v = s.split("=", 1)
            os.environ[k.strip()] = v.strip().strip('"').strip("'")


def _run_omni_i2v(
    prompt: str,
    first_frame: Path,
    ref_images: List[Path],
    out_mp4: Path,
    duration: int,
    resolution: str,
) -> bool:
    """Delegate true I2V shot generation to installed gemini-omni-flash-api script."""
    omni_script = Path(
        r"C:\Users\DELL\.gemini\config\plugins\gemini-api\skills\gemini-omni-flash-api\scripts\video\generate_video.py"
    )
    if not omni_script.exists():
        print("[warn] gemini-omni-flash-api generate_video.py not found; falling back to 2.5D parallax.")
        return False
    dur_clamped = max(3, min(15, int(round(duration))))
    cmd = [
        sys.executable, str(omni_script),
        prompt,
        "--first-frame", str(first_frame),
        "--aspect-ratio", "16:9",
        "--resolution", resolution,
        "--duration", str(dur_clamped),
        "--output", str(out_mp4),
    ]
    for r_img in ref_images[:5]:
        cmd.extend(["--image", str(r_img)])
    try:
        subprocess.run(cmd, check=True)
        return out_mp4.exists() and out_mp4.stat().st_size > 20_000
    except Exception as exc:
        print(f"[warn] Omni I2V failed for {out_mp4.name} ({exc}); falling back to 2.5D parallax.")
        return False


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--storyboard", required=True)
    ap.add_argument("--workdir", required=True)
    ap.add_argument("--mode", choices=("hybrid", "parallax_only", "i2v_all"), default="hybrid")
    ap.add_argument("--resolution", choices=("360p", "720p", "1080p", "4k"), default="1080p")
    ap.add_argument("--fps", type=int, default=25)
    args = ap.parse_args()

    load_dotenv_override()
    sb = json.loads(Path(args.storyboard).read_text(encoding="utf-8"))
    wd = Path(args.workdir)
    chars_dir = wd / "chars"
    frames_dir = wd / "keyframes"
    shots_dir = wd / "shots"
    for d in (chars_dir, frames_dir, shots_dir):
        d.mkdir(parents=True, exist_ok=True)

    enable_i2v = os.environ.get("ENABLE_I2V", "false").strip().lower() in ("1", "true", "yes")
    width, height = (1920, 1080) if args.resolution in ("1080p", "4k") else (1280, 720)
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"]) if os.environ.get("GEMINI_API_KEY") else None

    # 1. Character turnaround reference sheets
    char_map: Dict[str, dict] = {}
    char_imgs: Dict[str, Path] = {}
    for ch in sb.get("characters", []):
        cid = ch["char_id"]
        char_map[cid] = ch
        cp = chars_dir / f"{cid}.png"
        if not cp.exists() or cp.stat().st_size < 15_000:
            ay._reset_render_diagnostics()
            prompt = (
                f"Clean bright neutral studio character reference portrait of {ch['visual_bible']}. "
                "Authentic ancient South Asian Indian features, cinematic 3D film quality, "
                "full head crown and upper torso visible, soft warm sunlit lighting, strictly NO text NO watermarks."
            )
            ay.generate_image_asset(client, prompt, cp, "16:9", fallback_title=cid, high_quality=True)
            if ay._RENDER_DIAGNOSTICS["fallback_graphic_hits"] > 0:
                raise RuntimeError(f"Refusing fallback graphic for character sheet {cid}")
        char_imgs[cid] = cp
        print(f"[char] Ready: {cp.name}")

    # 2. Beat keyframes & 25fps shots
    i2v_used = 0
    par_used = 0
    for beat in sb.get("beats", []):
        bn = int(beat["beat_number"])
        dur = float(beat.get("duration_sec", 6.0))
        kf = frames_dir / f"beat_{bn:03d}.png"
        out_mp4 = shots_dir / f"beat_{bn:03d}.mp4"
        if out_mp4.exists() and out_mp4.stat().st_size > 20_000:
            continue

        present = [cid for cid in beat.get("characters_present", []) if cid in char_map]
        char_ctx = " ".join(char_map[c]["visual_bible"] for c in present)
        full_prompt = (
            f"{beat['visual_prompt_en']}. World palette: {sb.get('world_palette', '')}. "
            + (f"Consistent characters: {char_ctx}. " if char_ctx else "")
            + "Cinematic 25fps film frame, natural filmic colors, strictly NO text NO letters NO watermarks."
        )
        if not kf.exists() or kf.stat().st_size < 15_000:
            ay._reset_render_diagnostics()
            ay.generate_image_asset(client, full_prompt, kf, "16:9", fallback_title=f"beat_{bn}", high_quality=False)
            if ay._RENDER_DIAGNOSTICS["fallback_graphic_hits"] > 0:
                raise RuntimeError(f"Refusing fallback graphic for beat_{bn:03d}")

        want_i2v = (args.mode == "i2v_all") or (args.mode == "hybrid" and beat.get("shot_type") == "i2v")
        used_i2v = False
        if want_i2v and enable_i2v:
            refs = [char_imgs[c] for c in present if c in char_imgs]
            used_i2v = _run_omni_i2v(full_prompt, kf, refs, out_mp4, dur, args.resolution)
        if used_i2v:
            i2v_used += 1
            print(f"[i2v] beat_{bn:03d}.mp4 ({dur:.1f}s)")
        else:
            ok = render_25d_parallax_clip(kf, out_mp4, width, height, dur, fps=args.fps, shot_idx=bn)
            if not ok:
                raise RuntimeError(f"2.5D parallax failed on beat_{bn:03d}")
            par_used += 1
            print(f"[parallax] beat_{bn:03d}.mp4 ({dur:.1f}s)")

    print(f"[DONE] Shots ready -> i2v={i2v_used}, parallax={par_used}")


if __name__ == "__main__":
    main()
