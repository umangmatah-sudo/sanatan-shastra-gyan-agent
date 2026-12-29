"""
Broadcast Sound Design Engine for AutoStack Lab v6.0.
Synthesizes a zero-copyright CC0 SFX pack (whoosh, pop, cash, glitch, bass_drop, riser),
maps WordBoundary timestamps to contextual SFX cues, and masters voiceover + 3-act
dynamic music bed + SFX via FFmpeg.
"""

import math
import random
import struct
import subprocess
import wave
from pathlib import Path
from typing import Dict, List, Tuple

SAMPLE_RATE = 44100


def _write_wav(path: Path, samples: List[float]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        frames = bytearray()
        for s in samples:
            clamped = max(-0.98, min(0.98, s))
            frames.extend(struct.pack("<h", int(clamped * 32767)))
        wf.writeframes(bytes(frames))


def _gen_whoosh(dur: float = 0.35) -> List[float]:
    n = int(SAMPLE_RATE * dur)
    rng = random.Random(42)
    lp = 0.0
    out = []
    for i in range(n):
        t = i / n
        env = math.sin(math.pi * t) ** 1.4
        noise = rng.uniform(-1.0, 1.0)
        alpha = 0.04 + 0.25 * math.sin(math.pi * t)
        lp = lp + alpha * (noise - lp)
        sweep = 0.25 * math.sin(2 * math.pi * (160 + 420 * t) * (i / SAMPLE_RATE))
        out.append((lp * 0.7 + sweep) * env * 0.65)
    return out


def _gen_pop(dur: float = 0.14) -> List[float]:
    """Soft sacred wooden/tabla tap instead of electronic sine beep."""
    n = int(SAMPLE_RATE * dur)
    out = []
    for i in range(n):
        t = i / SAMPLE_RATE
        env = math.sin(min(1.0, t / 0.006) * math.pi / 2) * math.exp(-t * 28.0)
        body = math.sin(2 * math.pi * (195.0 + 90.0 * math.exp(-t * 36.0)) * t)
        over = 0.30 * math.sin(2 * math.pi * 390.0 * t) * math.exp(-t * 40.0)
        out.append((body + over) * env * 0.58)
    return out


def _gen_cash(dur: float = 0.95) -> List[float]:
    """Resonant miniature brass temple chime (replaces bright cash-register beep)."""
    n = int(SAMPLE_RATE * dur)
    out = []
    for i in range(n):
        t = i / SAMPLE_RATE
        env1 = math.sin(min(1.0, t / 0.006) * math.pi / 2) * math.exp(-t * 3.8)
        f1 = math.sin(2 * math.pi * 432.0 * t)
        f2 = 0.40 * math.sin(2 * math.pi * 864.0 * t) * math.exp(-t * 2.2)
        f3 = 0.18 * math.sin(2 * math.pi * 1296.0 * t) * math.exp(-t * 3.5)
        out.append((f1 + f2 + f3) * env1 * 0.45)
    return out


def _gen_glitch(dur: float = 0.38) -> List[float]:
    """Low dramatic damaru/thunder thud instead of harsh digital glitch."""
    n = int(SAMPLE_RATE * dur)
    rng = random.Random(99)
    out = []
    for i in range(n):
        t = i / SAMPLE_RATE
        hit1 = math.exp(-t * 14.0) * math.sin(2 * math.pi * (120.0 * math.exp(-t * 5.0) + 55.0) * t)
        hit2 = (math.exp(-(t - 0.14) * 16.0) * math.sin(2 * math.pi * (145.0 * math.exp(-(t - 0.14) * 6.0) + 60.0) * (t - 0.14))) if t >= 0.14 else 0.0
        rumble = rng.uniform(-0.18, 0.18) * math.exp(-t * 8.0)
        out.append((hit1 * 0.65 + hit2 * 0.55 + rumble) * 0.62)
    return out


def _gen_bass_drop(dur: float = 0.55) -> List[float]:
    n = int(SAMPLE_RATE * dur)
    phase = 0.0
    out = []
    for i in range(n):
        t = i / SAMPLE_RATE
        freq = 95.0 * math.exp(-t * 3.2) + 36.0
        phase += 2 * math.pi * freq / SAMPLE_RATE
        env = math.sin(min(1.0, t / 0.015) * math.pi / 2) * math.exp(-t * 4.5)
        out.append(math.sin(phase) * env * 0.85)
    return out


def _gen_riser(dur: float = 1.1) -> List[float]:
    n = int(SAMPLE_RATE * dur)
    phase = 0.0
    out = []
    for i in range(n):
        frac = i / n
        freq = 120.0 + 620.0 * (frac ** 2)
        phase += 2 * math.pi * freq / SAMPLE_RATE
        env = (frac ** 1.8) * (1.0 if frac < 0.92 else (1.0 - frac) / 0.08)
        out.append(math.sin(phase) * env * 0.5)
    return out


def _gen_ghanta(dur: float = 1.4) -> List[float]:
    """Warm resonant brass temple bell (ghanta) harmonic."""
    n = int(SAMPLE_RATE * dur)
    out = []
    for i in range(n):
        t = i / SAMPLE_RATE
        env = math.sin(min(1.0, t / 0.008) * math.pi / 2) * math.exp(-t * 2.8)
        f1 = math.sin(2 * math.pi * 528.0 * t)
        f2 = 0.45 * math.sin(2 * math.pi * 1056.0 * t) * math.exp(-t * 1.5)
        f3 = 0.25 * math.sin(2 * math.pi * 1584.0 * t) * math.exp(-t * 2.5)
        out.append((f1 + f2 + f3) * env * 0.42)
    return out


def _gen_shankh(dur: float = 1.2) -> List[float]:
    """Deep sacred conch (shankh) swell."""
    n = int(SAMPLE_RATE * dur)
    out = []
    for i in range(n):
        t = i / SAMPLE_RATE
        frac = i / n
        env = math.sin(math.pi * frac) ** 1.1
        vib = 1.0 + 0.008 * math.sin(2 * math.pi * 5.0 * t)
        f1 = math.sin(2 * math.pi * 220.0 * vib * t)
        f2 = 0.35 * math.sin(2 * math.pi * 440.0 * vib * t)
        out.append((f1 + f2) * env * 0.38)
    return out


def _gen_tanpura_loop(root_hz: float = 130.81, dur: float = 8.0) -> List[float]:
    """Synthesize a warm 4-string Karplus-Strong Tanpura drone (Pa - Sa' - Sa' - Sa)."""
    total_n = int(SAMPLE_RATE * dur)
    out = [0.0] * total_n
    rng = random.Random(int(root_hz * 10))
    # 4-string cycle: Pa (1.5x), upper Sa (2x), upper Sa (2x), lower Sa (1x)
    freqs = [root_hz * 1.5, root_hz * 2.0, root_hz * 2.0, root_hz]
    pluck_interval = dur / 4.0

    for s_idx, freq in enumerate(freqs):
        start_sample = int(s_idx * pluck_interval * SAMPLE_RATE)
        n_delay = max(8, int(round(SAMPLE_RATE / freq)))
        buf = [rng.uniform(-0.85, 0.85) for _ in range(n_delay)]
        prev = 0.0
        cur_idx = 0
        # Let each string ring for 5.5s with gentle jawari harmonic shimmer
        ring_samples = int(5.5 * SAMPLE_RATE)
        for j in range(ring_samples):
            target = (start_sample + j) % total_n
            sample = buf[cur_idx]
            # Karplus-Strong averaging + slight asymmetric jawari buzz
            nxt = 0.4985 * (sample + prev)
            jawari = 0.012 * math.sin(2.0 * math.pi * (freq * 2.0) * (j / SAMPLE_RATE)) * math.exp(-j / (SAMPLE_RATE * 2.2))
            buf[cur_idx] = nxt
            prev = sample
            cur_idx = (cur_idx + 1) % n_delay
            fade_in = min(1.0, j / (SAMPLE_RATE * 0.04))
            fade_out = min(1.0, (ring_samples - j) / (SAMPLE_RATE * 0.6))
            out[target] += (nxt + jawari) * fade_in * fade_out * 0.28

    # Gentle crossfade at loop seam + normalize
    seam = int(SAMPLE_RATE * 0.12)
    for k in range(seam):
        w = k / seam
        out[k] = out[k] * w + out[total_n - seam + k] * (1.0 - w)
    peak = max((abs(x) for x in out), default=1.0) or 1.0
    scale = 0.65 / peak
    return [x * scale for x in out]


def ensure_sfx_pack(
    sfx_dir: Path = Path("assets/sfx"),
    custom_dir: Path = Path("assets/sfx_custom"),
) -> Dict[str, Path]:
    """
    Ensure the CC0 SFX & Tanpura pack exists and return {name: Path}.
    If real studio WAV/MP3 recordings are placed in `assets/sfx_custom/<name>.(wav|mp3)`,
    they automatically override the synthesized fallback for cinema-grade impact.
    """
    generators = {
        "whoosh": _gen_whoosh,
        "pop": _gen_pop,
        "cash": _gen_cash,
        "glitch": _gen_glitch,
        "bass_drop": _gen_bass_drop,
        "riser": _gen_riser,
        "ghanta": _gen_ghanta,
        "shankh": _gen_shankh,
        "war_drum": _gen_glitch,
        "tanpura_c3": lambda: _gen_tanpura_loop(130.81, 8.0),
        "tanpura_d3": lambda: _gen_tanpura_loop(146.83, 8.0),
    }
    paths: Dict[str, Path] = {}
    for name, fn in generators.items():
        custom_hit = None
        if custom_dir.exists():
            for ext in (".wav", ".mp3", ".m4a"):
                cand = custom_dir / f"{name}{ext}"
                if cand.exists() and cand.stat().st_size > 1000:
                    custom_hit = cand
                    break
        if custom_hit is not None:
            paths[name] = custom_hit
            continue
        p = sfx_dir / f"{name}.wav"
        if not p.exists() or p.stat().st_size < 1000:
            _write_wav(p, fn())
        paths[name] = p
    return paths


def ensure_cc0_music_bed(music_dir: Path = Path("assets/music")) -> Path | None:
    """Optionally fetch and cache a verified CC0 Indian ambient track via Freesound APIv2."""
    import json
    import os
    import urllib.parse
    import urllib.request

    music_dir.mkdir(parents=True, exist_ok=True)
    cached = sorted(music_dir.glob("*.mp3")) + sorted(music_dir.glob("*.wav"))
    if cached:
        return cached[0]

    api_key = os.environ.get("FREESOUND_API_KEY", "").strip()
    if not api_key:
        return None
    try:
        filt = urllib.parse.quote('license:"Creative Commons 0" duration:[15 TO 300]')
        for query_str in ("tanpura", "indian flute", "sitar", "meditation drone", "temple ambient"):
            q = urllib.parse.quote(query_str)
            url = (
                f"https://freesound.org/apiv2/search/text/?query={q}&filter={filt}"
                f"&fields=id,name,previews,license&page_size=5&token={urllib.parse.quote(api_key)}"
            )
            req = urllib.request.Request(url, headers={"User-Agent": "SanatanShastraGyan/1.0"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            for item in data.get("results", []):
                prev_url = (item.get("previews") or {}).get("preview-hq-mp3")
                if not prev_url:
                    continue
                out_p = music_dir / f"freesound_{item['id']}_cc0.mp3"
                req_dl = urllib.request.Request(prev_url, headers={"User-Agent": "SanatanShastraGyan/1.0"})
                with urllib.request.urlopen(req_dl, timeout=30) as dl_resp:
                    out_p.write_bytes(dl_resp.read())
                if out_p.exists() and out_p.stat().st_size > 20_000:
                    print(f"[freesound] Cached CC0 music bed ({query_str}): {out_p.name}")
                    return out_p
    except Exception as exc:
        print(f"[info] Freesound CC0 fetch skipped ({exc}); using Karplus-Strong Tanpura.")
    return None


def detect_sfx_events(
    word_events: List[Tuple[float, float, str]],
    scene_idx: int,
    total_scenes: int,
    max_events: int = 5,
) -> List[Tuple[float, str]]:
    """Map WordBoundary events to contextual SFX timestamps (seconds, sfx_name)."""
    events: List[Tuple[float, str]] = []
    if scene_idx == 1:
        events.append((0.02, "bass_drop"))
        events.append((0.18, "ghanta"))
    else:
        events.append((0.02, "whoosh"))

    sacred_kw = ("रहस्य", "अवतार", "मंदिर", "महादेव", "कृष्ण", "विष्णु", "श्लोक", "गीता", "पुराण", "वेद")
    tension_kw = ("श्राप", "शाप", "प्रलय", "कलयुग", "भयानक", "अंत", "क्रोध", "युद्ध", "असुर", "यमदूत", "नरक", "मृत्यु")
    reveal_kw = ("सत्य", "चमत्कार", "वरदान", "अमर", "मोक्ष", "secret", "proof", "अचानक", "तभी")

    last_t = 0.7
    for start, _end, word in word_events:
        if len(events) >= max_events:
            break
        if start - last_t < 2.2:
            continue
        w = word.lower().strip(".,!?:;\"'।")
        if any(k in w for k in sacred_kw):
            events.append((max(0.1, start), "ghanta"))
            last_t = start
        elif any(k in w for k in tension_kw):
            events.append((max(0.1, start), "war_drum"))
            last_t = start
        elif any(k in w for k in reveal_kw):
            events.append((max(0.1, start), "shankh"))
            last_t = start

    return events


def build_mastered_scene_audio(
    vo_path: Path,
    word_events: List[Tuple[float, float, str]],
    sfx_pack: Dict[str, Path],
    scene_idx: int,
    total_scenes: int,
    out_audio_path: Path,
    duration: float,
    target_lufs: float = -12.0,
) -> Path:
    """Master voiceover (target -11.5 Long / -12.5 Short LUFS) + Tanpura/CC0 bed + SFX."""
    sfx_events = detect_sfx_events(word_events, scene_idx, total_scenes, max_events=6)

    # 3-act Sacred Tanpura drone (C3 for opening/closing, D3 for storytelling build) or cached CC0 track
    progress = scene_idx / max(1, total_scenes)
    tanpura_key = "tanpura_d3" if (0.30 < progress <= 0.75) else "tanpura_c3"
    tanpura_path = ensure_cc0_music_bed() or sfx_pack.get(tanpura_key)

    cmd = ["ffmpeg", "-y", "-i", str(vo_path)]
    next_input_idx = 1
    filter_parts = [
        (
            "[0:a]aresample=44100,aformat=channel_layouts=stereo,"
            "equalizer=f=115:width_type=h:width=95:g=3.2,"
            "equalizer=f=3200:width_type=o:width=1.3:g=2.2,"
            "acompressor=threshold=-17dB:ratio=3.2:attack=5:release=55:makeup=2.0,"
            "aecho=0.8:0.86:24:0.09,"
            f"loudnorm=I={target_lufs:.1f}:TP=-1.0:LRA=7,asplit=2[vo][vo_sc]"
        )
    ]

    if tanpura_path and tanpura_path.exists():
        cmd.extend(["-stream_loop", "-1", "-i", str(tanpura_path)])
        bed_idx = next_input_idx
        next_input_idx += 1
        filter_parts.append(
            f"[{bed_idx}:a]aresample=44100,aformat=channel_layouts=stereo,"
            f"lowpass=f=2400,volume=-15dB,"
            f"afade=t=in:st=0:d=0.06,afade=t=out:st={max(0.06, duration - 0.08):.3f}:d=0.08[bed_raw];"
            f"[bed_raw][vo_sc]sidechaincompress=threshold=0.028:ratio=3.5:attack=25:release=220[bed]"
        )
    else:
        f1, f2, f3 = (146.83, 220.00, 293.66) if tanpura_key == "tanpura_d3" else (130.81, 196.00, 261.63)
        filter_parts.append(
            f"sine=frequency={f1}:sample_rate=44100:duration={duration:.3f},volume=0.35[b1];"
            f"sine=frequency={f2}:sample_rate=44100:duration={duration:.3f},volume=0.25[b2];"
            f"sine=frequency={f3}:sample_rate=44100:duration={duration:.3f},volume=0.18[b3];"
            f"[b1][b2][b3]amix=inputs=3:duration=first:normalize=1,lowpass=f=360,"
            f"volume=-20dB,afade=t=in:st=0:d=0.04,afade=t=out:st={max(0.05, duration - 0.06):.3f}:d=0.06[bed_raw];"
            f"[bed_raw][vo_sc]sidechaincompress=threshold=0.028:ratio=3.5:attack=25:release=220[bed]"
        )

    mix_inputs = ["[vo]", "[bed]"]
    for ts, sfx_name in sfx_events:
        sfx_file = sfx_pack.get(sfx_name) or sfx_pack.get("shankh")
        if not sfx_file or not sfx_file.exists():
            continue
        cmd.extend(["-i", str(sfx_file)])
        sfx_idx = next_input_idx
        next_input_idx += 1
        delay_ms = max(0, int(round(ts * 1000)))
        vol = 0.44 if sfx_name in ("bass_drop", "war_drum") else 0.32
        filter_parts.append(
            f"[{sfx_idx}:a]aresample=44100,aformat=channel_layouts=stereo,"
            f"adelay={delay_ms}|{delay_ms},volume={vol}[sfx{sfx_idx}]"
        )
        mix_inputs.append(f"[sfx{sfx_idx}]")

    n_mix = len(mix_inputs)
    filter_parts.append(
        f"{''.join(mix_inputs)}amix=inputs={n_mix}:duration=first:normalize=0,"
        "alimiter=limit=0.96[aout]"
    )

    cmd.extend(
        [
            "-filter_complex",
            ";".join(filter_parts),
            "-map",
            "[aout]",
            "-c:a",
            "aac",
            "-ar",
            "44100",
            "-ac",
            "2",
            "-b:a",
            "192k",
            "-t",
            f"{duration:.3f}",
            str(out_audio_path),
        ]
    )
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return out_audio_path
