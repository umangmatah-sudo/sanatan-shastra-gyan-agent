# Sanatan Shastra Gyan — Channel SOP & Conversation History

This document consolidates all decisions, standard operating procedures (SOPs), and channel context discussed for **Sanatan Shastra Gyan** (`@SanatanShastraGyanHindi`) so everything is preserved in the workspace.

## 1. Channel Identity & Vision
- **Channel:** Sanatan Shastra Gyan (`@SanatanShastraGyanHindi`)
- **Language:** Hindi (Devanagari script for titles, descriptions, voiceover, and burned-in ASS subtitles)
- **Niche:** **Primary Pillar — Garuda Purana (*गरुड़ पुराण*)**: life after death (*मृत्यु के बाद क्या होता है*), Yamdoot (*यमदूत*), Yamraj, Yamalok journey (86,000 yojan / 16 cities), Chitragupta & karma accounting, Vaitarani river, Narak punishments, Pind Daan/13-day rituals, signs before death, and rebirth. Supporting Shastra lore (*Mahabharata*, *Shiv Purana*, *Ramayana*, *Bhagavad Gita*) only as secondary/companion topics.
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

## 4. Daily Funnel SOP (`1 Long + 2 Paired Shorts / day`)
- **Daily Automation (`youtube_agent.yml`):** Runs **every day** in a staggered **1 Long + 2 Shorts = 3 videos/day** cadence (`long_1` first so both Shorts cross-link straight to that day's Long video).
- **No Isolated Long Videos:** Every Long video is paired with 2 Shorts that funnel viewers into it.
- **Publish Order (Peak IST Windows):**
  - `long_1` at **04:00 PM IST** (`30 10 * * *` UTC)
  - `short_1` (paired to `long_1`) at **05:30 PM IST** (`0 12 * * *` UTC)
  - `short_2` (second unique Short, paired to `long_1`) at **08:00 PM IST** (`30 14 * * *` UTC)
- **Live Metadata Safety (`youtube_manager.yml`, `analytics_loop.py`):** Scheduled daily audits run in read-only mode for live titles/descriptions (no automatic `--apply` or unguarded 48–96h title swaps during Shorts seeding). Use manual `workflow_dispatch` with `apply_edits=true` when needed.
- **YouTube Studio Automation (`studio_related_linker.py`):**
  - Set Short **Related Video** to the paired Long video (`1c6f7e2`).
  - Upload **3-way A/B thumbnails** (`977766e`).
  - **Pin a companion comment** linking to the paired Long video (`428edda`).
  - Uses installed Chrome (`156c166`). When interactive Studio login is needed, run `studio_related_linker.py --login` or use the fallback checklist in `studio_handoff.md` (and `studio-handoff-*.zip`).

## 5. Active Cluster & Handoff State
- **Cluster:** `jyotirlinga_rudra_mysteries_20261208`
- **Long 1 (`Favi-v2VVec`):** *12 ज्योतिर्लिंगों की उत्पत्ति का रहस्यमयी सच* (blueprint in `blueprints/Favi-v2VVec.md`, handoff in `studio_handoff.md`).
- **Legacy Rescue Targets:** `_xvBxZ4RF14` (Hanuman 8 Siddhis) and `-UtWtGWF7BQ` (Ashwatthama Short), documented in `studio_handoff.md`.
