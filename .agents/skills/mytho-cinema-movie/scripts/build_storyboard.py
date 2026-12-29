"""
Build a Krishn Kehte hai-style cinematic storyboard JSON (archetype: action | documentary).
Uses Gemini structured output (prefers .env GEMINI_API_KEY so custom TTS voices align).
"""

import argparse
import json
import os
from pathlib import Path
from typing import List, Literal

from google import genai
from google.genai import types
from pydantic import BaseModel, Field


def load_dotenv_override(env_path: Path = Path(".env")) -> None:
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s and not s.startswith("#") and "=" in s:
            k, v = s.split("=", 1)
            os.environ[k.strip()] = v.strip().strip('"').strip("'")


class CharacterSheet(BaseModel):
    char_id: str = Field(description="snake_case identifier, e.g. lord_yamraj, mahishasur")
    name_hi: str
    visual_bible: str = Field(
        description="Locked English appearance: age, South Asian features, skin tone, hair/beard, crown, dhoti/armor color, cape, weapon"
    )
    voice_role: Literal["narrator", "villain", "deity", "hero_mortal", "crowd_chant"] = "deity"


class CinemaBeat(BaseModel):
    beat_number: int
    act: Literal["cold_open", "act1", "act2", "climax", "outro"]
    speaker: Literal["sfx_only", "narrator", "villain", "deity", "hero_mortal", "crowd_chant"]
    narration_hi: str = Field(default="", description="Short vivid spoken Hindi line (empty if sfx_only)")
    emotion: str = Field(default="intense", description="Performance cue for TTS director")
    sfx_tags: List[str] = Field(default_factory=list, description="Tags from resources/sfx_manifest.json")
    shot_type: Literal["i2v", "parallax"] = "parallax"
    duration_sec: float = Field(default=6.0, ge=2.0, le=15.0)
    characters_present: List[str] = Field(default_factory=list, description="char_id list for R2V consistency")
    visual_prompt_en: str = Field(
        description="Cinematic 16:9 English visual prompt (action motion + lighting + ancient Indian architecture, strictly NO text/watermarks)"
    )


class CinemaStoryboard(BaseModel):
    title_hi: str
    title_en_hook: str
    archetype: Literal["action", "documentary"]
    target_minutes: float
    thumbnail_hook_hi: str = Field(description="2-4 punchy Hindi words")
    thumbnail_sub_hi: str = Field(description="3-6 Hindi words")
    scripture_badge_hi: str
    thumbnail_prompt_en: str
    world_palette: str
    characters: List[CharacterSheet]
    beats: List[CinemaBeat]


SYSTEM_ACTION = """You are a master Hindi mythological film director creating an Epic Action Audio-Drama modeled on Krishn Kehte hai (n0XW1A5I7Dg, 5.9M views).
Rules:
1. Cold open (`00:00–00:20`): 3 beats of `speaker="sfx_only"` (pure flying/storm/ground-slam action with `sfx_tags` like thunder, wind, boom, fire; `shot_type="i2v"`).
2. Next beat (`00:20–00:27`): `speaker="crowd_chant"` roaring war/devotional chant (`sfx_tags=["crowd", "war_drum"]`, `shot_type="i2v"`).
3. Then deep baritone `narrator` + multi-voice character confrontation (`villain`, `hero_mortal`, `deity`) with literal Foley (`sword`, `war_drum`, `horn`).
4. Mark `cold_open` and `climax` beats as `shot_type="i2v"`, middle beats mostly `parallax` (aim ~25-35% i2v total for cost-smart hybrid quality).
5. Target ~5.8-6.2s median beat duration (`duration_sec`). Write active vivid spoken Hindi (NO 'क्या आप जानते हैं', NO 'नमस्कार', NO passive textbook phrasing).
6. Use bright filmic color palettes (NOT neon oversaturated, NOT pitch black). Lock South Asian features & Vedic attire in every `characters[]` sheet. Strictly NO text/letters/watermarks in image prompts."""

SYSTEM_DOC = """You are a master Hindi mythological documentary director modeled on Krishn Kehte hai (hpWIuNzAarc, 3.6M views).
Rules:
1. Cold open (`00:00–00:30`): Begin with `"कल्पना कीजिए..."` paradox framing over serene heavenly visuals (`shot_type="i2v"`).
2. `00:30–01:00`: Rapid 4-question curiosity stack (`duration_sec` 3.8-4.8s, `sfx_tags=["riser"]` or `["whoosh"]`, `shot_type="i2v"`).
3. Then seamless continuous `narrator` weaving authentic Purana/Shastra citations inside emotional storytelling (zero dead air, zero dry textbook tone).
4. Mark `cold_open` and `climax` beats as `shot_type="i2v"`, middle beats mostly `parallax` (~25-30% i2v).
5. Target ~5.8-6.0s median beat duration. Write pure spoken Hindi (NO 'क्या आप जानते हैं', NO 'नमस्कार'). Bright marble/gold sunlit heaven palettes, locked South Asian `characters[]` sheets, strictly NO text/watermarks."""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--topic", required=True)
    ap.add_argument("--archetype", choices=("action", "documentary"), default="action")
    ap.add_argument("--target-minutes", type=float, default=6.0)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    load_dotenv_override()
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise SystemExit("GEMINI_API_KEY missing in .env / environment")

    est_beats = max(24, min(140, int(round((args.target_minutes * 60.0) / 6.0))))
    sys_prompt = SYSTEM_ACTION if args.archetype == "action" else SYSTEM_DOC
    user_prompt = (
        f"Topic: {args.topic}\n"
        f"Archetype: {args.archetype}\n"
        f"Target duration: {args.target_minutes:.1f} minutes (~{est_beats} beats averaging ~6.0s each).\n"
        "Return ONLY valid JSON matching the schema."
    )

    client = genai.Client(api_key=api_key)
    resp = client.models.generate_content(
        model="gemini-3.8-flash",
        contents=user_prompt,
        config=types.GenerateContentConfig(
            system_instruction=sys_prompt,
            temperature=0.6,
            response_mime_type="application/json",
            response_schema=CinemaStoryboard,
        ),
    )
    sb = CinemaStoryboard.model_validate_json(resp.text)
    out_p = Path(args.out)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(sb.model_dump_json(indent=2), encoding="utf-8")

    i2v_n = sum(1 for b in sb.beats if b.shot_type == "i2v")
    par_n = len(sb.beats) - i2v_n
    tot_s = sum(b.duration_sec for b in sb.beats)
    print(f"[OK] Saved storyboard: {out_p}")
    print(f"     Title: {sb.title_hi} | {sb.title_en_hook}")
    print(f"     Characters: {len(sb.characters)} | Beats: {len(sb.beats)} (~{tot_s/60:.1f} min)")
    print(f"     COST GATE -> I2V shots: {i2v_n} | 2.5D Parallax shots: {par_n}")


if __name__ == "__main__":
    main()
