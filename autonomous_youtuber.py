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
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Tuple
import zipfile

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

from google_trends import format_trends_for_prompt, get_google_trends_context
from motion_renderer import render_ember_overlay, render_live_capture_shot, render_motion_shot
from panchang_context import get_panchang_summary, is_off_season_topic
from sfx_engine import build_mastered_scene_audio, ensure_sfx_pack
from depth_parallax import render_25d_parallax_clip
from studio_related_linker import (
    link_related_video_in_studio,
    pin_comment_in_studio,
    upload_ab_thumbnails_in_studio,
)
from thumbnail_generator import (
    _render_ass_overlay,
    generate_long_ab_thumbnails,
    generate_short_thumbnail,
)


# ==============================================================================
# 1. CHANNEL CONFIGURATION, MODELS & STRUCTURED OUTPUT SCHEMA
# ==============================================================================


def _autoload_local_env(env_path: Path = Path(".env")) -> None:
    """Load key=value pairs from local .env without overriding existing env vars.
    When a key appears multiple times in .env, keep the last non-empty value.
    """
    if not env_path.exists():
        return
    try:
        parsed: Dict[str, str] = {}
        for raw_line in env_path.read_text(encoding="utf-8-sig").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip().lstrip("\ufeff")
            v = v.strip().strip('"').strip("'")
            if k:
                parsed[k] = v
        for k, v in parsed.items():
            if k not in os.environ:
                os.environ[k] = v
            elif k.startswith("GEMINI_API_KEY") and v and os.environ[k].strip() != v:
                print(
                    f"[warn] Env var {k} (..{os.environ[k][-4:]}) overrides .env value (..{v[-4:]}); "
                    "verify custom TTS voice ownership."
                )
    except Exception as exc:
        print(f"[warn] Failed to auto-load {env_path}: {exc}")


_autoload_local_env()

