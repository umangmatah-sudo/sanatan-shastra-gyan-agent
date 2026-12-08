# Sanatan Shastra Gyan — Channel SOP & Conversation History

This document consolidates all decisions, standard operating procedures (SOPs), and channel context discussed for **Sanatan Shastra Gyan** (`@SanatanShastraGyanHindi`) so everything is preserved in the workspace.

## 1. Channel Identity & Vision
- **Channel:** Sanatan Shastra Gyan (`@SanatanShastraGyanHindi`)
- **Language:** Hindi (Devanagari script for titles, descriptions, voiceover, and burned-in ASS subtitles)
- **Niche:** Hindu Mythology, Shastras (*Garuda Purana*, *Shiv Purana*, *Mahabharata*, *Ramayana*, *Bhagavad Gita*), Vedic wisdom, Jyotirlinga/temple mysteries, and Puranic prophecies.
- **Branding Assets:** `branding/channel_banner.jpg`, `branding/profile_logo.jpg`
- **Architecture:** Autonomous daily YouTube pipeline (`autonomous_youtuber.py`, GitHub Actions) modeled after `autostack-lab-youtube-agent`.

## 2. Viral Content & Packaging Rules
- **High-Stakes Curiosity Hooks (`winning_playbook.json`):**
  - Focus on immortality/Chiranjivis, curses, apocalyptic Kalyug prophecies, and sacred mysteries (e.g., Mahakal Bhasma, Agnistambh, 12 Jyotirlingas).
  - Avoid generic textbook titles/endings (`a4f59d7`), low-stakes trivia, and generic lifestyle/ritual tips.
- **3-Way A/B Thumbnails (`977766e`, `5fda998`):**
  - Always generate and upload **3 thumbnails** (`thumb_A`, `thumb_B`, `thumb_C`) for every long-form upload so YouTube A/B testing can run.
  - Hero-right aura layout, watermark crop, topic-aware Wikimedia/AI fallback, clean headline wrapping without truncation.
  - Saved background assets: `assets/thumbnail_bgs/`.

## 3. Google Trends & Panchang Integration
- **Trend-Driven Topic Selection (`google_trends.py`, `trend_watcher.py`, `panchang_context.py`):**
  - Channel content revolves around trending topics in India within the Sanatana/mythology niche, aligned with the Hindu Panchang (`9ff2a0d`, `f13acda`).
  - Off-season festivals (e.g., Diwali/Holi when not in season) and monthly roundups are filtered out.
  - Trend snapshots and queue state are persisted in `google_trends_snapshot.json`, `trend_state.json`, and `topics_queue.json`.

## 4. Daily Full-Cluster Funnel SOP (`2 Longs + 2 Paired Shorts + 1 Additional Short`)
- **Daily Automation (`youtube_agent.yml`):** Runs **every day at `08:00 AM IST` (`02:30 UTC`)** in `full_cluster` mode (`2 Longs + 3 Shorts = 5 videos/day`).
- **No Isolated Long Videos:** Every Long video is paired with a Short that funnels viewers into it, plus 1 additional Short (`short_3`).
- **Publish Order (Evening Pair + Night Pair + Late-Night Additional Short):**
  - `long_1` at **06:00 PM IST** (Evening)
  - `short_1` (paired to `long_1`) at **07:00 PM IST** (Evening)
  - `long_2` at **09:00 PM IST** (Night)
  - `short_2` (paired to `long_2`) at **10:00 PM IST** (Night)
  - `short_3` (additional Short) at **11:00 PM IST** (Late Night)
- **YouTube Studio Automation (`studio_related_linker.py`):**
  - Set Short **Related Video** to the paired Long video (`1c6f7e2`).
  - Upload **3-way A/B thumbnails** (`977766e`).
  - **Pin a companion comment** linking to the paired Long video (`428edda`).
  - Uses installed Chrome (`156c166`). When interactive Studio login is needed, run `studio_related_linker.py --login` or use the fallback checklist in `studio_handoff.md` (and `studio-handoff-*.zip`).

## 5. Active Cluster & Handoff State
- **Cluster:** `jyotirlinga_rudra_mysteries_20261208`
- **Long 1 (`Favi-v2VVec`):** *12 ज्योतिर्लिंगों की उत्पत्ति का रहस्यमयी सच* (blueprint in `blueprints/Favi-v2VVec.md`, handoff in `studio_handoff.md`).
- **Legacy Rescue Targets:** `_xvBxZ4RF14` (Hanuman 8 Siddhis) and `-UtWtGWF7BQ` (Ashwatthama Short), documented in `studio_handoff.md`.
