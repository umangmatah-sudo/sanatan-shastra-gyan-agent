"""1-2 Word ALL-CAPS Hinglish ASS Subtitle Generator for 1080x1920 Puppet Shorts."""

from pathlib import Path
from typing import List

from .voice_engine import BeatAudioInfo


def _ass_time(sec: float) -> str:
    cs = max(0, int(round(sec * 100)))
    hrs, rem = divmod(cs, 360000)
    mins, rem = divmod(rem, 6000)
    secs, centis = divmod(rem, 100)
    return f"{hrs}:{mins:02d}:{secs:02d}.{centis:02d}"


def build_hinglish_ass(
    beat_infos: List[BeatAudioInfo],
    ass_path: Path,
    width: int = 1080,
    height: int = 1920,
    words_per_chunk: int = 2,
) -> Path:
    """Write 1-2 word ALL-CAPS white bold sans-serif ASS captions at y=76% (below puppet feet) with Outline=7."""
    y_pos = int(height * 0.76)  # 1459 on 1920px: below puppet feet (69%), above Shorts UI (82%+)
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
        "Style: PuppetCap,Arial,90,&H00FFFFFF,&H0000D7FF,&H00000000,&H90000000,"
        "-1,0,0,0,100,100,2,0,1,7,3,5,40,40,40,1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    lines = [header]
    for info in beat_infos:
        evs = info.word_events
        for i in range(0, len(evs), words_per_chunk):
            chunk = evs[i : i + words_per_chunk]
            if not chunk:
                continue
            st = info.start_sec + chunk[0][0]
            en = info.start_sec + max(chunk[-1][1], chunk[0][0] + 0.18)
            txt = " ".join(w[2].upper() for w in chunk).replace("{", "").replace("}", "").strip()
            if txt:
                lines.append(
                    f"Dialogue: 0,{_ass_time(st)},{_ass_time(en)},PuppetCap,,0,0,0,,"
                    f"{{\\an5\\pos({width // 2},{y_pos})}}{txt}\n"
                )
    ass_path.parent.mkdir(parents=True, exist_ok=True)
    ass_path.write_text("".join(lines), encoding="utf-8")
    return ass_path
