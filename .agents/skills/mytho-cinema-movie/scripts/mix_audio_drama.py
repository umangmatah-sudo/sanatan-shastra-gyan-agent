"""
Multi-voice Hindi cinema audio drama mixer modeled on Krishn Kehte hai:
- Casts separate speaker treatments (narrator, villain, deity, hero_mortal, crowd_chant).
- Strips dead pauses >0.22s and runs wall-to-wall sidechain-ducked ambient score (0-2% silence).
- Layers real CC0 Foley from resources/sfx_manifest.json + masters to -9.5 LUFS (action) / -10.0 LUFS (doc).
- Exports external captions.srt for YouTube CC (NO burnt-in subtitles).
"""

import argparse
import base64
import json
import os
import subprocess
import urllib.request
from pathlib import Path
from typing import Dict, List

ROOT = Path(__file__).resolve().parents[4]
SKILL_DIR = Path(__file__).resolve().parents[1]
MANIFEST = json.loads((SKILL_DIR / "resources" / "sfx_manifest.json").read_text(encoding="utf-8"))


def load_dotenv_override(env_path: Path = ROOT / ".env") -> None:
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s and not s.startswith("#") and "=" in s:
            k, v = s.split("=", 1)
            os.environ[k.strip()] = v.strip().strip('"').strip("'")


def _resolve_sfx(tag: str) -> Path | None:
    fname = MANIFEST["tags"].get(tag.lower())
    if not fname:
        return None
    for d in (ROOT / MANIFEST["base_dir"], ROOT / MANIFEST["fallback_dir"]):
        p = d / fname
        if p.exists() and p.stat().st_size > 1000:
            return p
    return None


def _get_dur(p: Path) -> float:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
        text=True,
    ).strip()
    return max(0.1, float(out or 0.1))


def _gemini_tts(text: str, voice_id: str, emotion: str, out_wav: Path) -> bool:
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        return False
    style = f"Perform as a dramatic Hindi cinema voice actor ({emotion}). Rich diction, natural intensity, zero robotic tone."
    payload = {
        "model": "gemini-3.8-flash-tts",
        "input": [{"type": "text", "text": f"[{style}]\n{text}"}],
        "generation_config": {"speech_config": [{"voice": voice_id}]},
    }
    req = urllib.request.Request(
        "https://generativelanguage.googleapis.com/v1beta/interactions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"x-goog-api-key": key, "Content-Type": "application/json"},
        method="POST",
    )
    try:
        data = json.loads(urllib.request.urlopen(req, timeout=55).read().decode("utf-8"))
        b64 = None
        for st in data.get("steps", []):
            if st.get("type") == "model_output":
                for c in st.get("content", []):
                    if c.get("type") == "audio" and c.get("data"):
                        b64 = c["data"]
        if not b64:
            return False
        out_wav.write_bytes(base64.b64decode(b64))
        return out_wav.exists() and out_wav.stat().st_size > 1000
    except Exception as exc:
        print(f"[warn] Gemini TTS skipped ({exc})")
        return False


def _speaker_fx_chain(speaker: str) -> str:
    strip = (
        "silenceremove=start_periods=1:start_threshold=-42dB:start_silence=0.04:"
        "stop_periods=-1:stop_duration=0.22:stop_threshold=-40dB:stop_silence=0.10"
    )
    if speaker == "villain":
        return (
            f"{strip},asetrate=44100*0.86,aresample=44100,atempo=1.16,"
            "equalizer=f=110:t=q:w=1.2:g=3.0,aecho=0.8:0.8:38:0.18"
        )
    if speaker == "deity":
        return f"{strip},equalizer=f=8000:t=q:w=1.0:g=2.2,aecho=0.8:0.88:55:0.22"
    if speaker == "hero_mortal":
        return f"{strip},equalizer=f=3200:t=q:w=1.3:g=2.0"
    # narrator
    return f"{strip},equalizer=f=160:t=q:w=1.2:g=1.6,equalizer=f=3400:t=q:w=1.3:g=2.6,aecho=0.8:0.86:22:0.08"


def _make_crowd_chant(base_wav: Path, out_wav: Path) -> None:
    """Layer 4 pitch/delay-shifted voices + wide reverb for stadium war-chant feel."""
    fc = (
        "[0:a]aresample=44100,asplit=4[a][b][c][d];"
        "[a]asetrate=44100*0.94,aresample=44100,atempo=1.06[v1];"
        "[b]adelay=38|38,asetrate=44100*0.99,aresample=44100,atempo=1.01[v2];"
        "[c]adelay=74|74,asetrate=44100*1.03,aresample=44100,atempo=0.97[v3];"
        "[d]adelay=118|118,asetrate=44100*1.08,aresample=44100,atempo=0.93[v4];"
        "[v1][v2][v3][v4]amix=inputs=4:normalize=0,aecho=0.8:0.85:70|110:0.28|0.18,alimiter=limit=0.95[out]"
    )
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(base_wav), "-filter_complex", fc, "-map", "[out]", "-ar", "44100", "-ac", "2", str(out_wav)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True,
    )


