"""
Pre-flight validation suite for Sanatan Shastra Gyan Autonomous YouTube Agent.
- Offline checks: topics_queue.json integrity, Hindi description & chapter math,
  Devanagari font loading, and FFmpeg 30fps zoompan/concat smoke test.
- Pass --live-api (with GEMINI_API_KEY set) to also test live Hindi blueprint generation.
"""

import argparse
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image


def get_audio_duration(audio_path: Path) -> float:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(audio_path),
    ]
    return float(subprocess.check_output(cmd).decode().strip())


def check_queue_integrity(queue_path: Path) -> None:
    data = json.loads(queue_path.read_text(encoding="utf-8"))
    assert isinstance(data, list) and len(data) > 0, "topics_queue.json must be a non-empty list"
    for idx, item in enumerate(data, start=1):
        if "long_1" in item and "shorts" in item:
            assert item.get("cluster_id"), f"Cluster {idx} missing cluster_id"
            assert item.get("sub_niche"), f"Cluster {idx} missing sub_niche"
            assert item.get("playlist_title"), f"Cluster {idx} missing playlist_title"
            assert item.get("status") in ("pending", "completed"), f"Cluster {idx} invalid status"
            assert len(item["shorts"]) >= 1, f"Cluster {idx} must have at least 1 paired short"
        else:
            assert "seed_topic" in item and item["seed_topic"].strip(), f"Row {idx} missing seed_topic"
            assert "cta_label" in item and "cta_url" in item, f"Row {idx} missing cta fields"
    print(f"[PASS] topics_queue.json valid ({len(data)} Cluster Packs / entries queued)")


def check_description_and_chapters() -> None:
    import autonomous_youtuber as agent
    import thumbnail_generator as tg

    dummy = agent.YouTubeBlueprint(
        approved=True,
        seo_title="गरुड़ पुराण के 5 अनसुने रहस्य",
        alt_title="मृत्यु के बाद क्या होता है? गरुड़ पुराण",
        title_c="क्या आप जानते हैं गरुड़ पुराण का सच?",
        seo_description_intro="गरुड़ पुराण में जीवन और मृत्यु से जुड़े कई गूढ़ रहस्य बताए गए हैं।",
        key_takeaways=["कर्मों का फल", "आत्मा की यात्रा", "मोक्ष का मार्ग"],
        tags=["garuda purana", "hindu mythology", "shastra gyan", "hindi", "sanatan dharma", "puran", "katha", "vedas", "spirituality", "gyan"],
        thumbnail_headline="गरुड़ पुराण रहस्य",
        thumbnail_headline_b="मृत्यु का सच",
        thumbnail_headline_c="कर्मों का फल",
        thumbnail_prompt="Ancient golden palm leaf manuscript glowing in a temple",
        scenes=[],
    )
    chapters = [
        (agent.format_timestamp(0.0), "रहस्य की शुरुआत"),
        (agent.format_timestamp(42.6), "गरुड़ पुराण का सत्य"),
        (agent.format_timestamp(125.2), "जीवन का अंतिम संदेश"),
    ]
    desc_long = agent.build_final_description(
        dummy, "सब्सक्राइब करें", "https://www.youtube.com/@SanatanShastraGyanHindi", chapters, is_short=False,
        cross_link_line="👉 अगला भाग देखें: https://www.youtube.com/watch?v=TEST123"
    )
    assert "00:00 रहस्य की शुरुआत" in desc_long
    assert "00:43 गरुड़ पुराण का सत्य" in desc_long
    assert "02:05 जीवन का अंतिम संदेश" in desc_long
    assert "TEST123" in desc_long.splitlines()[0]
    assert "AI की सहायता" in desc_long

    desc_short = agent.build_final_description(
        dummy, "सब्सक्राइब करें", "https://www.youtube.com/@SanatanShastraGyanHindi", chapters, is_short=True,
        cross_link_line="📺 पूरा वीडियो: https://www.youtube.com/watch?v=TEST123"
    )
    assert "Chapters:" not in desc_short
    assert "#Shorts" in desc_short and "#DharmikKatha" in desc_short

    cleaned_short_title = agent.validate_pure_hindi_title(
        "हनुमान जी का गुप्त रहस्य | Hanuman Chalisa Rahasya", is_short=True
    )
    assert "|" not in cleaned_short_title and len(cleaned_short_title) <= 88
    cleaned_long_title = agent.validate_pure_hindi_title(
        "हनुमान जी का गुप्त रहस्य | Hanuman Chalisa Rahasya", is_short=False
    )
    assert len(cleaned_long_title) <= 98 and "Hanuman Chalisa Rahasya" in cleaned_long_title

    slots = agent.compute_staggered_ist_slots()
    assert set(slots.keys()) == {"short_1", "long_1", "short_2", "short_3", "long_2"}

    opt_tags = agent.optimize_dharmik_tags(dummy.tags, is_short=True)
    assert "dharmik shorts" in opt_tags and sum(len(t) for t in opt_tags) <= 500
    assert "Strict Content SOP" in agent.SYSTEM_PROMPT and "STRICTLY BAN" in agent.SYSTEM_PROMPT
    from datetime import datetime
    import panchang_context as pc
    dec_dt = datetime(2026, 12, 7)
    assert pc.is_off_season_topic("दिवाली पर सिर्फ 1 दीपक", dec_dt) is True
    assert pc.is_off_season_topic("सोमवार चतुर्दशी शिव रहस्य", dec_dt) is False
    font = agent._load_bold_font(64)
    assert font is not None

    agent_src = Path("autonomous_youtuber.py").read_text(encoding="utf-8")
    assert agent_src.count("upload_ab_thumbnails_in_studio(") >= 2, (
        "3-way A/B thumbnail upload SOP must be wired into both cluster and single-video long-form paths"
    )

    with tempfile.TemporaryDirectory(prefix="yt_sanatan_test_") as tmp:
        tmp_dir = Path(tmp)
        raw1 = agent._render_fallback_graphic(tmp_dir / "r1.png", title="इन्द्रप्रस्थ का रहस्य", aspect_ratio="16:9")
        raw2 = agent._render_fallback_graphic(tmp_dir / "r2.png", title="कलयुग का अंत", aspect_ratio="16:9")
        assert raw1.read_bytes() != raw2.read_bytes(), "Fallback graphics should vary by title"

        ta, tb, tc = tg.generate_long_ab_thumbnails(
            lambda p, out, ar: agent._render_fallback_graphic(out, title=p[:20], aspect_ratio=ar),
            "हनुमान जी के गुप्त रहस्य",
            "शक्ति का श्राप",
            "8 महासिद्धियां",
            "कलयुग का सच",
            tmp_dir,
            prefix="test_long",
        )
        for p in (ta, tb, tc):
            assert p.exists() and p.stat().st_size < 2_000_000
            with Image.open(p) as im:
                assert im.size == (1280, 720)

        ts = tg.generate_short_thumbnail(
            lambda p, out, ar: agent._render_fallback_graphic(out, title=p[:20], aspect_ratio=ar),
            "अश्वत्थामा का रहस्य",
            "आज भी जीवित?",
            tmp_dir / "test_short.jpg",
        )
        assert ts.exists() and ts.stat().st_size < 2_000_000
        with Image.open(ts) as ims:
            assert ims.size == (1080, 1920)

        srt = agent.build_srt_subtitles([(0.0, 0.5, "नमस्ते"), (0.5, 1.0, "भारत")], tmp_dir / "c.srt")
        assert "00:00:00,000 --> 00:00:01,000" in srt.read_text(encoding="utf-8")

        cleaned = agent.sanitize_hindi_text("पांडوों ने ३००० वर्षों,तबक्रोधित")
        assert "و" not in cleaned and "3000" in cleaned and ", तबक्रोधित" in cleaned

    print("[PASS] Cluster schema, chapters, pure-Hindi titles, IST slots, Devanagari A/B thumbnails & SRT verified")


