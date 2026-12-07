"""
Sanatan Shastra Gyan — Autonomous Hindi Mythology & Shastra YouTube Agent
========================================================================
End-to-end daily autonomous YouTube pipeline for Hindi Hindu Mythology,
Puranic Katha, and Sanatan Shastra storytelling:
1. Generates viral Hindi scripts (Devanagari) with 0:00-0:08 pattern-interrupt hooks,
   tension bridges, and seamless Shorts loops via Gemini structured output.
2. Synthesizes expressive Hindi voiceover (hi-IN-MadhurNeural / hi-IN-SwaraNeural)
   with exact WordBoundary timings and Devanagari ASS subtitles.
3. Renders 30fps Ken Burns cinematic mythological visuals + CC0 SFX/music bed.
4. Generates 3 high-CTR saffron/gold thumbnail variants + brightness QA guard.
5. Uploads via YouTube Data API v3 (defaultLanguage="hi", synthetic media disclosure)
   and posts an engaging Hindi community comment.
"""

import argparse
import asyncio
import base64
import io
import json
import math
import os
import platform
import re
import subprocess
import textwrap
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Tuple

import edge_tts
from google import genai
from google.genai import types
from google.genai.errors import APIError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload
try:
    from gtts import gTTS
except ImportError:
    gTTS = None
from PIL import Image, ImageDraw, ImageEnhance, ImageFont, ImageOps, ImageStat
from pydantic import BaseModel, Field

from motion_renderer import render_ember_overlay, render_live_capture_shot, render_motion_shot
from panchang_context import get_panchang_summary, is_off_season_topic
from sfx_engine import build_mastered_scene_audio, ensure_sfx_pack


# ==============================================================================
# 1. CHANNEL CONFIGURATION, MODELS & STRUCTURED OUTPUT SCHEMA
# ==============================================================================

TEXT_MODELS = ["gemini-4-hydrogen", "gemini-3.5-flash", "gemini-3.5-flash-lite"]

DEFAULT_CHANNEL_NICHE = (
    "Channel: Sanatan Shastra Gyan (@SanatanShastraGyanHindi) | "
    "Niche: Hindi Hindu Mythology, Puranic Katha (Mahabharata, Ramayana, Garuda Purana, "
    "Shiv Purana, Bhagavad Gita, Upanishads), Vedic Wisdom & Temple Mysteries | "
    "Language: Natural, dramatic, respectful Hindi (Devanagari) | "
    "Audience: Hindi-speaking spiritual & mythology enthusiasts across India and worldwide | "
    "Format: {format} | Primary CTA: {cta_url}"
)


class VideoScene(BaseModel):
    scene_number: int
    chapter_title: str = Field(
        description="Short 3-5 word Hindi or Hinglish YouTube chapter title for this scene"
    )
    narration: str = Field(
        description="Clean spoken Hindi (Devanagari) narration with open loops and tension bridges (no markdown or stage directions)"
    )
    visual_type: Literal[
        "cinematic_broll",
        "shloka_card",
        "node_flow",
        "motion_counter",
        "bar_comparison",
    ] = Field(
        default="cinematic_broll",
        description="Prefer cinematic_broll for epic storytelling; use shloka_card when citing a Sanskrit verse/Granth; use node_flow for structured concepts (e.g. 4 Yugas, 7 Chakras)",
    )
    visual_data_json: str = Field(
        default="{}",
        description="Compact JSON string: shloka_card={'shloka':'...','source':'गीता 4.7','meaning':'...'}; otherwise '{}'",
    )
    shots: List[str] = Field(
        min_length=2,
        max_length=5,
        description="2-5 distinct, strictly text-free cinematic English image prompts depicting divine/epic Indian mythological scenes",
    )


class YouTubeBlueprint(BaseModel):
    approved: bool
    rejection_reason: str = ""
    seo_title: str = Field(
        max_length=75,
        description="High-CTR Search + Curiosity title (for long_form: '<Hindi Search Keyword> | <Hinglish/Curiosity Hook>' under 70 chars; for shorts: under 62 chars with #Shorts)",
    )
    alt_title: str = Field(
        max_length=70,
        description="Alternative high-CTR angle under 65 chars for 48h A/B rescue if initial velocity is flat",
    )
    seo_description_intro: str = Field(
        description="2 engaging Hindi sentences summarizing the Puranic story or Shastra mystery"
    )
    key_takeaways: List[str] = Field(
        min_length=3,
        max_length=5,
        description="3-5 concise Hindi takeaway bullets from the Shastra/Purana",
    )
    tags: List[str] = Field(
        min_length=10,
        max_length=18,
        description="10-18 Hindi, Hinglish (Roman Hindi), and English Dharmik YouTube search tags totaling under 450 characters",
    )
    category_id: str = Field(default="27", description="27 = Education")
    thumbnail_headline: str = Field(
        description="2-3 ULTRA-SHORT punchy Hindi or Hinglish words (e.g., 'गरुड़ पुराण रहस्य' or 'असली सच!')"
    )
    thumbnail_headline_b: str = Field(
        default="अनसुना रहस्य",
        description="Alternative 2-3 word hook for Thumbnail Variant B",
    )
    thumbnail_prompt: str = Field(
        description="Strictly text-free bright, vibrant, high-saturation 3D Indian mythological artwork depicting the exact deity/temple/event of this video with radiant golden sunlight, vivid saffron/cyan/crimson glow, and rich detail"
    )
    scenes: List[VideoScene]


SYSTEM_PROMPT = """# Role and Objective
You are an Elite Hindi Mythology & Shastra Storyteller, YouTube Packaging Strategist, and Visual Director for **Sanatan Shastra Gyan**. Transform a seed topic into a deeply respectful, awe-inspiring, high-retention Hindi video engineered for YouTube Browse & Shorts feeds.

# Context and Inputs
You will receive XML-delimited inputs per run:
- `<channel_niche>`: Positioning, format (`long_form` 16:9 or `shorts` 9:16), and CTA link.
- `<past_titles>`: Already-published titles (never repeat or slightly reword).
- `<winning_playbook>`: Data-driven rules learned from past channel performance (if available).
- `<outlier_patterns>`: Structural curiosity formulas from recent viral Hindi mythology outliers (if available).
- `<seed_topic>`: Raw Puranic, epic, or Shastra topic.

# Step-by-Step Instructions
1. **Strict Content SOP (Factual, Insightful & Astonishing — Zero Generic Sermons):**
   - Every script MUST include **at least 2 concrete, astonishing, verifiable Shastra facts** (exact Granth + Kanda/Parva/Skandha/Adhyay, exact numbers, names, places, boons, or scientific/architectural details—e.g., *Valmiki Ramayana Yuddha Kanda*, *Shrimad Bhagavatam Skandha 8*, *Nandighosha's 16 wheels*, *Brihadisvara temple's 80-ton capstone*).
   - **STRICTLY BAN** generic motivational/philosophical filler (e.g., "यह हमारे मन के भीतर के संघर्ष का प्रतीक है", "हमें जीवन में अच्छा बनना चाहिए"). Keep the narrative gripping, factual, and astonishing from start to finish.
   - Reject (`approved: false`) only if it duplicates `<past_titles>` or promotes hate, political controversy, or medical/financial advice.
2. **0:00-0:05 Scroll-Stopping Clickbait Hook + Open Loop:** Open Scene 1 immediately with a shocking, high-stakes claim or challenge in punchy Hindi (e.g., "99% लोग नहीं जानते...", "आज का विज्ञान भी इस रहस्य के आगे हार गया!", "क्या आप यकीन करेंगे कि...") paired with an unanswered mystery revealed at the end. Zero greetings ("नमस्कार दोस्तों, स्वागत है...").
3. **Seamless Narrative Flow:** Write all scenes as ONE continuous, unbroken documentary story. Each scene MUST flow naturally from the previous sentence with zero awkward pauses or abrupt topic jumps, using smooth tension bridges ("लेकिन असली रहस्य अभी बाकी था...", "परंतु श्रीकृष्ण ने जो कहा, उसने सब कुछ बदल दिया...").
4. **Format Pacing & Loops:**
   - `long_form`: 8-10 scenes (~800-1,000 Hindi words, ~5-7 min), 4-5 vivid visual `shots` per scene (and 5-6 rapid `shots` on Scene 1 & Scene 2 so the first 30 seconds cut every 2.5-3.5s). Include at least 2 `shloka_card` scenes with authentic Sanskrit verses and Granth references (`shloka`, `source`, `meaning`). End the final scene with a 1-line devotional/curiosity comment prompt AND a spoken next-video cliffhanger for End Screens ("अगर आप जानना चाहते हैं कि... तो स्क्रीन पर दिख रहे इस वीडियो को जरूर देखें").
   - `shorts`: 3-4 scenes (~85-105 Hindi words, ~32-40s MAX), 3-4 rapid `shots` per scene. **CRITICAL:** Write the final 5 words of the last scene so they flow grammatically straight back into the first 5 words of Scene 1 (seamless loop), and include a quick comment trigger (e.g., "कमेंट में 'हर हर महादेव' लिखें").
5. **Beat-by-Beat Visual Sync & Flux Art-Director Prompts (Strictly Text-Free `shots`):** Write `shots` in English for Cloudflare Flux-1-Schnell. Every single shot in `shots` MUST directly depict the **exact deity, temple, character, or event being spoken in that exact beat of `narration`** AND read like a cinematic art-director prompt: include camera framing (`low-angle heroic wide shot`, `dramatic close-up`, `aerial temple vista`), lighting (`volumetric golden god-rays`, `glowing diya embers`, `dramatic storm lightning`), art style (`hyper-detailed Indian mythological digital painting, Raja Ravi Varma meets cinematic 3D`), and vary the environment/color mood across consecutive shots (sunrise temple, cosmic indigo night, emerald forest, Kurukshetra dusk, Himalayas, underwater Dwarka). Never include text, letters, or watermarks.
6. **High-CTR Clickbait Packaging & Dharmik SEO (Natural Idiomatic Hindi):**
   - `seo_title` & `alt_title`: For `long_form`, use **Search + Curiosity** format (`<Exact Hindi Search Keyword> | <Hinglish or Curiosity Hook>` under 70 chars, e.g., `हनुमान जी की 8 सिद्धियां और 9 निधियां | Hanuman Chalisa Rahasya`). For `shorts`, under 62 chars in natural idiomatic Hindi with bold curiosity triggers ("99% लोग नहीं जानते...", "विज्ञान भी फेल!", "खौफनाक सच!") + 1 punchy emoji (`😱`, `🤯`, `🔥`) + `#Shorts`.
   - `thumbnail_headline` & `thumbnail_headline_b`: 2-3 ULTRA-PUNCHY words in Hindi (e.g., "99% अनजान!", "विज्ञान फेल!", "खौफनाक सच!", "आज भी जिंदा?"). NEVER repeat the title.
   - `tags` & `seo_description_intro`: Include exact **Hindi + Hinglish (Roman Hindi) + English** phrases Dharmik viewers search (`"sanatan dharma"`, `"dharmik katha"`, `"bhakti"`, `"hindu mythology"`, plus topic-specific Hinglish keywords like `"ashwatthama rahasya"`, `"kalyug ka ant"`).

# Output Specification
Return ONLY valid JSON matching the enforced schema. No markdown fences."""


# ==============================================================================
# 2. RETRY HELPER & GEMINI BLUEPRINT ARCHITECT
# ==============================================================================


def get_gemini_keys() -> List[str]:
    """Collect all configured Gemini API keys (GEMINI_API_KEYS, GEMINI_API_KEY, GEMINI_API_KEY_2/3)."""
    keys: List[str] = []
    multi = os.environ.get("GEMINI_API_KEYS", "")
    for part in multi.split(","):
        k = part.strip()
        if k and k not in keys:
            keys.append(k)
    for var in ("GEMINI_API_KEY", "GEMINI_API_KEY_2", "GEMINI_API_KEY_3"):
        k = os.environ.get(var, "").strip()
        if k and k not in keys:
            keys.append(k)
    return keys


def get_gemini_clients(primary: Optional[genai.Client] = None) -> List[genai.Client]:
    """Return [primary] followed by clients for any additional configured Gemini API keys."""
    clients: List[genai.Client] = []
    if primary is not None:
        clients.append(primary)
    for k in get_gemini_keys():
        c = genai.Client(api_key=k)
        if primary is None or getattr(c, "_api_client", None) != getattr(primary, "_api_client", None):
            clients.append(c)
    return clients


