# Cinematography & Visual Consistency Rules

Derived directly from `V1_Mahishasur_5.9M` and `V2_ShivaBrahma_3.6M` forensic frame analysis.

## Technical Frame Specs
- **Aspect Ratio:** `16:9` (`1920x1080` master, or `1280x720` fast draft)
- **Frame Rate:** **`25 fps`** (cinema cadence matching both reference hits)
- **Shot Duration Distribution:**
  - Median: **`5.8–6.0 sec`**
  - `action` cold open (`0:00–0:60`): 4–6 sweeping continuous shots (`6–14s` via I2V extension or `--first-frame` + `--last-frame`)
  - `documentary` cold open (`0:00–0:60`): 12–14 tighter montage cuts (`3.5–5.0s`)
  - Mid-story: `5.0–7.5s` per shot (`7.0–9.4 cuts/min`)
- **Transitions:** Clean hard cuts between angles; `0.25s` cross-dissolve only across scene/location shifts.

## Clean Cinema Frame Policy (STRICT)
- **NO** burnt-in subtitles on long-form (`captions.srt` exported separately for YouTube CC)
- **NO** top progress bar
- **NO** bottom audio waveform (`showwaves`)
- **NO** tech HUD badges (`"01 // ..."`) or rounded dark boxes
- **ONLY** branding element: small translucent channel logo watermark in the bottom-right corner (`width ~7%`, `opacity ~0.78`, `padding 24px`).

## Locked Character Bible & Turnarounds
1. Before generating scene shots, create **1 canonical reference portrait per recurring character** (`chars/<id>.png`), specifying exact age, skin tone, facial hair, crown/jewelry, dhoti/armor color, cape/shawl, and primary weapon.
2. Repeat the character's exact descriptors in every shot prompt AND pass `chars/<id>.png` via `--image` when calling `gemini-omni-1.2-flash` (supports up to 6 reference images).
3. Include **explicit South Asian ancient Indian features & Nagara/Dravidian sandstone architecture** so models never drift into East Asian or generic Western fantasy looks.

## Film-Grade Color Palette (Kill Neon Oversaturation)
- Target mean brightness: **`65–95 / 255`** (bright skies, readable faces, warm sunlit gold rim light)
- Target saturation: **`85–120`** (avoid `>150` neon orange!)
- `action` palette: sunlit snow/storm blue + volcanic ember amber + crimson silk.
- `documentary` palette: radiant white marble heaven + warm sunlight gold + soft lotus pink + cosmic starfield blue.

## Hybrid Cost-Smart Tiering
- **Tier 1 (`i2v` — `gemini-omni-1.2-flash`):** Opening `0:00–1:30` + Climax final `1:30–2:00` + key dialogue/action reveals.
- **Tier 2 (`parallax` — `depth_parallax.py`):** Atmospheric wide establishing shots, divine still poses, temple pan reveals between I2V beats.
- **ZERO Bad Fallbacks:** Never allow Wikimedia floorplans, random calendar prints, or concentric orange oval placeholders.