def _srt_ts(sec: float) -> str:
    ms = int(round(sec * 1000))
    hh, rem = divmod(ms, 3_600_000)
    mm, rem = divmod(rem, 60_000)
    ss, mmm = divmod(rem, 1000)
    return f"{hh:02d}:{mm:02d}:{ss:02d},{mmm:03d}"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--storyboard", required=True)
    ap.add_argument("--workdir", required=True)
    args = ap.parse_args()

    load_dotenv_override()
    sb = json.loads(Path(args.storyboard).read_text(encoding="utf-8"))
    wd = Path(args.workdir)
    aud_dir = wd / "audio_beats"
    aud_dir.mkdir(parents=True, exist_ok=True)
    archetype = sb.get("archetype", "action")
    target_lufs = -9.5 if archetype == "action" else -10.0
    voice_id = os.environ.get("GEMINI_TTS_VOICE_ID", "").strip() or "voice_gzl2mpfuwjma"

    seg_paths: List[Path] = []
    srt_lines: List[str] = []
    cursor = 0.0
    srt_idx = 1

    for beat in sb.get("beats", []):
        bn = int(beat["beat_number"])
        dur = float(beat.get("duration_sec", 6.0))
        spk = beat.get("speaker", "narrator")
        txt = (beat.get("narration_hi") or "").strip()
        beat_wav = aud_dir / f"beat_{bn:03d}.wav"

        inputs: List[str] = []
        filter_parts: List[str] = []
        mix_labels: List[str] = []

        if spk != "sfx_only" and txt:
            raw_tts = aud_dir / f"beat_{bn:03d}_raw.wav"
            proc_tts = aud_dir / f"beat_{bn:03d}_vo.wav"
            if not _gemini_tts(txt, voice_id, beat.get("emotion", "intense"), raw_tts):
                # Fallback to edge-tts Hindi
                subprocess.run(
                    [os.environ.get("PYTHON", "python"), "-m", "edge_tts", "--voice", "hi-IN-MadhurNeural", "--text", txt, "--write-media", str(raw_tts.with_suffix(".mp3"))],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
                raw_tts = raw_tts.with_suffix(".mp3")
            if raw_tts.exists():
                if spk == "crowd_chant":
                    _make_crowd_chant(raw_tts, proc_tts)
                else:
                    subprocess.run(
                        ["ffmpeg", "-y", "-i", str(raw_tts), "-af", _speaker_fx_chain(spk), "-ar", "44100", "-ac", "2", str(proc_tts)],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True,
                    )
                vo_dur = _get_dur(proc_tts)
                dur = max(dur, vo_dur + 0.12)
                inputs.extend(["-i", str(proc_tts)])
                idx = len(mix_labels)
                filter_parts.append(f"[{idx}:a]aresample=44100,aformat=channel_layouts=stereo,volume=1.0[vo]")
                mix_labels.append("[vo]")
                srt_lines.append(f"{srt_idx}\n{_srt_ts(cursor)} --> {_srt_ts(cursor + vo_dur)}\n{txt}\n")
                srt_idx += 1

        # Add Foley SFX layers for this beat
        for s_tag in beat.get("sfx_tags", [])[:3]:
            sf = _resolve_sfx(s_tag)
            if sf is not None:
                in_idx = len(inputs) // 2
                inputs.extend(["-i", str(sf)])
                vol = 0.55 if spk == "sfx_only" else 0.30
                lbl = f"[s{in_idx}]"
                filter_parts.append(f"[{in_idx}:a]aresample=44100,aformat=channel_layouts=stereo,volume={vol}{lbl}")
                mix_labels.append(lbl)

        if not mix_labels:
            subprocess.run(
                ["ffmpeg", "-y", "-f", "lavfi", "-i", f"anullsrc=r=44100:cl=stereo:d={dur:.2f}", str(beat_wav)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True,
            )
        else:
            fc = ";".join(filter_parts) + f";{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=longest:normalize=0,alimiter=limit=0.96[aout]"
            subprocess.run(
                ["ffmpeg", "-y", *inputs, "-filter_complex", fc, "-map", "[aout]", "-t", f"{dur:.3f}", "-ar", "44100", "-ac", "2", str(beat_wav)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True,
            )
        seg_paths.append(beat_wav)
        cursor += dur

    # Concat all beats + add continuous wall-to-wall ambient bed + master to target_lufs
    concat_txt = wd / "audio_concat.txt"
    concat_txt.write_text("\n".join(f"file '{p.resolve()}'" for p in seg_paths), encoding="utf-8")
    raw_mix = wd / "_raw_mix.wav"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c:a", "pcm_s16le", str(raw_mix)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True,
    )

    bed_name = MANIFEST["ambient_beds"].get(archetype, MANIFEST["ambient_beds"]["default"])
    bed_path = ROOT / MANIFEST["base_dir"] / bed_name
    if not bed_path.exists():
        bed_path = ROOT / MANIFEST["fallback_dir"] / MANIFEST["ambient_beds"]["default"]

    master_out = wd / "master_audio.m4a"
    fc_master = (
        "[0:a]aresample=44100,aformat=channel_layouts=stereo,asplit=2[vo_main][vo_sc];"
        "[1:a]aresample=44100,aformat=channel_layouts=stereo,volume=-14dB[bed_raw];"
        "[bed_raw][vo_sc]sidechaincompress=threshold=0.025:ratio=3.5:attack=25:release=220[bed];"
        f"[vo_main][bed]amix=inputs=2:duration=first:normalize=0,loudnorm=I={target_lufs:.1f}:TP=-1.0:LRA=6[out]"
    )
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(raw_mix), "-stream_loop", "-1", "-i", str(bed_path),
         "-filter_complex", fc_master, "-map", "[out]", "-c:a", "aac", "-b:a", "192k", str(master_out)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True,
    )
    raw_mix.unlink(missing_ok=True)
    (wd / "captions.srt").write_text("\n".join(srt_lines), encoding="utf-8")
    print(f"[OK] Mastered {master_out} ({_get_dur(master_out):.1f}s, target {target_lufs} LUFS) + captions.srt")


if __name__ == "__main__":
    main()