def retry_call(fn, *args, retries: int = 3, base_delay: float = 3.0, **kwargs):
    for attempt in range(1, retries + 1):
        try:
            return fn(*args, **kwargs)
        except Exception as exc:
            if attempt == retries:
                raise
            wait = base_delay * (2 ** (attempt - 1))
            print(f"[retry {attempt}/{retries}] {exc} — retrying in {wait:.1f}s")
            time.sleep(wait)


def _load_optional_json(path: Path) -> str:
    if path.exists():
        try:
            return path.read_text(encoding="utf-8")[:2500]
        except OSError:
            return "{}"
    return "{}"


_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


def sanitize_hindi_text(text: str) -> str:
    """Normalize Devanagari digits, strip stray foreign-script chars, and fix missing spaces."""
    if not text:
        return text
    cleaned = text.translate(_DEVANAGARI_DIGITS)
    # Remove stray Arabic/Urdu/Cyrillic/CJK characters accidentally injected inside Hindi text
    cleaned = re.sub(r"[\u0600-\u06FF\u0750-\u077F\u0400-\u04FF]+", "", cleaned)
    # Ensure space after punctuation when followed by a word character
    cleaned = re.sub(r"([,।!?])([^\s\d\"'’”\)])", r"\1 \2", cleaned)
    # Collapse repeated spaces
    return re.sub(r"\s{2,}", " ", cleaned).strip()


class HookPolish(BaseModel):
    seo_title: str = Field(max_length=70)
    alt_title: str = Field(max_length=70)
    thumbnail_headline: str
    thumbnail_headline_b: str
    scene_1_narration: str


def sharpen_hook_and_title(
    client: genai.Client, blueprint: YouTubeBlueprint
) -> YouTubeBlueprint:
    """2-step CTR & 0-3s retention polish on title, thumbnail hook, and Scene 1 opening."""
    if not blueprint.approved or not blueprint.scenes:
        return blueprint
    is_short = "#short" in blueprint.seo_title.lower()
    polish_prompt = (
        "You are a viral Hindi YouTube CTR & retention editor. Given the current title, "
        "thumbnail hooks, and Scene 1 narration, make them MORE scroll-stopping and curiosity-driven "
        "while staying 100% respectful and faithful to Hindu Shastras. "
        f"{'Keep #Shorts at the end of seo_title and alt_title.' if is_short else 'Do NOT add #Shorts.'} "
        "Keep seo_title/alt_title under 65 chars, thumbnail_headline 2-3 punchy Hindi words, "
        "and keep scene_1_narration roughly the same word count with an irresistible first sentence."
    )
    payload = json.dumps(
        {
            "seo_title": blueprint.seo_title,
            "alt_title": blueprint.alt_title,
            "thumbnail_headline": blueprint.thumbnail_headline,
            "thumbnail_headline_b": blueprint.thumbnail_headline_b,
            "scene_1_narration": blueprint.scenes[0].narration,
        },
        ensure_ascii=False,
    )
    clients = get_gemini_clients(client)
    ordered_clients = list(reversed(clients)) if len(clients) > 1 else clients
    for active_client in ordered_clients:
        try:
            resp = active_client.models.generate_content(
                model="gemini-3.5-flash",
                contents=payload,
                config=types.GenerateContentConfig(
                    system_instruction=polish_prompt,
                    temperature=0.65,
                    response_mime_type="application/json",
                    response_schema=HookPolish,
                ),
            )
            polished = HookPolish.model_validate_json(resp.text)
            if polished.seo_title.strip() and polished.scene_1_narration.strip():
                blueprint.seo_title = polished.seo_title.strip()
                blueprint.alt_title = polished.alt_title.strip() or blueprint.alt_title
                blueprint.thumbnail_headline = polished.thumbnail_headline.strip() or blueprint.thumbnail_headline
                blueprint.thumbnail_headline_b = polished.thumbnail_headline_b.strip() or blueprint.thumbnail_headline_b
                blueprint.scenes[0].narration = polished.scene_1_narration.strip()
                print("[qa] 2-step CTR hook & Scene 1 retention polish applied.")
            return blueprint
        except Exception as exc:
            print(f"[warn] Hook polish skipped ({exc})")
    return blueprint


def proofread_hindi_blueprint(
    client: genai.Client, blueprint: YouTubeBlueprint
) -> YouTubeBlueprint:
    """Run a strict Hindi spelling, spacing, and script-purity pass before rendering."""
    blueprint.seo_title = sanitize_hindi_text(blueprint.seo_title)
    blueprint.alt_title = sanitize_hindi_text(blueprint.alt_title)
    blueprint.thumbnail_headline = sanitize_hindi_text(blueprint.thumbnail_headline)
    blueprint.thumbnail_headline_b = sanitize_hindi_text(blueprint.thumbnail_headline_b)
    blueprint.seo_description_intro = sanitize_hindi_text(blueprint.seo_description_intro)
    blueprint.key_takeaways = [sanitize_hindi_text(t) for t in blueprint.key_takeaways]
    for sc in blueprint.scenes:
        sc.chapter_title = sanitize_hindi_text(sc.chapter_title)
        sc.narration = sanitize_hindi_text(sc.narration)

    proof_prompt = (
        "You are a strict Hindi (Devanagari) copy-editor. Fix ONLY spelling mistakes, "
        "missing spaces between words (e.g. 'तबक्रोधित' -> 'तब क्रोधित'), matra errors, "
        "and grammar slips in the JSON below. Keep the exact same structure, tone, length, "
        "English `shots`, and `approved` flag. Return ONLY valid JSON matching the schema."
    )
    payload = blueprint.model_dump_json()
    clients = get_gemini_clients(client)
    # Load-balance proofread pass onto backup key first when multiple keys exist
    ordered_clients = list(reversed(clients)) if len(clients) > 1 else clients
    for active_client in ordered_clients:
        try:
            resp = active_client.models.generate_content(
                model="gemini-3.5-flash-lite",
                contents=payload,
                config=types.GenerateContentConfig(
                    system_instruction=proof_prompt,
                    temperature=0.1,
                    response_mime_type="application/json",
                    response_schema=YouTubeBlueprint,
                ),
            )
            fixed = YouTubeBlueprint.model_validate_json(resp.text)
            if len(fixed.scenes) != len(blueprint.scenes):
                print("[warn] Hindi proofread changed scene count; keeping sanitized original.")
                return blueprint
            fixed.seo_title = sanitize_hindi_text(fixed.seo_title)
            fixed.alt_title = sanitize_hindi_text(fixed.alt_title)
            fixed.thumbnail_headline = sanitize_hindi_text(fixed.thumbnail_headline)
            fixed.thumbnail_headline_b = sanitize_hindi_text(fixed.thumbnail_headline_b)
            fixed.seo_description_intro = sanitize_hindi_text(fixed.seo_description_intro)
            fixed.key_takeaways = [sanitize_hindi_text(t) for t in fixed.key_takeaways]
            for sc in fixed.scenes:
                sc.chapter_title = sanitize_hindi_text(sc.chapter_title)
                sc.narration = sanitize_hindi_text(sc.narration)
            print("[qa] Hindi spelling & spacing proofread pass completed.")
            return fixed
        except Exception as exc:
            print(f"[warn] Hindi proofread pass skipped ({exc})")
    return blueprint


def generate_video_blueprint(
    client: genai.Client,
    channel_niche: str,
    past_titles: List[str],
    seed_topic: str,
) -> YouTubeBlueprint:
    if is_off_season_topic(seed_topic):
        return YouTubeBlueprint(
            approved=False,
            rejection_reason="Off-season festival topic blocked by Panchang guard",
            seo_title="Skipped Off-Season Topic",
            alt_title="Skipped Off-Season Topic",
            seo_description_intro="Off-season topic skipped.",
            key_takeaways=["Panchang", "Vaar", "Tithi"],
            tags=["sanatan dharma", "panchang", "shastra", "puran", "hindi", "bhakti", "katha", "gyan", "vedas", "temple"],
            thumbnail_headline="रद्द",
            thumbnail_prompt="Ancient temple",
            scenes=[],
        )

    playbook_ctx = _load_optional_json(Path("winning_playbook.json"))
    outlier_ctx = _load_optional_json(Path("outlier_patterns.json"))
    panchang_ctx = json.dumps(get_panchang_summary(), ensure_ascii=False)

    payload = (
        f"<today_panchang>{panchang_ctx}</today_panchang>\n"
        f"<channel_niche>{channel_niche}</channel_niche>\n"
        f"<past_titles>{json.dumps(past_titles, ensure_ascii=False)}</past_titles>\n"
        f"<winning_playbook>{playbook_ctx}</winning_playbook>\n"
        f"<outlier_patterns>{outlier_ctx}</outlier_patterns>\n"
        f"<seed_topic>{seed_topic}</seed_topic>"
    )

    last_exc: Optional[Exception] = None
    for c_idx, active_client in enumerate(get_gemini_clients(client), start=1):
        for model_name in TEXT_MODELS:
            try:
                def _call(m: str = model_name, ac: genai.Client = active_client):
                    response = ac.models.generate_content(
                        model=m,
                        contents=payload,
                        config=types.GenerateContentConfig(
                            system_instruction=SYSTEM_PROMPT,
                            temperature=0.55,
                            response_mime_type="application/json",
                            response_schema=YouTubeBlueprint,
                        ),
                    )
                    bp = YouTubeBlueprint.model_validate_json(response.text)
                    if bp.approved and len(bp.scenes) < 3:
                        raise ValueError(f"Expected >= 3 scenes, got {len(bp.scenes)}")
                    return bp

                bp = retry_call(_call)
                bp = sharpen_hook_and_title(active_client, bp)
                return proofread_hindi_blueprint(active_client, bp)
            except Exception as exc:
                last_exc = exc
                print(f"[warn] Key#{c_idx} model {model_name} failed ({exc}); trying next fallback.")

    raise RuntimeError(f"All Gemini keys/models failed: {last_exc}")


# ==============================================================================
# 3. VISUALS, DEVANAGARI FONTS, BRIGHTNESS QA, THUMBNAILS & HINDI VOICEOVER
# ==============================================================================


def _image_mean_brightness(image_path: Path) -> float:
    with Image.open(image_path) as img:
        gray = img.convert("L")
        return float(ImageStat.Stat(gray).mean[0])


