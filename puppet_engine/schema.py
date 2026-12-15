"""Pydantic schema & retention-loop storyboard prompt for 2D Cutout Puppet Shorts."""

from typing import List, Literal, Optional
from pydantic import BaseModel, Field

PUPPET_ARCHETYPES = (
    "rishi_guru",
    "king",
    "queen",
    "cook_villager",
    "spy_villain",
    "warrior",
    "krishna",
    "shiva",
    "hanuman",
    "devi",
)

PUPPET_BACKGROUNDS = (
    "palace",
    "kitchen",
    "battlefield",
    "court",
    "forest",
    "temple",
)


class PuppetCharacterPlacement(BaseModel):
    id: str = Field(
        description="Character name or archetype (mapped via ARCHETYPE_MAP to rishi_guru, king, queen, cook_villager, spy_villain, warrior)"
    )
    position: Literal["center", "left", "right"] = "center"
    pose: Literal["idle", "raise_hand", "namaste", "hold_flag", "point"] = "idle"
    expression: Literal["neutral", "smirk", "shocked", "closed_eyes"] = "neutral"


class PuppetBeat(BaseModel):
    beat_number: int
    narration_hi: str = Field(
        description="Pure Devanagari Hindi narration for accurate edge-tts pronunciation"
    )
    caption_hinglish: str = Field(
        description="Romanized ALL-CAPS Hinglish matching narration_hi for 1-2 word captions"
    )
    speaker: Literal["narrator", "character_alt"] = "narrator"
    background: str = Field(
        default="palace",
        description="Backdrop key: palace, kitchen, battlefield, court, forest, or temple",
    )
    characters: List[PuppetCharacterPlacement] = Field(default_factory=list)
    sunburst: bool = Field(
        default=False,
        description="True on major twist/reveal beats to trigger rotating sunburst FX",
    )
    top_callout: Optional[List[str]] = Field(
        default=None,
        description="Optional 2-line reveal title in upper-left safe zone, e.g. ['Boond Baba the...', 'CHANAKYA']",
    )


class PuppetStoryboard(BaseModel):
    title_hi: str = Field(description="Punchy <=55 char Hindi Shorts title ending with #Shorts")
    alt_title_hi: str = Field(default="", description="Alternate Hindi Shorts title")
    description_hi: str = Field(description="Short Hindi SEO description")
    tags: List[str] = Field(default_factory=list)
    beats: List[PuppetBeat] = Field(
        description="6 to 7 fast-paced retention-loop beats totaling 35-38 seconds"
    )


PUPPET_STORYBOARD_SYSTEM_PROMPT = """You are a viral Hindi mythology & Shastra Shorts director creating a fast-paced 35-38 second 2D Cutout Puppet Animation Short.
Output STRICT JSON matching the PuppetStoryboard schema.

RETENTION LOOP ARC (6-7 beats, 35-38s total at 1.25x narration):
- Beat 1 (0-2s): Pattern-interrupt cold shock hook with ZERO intro (e.g. a shocking temple ritual, hidden curse/boon, or Chanakya-style secret) + sunburst=true.
- Beats 2-4 (2-20s): Delayed identity + rapid escalation + AT LEAST 1-2 dialogue beats with speaker="character_alt".
- Beat 5 (20-28s): Relatable everyday analogy or astonishing scripture proof so viewers stay locked in.
- Beats 6-7 (28-38s): Twist reveal (sunburst=true + top_callout=["...", "..."]) -> final beat MUST end mid-thought on a Hindi connector ("क्योंकि..." or "और यही वजह है कि...") that loops seamlessly at 0ms back into Beat 1!

RULES:
- narration_hi: Pure Devanagari Hindi only (NO English words, NO markdown).
- caption_hinglish: Short, punchy Romanized ALL-CAPS Hinglish matching narration_hi word-for-word.
- background: Choose from palace, kitchen, battlefield, court, forest, temple.
- characters: 1-2 characters per beat using ids like rishi_guru, king, queen, cook_villager, spy_villain, warrior (or specific mythological names).
"""
