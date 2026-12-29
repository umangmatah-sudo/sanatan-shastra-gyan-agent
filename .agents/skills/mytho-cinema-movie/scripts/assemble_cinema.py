"""
Clean 25fps cinema assembler modeled on Krishn Kehte hai:
- Stitches shot clips at 25fps with NO burnt-in subtitles, NO progress bar, NO HUD/waveform.
- Adds subtle translucent bottom-right channel logo watermark.
- Renders movie-poster 16:9 thumbnail + 16-frame QA contact sheet + verifies LUFS/fps/silence.
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw
import thumbnail_generator as tg


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--storyboard", required=True)
    ap.add_argument("--workdir", required=True)
    ap.add_argument("--logo", default=str(ROOT / "branding" / "profile_logo.jpg"))
    ap.add_argument("--fps", type=int, default=25)
    args = ap.parse_args()

    sb = json.loads(Path(args.storyboard).read_text(encoding="utf-8"))
    wd = Path(args.workdir)
    shots = sorted((wd / "shots").glob("beat_*.mp4"))
    audio = wd / "master_audio.m4a"
    if not shots or not audio.exists():
        raise SystemExit("Missing shots/*.mp4 or master_audio.m4a")

    concat_txt = wd / "video_concat.txt"
    concat_txt.write_text("\n".join(f"file '{p.resolve()}'" for p in shots), encoding="utf-8")
    raw_vid = wd / "_raw_cinema.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt),
         "-vf", f"fps={args.fps},format=yuv420p", "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-an", str(raw_vid)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True,
    )

    final_mp4 = wd / "final_movie.mp4"
    logo_p = Path(args.logo)
    if logo_p.exists():
        fc = (
            "[1:v]scale=110:-1,format=rgba,colorchannelmixer=aa=0.78[wm];"
            "[0:v][wm]overlay=W-w-24:H-h-24[vout]"
        )
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(raw_vid), "-i", str(logo_p), "-i", str(audio),
             "-filter_complex", fc, "-map", "[vout]", "-map", "2:a:0",
             "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-r", str(args.fps),
             "-c:a", "copy", "-shortest", str(final_mp4)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True,
        )
    else:
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(raw_vid), "-i", str(audio),
             "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "copy", "-shortest", str(final_mp4)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True,
        )
    raw_vid.unlink(missing_ok=True)

    # Render movie-poster 16:9 thumbnail from beat_001 keyframe
    thumb_src = next(iter(sorted((wd / "keyframes").glob("beat_*.png"))), None)
    thumb_out = wd / "thumbnail_movie.jpg"
    if thumb_src is not None:
        tg.render_viral_long_thumbnail(
            bg_path=thumb_src,
            primary_hook=sb.get("thumbnail_hook_hi", "असली कथा"),
            secondary_question=sb.get("thumbnail_sub_hi", ""),
            output_path=thumb_out,
            scripture_badge=sb.get("scripture_badge_hi", "गरुड़ पुराण"),
            archetype="HERO_RIGHT_BADGE",
            width=1280,
            height=720,
        )

    # QA Audit: fps, duration, LUFS, silence %, 16-frame contact sheet
    dur = float(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(final_mp4)], text=True
    ).strip())
    fps_s = subprocess.check_output(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate", "-of", "csv=p=0", str(final_mp4)], text=True
    ).strip()
    ares = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(final_mp4), "-af", "ebur128=framelog=verbose,silencedetect=noise=-32dB:d=0.45", "-f", "null", "-"],
        capture_output=True, text=True,
    )
    lufs = (re.findall(r"I:\s*(-?[\d.]+)\s*LUFS", ares.stderr) or ["?"])[-1]
    sils = sum(float(x) for x in re.findall(r"silence_duration:\s*([\d.]+)", ares.stderr))
    sil_pct = round(100.0 * sils / max(0.1, dur), 1)

    tmp_dir = wd / "_qa_frames"
    tmp_dir.mkdir(exist_ok=True)
    imgs = []
    for i in range(16):
        t = min(max(0.2, dur - 0.5), (dur * i) / 16.0 + 0.5)
        fp = tmp_dir / f"f{i:02d}.jpg"
        subprocess.run(["ffmpeg", "-y", "-ss", f"{t:.2f}", "-i", str(final_mp4), "-frames:v", "1", "-vf", "scale=480:-2", str(fp)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if fp.exists():
            imgs.append((t, Image.open(fp).convert("RGB")))
    if imgs:
        tw, th = imgs[0][1].size
        sheet = Image.new("RGB", (tw * 4, th * 4), (8, 8, 12))
        dr = ImageDraw.Draw(sheet)
        for i, (t, im) in enumerate(imgs):
            x, y = (i % 4) * tw, (i // 4) * th
            sheet.paste(im.resize((tw, th)), (x, y))
            dr.rectangle([x + 2, y + 2, x + 78, y + 22], fill=(0, 0, 0))
            dr.text((x + 6, y + 5), f"{t:.1f}s", fill=(255, 225, 60))
        sheet.save(wd / "qa_contact_sheet.jpg", quality=86)

    print(f"[QA] {final_mp4.name} | dur={dur:.1f}s | fps={fps_s} | lufs={lufs} | silence={sil_pct}%")
    if thumb_out.exists():
        print(f"[QA] Thumbnail ready: {thumb_out}")


if __name__ == "__main__":
    main()