def _load_bold_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load a Devanagari-capable bold font across Linux (GitHub Actions) and Windows."""
    candidates = [
        "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansDevanagari-Bold.ttf",
        "/usr/share/fonts/truetype/lohit-devanagari/Lohit-Devanagari.ttf",
        "C:/Windows/Fonts/NirmalaB.ttf",
        "C:/Windows/Fonts/mangalb.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
    ]
    for path in candidates:
        try:
            return ImageFont.truetype(path, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def _ass_font_name() -> str:
    if platform.system() == "Windows":
        return "Nirmala UI"
    try:
        out = subprocess.check_output(
            ["fc-list", ":lang=hi", "family"], text=True, stderr=subprocess.DEVNULL
        )
        families = [f.split(",")[0].strip() for f in out.splitlines() if f.strip()]
        for preferred in ("Noto Sans Devanagari", "Lohit Devanagari", "Noto Serif Devanagari"):
            if preferred in families:
                return preferred
        if families:
            return families[0]
    except Exception:
        pass
    return "Lohit Devanagari" if Path("/usr/share/fonts/truetype/lohit-devanagari/Lohit-Devanagari.ttf").exists() else "Noto Sans Devanagari"


def _drawtext_font_arg() -> str:
    candidates = [
        "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansDevanagari-Bold.ttf",
        "/usr/share/fonts/truetype/lohit-devanagari/Lohit-Devanagari.ttf",
        "C:/Windows/Fonts/NirmalaB.ttf",
        "C:/Windows/Fonts/mangalb.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            escaped = path.replace(":", "\\:")
            return f"fontfile='{escaped}'"
    return f"font='{_ass_font_name()}'"


def _render_fallback_graphic(
    output_path: Path, title: str = "SANATAN SHASTRA GYAN", aspect_ratio: str = "16:9"
) -> Path:
    """Render a distinct, title-seeded sacred temple & cosmic mandala visual."""
    width, height = (1920, 1080) if aspect_ratio == "16:9" else (1080, 1920)
    seed = sum(ord(ch) * (i + 1) for i, ch in enumerate(title or "SANATAN"))
    palettes = [
        ((255, 190, 55), (235, 105, 25), (28, 16, 48)),   # Saffron Gold / Amber / Deep Indigo
        ((255, 215, 90), (200, 55, 65), (34, 12, 28)),    # Gold / Crimson / Maroon
        ((90, 210, 255), (255, 195, 70), (14, 22, 48)),   # Celestial Blue / Gold / Night Sky
        ((160, 235, 150), (255, 185, 50), (18, 30, 28)),  # Emerald / Saffron / Forest
    ]
    c_gold, c_warm, c_bg = palettes[seed % len(palettes)]

    cx = int(width * (0.46 + (seed % 9) * 0.01))
    cy = int(height * (0.42 + (seed % 7) * 0.01))

    sw, sh = (192, 108) if aspect_ratio == "16:9" else (108, 192)
    grad_small = Image.new("RGB", (sw, sh))
    px = grad_small.load()
    scx, scy = int(sw * (cx / width)), int(sh * (cy / height))
    smax = math.hypot(max(scx, sw - scx), max(scy, sh - scy))
    for y in range(sh):
        for x in range(sw):
            t = max(0.0, 1.0 - (math.hypot(x - scx, y - scy) / smax))
            t_glow = t ** 1.65
            r = int(c_bg[0] + (c_warm[0] - c_bg[0]) * t_glow * 0.85)
            g = int(c_bg[1] + (c_warm[1] - c_bg[1]) * t_glow * 0.75)
            b = int(c_bg[2] + (c_warm[2] - c_bg[2]) * t_glow * 0.65)
            px[x, y] = (max(0, min(255, r)), max(0, min(255, g)), max(0, min(255, b)))

    base = grad_small.resize((width, height), Image.Resampling.BICUBIC).convert("RGBA")
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    # Sacred mandala concentric rings & golden rays
    for radius, alpha in [(140, 110), (240, 85), (360, 60), (480, 40), (620, 25)]:
        draw.ellipse(
            [cx - radius, cy - radius, cx + radius, cy + radius],
            outline=(*c_gold, alpha),
            width=3,
        )

    ray_step = 15 if seed % 2 == 0 else 20
    for deg in range(0, 360, ray_step):
        rad = math.radians(deg)
        x1 = cx + int(math.cos(rad) * 140)
        y1 = cy + int(math.sin(rad) * 140)
        x2 = cx + int(math.cos(rad) * 620)
        y2 = cy + int(math.sin(rad) * 620)
        draw.line([(x1, y1), (x2, y2)], fill=(*c_warm, 50), width=2)

    # Stylized temple shikhara silhouette at bottom for grounded mythological depth
    base_y = height
    spire_w = int(width * 0.22)
    spire_h = int(height * 0.34)
    sx = int(width * (0.68 if aspect_ratio == "16:9" else 0.50))
    temple_poly = [
        (sx - spire_w // 2, base_y),
        (sx - spire_w // 3, base_y - int(spire_h * 0.55)),
        (sx - spire_w // 6, base_y - int(spire_h * 0.82)),
        (sx, base_y - spire_h),
        (sx + spire_w // 6, base_y - int(spire_h * 0.82)),
        (sx + spire_w // 3, base_y - int(spire_h * 0.55)),
        (sx + spire_w // 2, base_y),
    ]
    draw.polygon(temple_poly, fill=(10, 6, 16, 210), outline=(*c_gold, 110))

    # Central glowing lotus/bindu core
    for r_glow, a in [(95, 45), (60, 85), (30, 155), (14, 235)]:
        draw.ellipse([cx - r_glow, cy - r_glow, cx + r_glow, cy + r_glow], fill=(*c_gold, a))

    composed = Image.alpha_composite(base, overlay).convert("RGB")
    composed.save(output_path, format="PNG")
    print(
        f"[fallback-graphic] Rendered distinct sacred graphic ({_image_mean_brightness(output_path):.1f}/255): {output_path.name}"
    )
    return output_path


def generate_image_cloudflare(
    prompt: str, output_path: str, steps: int = 4, max_retries: int = 2
) -> bool:
    """Generate an image via Cloudflare Workers AI (@cf/black-forest-labs/flux-1-schnell)."""
    cf_account_id = os.environ.get("CF_ACCOUNT_ID", "").strip()
    cf_api_token = os.environ.get("CF_API_TOKEN", "").strip()
    if not cf_account_id or not cf_api_token:
        return False

    url = (
        f"https://api.cloudflare.com/client/v4/accounts/{cf_account_id}"
        "/ai/run/@cf/black-forest-labs/flux-1-schnell"
    )
    clamped_steps = max(1, min(int(steps), 4))
    payload = json.dumps({"prompt": prompt[:2048], "steps": clamped_steps}).encode("utf-8")
    headers = {
        "Authorization": f"Bearer {cf_api_token}",
        "Content-Type": "application/json",
    }

    out_file = Path(output_path)
    for attempt in range(1, max_retries + 1):
        try:
            req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=60) as resp:
                content_type = (resp.headers.get("Content-Type") or "").lower()
                raw_body = resp.read()

            if "application/json" in content_type or raw_body.lstrip().startswith(b"{"):
                data = json.loads(raw_body.decode("utf-8"))
                b64_img = (data.get("result") or {}).get("image")
                if not b64_img:
                    raise RuntimeError(f"Cloudflare AI returned no image payload: {data.get('errors')}")
                img_bytes = base64.b64decode(b64_img)
            else:
                img_bytes = raw_body

            if len(img_bytes) < 5000:
                raise RuntimeError(f"Cloudflare image too small ({len(img_bytes)} bytes < 5000)")

            if out_file.suffix.lower() == ".png":
                with Image.open(io.BytesIO(img_bytes)) as img:
                    img.convert("RGB").save(out_file, format="PNG")
            else:
                out_file.write_bytes(img_bytes)

            brightness = _image_mean_brightness(out_file)
            if brightness < 14.0:
                raise RuntimeError(f"Cloudflare image too dark ({brightness:.2f}/255 < 14.0)")
            return True
        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                return False
            print(f"[warn] Cloudflare AI HTTP {exc.code} (attempt {attempt}/{max_retries}): {exc}")
        except Exception as exc:
            print(f"[warn] Cloudflare AI error (attempt {attempt}/{max_retries}): {exc}")

        if attempt < max_retries:
            time.sleep(2.0 * attempt)

    return False


_GEMINI_IMG_EXHAUSTED = False
_POLLINATIONS_EXHAUSTED = False
_USED_WIKIMEDIA_URLS: set[str] = set()


def try_fetch_wikimedia_image(prompt: str, output_path: Path) -> bool:
    """Fetch a unique public-domain/CC Indian temple or mythology painting from Wikimedia Commons."""
    keywords = [w for w in re.sub(r"[^a-zA-Z0-9\s]", " ", prompt).split() if len(w) > 3][:4]
    primary_q = " ".join(keywords) if keywords else "ancient Indian Hindu temple"
    if "temple" not in primary_q.lower() and "india" not in primary_q.lower():
        primary_q = f"{primary_q} Hindu temple India"

    queries = [
        primary_q,
        f"{' '.join(keywords[:2])} Hindu painting" if keywords else "Mahabharata painting",
        "Mahabharata painting",
        "Hindu deity painting",
        "ancient Indian Hindu temple architecture",
        "Lord Shiva temple Himalaya",
    ]
    for query in queries:
        api_url = (
            "https://commons.wikimedia.org/w/api.php?action=query&generator=search"
            f"&gsrnamespace=6&gsrsearch={urllib.parse.quote(query)}&gsrlimit=8"
            "&prop=imageinfo&iiprop=url|mime|size&format=json"
        )
        try:
            req = urllib.request.Request(
                api_url,
                headers={"User-Agent": "SanatanShastraGyanBot/1.0 (https://youtube.com)"},
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            pages = (data.get("query") or {}).get("pages") or {}
            for page in pages.values():
                infos = page.get("imageinfo") or []
                if not infos:
                    continue
                info = infos[0]
                mime = (info.get("mime") or "").lower()
                w = int(info.get("width") or 0)
                h = int(info.get("height") or 0)
                img_url = info.get("url")
                if (
                    img_url
                    and img_url not in _USED_WIKIMEDIA_URLS
                    and mime in ("image/jpeg", "image/png")
                    and w >= 800
                    and h >= 500
                ):
                    img_req = urllib.request.Request(
                        img_url,
                        headers={"User-Agent": "SanatanShastraGyanBot/1.0 (https://youtube.com)"},
                    )
                    with urllib.request.urlopen(img_req, timeout=10) as img_resp:
                        raw = img_resp.read()
                    with Image.open(io.BytesIO(raw)) as im:
                        im.convert("RGB").save(output_path, format="PNG")
                    if _image_mean_brightness(output_path) >= 14.0:
                        _USED_WIKIMEDIA_URLS.add(img_url)
                        print(f"[wikimedia] Fetched heritage photo for '{query}': {output_path.name}")
                        return True
        except Exception as exc:
            print(f"[warn] Wikimedia Commons query '{query}' skipped ({exc})")
    return False


def try_generate_gemini_image(
    client: genai.Client,
    prompt: str,
    output_path: Path,
    aspect_ratio: str = "16:9",
) -> bool:
    """Try generating an image via Gemini native image generation across configured keys."""
    global _GEMINI_IMG_EXHAUSTED
    if _GEMINI_IMG_EXHAUSTED:
        return False
    for c_idx, active_client in enumerate(get_gemini_clients(client), start=1):
        try:
            cfg_kwargs: Dict[str, Any] = {"response_modalities": ["IMAGE"]}
            if hasattr(types, "ImageConfig"):
                cfg_kwargs["image_config"] = types.ImageConfig(aspect_ratio=aspect_ratio)
            resp = active_client.models.generate_content(
                model="gemini-2.5-flash-image",
                contents=f"{prompt}. Cinematic Indian mythological digital painting, golden temple lighting, no text, no watermarks.",
                config=types.GenerateContentConfig(**cfg_kwargs),
            )
            for cand in getattr(resp, "candidates", None) or []:
                content = getattr(cand, "content", None)
                for part in getattr(content, "parts", None) or []:
                    inline = getattr(part, "inline_data", None)
                    if inline and getattr(inline, "data", None):
                        with Image.open(io.BytesIO(inline.data)) as img:
                            img.convert("RGB").save(output_path, format="PNG")
                        if _image_mean_brightness(output_path) >= 14.0:
                            print(f"[gemini-image] Generated artwork (key#{c_idx}): {output_path.name}")
                            return True
        except Exception as exc:
            print(f"[info] Gemini image generation key#{c_idx} skipped ({exc})")
    _GEMINI_IMG_EXHAUSTED = True
    return False


def try_generate_pollinations_image(
    prompt: str,
    output_path: Path,
    aspect_ratio: str = "16:9",
    seed: int = 42,
) -> bool:
    """Generate free subject-matched AI mythological artwork via Pollinations.ai."""
    global _POLLINATIONS_EXHAUSTED
    if _POLLINATIONS_EXHAUSTED:
        return False
    w, h = (1280, 720) if aspect_ratio == "16:9" else (720, 1280)
    styled = f"{prompt}. Cinematic Indian mythological digital painting, golden temple lighting, rich detail, no text, no watermark"
    url = f"https://image.pollinations.ai/prompt/{urllib.parse.quote(styled[:900])}?width={w}&height={h}&nologo=true&seed={seed}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read()
        if len(raw) < 5000:
            return False
        with Image.open(io.BytesIO(raw)) as img:
            img.convert("RGB").save(output_path, format="PNG")
        if _image_mean_brightness(output_path) >= 14.0:
            print(f"[pollinations] Generated artwork ({w}x{h}): {output_path.name}")
            return True
    except urllib.error.HTTPError as exc:
        if exc.code == 402:
            _POLLINATIONS_EXHAUSTED = True
        print(f"[info] Pollinations image skipped (HTTP {exc.code})")
    except Exception as exc:
        print(f"[info] Pollinations image skipped ({exc})")
    return False


def generate_image_asset(
    client: genai.Client,
    prompt: str,
    output_path: Path,
    aspect_ratio: str = "16:9",
    fallback_title: str = "",
) -> Path:
    if generate_image_cloudflare(prompt, str(output_path)):
        return output_path
    if try_generate_gemini_image(client, prompt, output_path, aspect_ratio):
        return output_path
    if try_generate_pollinations_image(prompt, output_path, aspect_ratio):
        return output_path
    if try_fetch_wikimedia_image(prompt, output_path):
        return output_path
    return _render_fallback_graphic(
        output_path,
        title=fallback_title or prompt[:60] or "SANATAN SHASTRA GYAN",
        aspect_ratio=aspect_ratio,
    )


def _save_jpeg_under_limit(img: Image.Image, output_path: Path) -> Path:
    rgb = img.convert("RGB")
    for quality in (92, 85, 78, 70):
        rgb.save(output_path, format="JPEG", quality=quality, optimize=True)
        if output_path.stat().st_size < 1_900_000:
            break
    print(f"[thumbnail] Created {output_path.name} ({output_path.stat().st_size / 1024:.1f} KB)")
    return output_path


def _render_ass_text_on_image(
    bg_image: Image.Image,
    lines: List[str],
    output_path: Path,
    width: int,
    height: int,
    font_size: int,
    line_spacing: int,
    y_start: int,
    accent_rgb: Tuple[int, int, int],
    centered: bool = False,
    x_pos: int = 64,
    is_jpeg: bool = False,
) -> bool:
    """Render properly shaped Devanagari text onto an image via FFmpeg libass (HarfBuzz)."""
    font_name = _ass_font_name()
    accent_ass = f"&H00{accent_rgb[2]:02X}{accent_rgb[1]:02X}{accent_rgb[0]:02X}&"
    white_ass = "&H00FFFFFF&"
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
        f"Style: Head,{font_name},{font_size},&H00FFFFFF,&H00FFFFFF,&H00080410,&HA0000000,"
        "-1,0,0,0,100,100,0,0,1,5.0,3.5,7,20,20,20,1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    events = [header]
    for idx, line in enumerate(lines):
        clean_line = line.replace("{", "").replace("}", "").replace("\n", " ")
        col = accent_ass if (idx == len(lines) - 1) else white_ass
        y = y_start + idx * line_spacing
        if centered:
            tag = f"{{\\an8\\pos({width // 2},{y})\\c{col}}}"
        else:
            tag = f"{{\\an7\\pos({x_pos},{y})\\c{col}}}"
        events.append(f"Dialogue: 0,0:00:00.00,0:00:05.00,Head,,0,0,0,,{tag}{clean_line}\n")

    bg_tmp = output_path.with_suffix(".bg_tmp.png")
    ass_tmp = output_path.with_suffix(".thumb.ass")
    out_png = output_path.with_suffix(".out_tmp.png") if is_jpeg else output_path
    try:
        bg_image.convert("RGB").save(bg_tmp, format="PNG")
        ass_tmp.write_text("".join(events), encoding="utf-8")
        escaped_ass = str(ass_tmp.resolve()).replace("\\", "/").replace(":", "\\:")
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(bg_tmp),
                "-vf", f"ass='{escaped_ass}'",
                "-frames:v", "1", str(out_png),
            ],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        if is_jpeg:
            with Image.open(out_png) as rendered:
                _save_jpeg_under_limit(rendered, output_path)
        return True
    except Exception as exc:
        print(f"[warn] FFmpeg libass text overlay fallback to Pillow ({exc})")
        return False
    finally:
        for tmp in (bg_tmp, ass_tmp, out_png if is_jpeg else None):
            if tmp and tmp.exists():
                tmp.unlink(missing_ok=True)


def create_branded_thumbnail(
    raw_image_path: Path,
    headline: str,
    output_path: Path,
    accent_rgb: Tuple[int, int, int] = (255, 180, 40),
    show_text: bool = True,
    center_safe: bool = False,
) -> Path:
    """Create a clutter-free 1280x720 high-CTR JPEG thumbnail (<1.9 MB) with HarfBuzz Devanagari shaping."""
    target_w, target_h = 1280, 720
    with Image.open(raw_image_path) as src:
        fitted = ImageOps.fit(
            src.convert("RGB"), (target_w, target_h), method=Image.Resampling.LANCZOS
        )
        fitted = ImageEnhance.Brightness(fitted).enhance(1.18)
        fitted = ImageEnhance.Color(fitted).enhance(1.35)
        fitted = ImageEnhance.Contrast(fitted).enhance(1.12)
        base = fitted.convert("RGBA")

    if center_safe and show_text:
        # Center 9:16 safe-zone bright-bordered card (leaves surrounding artwork 100% bright & vivid)
        scrim = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
        s_draw = ImageDraw.Draw(scrim)
        s_draw.rounded_rectangle(
            [452, 200, 828, 520],
            radius=24,
            fill=(16, 8, 32, 165),
            outline=(*accent_rgb, 255),
            width=6,
        )
    else:
        scrim_strip = Image.new("RGBA", (target_w, 1))
        s_px = scrim_strip.load()
        for x in range(target_w):
            ratio = x / (target_w - 1)
            alpha = int(175 * max(0.0, 1.0 - ratio * 1.45)) if show_text else 0
            s_px[x, 0] = (14, 8, 28, min(180, alpha))
        scrim = scrim_strip.resize((target_w, target_h), Image.Resampling.BILINEAR)

    composed = Image.alpha_composite(base, scrim)
    draw = ImageDraw.Draw(composed)
    draw.rectangle([0, 0, target_w, 8], fill=(*accent_rgb, 255))
    draw.rectangle([0, target_h - 10, target_w, target_h], fill=(*accent_rgb, 255))

    if show_text:
        clean = " ".join(headline.split()) or "असली रहस्य"
        if center_safe:
            lines = textwrap.wrap(clean, width=9)[:3]
            font_sz = 66 if len(lines) <= 2 else 56
            line_spacing = int(font_sz * 1.25)
            y_cursor = (target_h - len(lines) * line_spacing) // 2
            if _render_ass_text_on_image(
                composed, lines, output_path, target_w, target_h,
                font_sz, line_spacing, y_cursor, accent_rgb,
                centered=True, is_jpeg=True,
            ):
                return output_path
        else:
            lines = textwrap.wrap(clean, width=12)[:2]
            font_sz = 116 if len(lines) == 1 else 102
            y_cursor = 220 if len(lines) == 1 else 160
            line_spacing = 132
            if _render_ass_text_on_image(
                composed, lines, output_path, target_w, target_h,
                font_sz, line_spacing, y_cursor, accent_rgb,
                centered=False, x_pos=64, is_jpeg=True,
            ):
                return output_path

        head_font = _load_bold_font(font_sz)
        for idx, line in enumerate(lines):
            fill_col = (*accent_rgb, 255) if idx == len(lines) - 1 else (255, 255, 255, 255)
            tx = (target_w // 2 - 140) if center_safe else 64
            draw.text((tx + 6, y_cursor + 6), line, font=head_font, fill=(0, 0, 0, 240))
            draw.text((tx, y_cursor), line, font=head_font, fill=fill_col)
            y_cursor += line_spacing

    return _save_jpeg_under_limit(composed, output_path)


def create_shorts_hook_frame(
    raw_image_path: Path,
    headline: str,
    output_path: Path,
    accent_rgb: Tuple[int, int, int] = (255, 180, 40),
) -> Path:
    """Create a 1080x1920 9:16 Shorts opening hook card with HarfBuzz-shaped Devanagari text."""
    target_w, target_h = 1080, 1920
    with Image.open(raw_image_path) as src:
        fitted = ImageOps.fit(
            src.convert("RGB"), (target_w, target_h), method=Image.Resampling.LANCZOS
        )
        fitted = ImageEnhance.Brightness(fitted).enhance(1.18)
        fitted = ImageEnhance.Color(fitted).enhance(1.35)
        fitted = ImageEnhance.Contrast(fitted).enhance(1.12)
        base = fitted.convert("RGBA")

    scrim = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
    composed = Image.alpha_composite(base, scrim)
    draw = ImageDraw.Draw(composed)

    clean = " ".join(headline.split()) or "असली रहस्य"
    lines = textwrap.wrap(clean, width=11)[:3]
    font_sz = 108 if len(lines) <= 2 else 92
    line_spacing = int(font_sz * 1.24)
    total_h = len(lines) * line_spacing
    y_cursor = (target_h - total_h) // 2 - 120

    draw.rounded_rectangle(
        [72, y_cursor - 44, target_w - 72, y_cursor + total_h + 44],
        radius=28,
        fill=(18, 10, 32, 165),
        outline=(*accent_rgb, 255),
        width=6,
    )
    if _render_ass_text_on_image(
        composed, lines, output_path, target_w, target_h,
        font_sz, line_spacing, y_cursor, accent_rgb,
        centered=True, is_jpeg=False,
    ):
        return output_path

    head_font = _load_bold_font(font_sz)
    for idx, line in enumerate(lines):
        bbox = draw.textbbox((0, 0), line, font=head_font)
        tw = bbox[2] - bbox[0]
        tx = max(96, (target_w - tw) // 2)
        fill_col = (*accent_rgb, 255) if idx == len(lines) - 1 else (255, 255, 255, 255)
        draw.text((tx + 5, y_cursor + 6), line, font=head_font, fill=(0, 0, 0, 240))
        draw.text((tx, y_cursor), line, font=head_font, fill=fill_col)
        y_cursor += line_spacing

    composed.convert("RGB").save(output_path, format="PNG")
    return output_path


def create_thumbnail_variants(
    raw_image_path: Path,
    headline_a: str,
    headline_b: str,
    work_dir: Path,
    center_safe: bool = False,
) -> Tuple[Path, Path, Path]:
    thumb_a = create_branded_thumbnail(
        raw_image_path, headline_a, work_dir / "thumbnail_A.jpg",
        accent_rgb=(255, 180, 40), show_text=True, center_safe=center_safe,
    )
    thumb_b = create_branded_thumbnail(
        raw_image_path, headline_b, work_dir / "thumbnail_B.jpg",
        accent_rgb=(239, 68, 68), show_text=True, center_safe=center_safe,
    )
    thumb_c = create_branded_thumbnail(
        raw_image_path, "", work_dir / "thumbnail_C.jpg",
        accent_rgb=(255, 153, 51), show_text=False, center_safe=False,
    )
    return thumb_a, thumb_b, thumb_c


def assert_video_not_black(video_path: Path, work_dir: Path) -> None:
    duration = get_audio_duration(video_path)
    midpoint = max(0.5, duration / 2.0)
    probe_frame = work_dir / "qa_midpoint_frame.png"
    subprocess.run(
        [
            "ffmpeg", "-y", "-ss", f"{midpoint:.2f}",
            "-i", str(video_path), "-vframes", "1", str(probe_frame),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    brightness = _image_mean_brightness(probe_frame)
    print(f"[qa] Midpoint frame brightness: {brightness:.2f}/255")
    if brightness < 12.0:
        raise RuntimeError(f"QA FAILED: video appears black ({brightness:.2f}/255)")


def try_generate_veo_clip(
    client: genai.Client,
    prompt: str,
    output_path: Path,
    aspect_ratio: str = "16:9",
) -> Optional[Path]:
    """Generate a real motion video clip via Veo 3.1 when ENABLE_VEO=true; otherwise skip."""
    if os.environ.get("ENABLE_VEO", "false").strip().lower() not in ("1", "true", "yes"):
        return None
    for c_idx, active_client in enumerate(get_gemini_clients(client), start=1):
        try:
            operation = active_client.models.generate_videos(
                model="veo-3.1-generate-preview",
                prompt=f"{prompt}. Cinematic epic Indian mythology, golden temple lighting, smooth camera motion.",
                config=types.GenerateVideosConfig(
                    aspect_ratio=aspect_ratio,
                    number_of_videos=1,
                ),
            )
            while not operation.done:
                time.sleep(10)
                operation = active_client.operations.get(operation)
            generated_video = operation.response.generated_videos[0]
            active_client.files.download(file=generated_video.video)
            generated_video.video.save(str(output_path))
            print(f"[veo] Generated motion clip (key#{c_idx}): {output_path.name}")
            return output_path
        except Exception as exc:
            print(f"[info] Veo 3.1 key#{c_idx} unavailable ({exc})")
    return None


def _srt_time(seconds: float) -> str:
    ms = max(0, int(round(seconds * 1000)))
    hrs, rem = divmod(ms, 3600000)
    mins, rem = divmod(rem, 60000)
    secs, millis = divmod(rem, 1000)
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{millis:03d}"


def build_srt_subtitles(
    word_events: List[tuple[float, float, str]],
    srt_path: Path,
    words_per_chunk: int = 8,
) -> Path:
    """Build standard .srt closed-caption file for YouTube CC upload."""
    blocks: List[str] = []
    cue_idx = 1
    for i in range(0, len(word_events), words_per_chunk):
        chunk = word_events[i : i + words_per_chunk]
        if not chunk:
            continue
        start_t = chunk[0][0]
        end_t = max(start_t + 0.35, chunk[-1][1])
        text = " ".join(w for _, _, w in chunk).strip()
        if not text:
            continue
        blocks.append(f"{cue_idx}\n{_srt_time(start_t)} --> {_srt_time(end_t)}\n{text}\n")
        cue_idx += 1
    srt_path.write_text("\n".join(blocks), encoding="utf-8")
    return srt_path


def _ass_time(seconds: float) -> str:
    cs = max(0, int(round(seconds * 100)))
    hrs, rem = divmod(cs, 360000)
    mins, rem = divmod(rem, 6000)
    secs, centis = divmod(rem, 100)
    return f"{hrs}:{mins:02d}:{secs:02d}.{centis:02d}"


def build_ass_subtitles(
    word_events: List[tuple[float, float, str]],
    ass_path: Path,
    width: int,
    height: int,
    words_per_chunk: int = 4,
) -> Path:
    """Builds bold Devanagari-compatible ASS subtitles chunked 4 words at a time."""
    font_size = 58 if width >= 1920 else 70
    margin_v = 68 if width >= 1920 else 230
    font_name = _ass_font_name()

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
        f"Style: Default,{font_name},{font_size},&H00FFFFFF,&H0000D7FF,&H00120A1E,&H80000000,"
        f"-1,0,0,0,100,100,0,0,1,4.0,1.8,2,80,80,{margin_v},1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )

    lines = [header]
    for i in range(0, len(word_events), words_per_chunk):
        chunk = word_events[i : i + words_per_chunk]
        if not chunk:
            continue
        start = chunk[0][0]
        end = max(chunk[-1][1], start + 0.35)
        text = (
            " ".join(w[2] for w in chunk)
            .replace("\n", " ")
            .replace("{", "")
            .replace("}", "")
        )
        lines.append(
            f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},Default,,0,0,0,,{text}\n"
        )

    ass_path.write_text("".join(lines), encoding="utf-8")
    return ass_path


async def _synthesize_with_timings(
    text: str,
    audio_path: Path,
    voice: str,
    rate: str = "+10%",
    pitch: str = "+2Hz",
    volume: str = "+10%",
) -> List[tuple[float, float, str]]:
    communicate = edge_tts.Communicate(
        text, voice, rate=rate, pitch=pitch, volume=volume
    )
    word_events: List[tuple[float, float, str]] = []
    with open(audio_path, "wb") as f:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start = chunk["offset"] / 10_000_000.0
                dur = chunk["duration"] / 10_000_000.0
                word_events.append((start, start + dur, chunk["text"]))
    if not audio_path.exists() or audio_path.stat().st_size < 1000:
        raise RuntimeError(f"edge-tts produced empty audio for voice {voice}")
    return word_events


def _estimate_word_timings(text: str, duration: float) -> List[tuple[float, float, str]]:
    words = [w for w in text.split() if w.strip()]
    if not words:
        return []
    total_chars = max(1, sum(len(w) for w in words))
    t = 0.0
    events: List[tuple[float, float, str]] = []
    for w in words:
        w_dur = max(0.08, duration * (len(w) / total_chars))
        events.append((t, min(duration, t + w_dur), w))
        t += w_dur
    return events


def _boost_gtts_energy(audio_path: Path) -> None:
    """Makes gTTS Hindi fallback brisk and punchy instead of flat 1.0x speed."""
    tmp_path = audio_path.with_suffix(".fast.mp3")
    try:
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(audio_path),
                "-af", "asetrate=24000*1.03,aresample=24000,atempo=1.15,volume=1.15",
                "-c:a", "libmp3lame", "-b:a", "192k", str(tmp_path),
            ],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        tmp_path.replace(audio_path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def _synthesize_elevenlabs(text: str, audio_path: Path, api_key: str, voice_id: str) -> None:
    """Synthesize expressive Hindi voiceover via ElevenLabs eleven_multilingual_v2."""
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
    payload = json.dumps(
        {
            "text": text,
            "model_id": "eleven_multilingual_v2",
            "voice_settings": {"stability": 0.45, "similarity_boost": 0.80, "style": 0.25},
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "xi-api-key": api_key,
            "Content-Type": "application/json",
            "Accept": "audio/mpeg",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=45) as resp:
        audio_bytes = resp.read()
    if len(audio_bytes) < 1000:
        raise RuntimeError("ElevenLabs returned empty audio")
    audio_path.write_bytes(audio_bytes)


def synthesize_voiceover(
    text: str,
    audio_path: Path,
    preferred_voice: str = "hi-IN-MadhurNeural",
    locked_voice: Optional[str] = None,
    rate: str = "+4%",
    pitch: str = "+0Hz",
) -> Tuple[List[tuple[float, float, str]], str]:
    """Synthesize Hindi voiceover (ElevenLabs eleven_multilingual_v2 when configured, else edge-tts/gTTS)."""
    el_key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
    el_voice = os.environ.get("ELEVENLABS_VOICE_ID", "JBFqnCBsd6RMkjVDRZzb").strip()

    if locked_voice is not None:
        if locked_voice == "elevenlabs" and el_key:
            try:
                retry_call(lambda: _synthesize_elevenlabs(text, audio_path, el_key, el_voice), retries=2, base_delay=2.0)
                return _estimate_word_timings(text, get_audio_duration(audio_path)), "elevenlabs"
            except Exception as exc:
                print(f"[warn] ElevenLabs TTS failed mid-video ({exc}); falling back to edge-tts.")
                locked_voice = preferred_voice
        if locked_voice == "gtts":
            if gTTS is None:
                raise RuntimeError("gTTS is not installed and primary TTS voices failed.")
            gTTS(text=text, lang="hi").save(str(audio_path))
            _boost_gtts_energy(audio_path)
            return _estimate_word_timings(text, get_audio_duration(audio_path)), "gtts"
        events = retry_call(
            lambda: asyncio.run(
                _synthesize_with_timings(text, audio_path, locked_voice, rate=rate, pitch=pitch)
            ),
            retries=3,
            base_delay=2.0,
        )
        if not events:
            events = _estimate_word_timings(text, get_audio_duration(audio_path))
        return events, locked_voice

    if el_key:
        try:
            retry_call(lambda: _synthesize_elevenlabs(text, audio_path, el_key, el_voice), retries=2, base_delay=2.0)
            print("[tts] Using ElevenLabs (eleven_multilingual_v2) for Hindi narration.")
            return _estimate_word_timings(text, get_audio_duration(audio_path)), "elevenlabs"
        except Exception as exc:
            print(f"[warn] ElevenLabs TTS failed ({exc}); falling back to edge-tts.")

    candidates = [preferred_voice]
    if "hi-IN-SwaraNeural" not in candidates:
        candidates.append("hi-IN-SwaraNeural")

    for candidate in candidates:
        try:
            events = retry_call(
                lambda v=candidate: asyncio.run(
                    _synthesize_with_timings(text, audio_path, v, rate=rate, pitch=pitch)
                ),
                retries=3,
                base_delay=2.0,
            )
            if not events:
                events = _estimate_word_timings(text, get_audio_duration(audio_path))
            return events, candidate
        except Exception as exc:
            print(f"[warn] Voice {candidate} failed after retries ({exc}); trying fallback.")

    print("[warn] Falling back to energetic Hindi gTTS for entire video narration.")
    if gTTS is None:
        raise RuntimeError("gTTS is not installed and primary TTS voices failed.")
    gTTS(text=text, lang="hi").save(str(audio_path))
    _boost_gtts_energy(audio_path)
    return _estimate_word_timings(text, get_audio_duration(audio_path)), "gtts"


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


def format_timestamp(seconds: float) -> str:
    total_sec = max(0, int(round(seconds)))
    mins, secs = divmod(total_sec, 60)
    return f"{mins:02d}:{secs:02d}"


# ==============================================================================
# 4. FFMPEG FACELESS MOTION + SFX ENGINE
# ==============================================================================


def build_shot_motion_filter(
    shot_global_idx: int,
    width: int,
    height: int,
    frames: int,
    fps: int,
    duration: float,
    apply_fades: bool = False,
) -> str:
    mode = shot_global_idx % 6
    denom = max(1, frames)

    if mode == 0:
        zp = (
            f"zoompan=z='1.0+0.32*(on/{denom})':d={frames}:fps={fps}:"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={width}x{height}"
        )
    elif mode == 1:
        zp = (
            f"zoompan=z='1.32-0.32*(on/{denom})':d={frames}:fps={fps}:"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={width}x{height}"
        )
    elif mode == 2:
        zp = (
            f"zoompan=z='1.24':d={frames}:fps={fps}:"
            f"x='(iw-iw/zoom)*(on/{denom})':y='(ih-ih/zoom)*(on/{denom})':s={width}x{height}"
        )
    elif mode == 3:
        zp = (
            f"zoompan=z='1.24':d={frames}:fps={fps}:"
            f"x='(iw-iw/zoom)*(1-on/{denom})':y='ih/2-(ih/zoom/2)':s={width}x{height}"
        )
    elif mode == 4:
        # Vertical upward reveal (great for temples, deities & 9:16 Shorts)
        zp = (
            f"zoompan=z='1.24':d={frames}:fps={fps}:"
            f"x='iw/2-(iw/zoom/2)':y='(ih-ih/zoom)*(1-on/{denom})':s={width}x{height}"
        )
    else:
        # Subtle dramatic breathing pulse
        zp = (
            f"zoompan=z='1.12+0.08*sin(2*PI*on/{denom})':d={frames}:fps={fps}:"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={width}x{height}"
        )

    color_grades = [
        "colorbalance=rs=0.06:gs=0.02:bs=-0.05,eq=contrast=1.08:saturation=1.22",   # Golden temple glow
        "colorbalance=rs=-0.04:gs=-0.01:bs=0.08,eq=contrast=1.10:saturation=1.18",  # Mystic indigo night
        "colorbalance=rs=0.08:gs=-0.02:bs=-0.04,eq=contrast=1.09:saturation=1.26",  # Saffron & crimson
        "colorbalance=rs=-0.03:gs=0.06:bs=0.02,eq=contrast=1.07:saturation=1.20",   # Sacred emerald forest
        "colorbalance=rs=0.07:gs=0.04:bs=-0.06,eq=contrast=1.08:saturation=1.24",   # Divine sunset amber
        "eq=contrast=1.12:saturation=1.18:brightness=0.02",                         # Crisp epic contrast
    ]
    grade_filter = color_grades[shot_global_idx % len(color_grades)]

    fade_part = ""
    if apply_fades:
        fade_out_start = max(0.0, duration - 0.18)
        fade_part = f"fade=t=in:st=0:d=0.18,fade=t=out:st={fade_out_start:.3f}:d=0.18,"

    return (
        f"scale={width * 2}:{height * 2}:force_original_aspect_ratio=increase,"
        f"crop={width * 2}:{height * 2},"
        f"{zp},"
        f"{grade_filter},"
        "vignette=PI/5,"
        f"{fade_part}"
        "format=yuv420p"
    )


def try_fetch_pexels_clip(
    prompt: str, output_path: Path, width: int, height: int
) -> Optional[Path]:
    """Optional $0 stock video B-roll via Pexels API when PEXELS_API_KEY is set."""
    api_key = os.environ.get("PEXELS_API_KEY", "").strip()
    if not api_key:
        return None
    try:
        keywords = " ".join(
            [w for w in re.sub(r"[^a-zA-Z0-9\s]", " ", prompt).split() if len(w) > 3][:4]
        ) or "temple light nature"
        orientation = "landscape" if width >= height else "portrait"
        req = urllib.request.Request(
            f"https://api.pexels.com/videos/search?query={urllib.parse.quote(keywords)}&orientation={orientation}&per_page=3",
            headers={"Authorization": api_key, "User-Agent": "SanatanShastraGyan/1.0"},
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        for vid in data.get("videos", []):
            files = sorted(
                vid.get("video_files", []),
                key=lambda f: abs((f.get("width") or 0) - width),
            )
            for vf in files:
                link = vf.get("link")
                if link and vf.get("file_type") == "video/mp4":
                    urllib.request.urlretrieve(link, str(output_path))
                    if output_path.exists() and output_path.stat().st_size > 10_000:
                        return output_path
    except Exception as exc:
        print(f"[info] Pexels B-roll skipped ({exc}); using animated image.")
    return None


def try_fetch_pixabay_clip(
    prompt: str, output_path: Path, width: int, height: int
) -> Optional[Path]:
    """Optional $0 stock video B-roll via Pixabay API when PIXABAY_API_KEY is set."""
    api_key = os.environ.get("PIXABAY_API_KEY", "").strip()
    if not api_key:
        return None
    try:
        keywords = " ".join(
            [w for w in re.sub(r"[^a-zA-Z0-9\s]", " ", prompt).split() if len(w) > 3][:4]
        ) or "temple light nature"
        req = urllib.request.Request(
            f"https://pixabay.com/api/videos/?key={urllib.parse.quote(api_key)}&q={urllib.parse.quote(keywords)}&per_page=3",
            headers={"User-Agent": "SanatanShastraGyan/1.0"},
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        for hit in data.get("hits", []):
            videos = hit.get("videos", {})
            for tier in ("large", "medium", "small"):
                url = (videos.get(tier) or {}).get("url")
                if url:
                    urllib.request.urlretrieve(url, str(output_path))
                    if output_path.exists() and output_path.stat().st_size > 10_000:
                        return output_path
    except Exception as exc:
        print(f"[info] Pixabay B-roll skipped ({exc}); using animated image.")
    return None


def concat_shots_with_xfade(
    shot_clips: List[Path],
    render_shot_duration: float,
    output_path: Path,
    fps: int,
    xfade_dur: float = 0.35,
) -> None:
    """Joins shot clips with dynamic FFmpeg xfade transitions (falls back to concat)."""
    if len(shot_clips) <= 1 or render_shot_duration <= xfade_dur * 2:
        shot_list = output_path.with_suffix(".shots.txt")
        shot_list.write_text("\n".join(f"file '{p.resolve()}'" for p in shot_clips))
        subprocess.run(
            ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(shot_list), "-c", "copy", str(output_path)],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        return

    transitions = ["fade", "dissolve", "fadeblack", "smoothleft", "smoothright"]
    inputs: List[str] = []
    for clip in shot_clips:
        inputs.extend(["-i", str(clip)])

    filter_parts: List[str] = []
    prev_label = "[0:v]"
    offset = render_shot_duration - xfade_dur
    for i in range(1, len(shot_clips)):
        out_label = f"[vx{i}]" if i < len(shot_clips) - 1 else "[vout]"
        trans = transitions[(i - 1) % len(transitions)]
        filter_parts.append(
            f"{prev_label}[{i}:v]xfade=transition={trans}:duration={xfade_dur:.3f}:offset={max(0.1, offset):.3f}{out_label}"
        )
        prev_label = out_label
        offset += render_shot_duration - xfade_dur

    try:
        subprocess.run(
            [
                "ffmpeg", "-y", *inputs,
                "-filter_complex", ";".join(filter_parts),
                "-map", "[vout]",
                "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-r", str(fps),
                "-pix_fmt", "yuv420p", str(output_path),
            ],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    except subprocess.CalledProcessError:
        shot_list = output_path.with_suffix(".shots.txt")
        shot_list.write_text("\n".join(f"file '{p.resolve()}'" for p in shot_clips))
        subprocess.run(
            ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(shot_list), "-c", "copy", str(output_path)],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )


def _escape_drawtext(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace(":", "\\:")
        .replace("'", "\\'")
        .replace("%", "\\%")
    )


def _parse_visual_data(raw_json: str) -> Dict[str, Any]:
    try:
        parsed = json.loads(raw_json)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def render_video(
    client: genai.Client,
    blueprint: YouTubeBlueprint,
    work_dir: Path,
    aspect_ratio: str = "16:9",
    voice: str = "hi-IN-MadhurNeural",
) -> tuple[Path, Path, List[tuple[str, str]]]:
    work_dir.mkdir(parents=True, exist_ok=True)
    sfx_pack = ensure_sfx_pack(Path("assets/sfx"))

    raw_thumb_path = work_dir / "thumbnail_raw.png"
    generate_image_asset(
        client,
        blueprint.thumbnail_prompt,
        raw_thumb_path,
        aspect_ratio,
        fallback_title=blueprint.seo_title,
    )
    thumb_a, _thumb_b, _thumb_c = create_thumbnail_variants(
        raw_thumb_path,
        blueprint.thumbnail_headline,
        blueprint.thumbnail_headline_b,
        work_dir,
        center_safe=(aspect_ratio != "16:9"),
    )
    shorts_hook_path: Optional[Path] = None
    if aspect_ratio != "16:9":
        hook_accents = [
            (255, 180, 40),   # Gold
            (255, 102, 51),   # Saffron
            (239, 68, 68),    # Crimson
            (56, 189, 248),   # Celestial Blue
            (16, 185, 129),   # Emerald
        ]
        hook_accent = hook_accents[sum(ord(c) for c in blueprint.seo_title) % len(hook_accents)]
        shorts_hook_path = create_shorts_hook_frame(
            raw_thumb_path,
            blueprint.thumbnail_headline,
            work_dir / "shorts_hook.png",
            accent_rgb=hook_accent,
        )

    all_srt_events: List[tuple[float, float, str]] = []

    scene_segments: List[Path] = []
    chapters: List[tuple[str, str]] = []
    cumulative_seconds = 0.0
    width, height = (1920, 1080) if aspect_ratio == "16:9" else (1080, 1920)
    fps = 30
    ember_loop_path = work_dir / "ember_loop.mp4"
    try:
        render_ember_overlay(ember_loop_path, width, height, duration=4.0, fps=fps)
    except Exception as exc:
        print(f"[warn] Ember overlay generation skipped ({exc})")
        ember_loop_path = None
    global_shot_idx = 0
    locked_voice: Optional[str] = None
    total_scenes = max(1, len(blueprint.scenes))
    font_arg = _drawtext_font_arg()

    for scene in blueprint.scenes:
        idx = scene.scene_number
        aud_path = work_dir / f"scene_{idx:02d}.mp3"
        master_audio_path = work_dir / f"scene_{idx:02d}_master.m4a"
        ass_path = work_dir / f"scene_{idx:02d}.ass"
        scene_vid_only = work_dir / f"scene_{idx:02d}_video.mp4"
        scene_final = work_dir / f"seg_{idx:02d}.mp4"

        is_short = aspect_ratio != "16:9"
        if is_short:
            scene_rate = "+6%" if idx in (1, total_scenes) else "+4%"
            scene_pitch = "+1Hz" if idx in (1, total_scenes) else "+0Hz"
        else:
            scene_rate = "+4%" if idx in (1, total_scenes) else "+2%"
            scene_pitch = "+0Hz" if idx in (1, total_scenes) else "-1Hz"
        word_events, locked_voice = synthesize_voiceover(
            scene.narration,
            aud_path,
            preferred_voice=voice,
            locked_voice=locked_voice,
            rate=scene_rate,
            pitch=scene_pitch,
        )
        scene_start_sec = cumulative_seconds
        tail_pad = 0.04 if is_short else 0.08
        scene_duration = get_audio_duration(aud_path) + tail_pad
        chapters.append((format_timestamp(cumulative_seconds), scene.chapter_title))
        cumulative_seconds += scene_duration
        for w_start, w_end, w_text in word_events:
            all_srt_events.append((scene_start_sec + w_start, scene_start_sec + w_end, w_text))

        build_mastered_scene_audio(
            vo_path=aud_path,
            word_events=word_events,
            sfx_pack=sfx_pack,
            scene_idx=idx,
            total_scenes=total_scenes,
            out_audio_path=master_audio_path,
            duration=scene_duration,
        )

        shots = list(
            scene.shots
            or [
                "Cinematic ancient Indian temple illuminated by golden oil lamps, cosmic night sky, volumetric divine light"
            ]
        )
        # Fast visual cuts in the first 30-45s (Scene 1 & 2) to maximize 30s retention
        if aspect_ratio == "16:9" and idx in (1, 2):
            while len(shots) < 5:
                shots.append(shots[len(shots) % len(scene.shots or shots)])
        shot_duration = scene_duration / len(shots)
        xfade_dur = 0.35
        render_shot_duration = shot_duration + (
            (xfade_dur * (len(shots) - 1)) / len(shots)
            if len(shots) > 1 and shot_duration > 1.0
            else 0.0
        )
        shot_clips: List[Path] = []
        visual_data = _parse_visual_data(scene.visual_data_json)

        for s_idx, shot_prompt in enumerate(shots, start=1):
            shot_clip = work_dir / f"scene_{idx:02d}_shot_{s_idx:02d}.mp4"
            frames = max(1, int(round(render_shot_duration * fps)))

            shot_motion_type = scene.visual_type
            shot_motion_data = dict(visual_data)

            if s_idx == 1 and shot_motion_type == "shloka_card":
                try:
                    render_motion_shot(
                        shot_type=shot_motion_type,
                        visual_data=shot_motion_data,
                        output_path=shot_clip,
                        width=width,
                        height=height,
                        duration=render_shot_duration,
                        fps=fps,
                    )
                    shot_clips.append(shot_clip)
                    global_shot_idx += 1
                    continue
                except Exception as exc:
                    print(f"[warn] Shloka card fallback to artwork ({exc})")

            veo_clip = (
                try_generate_veo_clip(
                    client,
                    shot_prompt,
                    work_dir / f"scene_{idx:02d}_shot_{s_idx:02d}_veo.mp4",
                    aspect_ratio=aspect_ratio,
                )
                if (idx == 1 and s_idx == 1)
                else None
            )
            img_path = work_dir / f"scene_{idx:02d}_shot_{s_idx:02d}.png"
            ai_art_ok = (
                veo_clip is None
                and (
                    generate_image_cloudflare(shot_prompt, str(img_path))
                    or try_generate_gemini_image(client, shot_prompt, img_path, aspect_ratio)
                    or try_generate_pollinations_image(
                        shot_prompt, img_path, aspect_ratio, seed=idx * 100 + s_idx
                    )
                )
            )
            pexels_clip = (
                veo_clip
                or (
                    None
                    if ai_art_ok
                    else (
                        try_fetch_pexels_clip(
                            shot_prompt,
                            work_dir / f"scene_{idx:02d}_shot_{s_idx:02d}_pexels.mp4",
                            width,
                            height,
                        )
                        or try_fetch_pixabay_clip(
                            shot_prompt,
                            work_dir / f"scene_{idx:02d}_shot_{s_idx:02d}_pixabay.mp4",
                            width,
                            height,
                        )
                    )
                )
            )
            if pexels_clip is not None:
                vf = (
                    f"scale={width}:{height}:force_original_aspect_ratio=increase,"
                    f"crop={width}:{height},fps={fps},"
                    "eq=contrast=1.06:saturation=1.12,vignette=PI/5,"
                    "format=yuv420p"
                )
                cmd = [
                    "ffmpeg", "-y", "-stream_loop", "-1", "-i", str(pexels_clip),
                    "-vf", vf, "-an", "-c:v", "libx264", "-preset", "fast",
                    "-crf", "20", "-r", str(fps), "-t", f"{render_shot_duration:.3f}",
                    str(shot_clip),
                ]
            else:
                if not ai_art_ok:
                    if not try_fetch_wikimedia_image(shot_prompt, img_path):
                        _render_fallback_graphic(
                            img_path,
                            title=f"{scene.chapter_title}_{idx}_{s_idx}",
                            aspect_ratio=aspect_ratio,
                        )
                vf = build_shot_motion_filter(
                    global_shot_idx, width, height, frames, fps, render_shot_duration
                )
                if ember_loop_path is not None and ember_loop_path.exists():
                    cmd = [
                        "ffmpeg", "-y", "-i", str(img_path),
                        "-stream_loop", "-1", "-i", str(ember_loop_path),
                        "-filter_complex",
                        f"[0:v]{vf},format=gbrp[bg];[1:v]format=gbrp[emb];[bg][emb]blend=all_mode=screen:shortest=1,format=yuv420p[vout]",
                        "-map", "[vout]", "-an", "-c:v", "libx264", "-preset", "fast",
                        "-crf", "20", "-r", str(fps), "-t", f"{render_shot_duration:.3f}",
                        str(shot_clip),
                    ]
                else:
                    cmd = [
                        "ffmpeg", "-y", "-i", str(img_path),
                        "-vf", vf, "-an", "-c:v", "libx264", "-preset", "fast",
                        "-crf", "20", "-r", str(fps), "-t", f"{render_shot_duration:.3f}",
                        str(shot_clip),
                    ]
            subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            shot_clips.append(shot_clip)
            global_shot_idx += 1

        concat_shots_with_xfade(
            shot_clips, render_shot_duration, scene_vid_only, fps, xfade_dur=xfade_dur
        )

        wave_size = "320x44" if width >= 1920 else "360x52"
        wave_y = "H-h-145" if width >= 1920 else "H-h-345"
        banner_x = 64 if width >= 1920 else 48
        banner_y = height - 220 if width >= 1920 else height - 430
        banner_w = 660 if width >= 1920 else 740
        banner_h = 56 if width >= 1920 else 62
        banner_font_sz = 24 if width >= 1920 else 28
        banner_enable = "between(t,0.2,4.2)"
        chapter_label = _escape_drawtext(f"{idx:02d} // {scene.chapter_title}")

        video_chain = (
            f"[1:a]showwaves=s={wave_size}:mode=cline:colors=0xFF9933|0xFFD700:rate={fps},format=rgba[wave];"
            f"[0:v][wave]overlay=x=(W-w)/2:y={wave_y}:shortest=1,"
            f"drawbox=x=0:y=0:w='iw*min(1,t/{max(0.5, scene_duration):.3f})':h=6:color=0xFF9933@0.95:t=fill"
        )
        if aspect_ratio == "16:9":
            video_chain += (
                f",drawbox=x={banner_x}:y={banner_y}:w={banner_w}:h={banner_h}:color=0x140A1E@0.78:t=fill:enable='{banner_enable}',"
                f"drawbox=x={banner_x}:y={banner_y}:w=6:h={banner_h}:color=0xFF9933@0.95:t=fill:enable='{banner_enable}',"
                f"drawtext={font_arg}:text='{chapter_label}':fontcolor=white:fontsize={banner_font_sz}:"
                f"x={banner_x + 22}:y={banner_y + 14}:enable='{banner_enable}'"
            )

        if word_events:
            build_ass_subtitles(word_events, ass_path, width, height, words_per_chunk=4)
            escaped_ass = str(ass_path.resolve()).replace("\\", "/").replace(":", "\\:")
            video_chain += f",ass='{escaped_ass}'"

        ffmpeg_inputs = ["-i", str(scene_vid_only), "-i", str(master_audio_path)]
        if idx == 1 and shorts_hook_path is not None and shorts_hook_path.exists():
            ffmpeg_inputs.extend(["-loop", "1", "-t", "0.65", "-i", str(shorts_hook_path)])
            video_chain += (
                "[pre_hook];"
                f"[2:v]scale={width*2}:{height*2},zoompan=z='1.0+0.18*(on/20)':d=20:fps={fps}:"
                f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={width}x{height}[hook_anim];"
                "[pre_hook][hook_anim]overlay=0:0:enable='between(t,0,0.65)'[vout]"
            )
        else:
            video_chain += "[vout]"

        subprocess.run(
            [
                "ffmpeg", "-y",
                *ffmpeg_inputs,
                "-filter_complex", video_chain,
                "-map", "[vout]",
                "-map", "1:a:0",
                "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-r", str(fps),
                "-c:a", "copy",
                "-t", f"{scene_duration:.3f}",
                str(scene_final),
            ],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        scene_segments.append(scene_final)

    concat_list = work_dir / "concat.txt"
    concat_list.write_text("\n".join(f"file '{p.resolve()}'" for p in scene_segments))

    final_video = work_dir / "final_upload.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "concat", "-safe", "0",
            "-i", str(concat_list),
            "-c:v", "copy",
            "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "192k",
            "-af", "aresample=async=1",
            str(final_video),
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    assert_video_not_black(final_video, work_dir)
    if all_srt_events:
        build_srt_subtitles(all_srt_events, work_dir / "captions.srt")
    return final_video, thumb_a, chapters


CORE_DHARMIK_TAGS = [
    "sanatan dharma",
    "dharmik katha",
    "bhakti",
    "hindu mythology",
    "pauraanik katha",
    "hinduism",
    "shastra gyan",
    "spiritual hindi",
    "सनातन धर्म",
    "धार्मिक कथा",
]

SHORTS_DISCOVERY_TAGS = [
    "shorts",
    "youtubeshorts",
    "ytshorts",
    "dharmik shorts",
    "bhakti shorts",
    "sanatan shorts",
]


def optimize_dharmik_tags(tags: List[str], is_short: bool = False) -> List[str]:
    """Merge topic tags with core Dharmik & Shorts audience tags under YouTube's 500-char limit."""
    merged: List[str] = []
    seen: set[str] = set()
    total_chars = 0
    pool = list(tags) + (SHORTS_DISCOVERY_TAGS if is_short else []) + CORE_DHARMIK_TAGS
    for raw in pool:
        tag = " ".join(str(raw).strip().split())
        if not tag:
            continue
        low = tag.lower()
        if low in seen:
            continue
        added_len = len(tag) + (2 if merged else 0)
        if total_chars + added_len > 480:
            continue
        seen.add(low)
        merged.append(tag)
        total_chars += added_len
    return merged