def check_ffmpeg_zoompan_and_concat() -> None:
    assert shutil.which("ffmpeg"), "ffmpeg not found on PATH"
    assert shutil.which("ffprobe"), "ffprobe not found on PATH"

    with tempfile.TemporaryDirectory(prefix="yt_smoke_") as tmp:
        tmp_dir = Path(tmp)
        img_path = tmp_dir / "frame.png"
        aud_path = tmp_dir / "tone.wav"
        seg_path = tmp_dir / "seg_01.mp4"
        concat_path = tmp_dir / "concat.txt"
        out_path = tmp_dir / "final.mp4"

        Image.new("RGB", (1920, 1080), color=(36, 20, 48)).save(img_path)
        subprocess.run(
            [
                "ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
                "-t", "1.5", str(aud_path),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        duration = get_audio_duration(aud_path) + 0.35
        fps = 30
        frames = int(round(duration * fps))
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(img_path), "-i", str(aud_path),
                "-vf", (
                    "scale=1280:720:force_original_aspect_ratio=increase,"
                    "crop=1280:720,"
                    f"zoompan=z='min(zoom+0.0006,1.15)':d={frames}:fps={fps}:"
                    "x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=640x360,"
                    "format=yuv420p"
                ),
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23", "-r", str(fps),
                "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "128k",
                "-t", f"{duration:.3f}", str(seg_path),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        concat_path.write_text(f"file '{seg_path.resolve()}'\n", encoding="utf-8")
        subprocess.run(
            ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_path), "-c", "copy", str(out_path)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        assert out_path.exists() and out_path.stat().st_size > 5000
        print("[PASS] FFmpeg 30fps zoompan & concat smoke test passed")


def check_live_blueprint() -> None:
    from google import genai
    import autonomous_youtuber as agent

    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    niche = agent.DEFAULT_CHANNEL_NICHE.format(
        format="shorts",
        cta_url="https://www.youtube.com/@SanatanShastraGyanHindi",
    )
    bp = agent.generate_video_blueprint(
        client,
        niche,
        [],
        "भगवान शिव के तीसरे नेत्र का असली रहस्य क्या है?",
    )
    assert bp.approved, f"Expected blueprint approval, got: {bp.rejection_reason}"
    assert len(bp.scenes) >= 3
    print(f"[PASS] Live Gemini Hindi blueprint generated: '{bp.seo_title}' ({len(bp.scenes)} scenes)")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live-api", action="store_true")
    args = parser.parse_args()

    check_queue_integrity(Path("topics_queue.json"))
    check_description_and_chapters()
    check_ffmpeg_zoompan_and_concat()
    if args.live_api:
        check_live_blueprint()


if __name__ == "__main__":
    main()
