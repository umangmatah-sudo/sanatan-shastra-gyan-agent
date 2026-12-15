"""
Free Hindi Voice, SFX & 30 FPS Lip-Sync Engine for 2D Cutout Puppet Shorts.
Uses edge-tts (hi-IN-MadhurNeural) with narrator/character_alt tuning, FFmpeg silence
trimming (0 ms loop cut), warm EQ + compression, -22 dB drone mix, and 30 FPS RMS array.
"""

import asyncio
import math
import subprocess
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

import edge_tts
import numpy as np

from sfx_engine import ensure_sfx_pack
from .schema import PuppetBeat


@dataclass
class BeatAudioInfo:
    beat_number: int
    start_sec: float
    duration_sec: float
    word_events: List[Tuple[float, float, str]]  # relative to beat start (seconds)


async def _synth_edge_beat(
    text: str,
    out_mp3: Path,
    speaker: str,
) -> List[Tuple[float, float, str]]:
    rate = "+30%" if speaker == "character_alt" else "+25%"
    pitch = "+4Hz" if speaker == "character_alt" else "-4Hz"
    for attempt in range(3):
        try:
            comm = edge_tts.Communicate(
                text, "hi-IN-MadhurNeural", rate=rate, pitch=pitch, volume="+10%"
            )
            events: List[Tuple[float, float, str]] = []
            with open(out_mp3, "wb") as f:
                async for chunk in comm.stream():
                    if chunk["type"] == "audio":
                        f.write(chunk["data"])
                    elif chunk["type"] == "WordBoundary":
                        st = chunk["offset"] / 10_000_000.0
                        dur = chunk["duration"] / 10_000_000.0
                        events.append((st, st + dur, chunk["text"]))
            if out_mp3.exists() and out_mp3.stat().st_size >= 800:
                return events
        except Exception as exc:
            if attempt == 2:
                print(f"[puppet_voice] edge-tts failed ({exc}); falling back to gTTS.")
            await asyncio.sleep(1.5 * (attempt + 1))

    from gtts import gTTS
    gTTS(text=text, lang="hi").save(str(out_mp3))
    return []


def _probe_duration(path: Path) -> float:
    out = subprocess.check_output(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(path),
        ]
    ).decode().strip()
    return max(0.25, float(out))