def build_dynamic_hashtags(tags: List[str], is_short: bool = False) -> str:
    """Build topic-relevant + core Dharmik hashtags for YouTube discovery."""
    base = ["#SanatanDharma", "#Hinduism", "#Bhakti", "#DharmikKatha", "#PuranicKatha", "#Hindi"]
    if is_short:
        base.insert(0, "#Shorts")
    topic_tags: List[str] = []
    seen = {h.lower() for h in base}
    for raw in tags:
        if not re.match(r"^[a-zA-Z0-9\s]+$", str(raw)):
            continue
        camel = "".join(w.capitalize() for w in str(raw).split() if len(w) > 1)
        if 3 <= len(camel) <= 24:
            ht = f"#{camel}"
            if ht.lower() not in seen:
                seen.add(ht.lower())
                topic_tags.append(ht)
        if len(topic_tags) >= 4:
            break
    return " ".join(topic_tags + base)


def build_final_description(
    blueprint: YouTubeBlueprint,
    cta_label: str,
    cta_url: str,
    chapters: List[tuple[str, str]],
    is_short: bool = False,
) -> str:
    chapter_lines = "\n".join(f"{ts} {title}" for ts, title in chapters)
    takeaway_lines = "\n".join(f"• {point}" for point in blueprint.key_takeaways)
    opt_tags = optimize_dharmik_tags(blueprint.tags, is_short=is_short)
    keyword_line = ", ".join(opt_tags[:10])
    hashtags = build_dynamic_hashtags(opt_tags, is_short=is_short)
    funnel_line = (
        "📺 पूरी पौराणिक कथाएं और 5-8 मिनट के गहरे रहस्य हमारे चैनल पर देखें: "
        "https://www.youtube.com/@SanatanShastraGyanHindi/videos\n\n"
        if is_short
        else ""
    )
    return (
        f"{blueprint.seo_description_intro.strip()}\n\n"
        f"🙏 {cta_label}: {cta_url}\n\n"
        f"{funnel_line}"
        f"इस वीडियो के मुख्य बिंदु:\n{takeaway_lines}\n\n"
        f"Chapters:\n{chapter_lines}\n\n"
        f"Topics & Search Keywords: {keyword_line}\n\n"
        "सूचना: इस वीडियो के दृश्य (Visuals) और वॉयसओवर AI की सहायता से तैयार किए गए हैं।\n\n"
        f"{hashtags}"
    )


