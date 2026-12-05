# Sanatan Shastra Gyan — Autonomous Hindi Mythology & Shastra YouTube Agent

Fully autonomous daily YouTube automation pipeline for **Sanatan Shastra Gyan** (`@SanatanShastraGyanHindi`), creating high-retention Hindi videos and Shorts on Hindu Mythology, Puranas (*Garuda Purana*, *Shiv Purana*, *Mahabharata*, *Ramayana*), *Bhagavad Gita*, and Vedic wisdom.

## Features
- **Hindi Storytelling & Viral Packaging:** Gemini generates structured Hindi (Devanagari) scripts with pattern-interrupt hooks, tension bridges, and seamless Shorts loops.
- **Expressive Hindi Voiceover + Devanagari Subtitles:** Uses `hi-IN-MadhurNeural` / `hi-IN-SwaraNeural` (`edge-tts`) with exact word-level timings and `Noto Sans Devanagari` / `Nirmala UI` burned-in ASS subtitles.
- **Cinematic Visuals & Audio Mastering:** 30fps Ken Burns motion, optional Cloudflare Workers AI (`flux-1-schnell`) art or sacred-mandala fallback, plus CC0 SFX & 3-act ambient music bed.
- **Self-Sustaining Growth Loop:**
  - `trend_watcher.py` monitors Indian festival, temple, and cultural news RSS feeds.
  - `analytics_loop.py` + `outlier_miner.py` track performance, auto-rescue underperforming titles after 48h, mine viewer comment questions into Shorts, and auto-refill `topics_queue.json`.

## Setup
1. Install dependencies & validate:
   ```bash
   pip install -r requirements.txt
   python validate_pipeline.py
   ```
2. Generate a channel-specific `YOUTUBE_REFRESH_TOKEN` (select **Sanatan Shastra Gyan** in the OAuth channel picker):
   ```bash
   python get_refresh_token.py
   ```
3. Push to a private GitHub repository and add Repository Secrets:
   - `GEMINI_API_KEY`
   - `YOUTUBE_CLIENT_ID`
   - `YOUTUBE_CLIENT_SECRET`
   - `YOUTUBE_REFRESH_TOKEN`
   - *(Optional, for AI-generated scene art)* `CF_ACCOUNT_ID`, `CF_API_TOKEN`