TEXT_MODELS = ["gemini-3.8-flash", "gemini-4-hydrogen", "gemini-3.5-flash"]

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
        description="Pure-Devanagari curiosity/mystery title <= 55 chars (NO trailing English pipe suffixes)",
    )
    alt_title: str = Field(
        max_length=75,
        description="Title B (Hidden Warning/Twist) in pure Devanagari <= 55 chars",
    )
    title_c: str = Field(
        default="",
        max_length=75,
        description="Title C (Direct Mystery Question) in pure Devanagari <= 55 chars",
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
        description="2-3 ULTRA-SHORT punchy Hindi words for Variant A (never repeat the title)"
    )
    thumbnail_headline_b: str = Field(
        default="अनसुना रहस्य",
        description="Alternative 2-3 word Hindi hook for Variant B",
    )
    thumbnail_headline_c: str = Field(
        default="99% अनजान!",
        description="Alternative 2-3 word Hindi hook for Variant C",
    )
    thumbnail_prompt: str = Field(
        description="Strictly text-free bright, cinematic movie-poster 3D Indian mythological artwork depicting dramatic conflict/interaction between the exact deities/characters of this video with warm sunlit golden rim lighting and natural filmic color grading"
    )
    character_bible: str = Field(
        default="",
        description="Consistent English visual description of the 1-2 lead characters (exact face, age, hair, attire, crown, weapon, skin tone) repeated in every shot prompt so characters look identical across the whole video",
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
   - **STRICTLY BAN** generic motivational/philosophical filler AND boring Wikipedia/textbook summaries (NEVER use words/chapters like `महत्व`, `महिमा`, `परिचय`, `आइए जानते हैं`, `कहानी सुनें`, `इतिहास जानें`, "यह हमारे मन के भीतर के संघर्ष का प्रतीक है", "हमें जीवन में अच्छा बनना चाहिए"). Every scene MUST reveal a **hidden secret, shocking conflict, curse/boon, or unexpected twist** that 99% of viewers do not know.
   - Reject (`approved: false`) only if it duplicates `<past_titles>` or promotes hate, political controversy, or medical/financial advice.
2. **0:00-0:25 Immediate Mystery Hook (NO Greetings):** Open Scene 1 immediately with a high-stakes mystery paying off the thumbnail. **STRICTLY BAN** greetings or filler ("नमस्कार", "स्वागत है", "आज के इस वीडियो में").
3. **Seamless Narrative Flow & Mini Open Loops:** Write all scenes as ONE continuous documentary story with mini open-loop curiosity transitions every 60-90 seconds ("लेकिन असली रहस्य अभी बाकी था...", "परंतु शास्त्रों में जो आगे लिखा है...").
4. **Format Pacing, Binge Bridge & Loops:**
   - `long_form`: **950-1,100 Hindi words** (~6.5-7.5 minutes spoken audio at 1.25x pace) structured as a **gripping FULL-STORY EPIC MOVIE ARC** (NOT dry Q&A trivia!) across 7-9 tight scenes:
     * Scene 1 (`0:00-0:15`): High-stakes 15s cold-open action hook (5-6 rapid `shots`, ZERO greetings or "क्या आप जानते हैं").
     * Middle Scenes (`0:15-5:30`): Rising conflict → confrontation → betrayal/twist → divine escalation with mini open loops every 45-60s.
     * Climax & Citation Scene (`5:30-6:30`): Dramatic payoff backed by authentic scripture citations (Purana, Skanda, Adhyaya, Sarga) — include 1-2 `shloka_card` scenes only mid-video (never in Scene 1).
     * **Final 20s Binge Bridge (`Final Scene`):** **STRICTLY BAN** "लाइक, शेयर, सब्सक्राइब, कमेंट में जय श्री राम लिखें". Instead, narrate a sharp curiosity tease using `<bridge_to_hook>` (if provided) and tell the viewer to tap the video appearing on screen right now ("अगला रहस्य देखने के लिए स्क्रीन पर दिख रहे इस वीडियो पर अभी क्लिक करें!").
   - `shorts`: **85-105 Hindi words** (~32-38 seconds MAX at 1.25x pace) across 3-4 scenes using the **4-Beat High-TAM Secret/Conflict Formula** (broad universal emotions like fear, karma, worry, death, or iconic epic matchups — e.g., Ravan vs Indra, Yamdoot vs Soul):
     * Scene 1 (`0-2.5s` — **MANDATORY SHOCKING HOOK**): Open with **ONE explosive 7-10 word Hindi shock statement or paradox** mid-action (curse, forbidden consequence, shocking number, or unbelievable conflict — e.g. `"महादेव ने क्रोध में ब्रह्मा का पाँचवाँ सिर काट दिया!"`, `"एकादशी पर एक दाना चावल — पूरा व्रत नष्ट?"`). **STRICTLY BAN** slow lead-ins: `"क्या आप जानते हैं"`, `"आज हम जानेंगे"`, `"जानिए"`, `"सुनिए"`, `"नमस्कार"`, `"दोस्तों"`.
     * Scene 2 (`2.5-15s`): **Hidden Granth Secret** — reveal the lesser-known scripture reason & exact Granth/Adhyaya/number 99% of people miss.
     * Scene 3 (`15-27s`): **Unexpected Twist** — reveal the shocking turn or secret detail inside the story/temple.
     * Scene 4 (`27-36s`): **Jaw-Dropping Climax + Related Video Pointer** — complete, punchy closing revelation followed by a crisp 4-7 word spoken pointer directing viewers to tap the clickable link above the title (`"पूरा रहस्य ऊपर दिए गए लिंक पर देखें!"`). **NEVER** say `"कमेंट में लिंक है"` or `"डिस्क्रिप्शन में लिंक है"` (links are not clickable in Shorts comments or descriptions!).
   - **Oral Storyteller Voice Cadence (MANDATORY — Sound Like a Gripping Cinema Narrator, NOT a Textbook):**
     * Write short, punchy **spoken Hindi sentences (6–13 words)**.
     * Use **dramatic pauses (`...` and `—`)** right before major twists, numbers, or curses so the narrator lands the punch.
     * Alternate energy: urgent whisper/tension → booming revelation → direct rhetorical question to the viewer ("जरा सोचिए...", "क्या सच में?", "लेकिन तभी...").
     * Use vivid sensory verbs (काँप उठे, चीर दिया, गूँज उठा, थर्रा उठा) instead of stiff passive phrasing (`किया गया था`, `बताया जाता है`, `उल्लेख मिलता है`).
5. **Character Consistency & Beat-by-Beat Visual Sync (`character_bible` + `shots`):** Fill `character_bible` with exact consistent descriptors of the 1-2 main characters (face, age, skin tone, hair, crown, attire, weapon). Write **4-5 DISTINCT `shots`** per scene in English for Flux/Veo (never duplicate prompts). Every shot MUST depict the **exact deity, temple, character, or action spoken in that beat**, explicitly specifying **authentic ancient Indian / South Asian facial features, traditional Vedic attire (dhoti, angavastram, brass kavach, rudraksha), and Indian stone architecture**. Use **bright sunlit/golden-amber cinematic film grading** (NOT neon oversaturated, NOT pitch black). Never include text, letters, or watermarks.
6. **High-CTR Titles (NO Template Repetition!):**
   - **AVOID overusing `"गुप्त रहस्य"`, `"गुप्त सच"`, `"वो सच जो कोई नहीं बताता"`** — use concrete conflict, emotional stakes, numbers, or direct story titles (e.g., `"रावण इंद्र से युद्ध क्यों हारा?"`, `"महिषासुर वध — पूरी कथा"`, `"ज्यादा चिंता करने वाले ये 4 बातें सुनें"`).
   - `seo_title`, `alt_title`, `title_c`:
     * For `shorts`: crisp complete pure Hindi/Devanagari question or paradox (`45–75` chars, optional `#Shorts` at end — NEVER chop mid-sentence!).
     * For `long_form`: Hindi story/conflict title + optional bilingual English search hook (`Hindi Hook | English Search Hook`, `<= 95` chars).
   - `thumbnail_headline`, `thumbnail_headline_b`, `thumbnail_headline_c`: 2-3 ULTRA-PUNCHY Hindi words each, never repeating the title verbatim.
   - `tags` & `seo_description_intro`: Include exact **Hindi + Hinglish + English** phrases Dharmik viewers search.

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
        c = genai.Client(api_key=k, http_options=types.HttpOptions(timeout=45_000))
        if primary is None or getattr(c, "_api_client", None) != getattr(primary, "_api_client", None):
            clients.append(c)
    return clients


def retry_call(fn, *args, retries: int = 3, base_delay: float = 3.0, **kwargs):
    for attempt in range(1, retries + 1):
        try:
            return fn(*args, **kwargs)
        except Exception as exc:
            msg = str(exc)
            if attempt == retries or "RESOURCE_EXHAUSTED" in msg or "429" in msg:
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
        "FORBIDDEN GENERIC PATTERNS: NEVER output textbook/documentary titles ending in "
        "'की उत्पत्ति का रहस्यमयी सच', 'का इतिहास', 'की पूरी कहानी', or 'का महत्व'. "
        "For long-form titles, ALWAYS use a sharp curiosity gap, specific conflict/question, or secret "
        "(e.g. 'क्यों...?', 'क्या सच में...?', 'जब ... ने ... किया: गुप्त सच!'). "
        f"{'Keep #Shorts at the end of seo_title and alt_title.' if is_short else 'Do NOT add #Shorts.'} "
        + (
            "SHORTS 0-2.5s SHOCK RULE: The VERY FIRST sentence of scene_1_narration MUST be a shocking "
            "7-10 word Hindi hook (paradox, forbidden rule, curse, terrifying consequence, or bold question) "
            "landing inside 2.5 seconds. STRICTLY BAN 'क्या आप जानते हैं', 'जानिए', 'आज हम जानेंगे', 'सुनिए', 'दोस्तों'. "
            if is_short
            else ""
        )
        + "Keep seo_title/alt_title under 62 chars, thumbnail_headline 2-3 punchy Hindi words, "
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

    nv_polish = call_nvidia_nim_text(
        f"{polish_prompt}\nReturn ONLY valid JSON with keys: seo_title, alt_title, thumbnail_headline, thumbnail_headline_b, scene_1_narration.",
        payload,
        temperature=0.65,
        json_mode=True,
    )
    if nv_polish:
        try:
            polished = HookPolish.model_validate_json(nv_polish)
            if polished.seo_title.strip() and polished.scene_1_narration.strip():
                blueprint.seo_title = polished.seo_title.strip()
                blueprint.alt_title = polished.alt_title.strip() or blueprint.alt_title
                blueprint.thumbnail_headline = polished.thumbnail_headline.strip() or blueprint.thumbnail_headline
                blueprint.thumbnail_headline_b = polished.thumbnail_headline_b.strip() or blueprint.thumbnail_headline_b
                blueprint.scenes[0].narration = polished.scene_1_narration.strip()
                print("[qa] 2-step CTR hook & Scene 1 retention polish applied via backup LLM.")
        except Exception as exc:
            print(f"[warn] Backup hook polish skipped ({exc})")
    return blueprint


def call_nvidia_nim_text(
    system_prompt: str,
    user_content: str,
    temperature: float = 0.2,
    json_mode: bool = True,
) -> Optional[str]:
    """Call free NVIDIA NIM (Llama-3.3-70B -> Nemotron-3.5) as a backup LLM when Gemini is overloaded."""
    nv_key = os.environ.get("NVIDIA_API_KEY", "").strip()
    if not nv_key:
        return None
    url = "https://integrate.api.nvidia.com/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {nv_key}",
        "Content-Type": "application/json",
    }
    for model_id in ("nvidia/nemotron-3.5-lightning-30b-a3b",):
        payload_dict: Dict[str, Any] = {
            "model": model_id,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
            "temperature": temperature,
            "max_tokens": 4096,
        }
        if json_mode:
            payload_dict["response_format"] = {"type": "json_object"}
        try:
            req = urllib.request.Request(
                url, data=json.dumps(payload_dict).encode("utf-8"), headers=headers, method="POST"
            )
            with urllib.request.urlopen(req, timeout=35) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            content = (((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
            # Strip optional markdown code fences if present
            if content.startswith("```"):
                content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content, flags=re.DOTALL).strip()
            if content:
                return content
        except Exception as exc:
            print(f"[warn] NVIDIA NIM ({model_id}) fallback failed ({exc})")
    # Final free fallback: Cloudflare Workers AI Llama-3.3-70B-Fast across configured CF accounts
    for suffix in ("", "_2", "_3"):
        cf_acc = os.environ.get(f"CF_ACCOUNT_ID{suffix}", "").strip()
        cf_tok = os.environ.get(f"CF_API_TOKEN{suffix}", "").strip()
        if not cf_acc or not cf_tok:
            continue
        try:
            cf_url = f"https://api.cloudflare.com/client/v4/accounts/{cf_acc}/ai/run/@cf/meta/llama-3.3-70b-instruct-fp8-fast"
            cf_body = {
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_content},
                ],
                "temperature": temperature,
                "max_tokens": 4096,
            }
            cf_req = urllib.request.Request(
                cf_url,
                data=json.dumps(cf_body).encode("utf-8"),
                headers={"Authorization": f"Bearer {cf_tok}", "Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(cf_req, timeout=60) as cf_resp:
                cf_data = json.loads(cf_resp.read().decode("utf-8"))
            cf_text = str((cf_data.get("result") or {}).get("response") or "").strip()
            if cf_text.startswith("```"):
                cf_text = re.sub(r"^```(?:json)?\s*|\s*```$", "", cf_text, flags=re.DOTALL).strip()
            if cf_text:
                print(f"[llm] Used Cloudflare Workers AI fallback (account{suffix or '_1'}).")
                return cf_text
        except Exception as exc:
            print(f"[warn] Cloudflare text fallback{suffix or '_1'} failed ({exc})")
    return None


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
                model="gemini-3.8-flash",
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

    nv_json = call_nvidia_nim_text(proof_prompt, payload, temperature=0.1, json_mode=True)
    if nv_json:
        try:
            checked = YouTubeBlueprint.model_validate_json(nv_json)
            if len(checked.scenes) == len(blueprint.scenes):
                print("[qa] Hindi spelling & spacing proofread pass completed (NVIDIA NIM).")
                return checked
        except Exception as exc:
            print(f"[warn] NVIDIA NIM proofread parse skipped ({exc})")
    return blueprint


MIN_LONG_AUDIO_SEC = 390.0  # 6:30 minimum for Long-Form
MAX_SHORT_AUDIO_SEC = 38.0  # 35-38s sweet spot for Shorts retention & >100% loop views


# Graphic/violent words that can trigger YouTube's automated Shorts safety classifier
_UNSAFE_TITLE_REPLACEMENTS = (
    ("सिर काटा", "शीश हरण किया"),
    ("गला काटा", "अंत किया"),
    ("टुकड़ों", "भागों"),
    ("टुकड़े", "भाग"),
    ("लाश", "देह"),
    ("हत्या", "संहार"),
    ("कत्ल", "संहार"),
    ("खून", "रक्त"),
    ("काटा", "अलग किया"),
)


def sanitize_safe_title(title: str) -> str:
    """Replace graphic/violent keywords with Puranic equivalents to avoid Shorts feed suppression."""
    cleaned = title
    for bad, safe in _UNSAFE_TITLE_REPLACEMENTS:
        cleaned = cleaned.replace(bad, safe)
    return re.sub(r"\s{2,}", " ", cleaned).strip()


def validate_pure_hindi_title(title: str, is_short: bool = False) -> str:
    """Shorts: crisp non-truncated Hindi (<=88 chars). Long-form: allows bilingual '| English Hook' (<=98 chars)."""
    raw = sanitize_safe_title(sanitize_hindi_text(title or ""))
    pipe_suffix = ""
    if not is_short and "|" in raw:
        left, right = raw.split("|", 1)
        cleaned = left.strip()
        right_clean = " ".join(right.split()).strip()
        if right_clean and len(right_clean) <= 44:
            pipe_suffix = f" | {right_clean}"
    else:
        cleaned = re.sub(r"\s*\|.*$", "", raw).strip()

    dangling = {
        "का", "की", "के", "में", "से", "को", "पर", "और", "एक", "था", "थी", "थे",
        "वो", "जो", "कौन", "सा", "सी", "गुप्त", "असली", "या", "तो", "ही", "भी",
    }

    def _smart_trim(text: str, limit: int) -> str:
        t = text.strip()
        if len(t) <= limit:
            return t
        for sep in ("? ", "! ", "। ", ": ", " — ", " - "):
            if sep in t:
                head = t.split(sep, 1)[0].strip()
                if sep in ("? ", "! "):
                    head += sep.strip()
                if 18 <= len(head) <= limit:
                    return head
        t = t[:limit].rsplit(" ", 1)[0].strip()
        parts = t.split()
        while len(parts) > 3 and parts[-1].rstrip("?!।,:-") in dangling:
            parts.pop()
        return " ".join(parts).strip()

    if is_short:
        cleaned = re.sub(r"\s*#shorts\b", "", cleaned, flags=re.IGNORECASE).strip()
        suffix = " #Shorts"
        max_base = 88 - len(suffix)
        return f"{_smart_trim(cleaned, max_base)}{suffix}".strip()

    if pipe_suffix and len(cleaned) + len(pipe_suffix) <= 98:
        return f"{cleaned}{pipe_suffix}".strip()
    if pipe_suffix:
        base_budget = 98 - len(pipe_suffix)
        if base_budget >= 28:
            return f"{_smart_trim(cleaned, base_budget)}{pipe_suffix}".strip()
    return _smart_trim(cleaned, 95)


def expand_long_form_blueprint(
    client: genai.Client, blueprint: YouTubeBlueprint, current_sec: float
) -> YouTubeBlueprint:
    """Expand middle scenes so Long-Form audio clears the 390s (6:30) floor."""
    prompt = (
        f"The current Hindi script only runs {current_sec:.0f}s, which is under the 390s (6:30) minimum. "
        "Expand the middle scenes (Scenes 2 to N-1) with deeper authentic Puranic storytelling, "
        "exact scripture citations (Purana, Skandha, Adhyaya), and mini open-loop bridges so total "
        "word count reaches 950-1,100 Hindi words (~6.5-7.5 min at 1.25x). Keep the exact same titles, scene count, and JSON schema."
    )
    for active_client in get_gemini_clients(client):
        for model_name in TEXT_MODELS:
            try:
                resp = active_client.models.generate_content(
                    model=model_name,
                    contents=blueprint.model_dump_json(),
                    config=types.GenerateContentConfig(
                        system_instruction=prompt,
                        temperature=0.5,
                        response_mime_type="application/json",
                        response_schema=YouTubeBlueprint,
                    ),
                )
                expanded = YouTubeBlueprint.model_validate_json(resp.text)
                if len(expanded.scenes) >= 3:
                    return proofread_hindi_blueprint(active_client, expanded)
            except Exception as exc:
                print(f"[warn] Long-form expansion skipped ({exc})")
    return blueprint


def trim_short_blueprint(
    client: genai.Client, blueprint: YouTubeBlueprint, current_sec: float
) -> YouTubeBlueprint:
    """Tighten Short narration to 85-105 Hindi words so audio stays <= 42s."""
    prompt = (
        f"The current Short narration runs {current_sec:.1f}s (> 42s limit). "
        "Tighten the narration across scenes to 85-105 punchy Hindi words total (32-38s spoken), "
        "keeping the 3s hook, core scripture fact, and 1-line full-video pointer. Preserve JSON schema."
    )
    for active_client in get_gemini_clients(client):
        try:
            resp = active_client.models.generate_content(
                model="gemini-3.5-flash",
                contents=blueprint.model_dump_json(),
                config=types.GenerateContentConfig(
                    system_instruction=prompt,
                    temperature=0.35,
                    response_mime_type="application/json",
                    response_schema=YouTubeBlueprint,
                ),
            )
            trimmed = YouTubeBlueprint.model_validate_json(resp.text)
            if len(trimmed.scenes) >= 3:
                return proofread_hindi_blueprint(active_client, trimmed)
        except Exception as exc:
            print(f"[warn] Short trim skipped ({exc})")
    return blueprint


def generate_video_blueprint(
    client: genai.Client,
    channel_niche: str,
    past_titles: List[str],
    seed_topic: str,
    scripture_sources: str = "",
    bridge_to_hook: str = "",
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
    trends_ctx = format_trends_for_prompt(get_google_trends_context())
    is_short = "format: shorts" in channel_niche.lower()

    payload = (
        f"<today_panchang>{panchang_ctx}</today_panchang>\n"
        f"<google_trends>{trends_ctx}</google_trends>\n"
        f"<channel_niche>{channel_niche}</channel_niche>\n"
        f"<scripture_sources>{scripture_sources}</scripture_sources>\n"
        f"<bridge_to_hook>{bridge_to_hook}</bridge_to_hook>\n"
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

                bp = retry_call(_call, retries=2)
                bp = sharpen_hook_and_title(active_client, bp)
                bp = proofread_hindi_blueprint(active_client, bp)
                bp.seo_title = validate_pure_hindi_title(bp.seo_title, is_short=is_short)
                bp.alt_title = validate_pure_hindi_title(bp.alt_title, is_short=is_short)
                bp.title_c = validate_pure_hindi_title(bp.title_c or bp.alt_title, is_short=is_short)
                return bp
            except Exception as exc:
                last_exc = exc
                print(f"[warn] Key#{c_idx} model {model_name} failed ({exc}); trying next fallback.")

    schema_hint = (
        f"{SYSTEM_PROMPT}\n\nSTRICT JSON SCHEMA (return ONLY valid JSON matching ALL required fields, "
        f"including >= 10 tags, key_takeaways, thumbnail_prompt, and >= 3 scenes):\n"
        f"{json.dumps(YouTubeBlueprint.model_json_schema(), ensure_ascii=False)}"
    )
    nv_bp_json = call_nvidia_nim_text(schema_hint, payload, temperature=0.55, json_mode=True)
    if nv_bp_json:
        try:
            bp = YouTubeBlueprint.model_validate_json(nv_bp_json)
            if bp.approved and len(bp.scenes) >= 3:
                bp = sharpen_hook_and_title(client, bp)
                bp.seo_title = validate_pure_hindi_title(bp.seo_title, is_short=is_short)
                bp.alt_title = validate_pure_hindi_title(bp.alt_title, is_short=is_short)
                bp.title_c = validate_pure_hindi_title(bp.title_c or bp.alt_title, is_short=is_short)
                print("[ok] Blueprint generated via NVIDIA NIM backup LLM (gemma-3-12b-it).")
                return bp
        except Exception as exc:
            print(f"[warn] NVIDIA NIM blueprint parse failed ({exc})")

    raise RuntimeError(f"All Gemini keys/models failed: {last_exc}")


# ==============================================================================
# 3. VISUALS, DEVANAGARI FONTS, BRIGHTNESS QA, THUMBNAILS & HINDI VOICEOVER
# ==============================================================================


def _image_mean_brightness(image_path: Path) -> float:
    with Image.open(image_path) as img:
        gray = img.convert("L")
        return float(ImageStat.Stat(gray).mean[0])


# Runtime quality diagnostics reset before each render & checked in pre_upload_seo_qa_gate
_RENDER_DIAGNOSTICS: Dict[str, Any] = {
    "wikimedia_hits": 0,
    "fallback_graphic_hits": 0,
    "reused_art_hits": 0,
    "font_fallback_hits": 0,
    "thumbnail_fallback_hits": 0,
    "veo_clips": 0,
}


def _reset_render_diagnostics() -> None:
    for k in _RENDER_DIAGNOSTICS:
        _RENDER_DIAGNOSTICS[k] = 0


_BANNED_OPENERS_RE = re.compile(
    r"^\s*(?:क्या\s+आप\s+जानते\s+हैं(?:\s+कि)?|आज\s+(?:हम|इस\s+वीडियो\s+में)\s+[^\।!?]*[\।!?]?|"
    r"नमस्कार[\s,!।]*|स्वागत\s+है[\s,!।]*|दोस्तों[\s,!।]*|सुनिए[\s,!।]*|जानिए(?:\s+आज)?[\s,!।]*)\s*",
    flags=re.UNICODE,
)


def strip_banned_hindi_openers(narration: str) -> str:
    """Hard code-level enforcement stripping stacked slow textbook lead-ins from Scene 1."""
    original = (narration or "").strip()
    cleaned = original
    for _ in range(5):
        nxt = _BANNED_OPENERS_RE.sub("", cleaned).strip()
        nxt = re.sub(r"^\s*कि\s+", "", nxt).strip()
        if nxt == cleaned:
            break
        cleaned = nxt
    if cleaned and cleaned != original:
        print(f"[qa] Stripped banned slow opener from Scene 1 -> '{cleaned[:60]}...'")
        return cleaned
    return original


def _check_overused_title_template(title: str) -> Optional[str]:
    """Warn/flag repetitive 'गुप्त रहस्य' / 'गुप्त सच' phrasing across recent uploads."""
    templates = ("गुप्त रहस्य", "गुप्त सच", "वो सच जो कोई नहीं बताता", "जो कोई नहीं जानता")
    hit = next((t for t in templates if t in (title or "")), None)
    if not hit:
        return None
    try:
        titles_p = Path("published_titles.json")
        if titles_p.exists():
            recent = json.loads(titles_p.read_text(encoding="utf-8"))[-5:]
            count = sum(1 for r in recent if any(t in str(r) for t in templates))
            if count >= 2:
                return f"Template '{hit}' already used in {count}/5 recent uploads"
    except Exception:
        pass
    return None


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
    _RENDER_DIAGNOSTICS["font_fallback_hits"] += 1
    print("[qa-ERROR] No Devanagari TTF font found; ImageFont.load_default() would emit tofu boxes!")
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


_EXHAUSTED_CF_ACCOUNTS: set[str] = set()


def get_cloudflare_accounts() -> List[Tuple[str, str]]:
    """Return configured (account_id, api_token) pairs for Cloudflare Workers AI failover."""
    pairs: List[Tuple[str, str]] = []
    for idx in ("", "_2", "_3"):
        acc = os.environ.get(f"CF_ACCOUNT_ID{idx}", "").strip()
        tok = os.environ.get(f"CF_API_TOKEN{idx}", "").strip()
        if acc and tok and acc not in _EXHAUSTED_CF_ACCOUNTS:
            pairs.append((acc, tok))
    return pairs


def generate_image_cloudflare(
    prompt: str,
    output_path: str,
    steps: int = 4,
    max_retries: int = 2,
    model: str = "@cf/black-forest-labs/flux-1-schnell",
) -> bool:
    """Generate an image via Cloudflare Workers AI with multi-account failover."""
    accounts = get_cloudflare_accounts()
    if not accounts:
        return False

    if "flux-1-schnell" in model:
        clamped_steps = max(1, min(int(steps), 4))
        payload_dict: Dict[str, Any] = {"prompt": prompt[:2048], "steps": clamped_steps}
    else:
        payload_dict = {"prompt": prompt[:2048]}
    payload = json.dumps(payload_dict).encode("utf-8")

    out_file = Path(output_path)
    for acc_idx, (cf_account_id, cf_api_token) in enumerate(accounts, start=1):
        url = (
            f"https://api.cloudflare.com/client/v4/accounts/{cf_account_id}"
            f"/ai/run/{model}"
        )
        headers = {
            "Authorization": f"Bearer {cf_api_token}",
            "Content-Type": "application/json",
        }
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
                if brightness < 24.0:
                    raise RuntimeError(f"Cloudflare image too dark ({brightness:.2f}/255 < 24.0)")
                return True
            except urllib.error.HTTPError as exc:
                if exc.code in (402, 429):
                    _EXHAUSTED_CF_ACCOUNTS.add(cf_account_id)
                    print(f"[warn] Cloudflare account #{acc_idx} quota exhausted (HTTP {exc.code}); failing over.")
                    break
                print(f"[warn] Cloudflare AI #{acc_idx} HTTP {exc.code} (attempt {attempt}/{max_retries}): {exc}")
            except Exception as exc:
                print(f"[warn] Cloudflare AI #{acc_idx} error (attempt {attempt}/{max_retries}): {exc}")

            if attempt < max_retries:
                time.sleep(2.0 * attempt)

    return False


def generate_image_cloudflare_hq(prompt: str, output_path: str) -> bool:
    """Try high-detail Cloudflare lucid-origin for thumbnails/hooks, falling back to flux-1-schnell."""
    if generate_image_cloudflare(
        prompt, output_path, max_retries=1, model="@cf/leonardo/lucid-origin"
    ):
        return True
    return generate_image_cloudflare(prompt, output_path)


_NVIDIA_IMG_EXHAUSTED = False


def try_generate_nvidia_image(
    prompt: str, output_path: Path, aspect_ratio: str = "16:9"
) -> bool:
    """NVIDIA NIM flux.1-dev endpoint was retired (HTTP 410 Gone); fast-skip to save runtime."""
    return False


_GEMINI_IMG_EXHAUSTED = False
_POLLINATIONS_EXHAUSTED = False
_USED_WIKIMEDIA_URLS: set[str] = set()


_DEITY_WIKIMEDIA_MAP: List[tuple[tuple[str, ...], str]] = [
    (("hanuman", "bajrangbali", "हनुमान", "अंजनेय", "बजरंगबली", "सुंदरकांड"), "Hanuman Ravi Varma painting"),
    (("shiva", "mahadev", "kailash", "shiv", "शिव", "महादेव", "कैलाश", "ज्योतिर्लिंग"), "Lord Shiva Kailash painting"),
    (("krishna", "gita", "dwarka", "कृष्ण", "गीता", "द्वारका"), "Krishna Ravi Varma painting"),
    (("rama", "ramayan", "ayodhya", "ravana", "sita", "राम", "रामायण", "रावण", "सीता"), "Ramayana Ravi Varma painting"),
    (("ashwatthama", "mahabharat", "arjuna", "karna", "अश्वत्थामा", "महाभारत", "अर्जुन", "कर्ण"), "Mahabharata Ravi Varma painting"),
    (("vishnu", "narayana", "garuda", "विष्णु", "नारायण", "गरुड़"), "Lord Vishnu Lakshmi painting"),
    (("durga", "kali", "lakshmi", "saraswati", "दुर्गा", "काली", "लक्ष्मी"), "Goddess Durga Ravi Varma painting"),
    (("ganesh", "ganesha", "गणेश"), "Ganesha Ravi Varma painting"),
]


def try_fetch_wikimedia_image(prompt: str, output_path: Path) -> bool:
    """Fetch a unique public-domain/CC Indian temple or mythology painting from Wikimedia Commons."""
    low_p = (prompt or "").lower()
    subject_queries: List[str] = []
    for tokens, wm_q in _DEITY_WIKIMEDIA_MAP:
        if any(tok in low_p for tok in tokens):
            subject_queries.append(wm_q)
            subject_queries.append(wm_q.replace("Ravi Varma ", ""))

    keywords = [
        w for w in re.sub(r"[^a-zA-Z0-9\s]", " ", prompt).split()
        if len(w) > 3 and w.lower() not in ("tight", "dramatic", "closeup", "close", "cinematic", "lighting", "background", "text", "golden", "painting", "digital")
    ][:4]
    primary_q = " ".join(keywords) if keywords else "ancient Indian Hindu temple"
    if "temple" not in primary_q.lower() and "india" not in primary_q.lower():
        primary_q = f"{primary_q} Hindu painting"

    queries = subject_queries + [
        primary_q,
        "Raja Ravi Varma Hindu painting",
        "Mahabharata painting",
        "Hindu deity painting",
        "ancient Indian Hindu temple architecture",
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
            rgb = img.convert("RGB")
            iw, ih = rgb.size
            # Crop bottom 9% to remove any corner watermark (e.g. pollinations.ai)
            cropped = rgb.crop((0, 0, iw, int(ih * 0.91)))
            resized = cropped.resize((w, h), Image.Resampling.LANCZOS)
            resized.save(output_path, format="PNG")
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


def _try_local_hero_art_fallback(prompt: str, fallback_title: str, output_path: Path, aspect_ratio: str) -> bool:
    """Reuse topic-matched high-res local mythological paintings instead of flat mandala placeholders."""
    blob = f"{prompt or ''} {fallback_title or ''}".lower()
    lt = Path("build_artifacts/viral_long_thumbs")
    jy = Path("build_artifacts/jyotirlinga_rudra_mysteries_20261208/short_1/scene_01_shot_01.png")
    candidates: List[tuple[tuple[str, ...], Path]] = [
        (("गरुड़", "यमराज", "मृत्यु", "आत्मा", "garud"), lt / "cngGNRDihp0_raw.png"),
        (("शिव", "महादेव", "महाकाल", "तांडव", "क्रोध", "shiva", "mahadev"), lt / "HE8wzTeFwZs_raw.png"),
        (("कैलाश", "केदारनाथ", "पर्वत", "kailash", "kedarnath"), lt / "wwZ88l6mj2c_raw.png"),
        (("ज्योतिर्लिंग", "शिवलिंग", "मंदिर", "jyotirlinga", "temple"), jy),
        (("सुदर्शन", "विष्णु", "sudarshan", "vishnu"), lt / "-whpftm0Knw_raw.png"),
        (("एकादशी", "वैकुंठ", "ekadashi", "vaikuntha"), lt / "bKDqPiFjkWI_raw.png"),
        (("हनुमान", "रामायण", "बजरंगबली", "hanuman"), Path("build_artifacts/rescue_xvBxZ4RF14/hanuman_custom_bg_A.png")),
        (("गणेश", "वेदव्यास", "ganesh"), lt / "3nocmVmwfco_raw.png"),
        (("जगन्नाथ", "रथ", "jagannath"), lt / "wateturWgWM_raw.png"),
        (("इन्द्रप्रस्थ", "किला", "indraprastha"), lt / "P9gCaJRaTpI_raw.png"),
        (("कृष्ण", "गीता", "कुरुक्षेत्र", "krishna", "gita"), lt / "N36x4S8Qo8s_raw.png"),
        (("जन्म", "मथुरा", "mathura"), lt / "TgFyZVi73Ns_raw.png"),
        (("पेड़", "अश्वत्थ", "tree"), lt / "hyqYdmOfSIE_raw.png"),
    ]
    picked = None
    for tokens, path in candidates:
        if any(t in blob for t in tokens) and path.exists():
            picked = path
            break
    if picked is None:
        fallback_pool = [p for _, p in candidates if p.exists()]
        if not fallback_pool:
            return False
        picked = fallback_pool[sum(ord(c) for c in blob) % len(fallback_pool)]

    try:
        tw, th = (1920, 1080) if aspect_ratio == "16:9" else (1080, 1920)
        with Image.open(picked) as raw:
            im = raw.convert("RGB")
            if picked.name == "hanuman_custom_bg_A.png":
                w, h = im.size
                im = im.crop((int(w * 0.46), 14, w, h - 14))
            cx = 0.35 + ((sum(ord(c) for c in (prompt or "")) % 30) / 100.0)
            cy = 0.32 + ((len(prompt or "") % 25) / 100.0)
            fitted = ImageOps.fit(im, (tw, th), method=Image.Resampling.LANCZOS, centering=(cx, cy))
            fitted.save(output_path, format="PNG")
        print(f"[art-fallback] Reused high-res local art {picked.name} -> {output_path.name}")
        return True
    except Exception:
        return False


def _enforce_indian_heritage_prompt(prompt: str) -> str:
    """Anchor every generated shot to authentic ancient Indian / South Asian visual heritage.

    Uses positive descriptors only (Flux-1-Schnell has no true negative-prompt parser, so
    naming excluded styles like East Asian/pagoda can inadvertently trigger them).
    """
    clean = " ".join((prompt or "").split()).strip()
    low = clean.lower()
    has_ethnicity = any(k in low for k in ("south asian", "indian", "vedic", "raja ravi varma", "hindu"))
    suffix_parts: List[str] = []
    if not has_ethnicity:
        suffix_parts.append("authentic ancient India, South Asian Indian features and attire")
    elif "south asian" not in low:
        suffix_parts.append("South Asian Indian features")
    if any(k in low for k in ("warrior", "sage", "king", "prince", "battle", "armor", "army", "soldier")):
        if "dhoti" not in low and "kavach" not in low and "angavastram" not in low:
            suffix_parts.append("traditional ancient Indian dhoti, angavastram, bronze kavach armor, rudraksha beads")
    if any(k in low for k in ("temple", "fort", "palace", "sanctum", "city", "ruins", "courtyard")):
        if "nagara" not in low and "dravidian" not in low and "sandstone" not in low and "deccan" not in low:
            suffix_parts.append("carved ancient Indian sandstone Nagara architecture")
    if not suffix_parts:
        return clean
    return f"{clean}, {', '.join(suffix_parts)}"


def generate_image_asset(
    client: genai.Client,
    prompt: str,
    output_path: Path,
    aspect_ratio: str = "16:9",
    fallback_title: str = "",
    high_quality: bool = False,
) -> Path:
    prompt = _enforce_indian_heritage_prompt(prompt)
    cf_ok = (
        generate_image_cloudflare_hq(prompt, str(output_path))
        if high_quality
        else generate_image_cloudflare(prompt, str(output_path))
    )
    if cf_ok:
        return output_path
    if try_generate_nvidia_image(prompt, output_path, aspect_ratio):
        return output_path
    if try_generate_gemini_image(client, prompt, output_path, aspect_ratio):
        return output_path
    # Never let low-quality Pollinations fallback produce hero thumbnails or vertical Shorts frames
    allow_wiki = os.environ.get("ALLOW_WIKIMEDIA_FALLBACK", "false").strip().lower() in ("1", "true", "yes")
    if not high_quality and aspect_ratio != "9:16" and try_generate_pollinations_image(prompt, output_path, aspect_ratio):
        return output_path
    if allow_wiki and not high_quality and aspect_ratio != "9:16" and try_fetch_wikimedia_image(prompt, output_path):
        _RENDER_DIAGNOSTICS["wikimedia_hits"] += 1
        return output_path
    if _try_local_hero_art_fallback(prompt, fallback_title, output_path, aspect_ratio):
        _RENDER_DIAGNOSTICS["reused_art_hits"] += 1
        if high_quality:
            _RENDER_DIAGNOSTICS["thumbnail_fallback_hits"] += 1
        return output_path
    _RENDER_DIAGNOSTICS["fallback_graphic_hits"] += 1
    if high_quality:
        _RENDER_DIAGNOSTICS["thumbnail_fallback_hits"] += 1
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
    accent_rgb: Tuple[int, int, int] = (255, 215, 40),
) -> Path:
    """
    Create a 1080x1920 9:16 Shorts opening hook frame WITHOUT hiding the deity/hero face:
    - Full-screen bright, filmic artwork from frame 1 (no dark rounded box across the center).
    - Soft lower-third gradient scrim + floating bold outlined Devanagari hook above Shorts UI.
    """
    target_w, target_h = 1080, 1920
    with Image.open(raw_image_path) as src:
        fitted = ImageOps.fit(
            src.convert("RGB"), (target_w, target_h), method=Image.Resampling.LANCZOS, centering=(0.5, 0.35)
        )
        fitted = ImageEnhance.Brightness(fitted).enhance(1.08)
        fitted = ImageEnhance.Color(fitted).enhance(1.08)
        fitted = ImageEnhance.Contrast(fitted).enhance(1.12)
        base = fitted.convert("RGBA")

    # Soft bottom-only scrim so center face/action stays 100% unobstructed from t=0.0s
    scrim = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
    scrim_start = int(target_h * 0.56)
    s_strip = Image.new("RGBA", (1, target_h - scrim_start))
    s_px = s_strip.load()
    span = float(max(1, target_h - scrim_start))
    for i in range(target_h - scrim_start):
        ratio = i / span
        alpha = int(205 * (ratio ** 1.35))
        s_px[0, i] = (6, 4, 12, alpha)
    scrim.paste(s_strip.resize((target_w, target_h - scrim_start), Image.Resampling.BILINEAR), (0, scrim_start))
    composed = Image.alpha_composite(base, scrim)
    draw = ImageDraw.Draw(composed)

    clean = " ".join(headline.split()) or "असली रहस्य"
    lines = textwrap.wrap(clean, width=12)[:2]
    font_sz = 112 if len(lines) == 1 else 96
    line_spacing = int(font_sz * 1.22)
    total_h = len(lines) * line_spacing
    y_cursor = int(target_h * 0.68) - total_h // 2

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
        tx = max(72, (target_w - tw) // 2)
        fill_col = (*accent_rgb, 255) if idx == len(lines) - 1 else (255, 255, 255, 255)
        draw.text((tx, y_cursor), line, font=head_font, fill=fill_col, stroke_width=8, stroke_fill=(8, 6, 14, 255))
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


_SCRIPTURE_CALLOUTS = (
    "श्रीमद्भगवद्गीता", "भगवद्गीता", "गरुड़ पुराण", "शिव पुराण", "विष्णु पुराण",
    "पद्म पुराण", "कल्कि पुराण", "गणेश पुराण", "स्कंद पुराण", "देवी भागवत",
    "श्रीमद्भागवत", "वाल्मीकि रामायण", "रामायण", "महाभारत", "अथर्ववेद", "ऋग्वेद", "मनुस्मृति",
)


def _estimate_word_timings_silence_aware(
    text: str,
    audio_path: Path,
    total_dur: float,
) -> List[tuple[float, float, str]]:
    """Align spoken Hindi words to real Gemini TTS speech segments via FFmpeg silencedetect."""
    words = [w for w in (text or "").split() if w.strip()]
    if not words or total_dur <= 0.05:
        return []
    try:
        proc = subprocess.run(
            [
                "ffmpeg", "-i", str(audio_path),
                "-af", "silencedetect=noise=-32dB:d=0.18",
                "-f", "null", "-",
            ],
            capture_output=True, text=True, timeout=15,
        )
        log = proc.stderr or ""
        silences: List[tuple[float, float]] = []
        s_start = None
        for ln in log.splitlines():
            m1 = re.search(r"silence_start:\s*([0-9.]+)", ln)
            m2 = re.search(r"silence_end:\s*([0-9.]+)", ln)
            if m1:
                s_start = float(m1.group(1))
            elif m2 and s_start is not None:
                silences.append((s_start, float(m2.group(1))))
                s_start = None
        if not silences:
            return _estimate_word_timings(text, total_dur)

        # Build non-silent speech windows
        windows: List[tuple[float, float]] = []
        cur = 0.0
        for st, en in silences:
            if st - cur >= 0.12:
                windows.append((cur, min(total_dur, st)))
            cur = max(cur, en)
        if total_dur - cur >= 0.12:
            windows.append((cur, total_dur))
        if not windows:
            return _estimate_word_timings(text, total_dur)

        total_speech = sum(b - a for a, b in windows)
        char_weights = [max(1, len(w)) for w in words]
        total_w = float(sum(char_weights))
        out: List[tuple[float, float, str]] = []
        speech_cursor = 0.0

        def _map_to_real(speech_t: float) -> float:
            rem = max(0.0, min(total_speech, speech_t))
            for a, b in windows:
                seg = b - a
                if rem <= seg:
                    return a + rem
                rem -= seg
            return windows[-1][1]

        for w, cw in zip(words, char_weights):
            seg_len = total_speech * (cw / total_w)
            t0 = _map_to_real(speech_cursor)
            t1 = _map_to_real(speech_cursor + seg_len)
            out.append((t0, max(t0 + 0.06, t1), w))
            speech_cursor += seg_len
        return out
    except Exception:
        return _estimate_word_timings(text, total_dur)


def build_ass_subtitles(
    word_events: List[tuple[float, float, str]],
    ass_path: Path,
    width: int,
    height: int,
    words_per_chunk: int = 3,
) -> Path:
    """
    Modern viral Devanagari ASS subtitles:
    - Shorts: raised safe zone (MarginV=430) above YouTube Shorts UI chrome.
    - Bold 2-3 word pop-in phrases (\\fscx108\\fscy108 punch) with gold highlights on numbers & power words.
    - Automatic top-center scripture authority pill whenever a Granth/Purana is spoken.
    """
    is_landscape = width >= 1920
    font_size = 60 if is_landscape else 88
    margin_v = 84 if is_landscape else 470
    pill_size = 34 if is_landscape else 42
    pill_y = 66 if is_landscape else 180
    font_name = _ass_font_name()
    chunk_sz = 4 if is_landscape else min(words_per_chunk, 3)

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
        f"Style: Default,{font_name},{font_size},&H00FFFFFF,&H0000E6FF,&H0008060E,&HA0000000,"
        f"-1,0,0,0,100,100,0,0,1,5.2,2.6,2,72,72,{margin_v},1\n"
        f"Style: Callout,{font_name},{pill_size},&H0000E6FF,&H0000E6FF,&H000B0B14,&HCC0B0B14,"
        f"-1,0,0,0,100,100,0,0,3,10.0,0.0,8,60,60,{pill_y},1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )

    highlight_kw = ("क्यों", "कैसे", "सच", "रहस्य", "गुप्त", "श्राप", "वरदान", "चौंकाने", "क्रोध", "भयानक", "मृत्यु", "अमर", "अस्त्र", "चक्र")
    lines = [header]
    shown_callouts: set[str] = set()

    for i in range(0, len(word_events), chunk_sz):
        chunk = word_events[i : i + chunk_sz]
        if not chunk:
            continue
        start = chunk[0][0]
        end = max(chunk[-1][1], start + 0.32)
        styled_words: List[str] = []
        raw_phrase = " ".join(wt.strip() for _, _, wt in chunk)
        for _, _, wt in chunk:
            cw = wt.replace("\n", " ").replace("{", "").replace("}", "").strip()
            if not cw:
                continue
            if any(ch.isdigit() for ch in cw) or any(hk in cw for hk in highlight_kw):
                styled_words.append(f"{{\\c&H0000E6FF&}}{cw}{{\\c&H00FFFFFF&}}")
            else:
                styled_words.append(cw)
        if styled_words:
            pop_fx = r"{\fscx110\fscy110\t(0,95,\fscx100\fscy100)}"
            lines.append(
                f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},Default,,0,0,0,,{pop_fx}{' '.join(styled_words)}\n"
            )
        # Pop-in top-center scripture citation pill (check sliding 2-chunk window so split names match!)
        next_chunk = word_events[i + chunk_sz : i + chunk_sz * 2]
        window_phrase = (raw_phrase + " " + " ".join(wt.strip() for _, _, wt in next_chunk)).strip()
        for sc_name in _SCRIPTURE_CALLOUTS:
            if sc_name in window_phrase and sc_name not in shown_callouts:
                shown_callouts.add(sc_name)
                c_end = min(end + 2.8, start + 3.4)
                fx_in = r"{\fad(180,260)\pos(" + f"{width // 2},{pill_y}" + r")}"
                lines.append(
                    f"Dialogue: 2,{_ass_time(start)},{_ass_time(c_end)},Callout,,0,0,0,,{fx_in}  {sc_name}  \n"
                )
                break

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


GEMINI_TTS_SHORTS_VOICE = "voice_cwjn1edpzh3y"  # 'Sanatan Fresh Energetic' (29yo crisp hi-IN host for Shorts)
GEMINI_TTS_LONG_VOICE = "voice_gzl2mpfuwjma"    # 'Sanatan Fresh Smooth' (34yo warm hi-IN documentary host for Long-form)
DEFAULT_GEMINI_TTS_VOICE = GEMINI_TTS_SHORTS_VOICE
GEMINI_TTS_MODELS = ("gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts")


def _classify_hindi_director_style(text: str) -> str:
    """Return dynamic acting direction for Gemini 3.8 Flash TTS based on scene emotional beat."""
    s = (text or "").strip()
    dark_kw = ("श्राप", "भयानक", "कलयुग", "प्रलय", "क्रोध", "मृत्यु", "अंधकार", "खून", "दंड", "वध", "असुर", "काँप", "चीर", "विष")
    sacred_kw = ("ॐ", "श्लोक", "महादेव", "हनुमान", "श्रीराम", "श्रीकृष्ण", "भगवान", "वरदान", "मोक्ष", "पुराण", "मंत्र", "दिव्य")
    hook_kw = ("क्यों", "कैसे", "क्या आप", "सोचिए", "हैरान", "रहस्य", "आखिर", "दंग", "99%")
    twist_kw = ("लेकिन", "परंतु", "तभी", "अचानक", "असली सच", "चौंकाने")

    base = (
        "Perform as an intensely captivating, resonant North Indian Hindi mythology documentary "
        "narrator like a blockbuster cinema trailer voiceover. Rich warm baritone, crisp Devanagari "
        "diction, natural breaths, zero monotone newsreader tone. "
    )
    if '"' in s or "“" in s or "”" in s:
        return base + "Deliver the quoted dialogue with theatrical commanding authority and emotion."
    if any(k in s for k in dark_kw):
        return base + "Drop into a deeper, ominous, suspenseful register with heavy dramatic gravity and tense pauses."
    if any(k in s for k in twist_kw):
        return base + "Build sharp anticipation, pause briefly before the reveal, then land the twist with powerful conviction."
    if "?" in s or "!" in s or any(k in s for k in hook_kw):
        return base + "Deliver with gripping intrigue, brisk rising energy on the question, and urgent scroll-stopping intensity."
    if any(k in s for k in sacred_kw):
        return base + "Speak with profound reverence, luminous warmth, awe, and steady majestic pacing."
    return base + "Maintain lively, confident storytelling rhythm with expressive pitch variation on key words."


def _master_voiceover_studio(audio_path: Path, target_lufs: float = -12.0) -> None:
    """
    Studio Hindi voice mastering:
    - Trim dead pauses >0.25s (drops silence from ~10.8% down to <2% for modern pacing).
    - Warm presence EQ + dynamic compression + punchy YouTube loudness (-11.5 Long / -12.5 Short).
    """
    tmp_out = audio_path.with_suffix(".mastered.mp3")
    af = (
        "silenceremove=start_periods=1:start_threshold=-42dB:start_silence=0.06:"
        "stop_periods=-1:stop_duration=0.28:stop_threshold=-40dB:stop_silence=0.14,"
        "highpass=f=85,"
        "equalizer=f=160:t=q:w=1.2:g=1.6,"
        "equalizer=f=3400:t=q:w=1.3:g=2.8,"
        "equalizer=f=8200:t=q:w=1.0:g=1.8,"
        "acompressor=threshold=-19dB:ratio=3.0:attack=5:release=75:makeup=2.5,"
        f"loudnorm=I={target_lufs:.1f}:TP=-1.0:LRA=7"
    )
    try:
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(audio_path),
                "-af", af,
                "-ar", "44100", "-ac", "2",
                "-c:a", "libmp3lame", "-b:a", "192k",
                str(tmp_out),
            ],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        if tmp_out.exists() and tmp_out.stat().st_size > 2000:
            tmp_out.replace(audio_path)
    except Exception as exc:
        print(f"[warn] Studio voice mastering skipped: {exc}")
        if tmp_out.exists():
            tmp_out.unlink(missing_ok=True)


# Twin project-scoped voices so GEMINI_API_KEY (#1) & GEMINI_API_KEY_2 (#2) match seamlessly on failover
_GEMINI_VOICE_TWINS = {
    "voice_cwjn1edpzh3y": "voice_yy78peh1x7ey",  # Shorts twin on Key #2
    "voice_gzl2mpfuwjma": "voice_4zhu0p7wyk6j",  # Long-form twin on Key #2
}
_GEMINI_VOICE_TWINS_REVERSE = {v: k for k, v in _GEMINI_VOICE_TWINS.items()}
_GEMINI_VOICE_404_CACHE: set[Tuple[str, str]] = set()
_LAST_GEMINI_TTS_TS = 0.0


def _synthesize_gemini_tts(
    text: str,
    audio_path: Path,
    voice_id: Optional[str] = None,
) -> Optional[str]:
    """
    Synthesize expressive cinema-grade Hindi narration via Gemini 3.8 Flash TTS.
    - Uses matching twin voice IDs across Key #1 and Key #2 (prevents 404 voice swaps).
    - Spaces consecutive calls >= 1.5s apart & backs off cleanly on 429/503.
    - Returns the actual `used_voice_id` on success (or None on failure) so callers
      lock the exact same voice across every scene in a video.
    """
    global _LAST_GEMINI_TTS_TS
    keys = get_gemini_keys()
    if not keys:
        return None
    chosen_voice = (voice_id or os.environ.get("GEMINI_TTS_VOICE_ID", "").strip() or DEFAULT_GEMINI_TTS_VOICE)
    style_dir = _classify_hindi_director_style(text)
    raw_wav = audio_path.with_suffix(".gtts_raw.wav")

    # Pass 1: try the primary requested custom voice across ALL keys FIRST (immune to key order).
    # Pass 2: try its project twin (forward or reverse) across ALL keys.
    # Pass 3: only if no custom voice works on any key, fall back to preset voices.
    custom_candidates: List[str] = [chosen_voice]
    twin_voice = _GEMINI_VOICE_TWINS.get(chosen_voice) or _GEMINI_VOICE_TWINS_REVERSE.get(chosen_voice)
    if twin_voice and twin_voice not in custom_candidates:
        custom_candidates.append(twin_voice)

    attempts_plan: List[Tuple[int, str, str]] = []
    for c_voice in custom_candidates:
        tier = "custom" if c_voice == chosen_voice else "custom_twin"
        for key_idx in range(len(keys)):
            attempts_plan.append((key_idx, c_voice, tier))
    for fb in ("hi-in-storyteller-1", "Charon"):
        if fb not in custom_candidates:
            for key_idx in range(len(keys)):
                attempts_plan.append((key_idx, fb, "fallback"))

    for key_idx, v_id, tier in attempts_plan:
        api_key = keys[key_idx]
        cache_key = (api_key[-6:], v_id)
        if cache_key in _GEMINI_VOICE_404_CACHE:
            continue
        for model_name in GEMINI_TTS_MODELS:
            if cache_key in _GEMINI_VOICE_404_CACHE:
                break
            for attempt in range(3):
                # Gentle pacing to avoid RPM burst rate limits on multi-scene Long-form
                elapsed = time.time() - _LAST_GEMINI_TTS_TS
                if elapsed < 1.5:
                    time.sleep(1.5 - elapsed)
                payload = {
                    "model": model_name,
                    "input": [{
                        "type": "user_input",
                        "content": [{
                            "type": "text",
                            "text": (text or "").strip(),
                            "annotations": [{"type": "speech_metadata", "style": style_dir}],
                        }],
                    }],
                    "response_format": {"type": "audio"},
                    "generation_config": {"speech_config": [{"voice": v_id}]},
                }
                req = urllib.request.Request(
                    "https://generativelanguage.googleapis.com/v1beta/interactions",
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                    method="POST",
                )
                try:
                    _LAST_GEMINI_TTS_TS = time.time()
                    with urllib.request.urlopen(req, timeout=55) as resp:
                        data = json.loads(resp.read().decode("utf-8"))
                    audio_b64 = None
                    for st in data.get("steps", []):
                        if st.get("type") == "model_output":
                            for c in st.get("content", []):
                                if c.get("type") == "audio" and c.get("data"):
                                    audio_b64 = c["data"]
                    if not audio_b64:
                        break
                    raw_wav.write_bytes(base64.b64decode(audio_b64))
                    subprocess.run(
                        [
                            "ffmpeg", "-y", "-i", str(raw_wav),
                            "-ar", "44100", "-ac", "2",
                            "-c:a", "libmp3lame", "-b:a", "192k",
                            str(audio_path),
                        ],
                        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    )
                    raw_wav.unlink(missing_ok=True)
                    if audio_path.exists() and audio_path.stat().st_size > 2000:
                        _master_voiceover_studio(audio_path)
                        print(f"[tts:gemini] Expressive narration ready (key#{key_idx+1}, {model_name}, voice={v_id}, tier={tier})")
                        return v_id
                    break
                except urllib.error.HTTPError as exc:
                    if exc.code in (429, 503):
                        wait_s = 3.0 * (2 ** attempt)
                        if attempt < 2:
                            print(f"[warn] Gemini TTS key#{key_idx+1} {model_name} HTTP {exc.code}; backing off {wait_s:.0f}s.")
                            time.sleep(wait_s)
                            continue
                        print(f"[warn] Gemini TTS key#{key_idx+1} {model_name} exhausted ({exc.code}); failing over.")
                        break
                    if exc.code == 404:
                        _GEMINI_VOICE_404_CACHE.add(cache_key)
                        print(f"[warn] Gemini TTS key#{key_idx+1} {model_name}/{v_id} returned HTTP 404 (cached; voice not accessible on this key).")
                        break
                    print(f"[warn] Gemini TTS key#{key_idx+1} {model_name}/{v_id} HTTP {exc.code}; trying next.")
                    break
                except Exception as exc:
                    print(f"[warn] Gemini TTS key#{key_idx+1} {model_name}/{v_id} skipped: {exc}")
                    break
                finally:
                    if raw_wav.exists():
                        raw_wav.unlink(missing_ok=True)
    return None


def _classify_hindi_emotion(sentence: str, base_rate: str, base_pitch: str) -> Tuple[str, str, float]:
    """Choose bold expressive rate, pitch, and post-sentence pause for edge-tts fallback."""
    s = sentence.strip()
    dark_kw = ("श्राप", "भयानक", "कलयुग", "प्रलय", "क्रोध", "मृत्यु", "अंधकार", "खून", "दंड", "वध", "असुर")
    sacred_kw = ("ॐ", "श्लोक", "महादेव", "हनुमान", "श्रीराम", "भगवान", "वरदान", "मोक्ष", "पुराण", "मंत्र")
    hook_kw = ("क्यों", "कैसे", "क्या आप", "सोचिए", "हैरान", "रहस्य", "आखिर")

    if '"' in s or "“" in s or "”" in s:
        return "+14%", "+5Hz", 0.24
    if any(k in s for k in dark_kw):
        return "-7%", "-7Hz", 0.36
    if "?" in s or "!" in s or any(k in s for k in hook_kw):
        return "+11%", "+5Hz", 0.28
    if any(k in s for k in sacred_kw):
        return "-3%", "-3Hz", 0.24
    return "+8%", "+1Hz", 0.20


def _synthesize_emotional_edge(
    text: str,
    audio_path: Path,
    voice: str,
    base_rate: str = "+2%",
    base_pitch: str = "+0Hz",
) -> List[tuple[float, float, str]]:
    """Synthesize Hindi narration beat-by-beat with emotional prosody & natural breath pauses."""
    raw_parts = re.split(r"(?<=[।?!.])\s+", (text or "").strip())
    sentences = [p.strip() for p in raw_parts if p.strip()]
    if len(sentences) <= 1:
        r, p, _ = _classify_hindi_emotion(text, base_rate, base_pitch)
        return asyncio.run(_synthesize_with_timings(text, audio_path, voice, rate=r, pitch=p))

    work_dir = audio_path.parent
    stem = audio_path.stem
    seg_files: List[Path] = []
    all_events: List[tuple[float, float, str]] = []
    cursor = 0.0
    filter_inputs: List[str] = []
    filter_parts: List[str] = []

    try:
        for idx, sent in enumerate(sentences):
            seg_mp3 = work_dir / f"{stem}_beat_{idx:02d}.mp3"
            r, p, pause_s = _classify_hindi_emotion(sent, base_rate, base_pitch)
            ev = asyncio.run(_synthesize_with_timings(sent, seg_mp3, voice, rate=r, pitch=p))
            seg_dur = get_audio_duration(seg_mp3)
            if not ev:
                ev = _estimate_word_timings(sent, seg_dur)
            for ws, we, wt in ev:
                all_events.append((cursor + ws, cursor + we, wt))
            seg_files.append(seg_mp3)
            filter_inputs.extend(["-i", str(seg_mp3)])
            filter_parts.append(f"[{idx}:a]aresample=44100,aformat=channel_layouts=stereo,apad=pad_dur={pause_s:.2f}[s{idx}]")
            cursor += seg_dur + pause_s

        n_seg = len(seg_files)
        concat_tags = "".join(f"[s{i}]" for i in range(n_seg))
        filter_parts.append(f"{concat_tags}concat=n={n_seg}:v=0:a=1[outa]")
        subprocess.run(
            [
                "ffmpeg", "-y", *filter_inputs,
                "-filter_complex", ";".join(filter_parts),
                "-map", "[outa]", "-c:a", "libmp3lame", "-b:a", "192k", str(audio_path),
            ],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        return all_events
    finally:
        for sf in seg_files:
            if sf.exists():
                sf.unlink(missing_ok=True)


def synthesize_voiceover(
    text: str,
    audio_path: Path,
    preferred_voice: str = "hi-IN-MadhurNeural",
    locked_voice: Optional[str] = None,
    rate: str = "+8%",
    pitch: str = "+1Hz",
    is_short: bool = False,
) -> Tuple[List[tuple[float, float, str]], str]:
    """
    Synthesize captivating Hindi cinema-style voiceover:
    1. Gemini 3.8 Flash TTS dual-voice combo:
       - Shorts: 'Sanatan Fresh Energetic' (voice_cwjn1edpzh3y)
       - Long-form: 'Sanatan Fresh Smooth' (voice_gzl2mpfuwjma)
    2. ElevenLabs eleven_multilingual_v2 (only when a non-default voice is set).
    3. Expressive beat-by-beat edge-tts + studio mastering fallback.
    4. Energetic gTTS fallback.
    """
    el_key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
    el_voice = os.environ.get("ELEVENLABS_VOICE_ID", "").strip()
    default_for_fmt = GEMINI_TTS_SHORTS_VOICE if is_short else GEMINI_TTS_LONG_VOICE
    gemini_tts_voice = os.environ.get("GEMINI_TTS_VOICE_ID", "").strip() or default_for_fmt

    # Keep voice consistent across scenes in a single video
    if locked_voice is not None:
        if locked_voice.startswith("gemini_tts:"):
            v_id = locked_voice.split(":", 1)[1] or gemini_tts_voice
            used_v = _synthesize_gemini_tts(text, audio_path, voice_id=v_id)
            if used_v:
                return _estimate_word_timings_silence_aware(text, audio_path, get_audio_duration(audio_path)), f"gemini_tts:{used_v}"
            print(f"[warn] Locked Gemini TTS ({v_id}) failed mid-video; falling back to emotional edge-tts.")
            locked_voice = preferred_voice
        if locked_voice == "elevenlabs" and el_key and el_voice:
            try:
                retry_call(lambda: _synthesize_elevenlabs(text, audio_path, el_key, el_voice), retries=2, base_delay=2.0)
                _master_voiceover_studio(audio_path)
                return _estimate_word_timings(text, get_audio_duration(audio_path)), "elevenlabs"
            except Exception as exc:
                print(f"[warn] ElevenLabs TTS failed mid-video ({exc}); falling back to edge-tts.")
                locked_voice = preferred_voice
        if locked_voice == "gtts":
            if gTTS is None:
                raise RuntimeError("gTTS is not installed and primary TTS voices failed.")
            gTTS(text=text, lang="hi").save(str(audio_path))
            _boost_gtts_energy(audio_path)
            _master_voiceover_studio(audio_path)
            return _estimate_word_timings(text, get_audio_duration(audio_path)), "gtts"
        try:
            events = retry_call(
                lambda: _synthesize_emotional_edge(
                    text, audio_path, locked_voice, base_rate=rate, base_pitch=pitch
                ),
                retries=3,
                base_delay=2.0,
            )
            _master_voiceover_studio(audio_path)
            if not events:
                events = _estimate_word_timings(text, get_audio_duration(audio_path))
            return events, locked_voice
        except Exception as exc:
            print(f"[warn] Locked voice {locked_voice} failed ({exc}); trying single-pass / gTTS fallback.")
            try:
                events = retry_call(
                    lambda: asyncio.run(
                        _synthesize_with_timings(text, audio_path, locked_voice, rate=rate, pitch=pitch)
                    ),
                    retries=2,
                    base_delay=3.0,
                )
                _master_voiceover_studio(audio_path)
                if not events:
                    events = _estimate_word_timings(text, get_audio_duration(audio_path))
                return events, locked_voice
            except Exception:
                if gTTS is None:
                    raise
                gTTS(text=text, lang="hi").save(str(audio_path))
                _boost_gtts_energy(audio_path)
                _master_voiceover_studio(audio_path)
                return _estimate_word_timings(text, get_audio_duration(audio_path)), "gtts"

    # #1 Primary: Gemini 3.8 Flash TTS with custom-designed Hindi cinema narrator
    used_gemini_v = _synthesize_gemini_tts(text, audio_path, voice_id=gemini_tts_voice)
    if used_gemini_v:
        return _estimate_word_timings_silence_aware(text, audio_path, get_audio_duration(audio_path)), f"gemini_tts:{used_gemini_v}"

    # #2 Secondary: ElevenLabs only when a non-default voice is configured
    if el_key and el_voice and el_voice != "JBFqnCBsd6RMkjVDRZzb":
        try:
            retry_call(lambda: _synthesize_elevenlabs(text, audio_path, el_key, el_voice), retries=2, base_delay=2.0)
            _master_voiceover_studio(audio_path)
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
                lambda v=candidate: _synthesize_emotional_edge(
                    text, audio_path, v, base_rate=rate, base_pitch=pitch
                ),
                retries=3,
                base_delay=2.0,
            )
            _master_voiceover_studio(audio_path)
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
    _master_voiceover_studio(audio_path)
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

    # Filmic cinema color grade (avoid muddy darks & neon orange oversaturation)
    if shot_global_idx == 0:
        grade_filter = "colorbalance=rs=0.02:gs=0.01:bs=-0.02,eq=contrast=1.08:saturation=1.06:brightness=0.05"
    else:
        grade_filter = "colorbalance=rs=0.01:gs=0.00:bs=-0.01,eq=contrast=1.06:saturation=1.04:brightness=0.04"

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
    xfade_dur: float = 0.22,
) -> None:
    """Joins shot clips with snappy cinematic FFmpeg xfade impact transitions (falls back to concat)."""
    if len(shot_clips) <= 1 or render_shot_duration <= xfade_dur * 2:
        shot_list = output_path.with_suffix(".shots.txt")
        shot_list.write_text("\n".join(f"file '{p.resolve()}'" for p in shot_clips))
        subprocess.run(
            ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(shot_list), "-c", "copy", str(output_path)],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        return

    transitions = ["fadewhite", "smoothleft", "zoomin", "smoothright", "fade"]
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


def _build_end_screen_slate(width: int, height: int, out_png: Path) -> Path:
    """Create a transparent 1920x1080 End Screen overlay with right-side card border, arrow, and Hindi CTA."""
    slate = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(slate)
    # Subtle left-to-right dim vignette
    draw.rectangle([0, 0, width, height], fill=(10, 5, 20, 125))
    # YouTube standard right-side End Screen card slot (1280x720 scaled to 1920x1080: ~1160..1780, 290..640)
    cx0, cy0 = int(width * 0.60), int(height * 0.27)
    cx1, cy1 = int(width * 0.93), int(height * 0.60)
    draw.rounded_rectangle(
        [cx0, cy0, cx1, cy1],
        radius=24,
        fill=(18, 10, 32, 90),
        outline=(255, 215, 0, 255),
        width=8,
    )
    # Glowing pointing arrow from left CTA toward the End Screen card
    ax0, ay0 = int(width * 0.44), int(height * 0.43)
    ax1, ay1 = cx0 - 28, int(height * 0.43)
    draw.line([(ax0, ay0), (ax1, ay1)], fill=(255, 215, 0, 255), width=10)
    draw.polygon(
        [(ax1 + 18, ay1), (ax1 - 22, ay1 - 20), (ax1 - 22, ay1 + 20)],
        fill=(255, 215, 0, 255),
    )

    bg_tmp = out_png.with_suffix(".slate_bg.png")
    slate.save(bg_tmp, format="PNG")
    # Render HarfBuzz-shaped Hindi label on the left side of the card
    if not _render_ass_overlay(
        bg_tmp,
        ["अगला रहस्य", "यहाँ देखें 👉"],
        out_png,
        width,
        height,
        font_size=76 if width >= 1920 else 54,
        line_spacing=96,
        y_start=int(height * 0.34),
        x_pos=int(width * 0.10),
        accent_rgb=(255, 215, 0),
        centered=False,
    ):
        slate.save(out_png, format="PNG")
    if bg_tmp.exists():
        bg_tmp.unlink(missing_ok=True)
    return out_png


def render_video(
    client: genai.Client,
    blueprint: YouTubeBlueprint,
    work_dir: Path,
    aspect_ratio: str = "16:9",
    voice: str = "hi-IN-MadhurNeural",
    thumb_prefix: str = "long",
) -> tuple[Path, Path, List[tuple[str, str]]]:
    work_dir.mkdir(parents=True, exist_ok=True)
    _reset_render_diagnostics()
    if not blueprint.approved or not blueprint.scenes:
        raise RuntimeError(
            f"Refusing to render unapproved/empty blueprint: approved={blueprint.approved}, "
            f"scenes={len(blueprint.scenes or [])}, title='{blueprint.seo_title}'"
        )
    # Hard code-level hook enforcement: strip banned slow textbook openers from Scene 1
    blueprint.scenes[0].narration = strip_banned_hindi_openers(blueprint.scenes[0].narration)
    sfx_pack = ensure_sfx_pack(Path("assets/sfx"))
    is_short = aspect_ratio != "16:9"
    target_lufs = -12.5 if is_short else -11.5

    def _img_gen_cb(prompt_txt: str, out_p: Path, ratio: str) -> Path:
        return generate_image_asset(
            client, prompt_txt, out_p, ratio, fallback_title=blueprint.seo_title, high_quality=True
        )

    if is_short:
        short_thumb_title = (
            re.sub(r"\s*#shorts\b", "", blueprint.seo_title or "", flags=re.IGNORECASE).strip()
            or blueprint.thumbnail_headline
        )
        short_thumb_hook = (
            (blueprint.thumbnail_headline or "").strip()
            or short_thumb_title
        )
        thumb_a = generate_short_thumbnail(
            _img_gen_cb,
            blueprint.thumbnail_prompt or blueprint.seo_title,
            short_thumb_hook,
            work_dir / "short_thumb.jpg",
            subject_hint=short_thumb_title,
        )
        shorts_hook_path: Optional[Path] = create_shorts_hook_frame(
            work_dir / "short_thumb.raw.png",
            short_thumb_hook,
            work_dir / "shorts_hook.png",
        )
    else:
        thumb_a, _thumb_b, _thumb_c = generate_long_ab_thumbnails(
            _img_gen_cb,
            blueprint.seo_title,
            blueprint.thumbnail_headline,
            blueprint.thumbnail_headline_b,
            blueprint.thumbnail_headline_c or blueprint.thumbnail_headline_b,
            work_dir,
            prefix=thumb_prefix,
            thumbnail_prompt=blueprint.thumbnail_prompt or "",
        )
        shorts_hook_path = None

    # Phase 2: Pre-synthesize TTS across all scenes & enforce hard ffprobe duration guards
    def _synth_all_scenes(bp: YouTubeBlueprint) -> Tuple[List[Dict[str, Any]], float]:
        nonlocal voice
        total_sc = max(1, len(bp.scenes))
        locked_v: Optional[str] = None
        items: List[Dict[str, Any]] = []
        tot_sec = 0.0
        for sc in bp.scenes:
            idx = sc.scene_number
            aud_p = work_dir / f"scene_{idx:02d}.mp3"
            if is_short:
                s_rate = "+25%"
                s_pitch = "-4Hz"
            else:
                s_rate = "+25%"
                s_pitch = "-2Hz" if idx in (1, total_sc) else "-3Hz"
            w_events, locked_v = synthesize_voiceover(
                sc.narration,
                aud_p,
                preferred_voice=voice,
                locked_voice=locked_v,
                rate=s_rate,
                pitch=s_pitch,
                is_short=is_short,
            )
            tail = 0.35 if (is_short and idx == total_sc) else (0.04 if is_short else 0.08)
            s_dur = get_audio_duration(aud_p) + tail
            tot_sec += s_dur
            items.append({"scene": sc, "aud_path": aud_p, "word_events": w_events, "duration": s_dur})
        return items, tot_sec

    synth_items, total_audio_sec = _synth_all_scenes(blueprint)
    if not is_short and total_audio_sec < MIN_LONG_AUDIO_SEC:
        print(f"[guard] Long-Form audio {total_audio_sec:.1f}s < {MIN_LONG_AUDIO_SEC:.0f}s; expanding script...")
        blueprint = expand_long_form_blueprint(client, blueprint, total_audio_sec)
        synth_items, total_audio_sec = _synth_all_scenes(blueprint)
        print(f"[guard] Post-expansion Long-Form audio: {total_audio_sec:.1f}s")
    elif is_short and total_audio_sec > MAX_SHORT_AUDIO_SEC:
        print(f"[guard] Short audio {total_audio_sec:.1f}s > {MAX_SHORT_AUDIO_SEC:.0f}s; trimming script...")
        blueprint = trim_short_blueprint(client, blueprint, total_audio_sec)
        synth_items, total_audio_sec = _synth_all_scenes(blueprint)
        print(f"[guard] Post-trim Short audio: {total_audio_sec:.1f}s")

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
    total_scenes = max(1, len(blueprint.scenes))
    font_arg = _drawtext_font_arg()

    for item in synth_items:
        scene = item["scene"]
        idx = scene.scene_number
        aud_path = item["aud_path"]
        word_events = item["word_events"]
        scene_duration = item["duration"]
        master_audio_path = work_dir / f"scene_{idx:02d}_master.m4a"
        ass_path = work_dir / f"scene_{idx:02d}.ass"
        scene_vid_only = work_dir / f"scene_{idx:02d}_video.mp4"
        scene_final = work_dir / f"seg_{idx:02d}.mp4"

        scene_start_sec = cumulative_seconds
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
            target_lufs=target_lufs,
        )

        shots = list(
            scene.shots
            or [
                "Cinematic ancient Indian temple illuminated by sunlit golden rays, natural filmic colors, South Asian heritage"
            ]
        )
        # Double pacing to match viral benchmarks: Shorts ~2.2s/shot (~27 cuts/min), Longs ~4.5s/shot (~13 cuts/min)
        if is_short:
            target_shots = max(4, math.ceil(scene_duration / 2.2))
            base_shots = list(shots)
            while len(shots) < target_shots:
                shots.append(base_shots[len(shots) % len(base_shots)])
        else:
            target_shots = max(6 if idx in (1, 2) else 4, math.ceil(scene_duration / 4.5))
            base_shots = list(shots)
            while len(shots) < target_shots:
                shots.append(base_shots[len(shots) % len(base_shots)])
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
                if (idx == 1 and s_idx <= (2 if is_short else 3))
                else None
            )
            if veo_clip is not None:
                _RENDER_DIAGNOSTICS["veo_clips"] += 1
            img_path = work_dir / f"scene_{idx:02d}_shot_{s_idx:02d}.png"
            char_ctx = (blueprint.character_bible or "").strip()
            enriched_prompt = f"{shot_prompt}. Consistent lead character appearance: {char_ctx}" if char_ctx else shot_prompt
            heritage_prompt = _enforce_indian_heritage_prompt(enriched_prompt)
            # Keep @cf/leonardo/lucid-origin reserved for thumbnails so 10k daily Neurons cover all 5 videos
            cf_hit = generate_image_cloudflare(heritage_prompt, str(img_path))
            ai_art_ok = (
                veo_clip is None
                and (
                    cf_hit
                    or try_generate_nvidia_image(heritage_prompt, img_path, aspect_ratio)
                    or try_generate_gemini_image(client, heritage_prompt, img_path, aspect_ratio)
                    or (
                        not is_short
                        and try_generate_pollinations_image(
                            heritage_prompt, img_path, aspect_ratio, seed=idx * 100 + s_idx
                        )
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
                    allow_wiki = os.environ.get("ALLOW_WIKIMEDIA_FALLBACK", "false").strip().lower() in ("1", "true", "yes")
                    wiki_ok = bool(allow_wiki and not is_short and try_fetch_wikimedia_image(shot_prompt, img_path))
                    if wiki_ok:
                        _RENDER_DIAGNOSTICS["wikimedia_hits"] += 1
                    else:
                        # Reuse cohesive AI artwork from the same video before touching geometric fallback
                        reused = False
                        pool = [
                            p for p in sorted(work_dir.parent.rglob("*.png"))
                            if p != img_path and ("raw" in p.name or "shot_" in p.name) and p.stat().st_size > 20_000
                        ] if work_dir.parent.exists() else []
                        if pool:
                            import shutil as _sh
                            _sh.copy2(pool[global_shot_idx % len(pool)], img_path)
                            _RENDER_DIAGNOSTICS["reused_art_hits"] += 1
                            reused = True
                        if not reused:
                            _RENDER_DIAGNOSTICS["fallback_graphic_hits"] += 1
                            _render_fallback_graphic(
                                img_path,
                                title=f"{scene.chapter_title}_{idx}_{s_idx}",
                                aspect_ratio=aspect_ratio,
                            )
                if render_25d_parallax_clip(
                    img_path,
                    shot_clip,
                    width,
                    height,
                    render_shot_duration,
                    fps=fps,
                    shot_idx=global_shot_idx,
                    ember_overlay_path=ember_loop_path,
                ):
                    shot_clips.append(shot_clip)
                    global_shot_idx += 1
                    continue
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

        # Clean cinematic progress line only (removed leftover '01 // ...' tech HUD & showwaves)
        video_chain = (
            f"[0:v]drawbox=x=0:y=0:w='iw*min(1,t/{max(0.5, scene_duration):.3f})':h=4:color=0xFF9933@0.85:t=fill"
        )

        if word_events:
            build_ass_subtitles(
                word_events,
                ass_path,
                width,
                height,
                words_per_chunk=4 if is_short else 6,
            )
            escaped_ass = str(ass_path.resolve()).replace("\\", "/").replace(":", "\\:")
            video_chain += f",ass='{escaped_ass}'"

        ffmpeg_inputs = ["-i", str(scene_vid_only), "-i", str(master_audio_path)]
        if idx == 1 and shorts_hook_path is not None and shorts_hook_path.exists():
            # Hold the punchy Shorts shocking-hook card across the opening 1.25s with fast zoom-in,
            # then cut directly to high-contrast action for seconds 1.25-2.5s.
            hook_dur = 1.25
            hook_frames = max(1, int(round(hook_dur * fps)))
            ffmpeg_inputs.extend(["-loop", "1", "-t", f"{hook_dur:.2f}", "-i", str(shorts_hook_path)])
            video_chain += (
                "[pre_hook];"
                f"[2:v]scale={width*2}:{height*2},zoompan=z='1.0+0.16*(on/{hook_frames})':d={hook_frames}:fps={fps}:"
                f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={width}x{height}[hook_anim];"
                f"[pre_hook][hook_anim]overlay=0:0:enable='between(t,0,{hook_dur:.2f})'[vout]"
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

    if not is_short and scene_segments:
        last_seg = scene_segments[-1]
        last_dur = get_audio_duration(last_seg)
        slate_start = max(0.0, last_dur - 20.0)
        slate_png = work_dir / "end_screen_slate.png"
        _build_end_screen_slate(width, height, slate_png)
        slated_last = work_dir / "last_seg_slated.mp4"
        subprocess.run(
            [
                "ffmpeg", "-y", "-i", str(last_seg),
                "-i", str(slate_png),
                "-filter_complex",
                f"[0:v][1:v]overlay=0:0:enable='gte(t,{slate_start:.3f})'[vout]",
                "-map", "[vout]", "-map", "0:a:0",
                "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-r", str(fps),
                "-c:a", "copy", str(slated_last),
            ],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        slated_last.replace(last_seg)
        print(f"[render] Applied 20s End Screen visual slate to {last_seg.name} (from {slate_start:.1f}s)")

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

    if is_short:
        try:
            from puppet_engine.asset_bootstrap import bootstrap_puppet_assets

            bootstrap_puppet_assets()
            drone_wav = Path("assets/sfx/suspense_drone.wav")
            whoosh_wav = Path("assets/sfx/whoosh.wav")
            if drone_wav.exists() and whoosh_wav.exists():
                sfx_video = work_dir / "final_upload_sfx.mp4"
                subprocess.run(
                    [
                        "ffmpeg", "-y",
                        "-i", str(final_video),
                        "-stream_loop", "-1", "-i", str(drone_wav),
                        "-i", str(whoosh_wav),
                        "-filter_complex",
                        "[1:a]volume=0.10[bg];[2:a]volume=0.35[hit];"
                        "[0:a][bg][hit]amix=inputs=3:duration=first:dropout_transition=1,aresample=async=1[aout]",
                        "-map", "0:v", "-map", "[aout]",
                        "-c:v", "copy", "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "192k",
                        str(sfx_video),
                    ],
                    check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
                sfx_video.replace(final_video)
        except Exception as exc:
            print(f"[warn] Shorts SFX/drone bed skipped: {exc}")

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
    skip_generic = {
        "shorts", "youtubeshorts", "ytshorts", "dharmikshorts", "bhaktishorts",
        "sanatanshorts", "spiritualhindi", "hindi", "hindumythologyinhindi",
        "sanatandharmainhindi",
    }
    topic_tags: List[str] = []
    seen = {h.lower() for h in base}
    for raw in tags:
        if not re.match(r"^[a-zA-Z0-9\s]+$", str(raw)):
            continue
        camel = "".join(w.capitalize() for w in str(raw).split() if len(w) > 1)
        if 3 <= len(camel) <= 24 and camel.lower() not in skip_generic:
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
    cross_link_line: str = "",
) -> str:
    chapter_lines = "\n".join(f"{ts} {title}" for ts, title in chapters)
    takeaway_lines = "\n".join(f"• {point}" for point in blueprint.key_takeaways)
    opt_tags = optimize_dharmik_tags(blueprint.tags, is_short=is_short)
    keyword_line = ", ".join(opt_tags[:10])
    hashtags = build_dynamic_hashtags(opt_tags, is_short=is_short)
    top_link = f"{cross_link_line.strip()}\n\n" if cross_link_line.strip() else ""
    short_related_hint = (
        "👆 पूरा वीडियो देखने के लिए टाइटल के ठीक ऊपर दिए गए Related Video लिंक पर क्लिक करें!\n\n"
        if is_short
        else ""
    )
    funnel_line = (
        "📺 पूरी पौराणिक कथाएं और 7-9 मिनट के गहरे रहस्य हमारे चैनल पर देखें: "
        "https://www.youtube.com/@SanatanShastraGyanHindi/videos\n\n"
        if is_short and not cross_link_line.strip()
        else ""
    )
    chapters_block = "" if is_short or not chapter_lines else f"Chapters:\n{chapter_lines}\n\n"
    cta_block = (
        f"🙏 {cta_label}\n\n"
        if is_short and "sub_confirmation" in (cta_url or "")
        else f"🙏 {cta_label}: {cta_url}\n\n"
    )
    return (
        f"{short_related_hint}"
        f"{top_link}"
        f"{blueprint.seo_description_intro.strip()}\n\n"
        f"{cta_block}"
        f"{funnel_line}"
        f"इस वीडियो के मुख्य बिंदु:\n{takeaway_lines}\n\n"
        f"{chapters_block}"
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


def _title_tokens(title: str) -> set[str]:
    stop = {"का", "की", "के", "में", "से", "को", "पर", "और", "एक", "है", "हैं", "था", "थी", "थे", "ने", "यह", "वो", "क्यों", "क्या", "कैसे", "shorts", "जी"}
    words = re.findall(r"[\w\u0900-\u097F]+", (title or "").lower())
    return {w for w in words if len(w) >= 2 and w not in stop}


def _is_recent_duplicate_title(candidate: str, history_file: Path = Path("published_titles.json")) -> Optional[str]:
    if not history_file.exists():
        return None
    try:
        recent = json.loads(history_file.read_text(encoding="utf-8"))[-14:]
    except Exception:
        return None
    cand_toks = _title_tokens(candidate)
    if len(cand_toks) < 3:
        return None
    for prev in recent:
        prev_toks = _title_tokens(str(prev))
        if not prev_toks:
            continue
        overlap = len(cand_toks & prev_toks) / max(1, min(len(cand_toks), len(prev_toks)))
        if overlap >= 0.65:
            return str(prev)
    return None


def build_hinglish_search_tags(title: str, description: str = "") -> List[str]:
    """Generate Romanized Hinglish search phrases matching Indian YouTube search behavior."""
    blob = f"{title} {description}".lower()
    mapping = (
        (("गरुड़", "मृत्यु", "यमराज", "आत्मा", "garud"), ["garud puran in hindi", "mrityu ke baad kya hota hai", "garud puran rahasya"]),
        (("शिव", "महादेव", "महाकाल", "ज्योतिर्लिंग", "केदारनाथ", "कैलाश", "shiva", "mahadev"), ["shiv puran in hindi", "mahadev rahasya", "mahakal bhasma aarti"]),
        (("हनुमान", "बजरंगबली", "चिरंजीवी", "hanuman"), ["hanuman ji ki shaktiyan", "hanuman rahasya in hindi", "chiranjeevi hanuman"]),
        (("कृष्ण", "गीता", "एकादशी", "krishna", "gita"), ["bhagavad gita secrets", "shri krishna leela hindi", "gita updesh in hindi"]),
        (("महाभारत", "कर्ण", "अर्जुन", "अश्वत्थामा", "इन्द्रप्रस्थ", "mahabharat"), ["mahabharat rahasya", "mahabharat untold stories", "ashwatthama alive today"]),
        (("रामायण", "राम", "लक्ष्मण", "रावण", "ramayan"), ["ramayan untold story", "ramayan secrets hindi"]),
        (("चाणक्य", "चंद्रगुप्त", "chanakya"), ["chanakya niti in hindi", "chanakya secret story"]),
        (("मांस", "पाप", "पुण्य", "पूजा", "व्रत", "नियम"), ["hindu dharm niyam", "paap punya garud puran", "sanatan dharma facts"]),
        (("विष्णु", "सुदर्शन", "vishnu"), ["vishnu puran in hindi", "sudarshan chakra mystery"]),
    )
    out = ["sanatan dharma in hindi", "hindu mythology in hindi", "puran rahasya hindi"]
    for tokens, phrases in mapping:
        if any(tok in blob for tok in tokens):
            out.extend(phrases)
    return out


def enrich_viral_description(title: str, description: str, is_short: bool) -> str:
    """Apply The Divine Tales / Hyper Quest SEO structure: 3 hook questions + Source/स्त्रोत + Hinglish index."""
    desc = (description or "").strip()
    if is_short:
        if "#shorts" not in desc.lower():
            desc = f"{desc}\n\n#Shorts #SanatanDharma #HinduMythology #ShastraGyan #Mahadev"
        return desc

    hinglish_kws = build_hinglish_search_tags(title, desc)
    if "Source/स्त्रोत" not in desc and "स्त्रोत:" not in desc:
        source_line = "Source/स्त्रोत : महाभारत, श्रीमद्भागवत महापुराण, शिव पुराण एवं गरुड़ पुराण (प्रामाणिक ग्रंथ संदर्भ)"
        if len(desc) < 900:
            hook_block = (
                f"{title}\n\n"
                "क्या आप इस पौराणिक रहस्य का असली सच जानते हैं?\n"
                "हमारे प्राचीन शास्त्रों और पुराणों में इसके बारे में क्या लिखा है?\n"
                "और आज के विज्ञान व जीवन से इसका क्या गहरा संबंध है?\n\n"
            )
            seo_footer = (
                f"\n\n{source_line}\n\n"
                "👇 कमेंट में बताएं: आप इस रहस्य के बारे में क्या सोचते हैं?\n"
                "🙏 ऐसे ही प्रामाणिक शास्त्र ज्ञान के लिए सब्सक्राइब करें: "
                "https://www.youtube.com/@SanatanShastraGyanHindi?sub_confirmation=1\n\n"
                "🔎 Related Topics / Queries:\n"
                + ", ".join(hinglish_kws[:12])
                + "\n\n#SanatanDharma #HinduMythology #HinduPuran #Mahabharat #Ramayan #Geeta #ShivPuran #GarudPuran #ShastraGyan"
            )
            desc = f"{hook_block}{desc}{seo_footer}"
    return desc[:4900]


_LAST_VISION_QA_CHECKED: bool = False


def pre_upload_seo_qa_gate(
    video_path: Path,
    thumbnail_path: Path,
    blueprint: YouTubeBlueprint,
    description: str,
    is_short: bool,
) -> tuple[str, str, List[str]]:
    """Inspect video/thumbnail integrity, duration floors, anti-fluff, uniqueness & SEO before upload."""
    global _LAST_VISION_QA_CHECKED
    _LAST_VISION_QA_CHECKED = False
    if not video_path.exists() or video_path.stat().st_size < 100_000:
        raise RuntimeError(f"Pre-upload QA failed: video missing or too small ({video_path})")
    if not thumbnail_path.exists() or thumbnail_path.stat().st_size < 5_000:
        raise RuntimeError(f"Pre-upload QA failed: thumbnail missing or too small ({thumbnail_path})")

    # Hard pre-upload visual/fallback/tofu QA abort gate (blocks broken orange-oval / Wikimedia / tofu uploads)
    allow_fb_upload = os.environ.get("ALLOW_FALLBACK_UPLOAD", "false").strip().lower() in ("1", "true", "yes")
    if not allow_fb_upload:
        bad_reasons: List[str] = []
        if _RENDER_DIAGNOSTICS.get("fallback_graphic_hits", 0) > 0:
            bad_reasons.append(f"fallback_graphic_hits={_RENDER_DIAGNOSTICS['fallback_graphic_hits']}")
        if _RENDER_DIAGNOSTICS.get("wikimedia_hits", 0) > 0:
            bad_reasons.append(f"wikimedia_hits={_RENDER_DIAGNOSTICS['wikimedia_hits']}")
        if _RENDER_DIAGNOSTICS.get("font_fallback_hits", 0) > 0:
            bad_reasons.append(f"font_fallback_hits={_RENDER_DIAGNOSTICS['font_fallback_hits']}")
        if _RENDER_DIAGNOSTICS.get("thumbnail_fallback_hits", 0) > 0:
            bad_reasons.append(f"thumbnail_fallback_hits={_RENDER_DIAGNOSTICS['thumbnail_fallback_hits']}")
        if bad_reasons:
            raise RuntimeError(
                f"Pre-upload QA ABORTED (broken visual/font fallback detected): {', '.join(bad_reasons)}"
            )

    # Thumbnail brightness & contrast hard check (prevents crushed-black & flat orange-oval thumbnails)
    with Image.open(thumbnail_path) as _t_im:
        _t_gray = _t_im.convert("L")
        _t_stat = ImageStat.Stat(_t_gray)
        _t_mean, _t_std = _t_stat.mean[0], _t_stat.stddev[0]
        if _t_mean < 42.0 or _t_mean > 228.0 or _t_std < 32.0:
            raise RuntimeError(
                f"Pre-upload QA ABORTED: thumbnail quality failed (brightness={_t_mean:.1f}/255, contrast={_t_std:.1f})"
            )

    dur_sec = get_audio_duration(video_path)
    if dur_sec < 3.0:
        raise RuntimeError(f"Pre-upload QA failed: video duration {dur_sec:.1f}s is too short")
    if is_short:
        if dur_sec < 24.0:
            raise RuntimeError(f"Pre-upload QA failed: Short duration {dur_sec:.1f}s < 24s minimum")
        if dur_sec > 59.5:
            raise RuntimeError(f"Pre-upload QA failed: Short duration {dur_sec:.1f}s > 59.5s limit")
        if dur_sec > 43.0:
            print(f"[qa-gate WARN] Short duration {dur_sec:.1f}s > 43s sweet spot (winners average 36-41s)")
    else:
        if dur_sec < 180.0:
            raise RuntimeError(
                f"Pre-upload QA ABORTED: video {dur_sec:.1f}s < 180s cannot be published as long_form (possible Short misclassification)"
            )
        if dur_sec < 360.0:
            raise RuntimeError(f"Pre-upload QA failed: Long-form duration {dur_sec:.1f}s < 360s (6:00) floor")

    # Anti-fluff specificity check
    banned_fluff = (
        "एक गुप्त संदेश का उल्लेख है",
        "अनसुनी बातें",
        "चौंकाने वाला मोड़ को समझें",
        "महादेव, हनुमान या महाभारत का एक अनसुना गुप्त रहस्य",
    )
    desc_check = description or ""
    for phrase in banned_fluff:
        if phrase in desc_check:
            raise RuntimeError(f"Pre-upload QA failed: generic circular fluff detected ('{phrase}')")

    clean_title = validate_pure_hindi_title(blueprint.seo_title, is_short=is_short)
    dup = _is_recent_duplicate_title(clean_title)
    if dup:
        print(f"[qa-gate WARN] Title overlaps heavily with recent upload: '{dup}'")
    tpl_warn = _check_overused_title_template(clean_title)
    if tpl_warn:
        print(f"[qa-gate WARN] Repetitive title template detected: {tpl_warn}")
    blueprint.seo_title = clean_title

    # Merge topic tags -> Hinglish search tags -> ONLY relevant trend keywords -> core Dharmik/Shorts tags
    # (prevents unrelated trends like "ayodhya" from polluting Ashwatthama/Shiva videos!)
    hinglish_tags = build_hinglish_search_tags(clean_title, desc_check)
    context_blob = f"{clean_title} {desc_check} {' '.join(str(t) for t in (blueprint.tags or []))}".lower()
    relevant_trends: List[str] = []
    trend_snap = get_google_trends_context()
    for kw in (trend_snap.get("top_niche_keywords") or []):
        if isinstance(kw, dict) and kw.get("keyword"):
            k_str = str(kw["keyword"]).strip()
            k_low = k_str.lower()
            if k_str and any(tok in context_blob for tok in k_low.split() if len(tok) >= 4):
                relevant_trends.append(k_str)
    base_tags = optimize_dharmik_tags(
        list(blueprint.tags or []) + hinglish_tags + relevant_trends,
        is_short=is_short,
    )
    final_tags: List[str] = []
    seen_tags: set[str] = set()
    char_budget = 0
    for tag in base_tags:
        clean_tag = re.sub(r"[<>#\"',\r\n\t]+", " ", str(tag))
        clean_tag = re.sub(r"\s+", " ", clean_tag).strip()
        if not clean_tag or len(clean_tag) < 2 or len(clean_tag) > 60 or clean_tag.lower() in seen_tags:
            continue
        cost = len(clean_tag) + (2 if " " in clean_tag else 0) + (1 if final_tags else 0)
        if char_budget + cost <= 400:
            final_tags.append(clean_tag)
            seen_tags.add(clean_tag.lower())
            char_budget += cost

    final_desc = enrich_viral_description(clean_title, description, is_short=is_short)

    # Mandatory YouTube Manager pre-upload inspection & auto-fix gate
    try:
        from youtube_manager import pre_upload_inspect_and_fix

        clean_title, final_desc, final_tags, _audit = pre_upload_inspect_and_fix(
            video_path=video_path,
            thumbnail_path=thumbnail_path,
            title=clean_title,
            description=final_desc,
            tags=final_tags,
            is_short=is_short,
            duration_sec=dur_sec,
        )
        blueprint.seo_title = clean_title
        vision_qa = (_audit.get("thumbnail") or {}).get("vision_qa") or {}
        if vision_qa.get("checked") and not vision_qa.get("passed", False):
            raise RuntimeError(
                f"Blocked upload: thumbnail failed Gemini Vision QA "
                f"(score={vision_qa.get('score', '?')}/10, reason={vision_qa.get('reason')})"
            )
        _LAST_VISION_QA_CHECKED = bool(vision_qa.get("checked") and vision_qa.get("passed", False))
        if not _LAST_VISION_QA_CHECKED:
            print(
                f"[qa-gate WARN] Vision QA did not complete ({vision_qa.get('reason', 'unknown')}); "
                "upload will be held as private draft for manual review."
            )
    except RuntimeError:
        raise
    except Exception as exc:
        print(f"[qa-gate WARN] Manager pre-upload inspection skipped: {exc}")

    print(
        f"[qa-gate] Verified {video_path.name} ({dur_sec:.1f}s, {video_path.stat().st_size // 1024}KB), "
        f"thumb={thumbnail_path.name} ({thumbnail_path.stat().st_size // 1024}KB), "
        f"title='{clean_title}', tags={len(final_tags)}"
    )
    return clean_title, final_desc, final_tags


def publish_to_youtube(
    video_path: Path,
    thumbnail_path: Path,
    blueprint: YouTubeBlueprint,
    description: str,
    privacy_status: Literal["public", "unlisted", "private"] = "public",
    is_short: bool = False,
    publish_at: Optional[str] = None,
    playlist_title: Optional[str] = None,
    playlist_id: Optional[str] = None,
    playlist_state: Optional[Dict[str, Optional[str]]] = None,
) -> str:
    clean_title, description, seo_tags = pre_upload_seo_qa_gate(
        video_path, thumbnail_path, blueprint, description, is_short=is_short
    )
    youtube = get_youtube_client()
    if is_short and publish_at:
        print(f"[guard] Ignoring publish_at={publish_at} for Short; publishing directly as {privacy_status}.")
        publish_at = None
    effective_privacy = "private" if publish_at else privacy_status
    if not _LAST_VISION_QA_CHECKED and effective_privacy == "public" and not publish_at:
        print(
            "[qa-gate FAIL-CLOSED] Holding upload as 'private' draft because Gemini Vision QA "
            "did not complete cleanly."
        )
        effective_privacy = "private"
    status_obj: Dict[str, Any] = {
        "privacyStatus": effective_privacy,
        "selfDeclaredMadeForKids": False,
        "containsSyntheticMedia": True,
    }
    if publish_at:
        status_obj["publishAt"] = publish_at

    body: Dict[str, Any] = {
        "snippet": {
            "title": clean_title,
            "description": description,
            "tags": seo_tags,
            "categoryId": "27",
            "defaultLanguage": "hi",
            "defaultAudioLanguage": "hi",
        },
        "status": status_obj,
        "paidProductPlacementDetails": {"hasPaidProductPlacement": False},
    }

    def _upload_with_parts(parts: str, upload_body: Dict[str, Any]) -> Dict[str, Any]:
        media = MediaFileUpload(
            str(video_path),
            chunksize=4 * 1024 * 1024,
            resumable=True,
            mimetype="video/mp4",
        )
        request = youtube.videos().insert(
            part=parts,
            body=upload_body,
            media_body=media,
        )
        resp = None
        while resp is None:
            _, resp = retry_call(request.next_chunk)
        return resp

    try:
        response = _upload_with_parts("snippet,status,paidProductPlacementDetails", body)
    except HttpError as exc:
        if "paidProductPlacementDetails" in str(exc) or exc.resp.status == 400:
            print(f"[warn] Retrying upload without paidProductPlacementDetails ({exc})")
            fallback_body = {k: v for k, v in body.items() if k != "paidProductPlacementDetails"}
            response = _upload_with_parts("snippet,status", fallback_body)
        else:
            raise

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
        except HttpError as exc:
            if exc.resp.status == 403 or "insufficientPermissions" in str(exc):
                print(
                    f"[warn] Closed caption upload skipped for {video_id}: "
                    "OAuth token lacks youtube.force-ssl scope."
                )
            else:
                print(f"[warn] Closed caption upload skipped ({exc})")
        except Exception as exc:
            print(f"[warn] Closed caption upload skipped ({exc})")

    resolved_pl_id = assign_video_to_series_playlist(
        youtube,
        video_id,
        blueprint.seo_title,
        seo_tags,
        playlist_title=playlist_title,
        playlist_id=playlist_id,
    )
    if playlist_state is not None and resolved_pl_id:
        playlist_state["playlist_id"] = resolved_pl_id
    return video_id


def update_video_description(video_id: str, new_description: str) -> None:
    """Update a video's snippet.description safely without altering its title/tags."""
    try:
        youtube = get_youtube_client()
        resp = retry_call(
            lambda: youtube.videos().list(part="snippet", id=video_id).execute()
        )
        items = resp.get("items", [])
        if not items:
            print(f"[warn] Could not find {video_id} to cross-link description.")
            return
        snippet = items[0]["snippet"]
        snippet["description"] = new_description
        retry_call(
            lambda: youtube.videos()
            .update(part="snippet", body={"id": video_id, "snippet": snippet})
            .execute()
        )
        print(f"[ok] Updated cross-linked description on {video_id}")
    except Exception as exc:
        print(f"[warn] Description cross-link update skipped for {video_id} ({exc})")


def assign_video_to_series_playlist(
    youtube,
    video_id: str,
    title: str,
    tags: List[str],
    playlist_title: Optional[str] = None,
    playlist_id: Optional[str] = None,
) -> Optional[str]:
    """Group uploads into bingeable Sanatan series playlists."""
    text = f"{title} {' '.join(tags)}".lower()
    if playlist_title:
        pl_title = playlist_title
    elif any(k in text for k in ("शिव", "महादेव", "कैलाश", "ज्योतिर्लिंग", "shiv", "mahadev", "लिंग")):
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
        pl_id = playlist_id
        if not pl_id:
            pls = retry_call(
                lambda: youtube.playlists().list(part="snippet", mine=True, maxResults=50).execute()
            ).get("items", [])
            pl_id = next((p["id"] for p in pls if p["snippet"]["title"] == pl_title), None)
        if not pl_id:
            created = retry_call(
                lambda: youtube.playlists().insert(
                    part="snippet,status",
                    body={
                        "snippet": {"title": pl_title, "description": f"{pl_title} — Sanatan Shastra Gyan", "defaultLanguage": "hi"},
                        "status": {"privacyStatus": "public"},
                    },
                ).execute()
            )
            pl_id = created["id"]
        retry_call(
            lambda: youtube.playlistItems().insert(
                part="snippet",
                body={"snippet": {"playlistId": pl_id, "resourceId": {"kind": "youtube#video", "videoId": video_id}}},
            ).execute()
        )
        print(f"[ok] Added {video_id} to series playlist: {pl_title} ({pl_id})")
        return pl_id
    except Exception as exc:
        print(f"[warn] Series playlist assignment skipped ({exc})")
        return playlist_id


def _build_short_comment_cta(target_title: str = "") -> str:
    """Build a YouTube Shorts comment that directs viewers to the clickable Related Video link.

    YouTube disables clickable URLs in Shorts comments and descriptions, so pasting raw URLs
    leaves viewers with dead plain text. Point directly to the Related Video link above the title.
    """
    clean_title = (target_title or "").strip()
    if clean_title:
        return (
            "📺 पूरा वीडियो अभी देखें!\n"
            "टाइटल के ठीक ऊपर दिए गए लिंक (Related Video) पर क्लिक करें 👆\n"
            f"👉 {clean_title}\n\n"
            "🙏 हर हर महादेव! जय श्री कृष्ण!"
        )
    return (
        "📺 इस रहस्य का पूरा वीडियो अभी देखें!\n"
        "टाइटल के ठीक ऊपर दिए गए लिंक (Related Video) पर क्लिक करें 👆\n\n"
        "🙏 हर हर महादेव! जय श्री कृष्ण!"
    )


def _resolve_fallback_long_target(
    topic_text: str,
    metadata_log_file: Path = Path("published_metadata.json"),
) -> tuple[Optional[str], str]:
    """Return (video_id, title) of the best-matching published Long video (or latest Long)."""
    if not metadata_log_file.exists():
        return None, ""
    try:
        entries = json.loads(metadata_log_file.read_text(encoding="utf-8"))
    except Exception:
        return None, ""
    if not isinstance(entries, list):
        return None, ""

    long_candidates: List[Dict[str, Any]] = []
    for m in entries:
        if not isinstance(m, dict) or not m.get("video_id"):
            continue
        title = str(m.get("title") or "").strip()
        role = str(m.get("role") or "").strip().lower()
        if "#short" in title.lower() or role.startswith("short"):
            continue
        if role.startswith("long") or title:
            long_candidates.append(m)

    if not long_candidates:
        return None, ""

    stopwords = {
        "क्यों", "क्या", "कैसे", "कब", "कहाँ", "कहा", "है", "हैं", "था", "थे", "थी",
        "का", "की", "के", "को", "में", "से", "पर", "ने", "और", "या", "यह", "वह", "इस",
        "आप", "भी", "ही", "न", "नहीं", "एक", "सच", "रहस्य", "गुप्त", "असली", "shorts",
        "video", "full", "story", "hindi", "पुरानी", "कथा", "वाला", "दिया",
    }

    def _kws(text: str) -> set[str]:
        toks = re.findall(r"[\w\u0900-\u097F]+", (text or "").lower())
        return {t for t in toks if len(t) >= 3 and t not in stopwords}

    src_kws = _kws(topic_text)
    best_item = None
    best_score = -1
    for m in reversed(long_candidates):
        cand_title = str(m.get("title") or "")
        score = len(src_kws & _kws(cand_title))
        if score > best_score:
            best_score = score
            best_item = m

    if best_item is None:
        best_item = long_candidates[-1]
    return str(best_item["video_id"]), str(best_item.get("title") or "")


def post_initial_comment(
    video_id: str,
    cta_label: str,
    cta_url: str,
    comment_text: Optional[str] = None,
    is_short: bool = False,
) -> bool:
    try:
        youtube = get_youtube_client()
        if comment_text:
            body_text = comment_text
        elif is_short:
            body_text = _build_short_comment_cta(cta_label)
        else:
            body_text = (
                f"🙏 हर हर महादेव! जय श्री कृष्ण!\n\n"
                f"इस रहस्य का अगला भाग यहाँ देखें 👇\n"
                f"{cta_label}: {cta_url}"
            )
        retry_call(
            lambda: youtube.commentThreads().insert(
                part="snippet",
                body={
                    "snippet": {
                        "videoId": video_id,
                        "topLevelComment": {"snippet": {"textOriginal": body_text}},
                    }
                },
            ).execute()
        )
        print(f"[ok] Posted initial engagement comment on {video_id}")
        return True
    except HttpError as exc:
        if exc.resp.status == 403 or "insufficientPermissions" in str(exc):
            print(
                f"[warn] Initial comment skipped for {video_id}: "
                "OAuth token lacks youtube.force-ssl scope (copied to studio_handoff.md)."
            )
        else:
            print(f"[warn] Initial comment skipped ({exc})")
        return False
    except Exception as exc:
        print(f"[warn] Initial comment skipped ({exc})")
        return False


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
    perf_ctx = _load_optional_json(Path("performance_log.json"))
    trends_ctx = format_trends_for_prompt(get_google_trends_context())

    prompt = (
        f"Generate {count} mass-appeal, curiosity-driven Hindi Hindu mythology & Shastra YouTube topics "
        "for Sanatan Shastra Gyan (Garuda Purana, Mahabharata, Ramayana, Shiv Purana, Bhagavad Gita, "
        "Upanishads, ancient temple mysteries). Write seed_topic and cta_label in natural Hindi (Devanagari). "
        f"Prioritize topics aligned with live Google Trends India niche signals: {trends_ctx}. "
        f"None may repeat or overlap with: {json.dumps(past_titles[-60:], ensure_ascii=False)}. "
        f"Winning playbook: {playbook_ctx}. Outlier formulas: {outlier_ctx}. "
        f"Channel performance log: {perf_ctx}."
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
        client = genai.Client(api_key=keys[0], http_options=types.HttpOptions(timeout=45_000))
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
    cluster_id: Optional[str] = None,
    role: Optional[str] = None,
) -> None:
    raw = (
        json.loads(metadata_log_file.read_text(encoding="utf-8"))
        if metadata_log_file.exists()
        else []
    )
    meta = raw if isinstance(raw, list) else []
    entry: Dict[str, Any] = {
        "video_id": video_id,
        "title": blueprint.seo_title,
        "alt_title": blueprint.alt_title,
        "title_c": getattr(blueprint, "title_c", ""),
        "thumbnail_headline": blueprint.thumbnail_headline,
        "thumbnail_headline_b": blueprint.thumbnail_headline_b,
        "thumbnail_headline_c": getattr(blueprint, "thumbnail_headline_c", ""),
        "published_at": datetime.now(timezone.utc).isoformat(),
        "rescued": False,
    }
    if cluster_id:
        entry["cluster_id"] = cluster_id
    if role:
        entry["role"] = role
    meta.append(entry)
    metadata_log_file.write_text(
        json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8"
    )


IST_TZ = timezone(timedelta(hours=5, minutes=30))


def compute_staggered_ist_slots(
    base_utc: Optional[datetime] = None,
) -> Dict[str, Dict[str, str]]:
    """Compute same-day staggered IST publish slots (>= 4h in future, Longs before paired Shorts)."""
    now_utc = base_utc or datetime.now(timezone.utc)
    now_ist = now_utc.astimezone(IST_TZ)
    min_ist = now_ist + timedelta(hours=4)

    day1_date = now_ist.date()
    first_slot_day1 = datetime(day1_date.year, day1_date.month, day1_date.day, 13, 0, tzinfo=IST_TZ)
    if first_slot_day1 < min_ist:
        day1_date = day1_date + timedelta(days=1)

    raw_slots = {
        "short_3": datetime(day1_date.year, day1_date.month, day1_date.day, 13, 0, tzinfo=IST_TZ),
        "long_1": datetime(day1_date.year, day1_date.month, day1_date.day, 18, 0, tzinfo=IST_TZ),
        "short_1": datetime(day1_date.year, day1_date.month, day1_date.day, 19, 0, tzinfo=IST_TZ),
        "long_2": datetime(day1_date.year, day1_date.month, day1_date.day, 21, 0, tzinfo=IST_TZ),
        "short_2": datetime(day1_date.year, day1_date.month, day1_date.day, 22, 0, tzinfo=IST_TZ),
    }
    return {
        key: {
            "publish_at_utc": dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "ist_label": dt.strftime("%Y-%m-%d %I:%M %p IST"),
        }
        for key, dt in raw_slots.items()
    }


def generate_studio_handoff(
    pack: Dict[str, Any],
    items_summary: List[Dict[str, Any]],
    playlist_id: Optional[str],
    output_md: Path = Path("studio_handoff.md"),
) -> Path:
    """Create studio_handoff.md + artifact zip and append to GITHUB_STEP_SUMMARY."""
    cluster_id = pack.get("cluster_id", "cluster")
    sub_niche = pack.get("sub_niche", "")
    playlist_title = pack.get("playlist_title", "")
    pl_link = f"https://www.youtube.com/playlist?list={playlist_id}" if playlist_id else "(Auto-create in Studio)"

    studio_auth_ok = bool(os.environ.get("YOUTUBE_STUDIO_STORAGE_STATE", "").strip()) or Path("studio_auth_state.json").exists()
    studio_status = "OK (configured)" if studio_auth_ok else "WARNING: Missing YOUTUBE_STUDIO_STORAGE_STATE / studio_auth_state.json (A/B thumbnails & Related Video links skipped)"

    lines: List[str] = [
        f"# Studio Handoff — Cluster `{cluster_id}`",
        "",
        f"- **Sub-Niche:** {sub_niche}",
        f"- **Series Playlist:** {playlist_title} — {pl_link}",
        f"- **Generated (IST):** {datetime.now(IST_TZ).strftime('%Y-%m-%d %I:%M %p IST')}",
        f"- **Studio Session Auth:** {studio_status}",
        "",
        "## Uploaded Videos & 1-Line Checklists",
        "",
    ]

    zip_files: List[Path] = []
    for entry in items_summary:
        role = entry["role"]
        vid = entry.get("video_id") or "DRY_RUN"
        bp: YouTubeBlueprint = entry["blueprint"]
        ist_label = entry.get("ist_label", "")
        studio_url = f"https://studio.youtube.com/video/{vid}/edit" if vid != "DRY_RUN" else "(Dry Run — No Upload)"
        lines.append(f"### {role.upper()} — {bp.seo_title}")
        lines.append(f"- **Studio Edit:** {studio_url}")
        lines.append(f"- **Scheduled Publish:** {ist_label}")
        if role.startswith("long"):
            lines.append(f"- **Title A (Live):** {bp.seo_title}")
            lines.append(f"- **Title B (A/B):** {bp.alt_title}")
            lines.append(f"- **Title C (A/B):** {getattr(bp, 'title_c', '')}")
            lines.append(
                f"- **1-Line Checklist:** Upload `thumb_B` & `thumb_C` for 3-way A/B test; "
                f"snap End Screen Video card onto `अगला रहस्य यहाँ देखें` pointing to paired Long; pin companion comment."
            )
            for suffix in ("B", "C"):
                cand = entry.get(f"thumb_{suffix.lower()}")
                if cand and Path(cand).exists():
                    zip_files.append(Path(cand))
        else:
            lines.append(f"- **1-Line Checklist:** Verify Related Video link points to `{entry.get('target_long_id', 'paired Long')}` and pin companion comment.")

        comment_text = entry.get("companion_comment", "")
        if comment_text:
            lines.append(f"- **Ready-to-Pin Comment:** `{comment_text}`")
        lines.append("")

    lines.extend(
        [
            "## One-Time Legacy Rescue Block (Cluster 1 Compounding)",
            "",
            "1. **Hanuman 8 Siddhis (`_xvBxZ4RF14`)** — https://studio.youtube.com/video/_xvBxZ4RF14/edit",
            "   - Suggested Title (<55 chars): `हनुमान जी की 8 चमत्कारी सिद्धियां जो कलयुग में भी जागृत हैं`",
            "   - Action: Add top-line link to Cluster 1 Long 1 + add End Screen card to Long 1 + add to Cluster 1 Series Playlist.",
            "2. **Ashwatthama Short (`-UtWtGWF7BQ`)** — https://studio.youtube.com/video/-UtWtGWF7BQ/edit",
            "   - Action: Set **Related Video** to Cluster 1 Long 2 (`अश्वत्थामा आज भी जीवित हैं? 7 चिरंजीवियों का पूरा सच`) + pin companion comment with Long 2 link.",
            "",
        ]
    )

    output_md.write_text("\n".join(lines), encoding="utf-8")

    zip_path = Path(f"studio-handoff-{cluster_id}.zip")
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(output_md, arcname=output_md.name)
        for img_path in zip_files:
            zf.write(img_path, arcname=img_path.name)

    step_summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if step_summary:
        try:
            with open(step_summary, "a", encoding="utf-8") as fh:
                fh.write("\n" + output_md.read_text(encoding="utf-8") + "\n")
        except Exception as exc:
            print(f"[warn] Could not append GITHUB_STEP_SUMMARY ({exc})")

    print(f"[ok] Studio handoff written: {output_md} & {zip_path}")
    return zip_path


def _pack_to_seed_topic(pack: Dict[str, Any], item: Dict[str, Any], is_short: bool) -> str:
    sources = ", ".join(item.get("scripture_sources", []))
    if not is_short:
        return (
            f"[Cluster: {pack.get('sub_niche', '')}] {item['topic']} | "
            f"Angle: {item.get('angle', '')} | Sources: {sources} | "
            f"Final 20s Binge Bridge to '{item.get('bridge_to_title', '')}': {item.get('bridge_to_hook', '')}"
        )
    return (
        f"[Cluster Short: {pack.get('sub_niche', '')}] {item['topic']} | "
        f"Hook: {item.get('hook', '')} | Core Fact: {item.get('core_fact', '')} | "
        f"Final 1-line CTA pointing to full mystery video ({item.get('target_long', 'long_1')})."
    )


def _auto_refill_cluster_packs(client: genai.Client, topics_file: Path, history_file: Path) -> List[Dict[str, Any]]:
    """Refill topics_queue.json with a Short-first 1-Short + 1-Long pack informed by Google Trends."""
    past_titles = json.loads(history_file.read_text(encoding="utf-8")) if history_file.exists() else []
    perf_ctx = _load_optional_json(Path("performance_log.json"))
    trends_ctx = format_trends_for_prompt(get_google_trends_context())
    prompt = (
        "Create 1 complete Hindi Sanatan Shastra 1-Short + 1-Long Paired Pack JSON object.\n"
        "SHORT-FIRST SOP: First select a high-CTR, viral Short topic from Google Trends India niche signals, "
        "then design its deep-dive Long-form video (long_1) that viewers of the Short will be funneled into.\n"
        "PRIMARY CHANNEL PILLAR (MANDATORY — 80%+ OF CONTENT): Focus tightly on Garuda Purana "
        "(गरुड़ पुराण) stories and mysteries — death ke baad kya hota hai (life after death), Yamdoot "
        "(यमदूत), Yamraj (यमराज), Yamalok journey (86,000 yojan / 16 cities), Chitragupta & karma "
        "accounting, Vaitarani river, Narak punishments, Pind Daan/Shraddha/13-day soul rituals, signs "
        "before death, and rebirth (punarjanm). Always tie trending cues back to this Garuda Purana pillar "
        "when natural; avoid generic calendar/tithi date explainers.\n"
        "Required keys: cluster_id, sub_niche, playlist_title, status ('pending'), "
        "long_1 (topic, scripture_sources, angle, bridge_to_title, bridge_to_hook), "
        "shorts (list with short_1 targeting long_1: role='short_1', target_long='long_1', topic, hook, core_fact). "
        f"Anchor around currently trending Google Trends India niche keywords/queries: {trends_ctx}. "
        f"Prioritize high-performing themes from performance_log: {perf_ctx}. "
        f"Avoid repeating: {json.dumps(past_titles[-40:], ensure_ascii=False)}."
    )
    for model_name in TEXT_MODELS:
        try:
            resp = retry_call(
                lambda m=model_name: client.models.generate_content(
                    model=m,
                    contents=prompt,
                    config=types.GenerateContentConfig(temperature=0.75, response_mime_type="application/json"),
                )
            )
            pack = json.loads(resp.text)
            if isinstance(pack, dict) and "long_1" in pack and "shorts" in pack:
                pack["status"] = "pending"
                pack["pack_type"] = "paired_duo"
                topics_file.write_text(json.dumps([pack], indent=2, ensure_ascii=False), encoding="utf-8")
                return [pack]
        except Exception as exc:
            print(f"[warn] Cluster pack refill failed on {model_name}: {exc}")
    return []


def run_cluster_pack(
    topics_file: Path,
    mode: Literal["dry_run", "paired_duo", "single_short", "single_long", "full_cluster", "long_1", "longs_only", "short_1", "short_2", "short_3"] = "full_cluster",
    privacy_status: Literal["public", "unlisted", "private"] = "private",
    history_file: Path = Path("published_titles.json"),
    short_style: str = "cinematic",
) -> None:
    keys = get_gemini_keys()
    if not keys:
        raise EnvironmentError("Set GEMINI_API_KEY (or GEMINI_API_KEY_2 / GEMINI_API_KEYS).")
    client = genai.Client(api_key=keys[0], http_options=types.HttpOptions(timeout=45_000))

    raw_queue = json.loads(topics_file.read_text(encoding="utf-8")) if topics_file.exists() else []
    if not isinstance(raw_queue, list):
        raw_queue = []

    # Backward compatibility: legacy flat topic list
    if raw_queue and "long_1" not in raw_queue[0] and "seed_topic" in raw_queue[0]:
        item = pop_next_topic(topics_file, history_file)
        if item:
            run_pipeline(
                seed_topic=item["seed_topic"],
                cta_label=item.get("cta_label", "सनातन शास्त्र ज्ञान से जुड़ें"),
                cta_url=item.get("cta_url", "https://www.youtube.com/@SanatanShastraGyanHindi?sub_confirmation=1"),
                video_format="shorts" if mode == "single_short" else "long_form",
                privacy_status=privacy_status,
                dry_run=(mode == "dry_run"),
            )
        return

    if mode in ("long_1", "short_1", "short_2") and Path("published_metadata.json").exists():
        try:
            today_ist = datetime.now(IST_TZ).strftime("%Y-%m-%d")
            _pm_check = json.loads(Path("published_metadata.json").read_text(encoding="utf-8"))
            for _m in _pm_check:
                if not isinstance(_m, dict) or _m.get("role") != mode:
                    continue
                _pub = _m.get("published_at") or ""
                if not _pub:
                    continue
                _pub_ist = datetime.fromisoformat(_pub.replace("Z", "+00:00")).astimezone(IST_TZ).strftime("%Y-%m-%d")
                if _pub_ist == today_ist:
                    print(f"[sop] {mode} already published today ({today_ist}, id={_m.get('video_id')}); skipping duplicate run.")
                    return
        except Exception as _exc:
            print(f"[sop] Daily guard check skipped: {_exc}")

    if mode == "long_1":
        # Pick the first pending pack whose long_1 has not been uploaded yet
        pack_idx = next(
            (i for i, p in enumerate(raw_queue) if p.get("status", "pending") == "pending" and "long_1" not in (p.get("uploaded_ids") or {})),
            None,
        )
    elif mode in ("short_1", "short_2"):
        # Prefer the active pending pack that already has long_1 uploaded (for cross-linking) and still needs this short role
        pack_idx = next(
            (
                i for i, p in enumerate(raw_queue)
                if p.get("status", "pending") == "pending"
                and "long_1" in (p.get("uploaded_ids") or {})
                and mode not in (p.get("uploaded_ids") or {})
            ),
            None,
        )
        if pack_idx is None:
            pack_idx = next(
                (i for i, p in enumerate(raw_queue) if p.get("status", "pending") == "pending" and mode not in (p.get("uploaded_ids") or {})),
                None,
            )
    else:
        pack_idx = next((i for i, p in enumerate(raw_queue) if p.get("status", "pending") == "pending"), None)
    if pack_idx is None:
        raw_queue = _auto_refill_cluster_packs(client, topics_file, history_file)
        pack_idx = 0 if raw_queue else None
    if pack_idx is None:
        print("No pending Cluster Packs available.")
        return

    pack = raw_queue[pack_idx]
    slots = compute_staggered_ist_slots()
    past_titles = json.loads(history_file.read_text(encoding="utf-8")) if history_file.exists() else []
    playlist_title = pack.get("playlist_title")
    playlist_state: Dict[str, Optional[str]] = {"playlist_id": pack.get("playlist_id")}

    uploaded_ids: Dict[str, str] = dict(pack.get("uploaded_ids") or {})

    roles_to_run: List[str]
    if mode == "paired_duo":
        # Standard Operating Procedure: 1 Long (published first) + 1 Short (funnels to that Long)
        short_1_target = (pack.get("shorts") or [{}])[0].get("target_long", "long_1")
        roles_to_run = [short_1_target, "short_1"]
    elif mode == "long_1":
        roles_to_run = ["long_1"]
    elif mode == "longs_only":
        roles_to_run = ["long_1", "long_2"]
    elif mode in ("short_1", "short_2", "short_3"):
        roles_to_run = [mode]
    elif mode == "single_long":
        # No isolated Longs: always pair with short_1 so viewers are funneled in
        roles_to_run = ["long_1", "short_1"]
    elif mode == "single_short":
        short_1_target = (pack.get("shorts") or [{}])[0].get("target_long", "long_1")
        roles_to_run = ["short_1"] if short_1_target in uploaded_ids else [short_1_target, "short_1"]
    else:
        roles_to_run = ["long_1", "long_2", "short_1", "short_2", "short_3"]

    rendered_blueprints: Dict[str, YouTubeBlueprint] = {}
    rendered_chapters: Dict[str, List[tuple[str, str]]] = {}
    items_summary: List[Dict[str, Any]] = []
    default_cta_url = "https://www.youtube.com/@SanatanShastraGyanHindi?sub_confirmation=1"

    # 1. Process Longs first so Shorts and Longs can cross-link by exact video_id
    for long_role in ("long_1", "long_2"):
        if long_role not in roles_to_run or long_role not in pack:
            continue
        if long_role in uploaded_ids and mode != "dry_run":
            print(f"[sop] Reusing already-published {long_role}: https://www.youtube.com/watch?v={uploaded_ids[long_role]}")
            continue
        item = pack[long_role]
        seed = _pack_to_seed_topic(pack, item, is_short=False)
        niche = DEFAULT_CHANNEL_NICHE.format(format="long_form", cta_url=default_cta_url)
        bp = generate_video_blueprint(client, niche, past_titles, seed)
        rendered_blueprints[long_role] = bp
        if mode == "dry_run":
            work_dir = Path("./build_artifacts") / pack["cluster_id"] / long_role
            thumb_a, thumb_b, thumb_c = generate_long_ab_thumbnails(
                lambda p, out, ar: generate_image_asset(client, p, out, ar, fallback_title=bp.seo_title),
                bp.seo_title,
                bp.thumbnail_headline,
                bp.thumbnail_headline_b,
                getattr(bp, "thumbnail_headline_c", bp.thumbnail_headline),
                work_dir,
                prefix=long_role,
                thumbnail_prompt=bp.thumbnail_prompt or "",
            )
            items_summary.append({
                "role": long_role,
                "video_id": "DRY_RUN",
                "blueprint": bp,
                "ist_label": slots[long_role]["ist_label"],
                "thumb_b": str(thumb_b),
                "thumb_c": str(thumb_c),
                "companion_comment": f"🙏 हर हर महादेव! अगला रहस्य ({item.get('bridge_to_title', '')}) यहाँ देखें।",
            })
            continue

        work_dir = Path("./build_artifacts") / pack["cluster_id"] / long_role
        video_file, thumb_a, chapters = render_video(
            client, bp, work_dir, aspect_ratio="16:9", thumb_prefix=long_role
        )
        rendered_chapters[long_role] = chapters
        desc = build_final_description(
            bp,
            cta_label=item.get("bridge_to_title", "अगला रहस्य"),
            cta_url=default_cta_url,
            chapters=chapters,
            is_short=False,
        )
        long_privacy = "public" if mode == "long_1" else "private"
        long_publish_at = None if mode == "long_1" else slots[long_role]["publish_at_utc"]
        vid = publish_to_youtube(
            video_file,
            thumb_a,
            bp,
            description=desc,
            privacy_status=long_privacy,
            is_short=False,
            publish_at=long_publish_at,
            playlist_title=playlist_title,
            playlist_id=playlist_state.get("playlist_id"),
            playlist_state=playlist_state,
        )
        uploaded_ids[long_role] = vid
        upload_ab_thumbnails_in_studio(
            vid,
            [
                thumb_a,
                work_dir / f"{long_role}_thumb_B.jpg",
                work_dir / f"{long_role}_thumb_C.jpg",
            ],
            titles=[bp.seo_title, bp.alt_title, bp.title_c or bp.alt_title],
        )
        # If a paired Short from this cluster was already published earlier (e.g. via short_2 fallback),
        # immediately link its Related Video pill to this newly uploaded Long video.
        if long_role == "long_1":
            for _s_role, _s_id in uploaded_ids.items():
                if _s_role.startswith("short") and _s_id:
                    print(f"[funnel] Back-linking pre-published {_s_role} ({_s_id}) -> new {long_role} ({vid})")
                    link_related_video_in_studio(short_id=_s_id, long_id=vid, long_title=bp.seo_title)
        past_titles.append(bp.seo_title)
        _record_published_metadata(vid, bp, cluster_id=pack["cluster_id"], role=long_role)
        export_blueprint_markdown(vid, bp, item.get("bridge_to_title", "अगला रहस्य"), default_cta_url, chapters)
        comment_text = (
            f"🙏 हर हर महादेव! इस रहस्य का अगला भाग यहाँ देखें 👇\n"
            f"{item.get('bridge_to_title', 'अगला रहस्य')}: {default_cta_url}"
        )
        items_summary.append({
            "role": long_role,
            "video_id": vid,
            "blueprint": bp,
            "ist_label": slots[long_role]["ist_label"],
            "thumb_b": str(work_dir / f"{long_role}_thumb_B.jpg"),
            "thumb_c": str(work_dir / f"{long_role}_thumb_C.jpg"),
            "companion_comment": comment_text,
        })

    # Cross-link Long 1 <-> Long 2 descriptions & comments
    if mode != "dry_run" and "long_1" in uploaded_ids and "long_2" in uploaded_ids:
        id1, id2 = uploaded_ids["long_1"], uploaded_ids["long_2"]
        for src_role, dst_role, dst_id in (("long_1", "long_2", id2), ("long_2", "long_1", id1)):
            if src_role not in rendered_blueprints or src_role not in rendered_chapters:
                continue
            dst_title = (
                rendered_blueprints[dst_role].seo_title
                if dst_role in rendered_blueprints
                else pack.get(dst_role, {}).get("topic", "अगला रहस्य")
            )
            cross_line = f"👉 इस रहस्य का अगला भाग ({dst_title}) यहाँ देखें: https://www.youtube.com/watch?v={dst_id}"
            new_desc = build_final_description(
                rendered_blueprints[src_role],
                cta_label=dst_title,
                cta_url=f"https://www.youtube.com/watch?v={dst_id}",
                chapters=rendered_chapters[src_role],
                is_short=False,
                cross_link_line=cross_line,
            )
            update_video_description(uploaded_ids[src_role], new_desc)
            post_initial_comment(
                uploaded_ids[src_role],
                dst_title,
                f"https://www.youtube.com/watch?v={dst_id}",
            )

    # 2. Process 3 paired Shorts funneling into Long 1 & Long 2
    ran_short_roles: List[str] = []
    for idx, short_item in enumerate(pack.get("shorts", []), start=1):
        short_role = short_item.get("role", f"short_{idx}")
        if short_role not in roles_to_run:
            continue
        ran_short_roles.append(short_role)
        if short_role in uploaded_ids and mode != "dry_run":
            print(f"[sop] Reusing already-published {short_role}: https://www.youtube.com/watch?v={uploaded_ids[short_role]}")
            continue
        target_long = short_item.get("target_long", "long_1")
        target_id = uploaded_ids.get(target_long)
        target_title = None
        if target_long in rendered_blueprints:
            target_title = rendered_blueprints[target_long].seo_title
        elif target_id and Path("published_metadata.json").exists():
            try:
                _meta_list = json.loads(Path("published_metadata.json").read_text(encoding="utf-8"))
                target_title = next(
                    (m.get("title") for m in reversed(_meta_list) if m.get("video_id") == target_id and m.get("title")),
                    None,
                )
            except Exception:
                target_title = None
        if not target_id:
            target_id, fallback_title = _resolve_fallback_long_target(
                f"{short_item.get('topic', '')} {pack.get('sub_niche', '')}"
            )
            if target_id and not target_title:
                target_title = fallback_title
        target_url = f"https://www.youtube.com/watch?v={target_id}" if target_id else default_cta_url
        if not target_title:
            target_title = pack.get(target_long, {}).get("topic", "पूरा रहस्य")[:55]

        seed = _pack_to_seed_topic(pack, short_item, is_short=True)
        niche = DEFAULT_CHANNEL_NICHE.format(format="shorts", cta_url=target_url)
        bp = generate_video_blueprint(client, niche, past_titles, seed)
        if mode == "dry_run":
            items_summary.append({
                "role": short_role,
                "video_id": "DRY_RUN",
                "blueprint": bp,
                "ist_label": slots[short_role]["ist_label"],
                "target_long_id": target_long,
                "companion_comment": f"📺 पूरा रहस्य यहाँ देखें: {target_url}",
            })
            continue

        work_dir = Path("./build_artifacts") / pack["cluster_id"] / short_role
        if short_style == "puppet_story":
            from puppet_engine.build_short import build_puppet_short

            video_file, sb = build_puppet_short(
                topic=short_item.get("topic", seed),
                output_mp4=work_dir / f"{short_role}_puppet.mp4",
            )
            clean_title = validate_pure_hindi_title(sb.title_hi, is_short=True)
            bp = YouTubeBlueprint(
                approved=True,
                seo_title=clean_title,
                alt_title=validate_pure_hindi_title(sb.alt_title_hi or sb.title_hi, is_short=True),
                seo_description_intro=sb.description_hi,
                key_takeaways=[sb.beats[0].narration_hi[:80], sb.beats[-1].narration_hi[:80], "सनातन शास्त्र ज्ञान"],
                tags=(list(sb.tags or []) + ["sanatan dharma", "hindu mythology", "shorts", "hindi", "katha", "puran", "gyan"])[:15],
                thumbnail_headline=re.sub(r"\s*#shorts\b", "", clean_title, flags=re.IGNORECASE).strip(),
                thumbnail_prompt="2D cutout puppet style Indian mythology",
                scenes=[],
            )
            raw_frame = work_dir / f"{short_role}_frame.png"
            thumb_file = work_dir / f"{short_role}_thumb.jpg"
            subprocess.run(
                ["ffmpeg", "-y", "-ss", "1.0", "-i", str(video_file), "-vframes", "1", str(raw_frame)],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            from thumbnail_generator import compose_thumbnail

            compose_thumbnail(
                raw_frame,
                bp.thumbnail_headline,
                thumb_file,
                width=1080,
                height=1920,
                is_short=True,
            )
            chapters = []
        else:
            video_file, thumb_file, chapters = render_video(
                client, bp, work_dir, aspect_ratio="9:16", thumb_prefix=short_role
            )
        cross_line = (
            f"📺 पूरा वीडियो देखें ({target_title}): {target_url}"
            if target_id
            else ""
        )
        desc = build_final_description(
            bp,
            cta_label=f"पूरा वीडियो देखने के लिए ऊपर Related Video पर क्लिक करें ({target_title[:45]})",
            cta_url=target_url,
            chapters=chapters,
            is_short=True,
            cross_link_line=cross_line,
        )
        vid = publish_to_youtube(
            video_file,
            thumb_file,
            bp,
            description=desc,
            privacy_status="public",
            is_short=True,
            publish_at=None,
            playlist_title=playlist_title,
            playlist_id=playlist_state.get("playlist_id"),
            playlist_state=playlist_state,
        )
        uploaded_ids[short_role] = vid
        past_titles.append(bp.seo_title)
        _record_published_metadata(vid, bp, cluster_id=pack["cluster_id"], role=short_role)
        comment_text = _build_short_comment_cta(target_title)
        post_initial_comment(vid, target_title, target_url, comment_text=comment_text, is_short=True)
        pin_comment_in_studio(vid)
        if target_id:
            link_related_video_in_studio(short_id=vid, long_id=target_id, long_title=target_title)
        items_summary.append({
            "role": short_role,
            "video_id": vid,
            "blueprint": bp,
            "ist_label": slots[short_role]["ist_label"],
            "target_long_id": target_id or target_long,
            "companion_comment": comment_text,
        })

    if mode in ("short_2", "short_3") and not ran_short_roles and mode != "dry_run":
        # Never reuse a generic duplicate fallback prompt against the same cluster.
        # Only run a Short if there is a genuinely unique pending topic queued.
        alt_idx = None
        for idx_q, q_item in enumerate(raw_queue):
            if idx_q == pack_idx or not isinstance(q_item, dict) or q_item.get("status") != "pending":
                continue
            q_shorts = q_item.get("shorts") or []
            if q_shorts and isinstance(q_shorts[0], dict) and q_shorts[0].get("topic"):
                cand = str(q_shorts[0]["topic"])
                if not _is_recent_duplicate_title(cand, history_file):
                    alt_idx = idx_q
                    break
        if alt_idx is None:
            print(f"[sop] {mode} skipped cleanly — no unique pending Short topic available (prevents duplicates).")
        else:
            alt_pack = raw_queue[alt_idx]
            alt_short = alt_pack["shorts"][0]
            alt_seed = f"{alt_short['topic']} — {alt_short.get('hook', '')} {alt_short.get('core_fact', '')}".strip()
            fb_long_id, fb_long_title = _resolve_fallback_long_target(
                f"{alt_short.get('topic', '')} {alt_pack.get('sub_niche', '')}"
            )
            fb_url = f"https://www.youtube.com/watch?v={fb_long_id}" if fb_long_id else default_cta_url
            fb_label = fb_long_title or "पूरा रहस्य यहाँ देखें"
            print(
                f"[sop] {mode} pulling unique pending Short from cluster '{alt_pack.get('cluster_id')}' "
                f"(funneling to Long={fb_long_id or 'none'})."
            )
            alt_vid = run_pipeline(
                seed_topic=alt_seed,
                cta_label=fb_label,
                cta_url=fb_url,
                video_format="shorts",
                privacy_status="public",
                history_file=history_file,
                dry_run=False,
                target_long_id=fb_long_id,
                target_long_title=fb_long_title,
                cluster_id=alt_pack.get("cluster_id"),
                role=mode,
                playlist_title=alt_pack.get("playlist_title"),
                playlist_id=alt_pack.get("playlist_id"),
            )
            if alt_vid:
                # Keep alt_pack pending so its long_1 is NOT skipped; record short_1 to prevent duplicates.
                alt_uploaded = dict(alt_pack.get("uploaded_ids") or {})
                alt_uploaded["short_1"] = alt_vid
                alt_pack["uploaded_ids"] = alt_uploaded
                if "long_1" in alt_uploaded:
                    alt_pack["status"] = "completed"
                raw_queue[alt_idx] = alt_pack
                items_summary.append({
                    "role": mode,
                    "video_id": alt_vid,
                    "blueprint": YouTubeBlueprint(
                        approved=True,
                        seo_title=str(alt_short.get("topic") or mode),
                        alt_title=str(alt_short.get("topic") or mode),
                        seo_description_intro="",
                        key_takeaways=["", "", ""],
                        tags=["sanatan dharma", "hindu mythology", "shorts", "hindi", "katha", "puran", "gyan", "vedas", "shastra", "bhakti"],
                        thumbnail_headline="",
                        thumbnail_prompt="",
                        scenes=[],
                    ),
                    "ist_label": slots[mode]["ist_label"],
                    "target_long_id": fb_long_id or "paired Long",
                    "companion_comment": _build_short_comment_cta(fb_long_title),
                })

    if mode != "dry_run":
        history_file.write_text(json.dumps(past_titles, indent=2, ensure_ascii=False), encoding="utf-8")
        if playlist_state.get("playlist_id"):
            raw_queue[pack_idx]["playlist_id"] = playlist_state["playlist_id"]
        if uploaded_ids:
            raw_queue[pack_idx]["uploaded_ids"] = uploaded_ids
        expected_roles = [r for r in ("long_1", "long_2") if r in pack] + [
            s.get("role", f"short_{i}") for i, s in enumerate(pack.get("shorts", []), start=1)
        ]
        if mode in ("full_cluster", "paired_duo", "single_long", "single_short") or (
            expected_roles and all(r in uploaded_ids for r in expected_roles)
        ) or (
            mode == "short_2" and "long_1" in uploaded_ids and "short_1" in uploaded_ids
        ):
            raw_queue[pack_idx]["status"] = "completed"
        topics_file.write_text(json.dumps(raw_queue, indent=2, ensure_ascii=False), encoding="utf-8")

    generate_studio_handoff(pack, items_summary, playlist_state.get("playlist_id"))


def run_pipeline(
    seed_topic: str,
    cta_label: str,
    cta_url: str,
    video_format: Literal["long_form", "shorts"] = "long_form",
    privacy_status: Literal["public", "unlisted", "private"] = "public",
    history_file: Path = Path("published_titles.json"),
    dry_run: bool = False,
    target_long_id: Optional[str] = None,
    target_long_title: Optional[str] = None,
    cluster_id: Optional[str] = None,
    role: Optional[str] = None,
    playlist_title: Optional[str] = None,
    playlist_id: Optional[str] = None,
) -> Optional[str]:
    keys = get_gemini_keys()
    if not keys:
        raise EnvironmentError("Set GEMINI_API_KEY (or GEMINI_API_KEY_2 / GEMINI_API_KEYS).")
    client = genai.Client(api_key=keys[0], http_options=types.HttpOptions(timeout=45_000))
    past_titles = (
        json.loads(history_file.read_text(encoding="utf-8"))
        if history_file.exists()
        else []
    )
    is_short = video_format == "shorts"
    if is_short and not target_long_id:
        match_v = re.search(r"[?&]v=([A-Za-z0-9_-]{11})", cta_url or "")
        if match_v:
            target_long_id = match_v.group(1)
            target_long_title = target_long_title or cta_label
        else:
            target_long_id, fb_title = _resolve_fallback_long_target(seed_topic)
            if target_long_id:
                target_long_title = target_long_title or fb_title
                cta_url = f"https://www.youtube.com/watch?v={target_long_id}"
                cta_label = target_long_title

    channel_niche = DEFAULT_CHANNEL_NICHE.format(format=video_format, cta_url=cta_url)

    blueprint = generate_video_blueprint(client, channel_niche, past_titles, seed_topic)
    if not blueprint.approved:
        print(f"Skipped topic per policy/dedup gate: {blueprint.rejection_reason}")
        return None

    if dry_run:
        print(blueprint.model_dump_json(indent=2))
        return None

    aspect_ratio = "16:9" if video_format == "long_form" else "9:16"
    work_dir = Path("./build_artifacts")
    video_file, thumb_file, chapters = render_video(
        client,
        blueprint,
        work_dir,
        aspect_ratio=aspect_ratio,
    )
    cross_line = (
        f"📺 पूरा वीडियो देखें ({target_long_title or cta_label}): {cta_url}"
        if is_short and target_long_id
        else ""
    )
    description = build_final_description(
        blueprint,
        cta_label,
        cta_url,
        chapters,
        is_short=is_short,
        cross_link_line=cross_line,
    )

    video_id = publish_to_youtube(
        video_file,
        thumb_file,
        blueprint,
        description=description,
        privacy_status=privacy_status,
        is_short=is_short,
        playlist_title=playlist_title,
        playlist_id=playlist_id,
    )

    export_blueprint_markdown(video_id, blueprint, cta_label, cta_url, chapters)
    post_initial_comment(
        video_id,
        target_long_title or cta_label,
        cta_url,
        comment_text=_build_short_comment_cta(target_long_title or "") if is_short else None,
        is_short=is_short,
    )
    if is_short and target_long_id:
        link_related_video_in_studio(
            short_id=video_id,
            long_id=target_long_id,
            long_title=target_long_title or "",
        )
    if not is_short:
        ab_ok = upload_ab_thumbnails_in_studio(
            video_id,
            [
                thumb_file,
                work_dir / "long_thumb_B.jpg",
                work_dir / "long_thumb_C.jpg",
            ],
            titles=[
                blueprint.seo_title,
                blueprint.alt_title,
                blueprint.title_c or blueprint.alt_title,
            ],
        )
        if not ab_ok:
            print(
                f"[SOP WARN] 3-way A/B thumbnail upload did not complete in Studio for {video_id}. "
                "Ensure studio_auth_state.json / YOUTUBE_STUDIO_STORAGE_STATE is configured."
            )
    pin_comment_in_studio(video_id)

    past_titles.append(blueprint.seo_title)
    history_file.write_text(
        json.dumps(past_titles, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    _record_published_metadata(video_id, blueprint, cluster_id=cluster_id, role=role)
    if video_format == "long_form":
        q_file = Path("topics_queue.json")
        try:
            queue = json.loads(q_file.read_text(encoding="utf-8")) if q_file.exists() else []
            teaser_item = {
                "seed_topic": (
                    f"35-second cliffhanger Teaser Short for '{blueprint.seo_title}': "
                    "Reveal the single most astonishing fact from this story and tell viewers "
                    "'पूरा रहस्य ऊपर दिए गए लिंक पर देखें!'"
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
    return video_id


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
    parser.add_argument(
        "--style",
        choices=["cinematic", "puppet_story"],
        default="cinematic",
        help="Short rendering style (default: cinematic; puppet_story = 100% free 2D cutout puppet Shorts)",
    )
    parser.add_argument(
        "--mode",
        choices=[
            "dry_run",
            "paired_duo",
            "single_short",
            "single_long",
            "full_cluster",
            "long_1",
            "longs_only",
            "short_1",
            "short_2",
            "short_3",
        ],
        default=None,
        help="Execution mode (default SOP: full_cluster = 2 Longs + 2 paired Shorts + 1 additional Short daily)",
    )
    args = parser.parse_args()

    if args.style == "puppet_story" and args.format == "shorts":
        from puppet_engine.build_short import build_puppet_short

        seed_t = args.topic or (pop_next_topic(args.topics_file) or {}).get("seed_topic", "चाणक्य का रहस्य")
        out_mp4, sb = build_puppet_short(topic=seed_t)
        if args.dry_run:
            print(f"[DRY RUN] Puppet Short ready: {out_mp4} ({sb.title_hi})")
            return
        bp_stub = YouTubeBlueprint(
            approved=True,
            seo_title=validate_pure_hindi_title(sb.title_hi, is_short=True),
            alt_title=validate_pure_hindi_title(sb.alt_title_hi or sb.title_hi, is_short=True),
            seo_description_intro=sb.description_hi,
            key_takeaways=[sb.beats[0].narration_hi[:80], sb.beats[-1].narration_hi[:80], "सनातन शास्त्र ज्ञान"],
            tags=(list(sb.tags or []) + ["sanatan dharma", "hindu mythology", "shorts", "hindi", "katha", "puran", "gyan", "vedas", "dharmik", "bharat"])[:15],
            thumbnail_headline=sb.beats[-1].top_callout[-1] if sb.beats and sb.beats[-1].top_callout else "रहस्य!",
            thumbnail_prompt="2D cutout puppet style Indian mythology",
            scenes=[],
        )
        puppet_raw = out_mp4.with_suffix(".raw.png")
        puppet_thumb = out_mp4.with_suffix(".jpg")
        subprocess.run(
            ["ffmpeg", "-y", "-ss", "1.0", "-i", str(out_mp4), "-vframes", "1", str(puppet_raw)],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        from thumbnail_generator import compose_thumbnail

        compose_thumbnail(
            puppet_raw,
            re.sub(r"\s*#shorts\b", "", bp_stub.seo_title, flags=re.IGNORECASE).strip(),
            puppet_thumb,
            width=1080,
            height=1920,
            is_short=True,
        )
        vid = publish_to_youtube(
            out_mp4, puppet_thumb,
            bp_stub, description=sb.description_hi, privacy_status=args.privacy, is_short=True,
        )
        print(f"Published puppet_story ({args.privacy}): https://www.youtube.com/watch?v={vid}")
        return

    if args.mode and not args.topic:
        effective_mode = "dry_run" if args.dry_run else args.mode
        run_cluster_pack(
            topics_file=args.topics_file,
            mode=effective_mode,
            privacy_status=args.privacy,
            short_style=args.style,
        )
        return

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