# ==============================================================================
# 5. HEADLESS YOUTUBE DATA API V3 UPLOAD + THUMBNAIL + AI DISCLOSURE
# ==============================================================================


def get_youtube_client():
    creds = Credentials(
        token=None,
        refresh_token=os.environ["YOUTUBE_REFRESH_TOKEN"],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["YOUTUBE_CLIENT_ID"],
        client_secret=os.environ["YOUTUBE_CLIENT_SECRET"],
    )
    creds.refresh(Request())
    return build("youtube", "v3", credentials=creds)


def wait_for_processing(youtube, video_id: str, timeout_sec: int = 300) -> None:
    deadline = time.time() + timeout_sec
    while time.time() < timeout_sec + time.time() and time.time() < deadline:
        resp = youtube.videos().list(part="processingDetails", id=video_id).execute()
        items = resp.get("items", [])
        status = (
            items[0].get("processingDetails", {}).get("processingStatus")
            if items
            else None
        )
        if status == "succeeded":
            return
        if status in ("failed", "terminated"):
            raise RuntimeError(f"YouTube processing failed for {video_id}: {status}")
        time.sleep(10)
    print(f"[warn] Timed out waiting for processing on {video_id}; attempting thumbnail upload anyway.")


def publish_to_youtube(
    video_path: Path,
    thumbnail_path: Path,
    blueprint: YouTubeBlueprint,
    description: str,
    privacy_status: Literal["public", "unlisted", "private"] = "public",
    is_short: bool = False,
) -> str:
    youtube = get_youtube_client()
    seo_tags = optimize_dharmik_tags(blueprint.tags, is_short=is_short)
    body = {
        "snippet": {
            "title": blueprint.seo_title,
            "description": description,
            "tags": seo_tags,
            "categoryId": blueprint.category_id,
            "defaultLanguage": "hi",
            "defaultAudioLanguage": "hi",
        },
        "status": {
            "privacyStatus": privacy_status,
            "selfDeclaredMadeForKids": False,
            "containsSyntheticMedia": True,
        },
    }

    media = MediaFileUpload(
        str(video_path),
        chunksize=4 * 1024 * 1024,
        resumable=True,
        mimetype="video/mp4",
    )
    request = youtube.videos().insert(
        part="snippet,status",
        body=body,
        media_body=media,
    )

    response = None
    while response is None:
        _, response = retry_call(request.next_chunk)

    video_id = response["id"]
    wait_for_processing(youtube, video_id)

    try:
        retry_call(
            lambda: youtube.thumbnails()
            .set(
                videoId=video_id,
                media_body=MediaFileUpload(str(thumbnail_path), mimetype="image/jpeg"),
            )
            .execute()
        )
        print(f"[ok] Custom thumbnail uploaded for {video_id}")
    except HttpError as exc:
        print(
            f"[warn] Custom thumbnail upload skipped ({exc}). "
            "Enable Intermediate features (phone verification) in YouTube Studio for Sanatan Shastra Gyan."
        )

    srt_file = video_path.parent / "captions.srt"
    if srt_file.exists():
        try:
            retry_call(
                lambda: youtube.captions()
                .insert(
                    part="snippet",
                    body={
                        "snippet": {
                            "videoId": video_id,
                            "language": "hi",
                            "name": "Hindi",
                            "isDraft": False,
                        }
                    },
                    media_body=MediaFileUpload(str(srt_file), mimetype="application/octet-stream"),
                )
                .execute()
            )
            print(f"[ok] Hindi closed captions uploaded for {video_id}")
        except Exception as exc:
            print(f"[warn] Closed caption upload skipped ({exc})")

    assign_video_to_series_playlist(youtube, video_id, blueprint.seo_title, seo_tags)
    return video_id


