---
name: mytho-cinema-movie
description: >-
  Use this skill when the user asks to create a cinematic Hindi mythological
  Short Movie or mystery documentary modeled after Krishn Kehte hai
  (25fps, locked-character true I2V shots, zero burnt-in subtitles, multi-voice
  audio drama mastered to -9.5 LUFS with 0-2% silence, and movie-poster thumbnail).
---

# Mytho Cinema Movie Skill

Creates Hollywood-paced, consistent-character Hindi mythological **Short Movies** (`Action Audio-Drama`, `V1`) and **Mystery Documentaries** (`V2`) reverse-engineered from **Krishn Kehte hai** (`n0XW1A5I7Dg`, 5.9M views & `hpWIuNzAarc`, 3.6M views).

## Reference Guides (Read On Demand)

- **Story & Hook Templates:** [story_archetypes.md](./references/story_archetypes.md)
- **Visual Direction & Hybrid I2V Rules:** [cinematography.md](./references/cinematography.md)
- **Multi-Voice Audio Drama & `-9.5 LUFS` Mix:** [audio_mix_spec.md](./references/audio_mix_spec.md)
- **SFX Mapping Manifest:** [sfx_manifest.json](./resources/sfx_manifest.json)

## Prerequisites

- `google-genai >= 2.30.1` (workspace `.venv` has `3.7.0`)
- `ffmpeg` and `ffprobe` on `PATH`
- `.env` with `GEMINI_API_KEY` (owner of your custom Hindi TTS voices; check that no stale Windows User `GEMINI_API_KEY` overrides it)
- Real CC0 SFX & ambient beds in `assets/sfx_custom/` (14 WAVs ready)
- Channel watermark at `branding/profile_logo.jpg`

## Step-by-Step Workflow

### 1. Choose Archetype & Build Storyboard
Pick **`action`** (`V1`: 15–20s SFX-only cold open → crowd war-chant → narrator + multi-voice character dialogue) or **`documentary`** (`V2`: `"कल्पना कीजिए..."` paradox opener → 4-question curiosity stack → 5-act story).

```powershell
.\.venv\Scripts\python.exe .agents/skills/mytho-cinema-movie/scripts/build_storyboard.py `
  --topic "यमलोक का पहला न्याय: गरुड़ पुराण की पूरी कथा" `
  --archetype action `
  --target-minutes 8 `
  --out output/cinema_run/storyboard.json
```

Verify `storyboard.json` contains:
- `character_bible` (1–2+ lead characters with locked face/crown/attire/weapon descriptors)
- `world_palette` (natural filmic colors — never neon oversaturated)
- `beats[]` with `speaker`, `emotion`, `sfx_tags`, `shot_type` (`i2v` for cold open + climax, `parallax` for middle atmosphere), and `duration_sec` (~5.8s median)

### 2. Cost Confirmation Gate (MANDATORY Before Paid I2V Calls)
Count how many shots are marked `shot_type == "i2v"` before running Stage 3. Report the exact count (e.g., `"18 gemini-omni-1.2-flash I2V clips + 52 local 2.5D parallax shots"`) and confirm with the user before spending paid video-generation quota. Use `--mode parallax_only` for a `$0` dry-run preview.

### 3. Generate Character Turnarounds, Keyframes & Shots
```powershell
.\.venv\Scripts\python.exe .agents/skills/mytho-cinema-movie/scripts/generate_shots.py `
  --storyboard output/cinema_run/storyboard.json `
  --workdir output/cinema_run `
  --mode hybrid `
  --resolution 1080p
```
- Uses `gemini-omni-1.2-flash` (`--first-frame` + up to 6 `--image` character reference sheets) for `i2v` shots when `ENABLE_I2V=true`.
- Uses `depth_parallax.py` (CPU Depth-Anything-V2-Small ONNX) for `parallax` shots.
- Never falls back to Wikimedia diagrams or concentric orange ovals; aborts cleanly on missing real artwork.

### 4. Synthesize Multi-Voice Cinema Audio Drama
```powershell
.\.venv\Scripts\python.exe .agents/skills/mytho-cinema-movie/scripts/mix_audio_drama.py `
  --storyboard output/cinema_run/storyboard.json `
  --workdir output/cinema_run
```
- Uses `Gemini 3.8 Flash TTS` (prefers `.env` key) with speaker casting (`narrator`, `villain`, `deity`, `crowd_chant`).
- Strips dead pauses `>0.25s`, layers Foley from [sfx_manifest.json](./resources/sfx_manifest.json) + continuous ambient score (`0.0–1.6%` silence), and masters to **`-9.5 LUFS`** (`action`: `LRA ~6–7 LU`; `documentary`: `LRA ~3–4 LU`).
- Also exports external `captions.srt` for YouTube CC upload.

### 5. Clean Cinema Assembly & Automated QA Verification
```powershell
.\.venv\Scripts\python.exe .agents/skills/mytho-cinema-movie/scripts/assemble_cinema.py `
  --storyboard output/cinema_run/storyboard.json `
  --workdir output/cinema_run `
  --logo branding/profile_logo.jpg
```
- Outputs `final_movie.mp4` at **`25 fps`**, **`16:9`**, **zero burnt-in subtitles**, **zero HUD/progress bar/waveform**, subtle bottom-right logo watermark, plus movie-poster `thumbnail_movie.jpg`.
- Runs mandatory QA checks via `ffprobe` & `ffmpeg`:
  - `fps == 25`
  - Loudness between `-11.0` and `-8.0 LUFS`
  - Silence `< 2.5%`
  - Saves `qa_contact_sheet.jpg` (16 frames across full runtime) for visual inspection before uploading.

## Verification Checklist
1. Inspect `output/cinema_run/qa_contact_sheet.jpg` visually — confirm consistent lead character appearance from `00:00` to final scene, bright filmic grade, zero tofu boxes, zero eagles/off-topic fallbacks.
2. Listen to the first 60s of `output/cinema_run/master_audio.m4a` — confirm zero dead air, clear dialogue separation, and punchy SFX cold open.
3. Inspect `output/cinema_run/thumbnail_movie.jpg` — confirm conflict framing, crisp Devanagari typography, brightness `50–110/255`, and contrast `>= 40`.