def _ensure_suspense_drone(sfx_dir: Path) -> Path:
    drone = sfx_dir / "suspense_drone.wav"
    if drone.exists() and drone.stat().st_size > 10_000:
        return drone
    sfx_dir.mkdir(parents=True, exist_ok=True)
    sr = 44100
    dur = 8.0
    n = int(sr * dur)
    t = np.linspace(0.0, dur, n, endpoint=False)
    sig = (
        0.45 * np.sin(2 * np.pi * 65.41 * t)
        + 0.30 * np.sin(2 * np.pi * 98.00 * t)
        + 0.18 * np.sin(2 * np.pi * 130.81 * t)
    ) * (0.85 + 0.15 * np.sin(2 * np.pi * 0.25 * t))
    pcm = np.clip(sig * 0.55 * 32767.0, -32767, 32767).astype(np.int16)
    with wave.open(str(drone), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return drone


def extract_30fps_rms(wav_path: Path, total_duration: float, fps: int = 30) -> List[float]:
    """Return normalized [0.0..1.0] per-frame RMS amplitude array from mono/stereo 16-bit WAV."""
    total_frames = max(1, int(round(total_duration * fps)))
    with wave.open(str(wav_path), "rb") as wf:
        n_ch = wf.getnchannels()
        sr = wf.getframerate()
        raw = wf.readframes(wf.getnframes())
    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if n_ch > 1:
        samples = samples.reshape(-1, n_ch).mean(axis=1)
    spf = max(1, int(round(sr / fps)))
    rms_vals: List[float] = []
    for f_idx in range(total_frames):
        s0 = f_idx * spf
        s1 = min(len(samples), s0 + spf)
        if s0 >= len(samples):
            rms_vals.append(0.0)
        else:
            chunk = samples[s0:s1]
            rms_vals.append(float(math.sqrt(float(np.mean(chunk * chunk)))))
    peak = max(rms_vals) if rms_vals else 1.0
    if peak > 1e-6:
        rms_vals = [min(1.0, v / peak) for v in rms_vals]
    return rms_vals


def synthesize_puppet_audio(
    beats: List[PuppetBeat],
    work_dir: Path,
    fps: int = 30,
) -> Tuple[Path, Path, List[BeatAudioInfo], List[float], float]:
    """
    Synthesize all beats, trim silence for 0 ms loop, mix with -22 dB drone + SFX,
    and return (master_m4a, clean_voice_wav, beat_infos, rms_30fps, total_duration).
    """
    work_dir.mkdir(parents=True, exist_ok=True)
    sfx_pack = ensure_sfx_pack(Path("assets/sfx"))
    drone_path = _ensure_suspense_drone(Path("assets/sfx"))

    beat_wavs: List[Path] = []
    beat_infos: List[BeatAudioInfo] = []
    sfx_cues: List[Tuple[float, str]] = []
    cursor = 0.0

    for idx, beat in enumerate(beats):
        raw_mp3 = work_dir / f"beat_{beat.beat_number:02d}_raw.mp3"
        clean_wav = work_dir / f"beat_{beat.beat_number:02d}_clean.wav"
        raw_events = asyncio.run(_synth_edge_beat(beat.narration_hi, raw_mp3, beat.speaker))

        is_last = idx == len(beats) - 1
        if is_last:
            # Keep natural trailing tail + 0.22s pad so the final word never cuts abruptly
            af = (
                "aresample=44100,aformat=channel_layouts=mono,"
                "silenceremove=start_periods=1:start_silence=0.03:start_threshold=-45dB,"
                "equalizer=f=120:width_type=h:width=100:g=3,"
                "acompressor=threshold=-18dB:ratio=3:attack=5:release=50,"
                "apad=pad_dur=0.22"
            )
        else:
            af = (
                "aresample=44100,aformat=channel_layouts=mono,"
                "silenceremove=start_periods=1:start_silence=0.03:start_threshold=-45dB,"
                "areverse,silenceremove=start_periods=1:start_silence=0.04:start_threshold=-45dB,areverse,"
                "equalizer=f=120:width_type=h:width=100:g=3,"
                "acompressor=threshold=-18dB:ratio=3:attack=5:release=50"
            )
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(raw_mp3), "-af", af, "-ar", "44100", "-ac", "1", str(clean_wav)],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        dur = _probe_duration(clean_wav)

        # Align Hinglish caption words across the trimmed beat duration
        hinglish_words = [w for w in beat.caption_hinglish.strip().split() if w]
        if not hinglish_words:
            hinglish_words = [w for _, _, w in raw_events] or ["..."]
        w_dur = dur / max(1, len(hinglish_words))
        mapped_events = [
            (w_idx * w_dur, min(dur, (w_idx + 1) * w_dur), w.upper())
            for w_idx, w in enumerate(hinglish_words)
        ]

        beat_wavs.append(clean_wav)
        beat_infos.append(
            BeatAudioInfo(
                beat_number=beat.beat_number,
                start_sec=cursor,
                duration_sec=dur,
                word_events=mapped_events,
            )
        )
        if idx > 0:
            sfx_cues.append((cursor, "pop" if beat.sunburst else "whoosh"))
        elif beat.sunburst:
            sfx_cues.append((0.02, "pop"))
        cursor += dur

    # Concatenate all trimmed voice WAVs
    voice_concat_txt = work_dir / "voice_concat.txt"
    voice_concat_txt.write_text("\n".join(f"file '{p.resolve()}'" for p in beat_wavs), encoding="utf-8")
    voice_wav = work_dir / "voice_master.wav"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(voice_concat_txt), "-c:a", "pcm_s16le", str(voice_wav)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    total_dur = _probe_duration(voice_wav)
    rms_30fps = extract_30fps_rms(voice_wav, total_dur, fps=fps)

    # Mix voice + -22 dB drone + transition SFX into master M4A
    master_m4a = work_dir / "puppet_master.m4a"
    cmd = ["ffmpeg", "-y", "-i", str(voice_wav), "-stream_loop", "-1", "-i", str(drone_path)]
    filters = [
        "[0:a]aresample=44100,aformat=channel_layouts=stereo,loudnorm=I=-14:TP=-1.5:LRA=9[vo]",
        f"[1:a]aresample=44100,aformat=channel_layouts=stereo,volume=-22dB,afade=t=in:st=0:d=0.05,afade=t=out:st={max(0.05, total_dur - 0.05):.3f}:d=0.05[bed]",
    ]
    mix_labels = ["[vo]", "[bed]"]
    next_idx = 2
    for ts, sfx_name in sfx_cues:
        sfx_p = sfx_pack.get(sfx_name)
        if not sfx_p or not sfx_p.exists():
            continue
        cmd.extend(["-i", str(sfx_p)])
        delay_ms = max(0, int(round(ts * 1000)))
        filters.append(
            f"[{next_idx}:a]aresample=44100,aformat=channel_layouts=stereo,adelay={delay_ms}|{delay_ms},volume=0.35[sfx{next_idx}]"
        )
        mix_labels.append(f"[sfx{next_idx}]")
        next_idx += 1

    filters.append(
        f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:normalize=0,"
        f"alimiter=limit=0.95,afade=t=out:st={max(0.1, total_dur - 0.16):.3f}:d=0.16[aout]"
    )
    cmd.extend([
        "-filter_complex", ";".join(filters),
        "-map", "[aout]", "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "192k",
        "-t", f"{total_dur:.3f}", str(master_m4a),
    ])
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return master_m4a, voice_wav, beat_infos, rms_30fps, total_dur