def assign_video_to_series_playlist(
    youtube, video_id: str, title: str, tags: List[str]
) -> None:
    """Group uploads into bingeable Sanatan series playlists."""
    text = f"{title} {' '.join(tags)}".lower()
    if any(k in text for k in ("शिव", "महादेव", "कैलाश", "ज्योतिर्लिंग", "shiv", "mahadev", "लिंग")):
        pl_title = "शिव पुराण एवं महादेव रहस्य"
    elif any(k in text for k in ("महाभारत", "कृष्ण", "गीता", "अश्वत्थामा", "पांडव", "krishna", "mahabharat")):
        pl_title = "महाभारत एवं श्रीकृष्ण रहस्य"
    elif any(k in text for k in ("रामायण", "राम", "हनुमान", "रावण", "अयोध्या", "ramayan", "hanuman")):
        pl_title = "रामायण एवं हनुमान कथाएं"
    elif any(k in text for k in ("मंदिर", "जगन्नाथ", "पद्मनाभ", "तीर्थ", "temple", "puri")):
        pl_title = "भारत के रहस्यमयी मंदिर"
    else:
        pl_title = "सनातन शास्त्र ज्ञान एवं पुराण"

    try:
        pls = youtube.playlists().list(part="snippet", mine=True, maxResults=25).execute().get("items", [])
        pl_id = next((p["id"] for p in pls if p["snippet"]["title"] == pl_title), None)
        if not pl_id:
            created = youtube.playlists().insert(
                part="snippet,status",
                body={
                    "snippet": {"title": pl_title, "description": f"{pl_title} — Sanatan Shastra Gyan", "defaultLanguage": "hi"},
                    "status": {"privacyStatus": "public"},
                },
            ).execute()
            pl_id = created["id"]
        youtube.playlistItems().insert(
            part="snippet",
            body={"snippet": {"playlistId": pl_id, "resourceId": {"kind": "youtube#video", "videoId": video_id}}},
        ).execute()
        print(f"[ok] Added {video_id} to series playlist: {pl_title}")
    except Exception as exc:
        print(f"[warn] Series playlist assignment skipped ({exc})")



