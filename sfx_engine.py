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


def _gen_pop(dur: float = 0.09) -> List[float]:
    n = int(SAMPLE_RATE * dur)
    out = []
    for i in range(n):
        t = i / SAMPLE_RATE
        env = math.exp(-t * 42.0)
        freq = 520.0 + 380.0 * math.exp(-t * 50.0)
        out.append(math.sin(2 * math.pi * freq * t) * env * 0.7)
    return out


def _gen_cash(dur: float = 0.42) -> List[float]:
    n = int(SAMPLE_RATE * dur)
    out = []
    for i in range(n):
        t = i / SAMPLE_RATE
        env1 = math.exp(-t * 14.0)
        env2 = math.exp(-max(0.0, t - 0.06) * 11.0) if t >= 0.06 else 0.0
        tone1 = math.sin(2 * math.pi * 1318.5 * t) * env1  # E6
        tone2 = math.sin(2 * math.pi * 1760.0 * t) * env2  # A6
        shimmer = 0.25 * math.sin(2 * math.pi * 2637.0 * t) * env2
        out.append((tone1 * 0.5 + tone2 * 0.5 + shimmer) * 0.6)
    return out


def _gen_glitch(dur: float = 0.26) -> List[float]:
    n = int(SAMPLE_RATE * dur)
    rng = random.Random(99)
    out = []
    for i in range(n):
        t = i / SAMPLE_RATE
        gate = 1.0 if ((i // 700) % 2 == 0) else 0.25
        env = (1.0 - i / n) * gate
        buzz = 0.5 if math.sin(2 * math.pi * 145.0 * t) > 0 else -0.5
        crackle = rng.uniform(-0.4, 0.4)
        out.append((buzz * 0.65 + crackle * 0.35) * env * 0.55)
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


def ensure_sfx_pack(sfx_dir: Path = Path("assets/sfx")) -> Dict[str, Path]:
    """Ensure the CC0 synthesized SFX pack exists and return {name: Path}."""
    generators = {
        "whoosh": _gen_whoosh,
        "pop": _gen_pop,
        "cash": _gen_cash,
        "glitch": _gen_glitch,
        "bass_drop": _gen_bass_drop,
        "riser": _gen_riser,
    }
    paths: Dict[str, Path] = {}
    for name, fn in generators.items():
        p = sfx_dir / f"{name}.wav"
        if not p.exists() or p.stat().st_size < 1000:
            _write_wav(p, fn())
        paths[name] = p
    return paths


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
    else:
        events.append((0.02, "whoosh"))

    cash_kw = ("$", "dollar", "cost", "save", "saving", "free", "price", "bill", "revenue", "profit")
    glitch_kw = ("fail", "broke", "broken", "trap", "scam", "leak", "error", "crash", "stop", "never", "dead")
    pop_kw = ("watch", "proof", "secret", "result", "actually", "exact", "instant", "winner")

    last_t = 0.8
    for start, _end, word in word_events:
        if len(events) >= max_events:
            break
        if start - last_t < 2.2:
            continue
        w = word.lower().strip(".,!?:;\"'")
        if any(k in w for k in cash_kw) or (w.isdigit() and len(w) >= 2):
            events.append((max(0.1, start), "cash"))
            last_t = start
        elif any(k in w for k in glitch_kw):
            events.append((max(0.1, start), "glitch"))
            last_t = start
        elif any(k in w for k in pop_kw):
            events.append((max(0.1, start), "pop"))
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
) -> Path:
    """Master voiceover (-14 LUFS) + 3-act dynamic music bed + timed SFX via FFmpeg."""
    sfx_events = detect_sfx_events(word_events, scene_idx, total_scenes)

    # 3-act harmonic bed frequency shift
    progress = scene_idx / max(1, total_scenes)
    if progress <= 0.30:
        f1, f2 = 55, 82.4  # Act 1: investigative tension
    elif progress <= 0.75:
        f1, f2 = 65.4, 98.0  # Act 2: momentum build
    else:
        f1, f2 = 73.4, 110.0  # Act 3: payoff resolution

    cmd = ["ffmpeg", "-y", "-i", str(vo_path)]
    filter_parts = [
        "[0:a]aresample=44100,aformat=channel_layouts=stereo,loudnorm=I=-14:TP=-1.5:LRA=9[vo]",
        (
            f"sine=frequency={f1}:sample_rate=44100:duration={duration:.3f},"
            f"volume=0.045[b1];"
            f"sine=frequency={f2}:sample_rate=44100:duration={duration:.3f},"
            f"volume=0.030[b2];"
            "anoisesrc=color=pink:r=44100:a=0.012,lowpass=f=210,volume=0.12[b3];"
            "[b1][b2][b3]amix=inputs=3:duration=first,lowpass=f=260[bed]"
        ),
    ]

    mix_inputs = ["[vo]", "[bed]"]
    for idx, (ts, sfx_name) in enumerate(sfx_events, start=1):
        sfx_file = sfx_pack.get(sfx_name)
        if not sfx_file or not sfx_file.exists():
            continue
        cmd.extend(["-i", str(sfx_file)])
        delay_ms = max(0, int(round(ts * 1000)))
        vol = 0.38 if sfx_name == "bass_drop" else 0.30
        filter_parts.append(
            f"[{idx}:a]aresample=44100,aformat=channel_layouts=stereo,"
            f"adelay={delay_ms}|{delay_ms},volume={vol}[sfx{idx}]"
        )
        mix_inputs.append(f"[sfx{idx}]")

    n_mix = len(mix_inputs)
    filter_parts.append(
        f"{''.join(mix_inputs)}amix=inputs={n_mix}:duration=first:normalize=0,"
        "alimiter=limit=0.95[aout]"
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