def post_initial_comment(video_id: str, cta_label: str, cta_url: str) -> None:
    try:
        youtube = get_youtube_client()
        comment_text = (
            f"🙏 हर हर महादेव! जय श्री कृष्ण!\n\n"
            f"आप अगली कथा किस पुराण या शास्त्र पर देखना चाहते हैं? कमेंट में जरूर बताएं!\n\n"
            f"{cta_label}: {cta_url}"
        )
        youtube.commentThreads().insert(
            part="snippet",
            body={
                "snippet": {
                    "videoId": video_id,
                    "topLevelComment": {"snippet": {"textOriginal": comment_text}},
                }
            },
        ).execute()
        print(f"[ok] Posted initial engagement comment on {video_id}")
    except Exception as exc:
        print(f"[warn] Initial comment skipped ({exc})")


def export_blueprint_markdown(
    video_id: str,
    blueprint: YouTubeBlueprint,
    cta_label: str,
    cta_url: str,
    chapters: List[tuple[str, str]],
    out_dir: Path = Path("blueprints"),
) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    md_path = out_dir / f"{video_id}.md"
    takeaways = "\n".join(f"- {t}" for t in blueprint.key_takeaways)
    chap_lines = "\n".join(f"- `{ts}` {title}" for ts, title in chapters)
    content = (
        f"# {blueprint.seo_title}\n\n"
        f"**Watch on YouTube:** https://www.youtube.com/watch?v={video_id}\n\n"
        f"{blueprint.seo_description_intro}\n\n"
        f"## मुख्य बिंदु\n{takeaways}\n\n"
        f"## Chapters\n{chap_lines}\n\n"
        f"- [{cta_label}]({cta_url})\n"
    )
    md_path.write_text(content, encoding="utf-8")
    return md_path


# ==============================================================================
# 6. AUTO-REFILLING QUEUE, METADATA LOGGING & CLI ENTRYPOINT
# ==============================================================================


class RefillTopicItem(BaseModel):
    seed_topic: str
    cta_label: str


class RefillTopicBatch(BaseModel):
    topics: List[RefillTopicItem]


def auto_refill_topics(
    client: genai.Client, topics_file: Path, history_file: Path, count: int = 10
) -> List[dict]:
    past_titles = (
        json.loads(history_file.read_text(encoding="utf-8"))
        if history_file.exists()
        else []
    )
    playbook_ctx = _load_optional_json(Path("winning_playbook.json"))
    outlier_ctx = _load_optional_json(Path("outlier_patterns.json"))

    prompt = (
        f"Generate {count} mass-appeal, curiosity-driven Hindi Hindu mythology & Shastra YouTube topics "
        "for Sanatan Shastra Gyan (Garuda Purana, Mahabharata, Ramayana, Shiv Purana, Bhagavad Gita, "
        "Upanishads, ancient temple mysteries). Write seed_topic and cta_label in natural Hindi (Devanagari). "
        f"None may repeat or overlap with: {json.dumps(past_titles[-60:], ensure_ascii=False)}. "
        f"Winning playbook: {playbook_ctx}. Outlier formulas: {outlier_ctx}."
    )

    last_exc: Optional[Exception] = None
    batch: Optional[RefillTopicBatch] = None
    for model_name in TEXT_MODELS:
        try:
            resp = retry_call(
                lambda m=model_name: client.models.generate_content(
                    model=m,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        temperature=0.75,
                        response_mime_type="application/json",
                        response_schema=RefillTopicBatch,
                    ),
                )
            )
            batch = RefillTopicBatch.model_validate_json(resp.text)
            break
        except Exception as exc:
            last_exc = exc
            print(f"[warn] Refill model {model_name} failed ({exc}); trying fallback.")

    if batch is None:
        raise RuntimeError(f"All text models failed during topic refill: {last_exc}")

    new_items = [
        {
            "seed_topic": t.seed_topic,
            "cta_label": t.cta_label,
            "cta_url": "https://www.youtube.com/@SanatanShastraGyanHindi?sub_confirmation=1",
        }
        for t in batch.topics
    ]
    topics_file.write_text(
        json.dumps(new_items, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(f"[auto-refill] Added {len(new_items)} fresh Hindi topics to {topics_file}")
    return new_items


def pop_next_topic(
    topics_file: Path, history_file: Path = Path("published_titles.json")
) -> Optional[dict]:
    queue = (
        json.loads(topics_file.read_text(encoding="utf-8"))
        if topics_file.exists()
        else []
    )
    queue = [it for it in queue if not is_off_season_topic(it.get("seed_topic", ""))]
    if not queue:
        keys = get_gemini_keys()
        if not keys:
            return None
        client = genai.Client(api_key=keys[0])
        queue = auto_refill_topics(client, topics_file, history_file)
    if not queue:
        return None
    item = queue.pop(0)
    topics_file.write_text(
        json.dumps(queue, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return item


def _record_published_metadata(
    video_id: str,
    blueprint: YouTubeBlueprint,
    metadata_log_file: Path = Path("published_metadata.json"),
) -> None:
    raw = (
        json.loads(metadata_log_file.read_text(encoding="utf-8"))
        if metadata_log_file.exists()
        else []
    )
    meta = raw if isinstance(raw, list) else []
    meta.append(
        {
            "video_id": video_id,
            "title": blueprint.seo_title,
            "alt_title": blueprint.alt_title,
            "thumbnail_headline": blueprint.thumbnail_headline,
            "thumbnail_headline_b": blueprint.thumbnail_headline_b,
            "published_at": datetime.now(timezone.utc).isoformat(),
            "rescued": False,
        }
    )
    metadata_log_file.write_text(
        json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def run_pipeline(
    seed_topic: str,
    cta_label: str,
    cta_url: str,
    video_format: Literal["long_form", "shorts"] = "long_form",
    privacy_status: Literal["public", "unlisted", "private"] = "public",
    history_file: Path = Path("published_titles.json"),
    dry_run: bool = False,
) -> None:
    keys = get_gemini_keys()
    if not keys:
        raise EnvironmentError("Set GEMINI_API_KEY (or GEMINI_API_KEY_2 / GEMINI_API_KEYS).")
    client = genai.Client(api_key=keys[0])
    past_titles = (
        json.loads(history_file.read_text(encoding="utf-8"))
        if history_file.exists()
        else []
    )
    channel_niche = DEFAULT_CHANNEL_NICHE.format(format=video_format, cta_url=cta_url)

    blueprint = generate_video_blueprint(client, channel_niche, past_titles, seed_topic)
    if not blueprint.approved:
        print(f"Skipped topic per policy/dedup gate: {blueprint.rejection_reason}")
        return

    if dry_run:
        print(blueprint.model_dump_json(indent=2))
        return

    aspect_ratio = "16:9" if video_format == "long_form" else "9:16"
    work_dir = Path("./build_artifacts")
    video_file, thumb_file, chapters = render_video(
        client,
        blueprint,
        work_dir,
        aspect_ratio=aspect_ratio,
    )
    is_short = video_format == "shorts"
    description = build_final_description(
        blueprint, cta_label, cta_url, chapters, is_short=is_short
    )

    video_id = publish_to_youtube(
        video_file,
        thumb_file,
        blueprint,
        description=description,
        privacy_status=privacy_status,
        is_short=is_short,
    )

    export_blueprint_markdown(video_id, blueprint, cta_label, cta_url, chapters)
    post_initial_comment(video_id, cta_label, cta_url)

    past_titles.append(blueprint.seo_title)
    history_file.write_text(
        json.dumps(past_titles, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    _record_published_metadata(video_id, blueprint)
    if video_format == "long_form":
        q_file = Path("topics_queue.json")
        try:
            queue = json.loads(q_file.read_text(encoding="utf-8")) if q_file.exists() else []
            teaser_item = {
                "seed_topic": (
                    f"35-second cliffhanger Teaser Short for '{blueprint.seo_title}': "
                    "Reveal the single most astonishing fact from this story and tell viewers "
                    "'पूरा वीडियो हमारे चैनल पर देखें!'"
                ),
                "cta_label": f"पूरा वीडियो देखें ({blueprint.seo_title[:36]})",
                "cta_url": f"https://www.youtube.com/watch?v={video_id}",
                "source": "long_form_teaser",
            }
            queue.insert(0, teaser_item)
            q_file.write_text(json.dumps(queue, indent=2, ensure_ascii=False), encoding="utf-8")
            print(f"[funnel] Queued Teaser Short at #1 linking to Long-Form {video_id}")
        except Exception as exc:
            print(f"[warn] Could not queue teaser short ({exc})")
    print(f"Published ({privacy_status}): https://www.youtube.com/watch?v={video_id}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Sanatan Shastra Gyan — Autonomous Hindi YouTube Agent"
    )
    parser.add_argument("--topic", type=str, help="Single seed topic override")
    parser.add_argument(
        "--topics-file",
        type=Path,
        default=Path("topics_queue.json"),
        help="JSON queue of topics to pop from",
    )
    parser.add_argument("--format", choices=["long_form", "shorts"], default="long_form")
    parser.add_argument(
        "--privacy", choices=["unlisted", "public", "private"], default="public"
    )
    parser.add_argument(
        "--cta-label",
        type=str,
        default="सनातन शास्त्र ज्ञान से जुड़ने के लिए सब्सक्राइब करें",
    )
    parser.add_argument(
        "--cta-url",
        type=str,
        default="https://www.youtube.com/@SanatanShastraGyanHindi?sub_confirmation=1",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate blueprint JSON without rendering or uploading",
    )
    args = parser.parse_args()

    if args.topic:
        seed_topic = args.topic
        cta_label = args.cta_label
        cta_url = args.cta_url
    else:
        item = pop_next_topic(args.topics_file)
        if not item:
            print("Topics queue is empty and GEMINI_API_KEY is unset.")
            return
        seed_topic = item["seed_topic"]
        cta_label = item.get("cta_label", args.cta_label)
        cta_url = item.get("cta_url", args.cta_url)

    run_pipeline(
        seed_topic=seed_topic,
        cta_label=cta_label,
        cta_url=cta_url,
        video_format=args.format,
        privacy_status=args.privacy,
        dry_run=args.dry_run,
    )


if __name__ == "__main__":
    main()
