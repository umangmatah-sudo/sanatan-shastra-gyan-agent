# Multi-Voice Audio Drama & Mastering Spec

Derived directly from `V1_Mahishasur_5.9M` (`-8.9 LUFS`, `7.3 LU` LRA, `1.6%` silence) and `V2_ShivaBrahma_3.6M` (`-9.8 LUFS`, `2.9 LU` LRA, `0.0%` silence).

## Loudness & Silence Targets
| Mode | Target LUFS | True Peak | Target LRA | Max Silence % |
| :--- | :---: | :---: | :---: | :---: |
| **`action` (`V1`)** | **`-9.5 LUFS`** | `-1.0 dBTP` | `5.5–7.5 LU` | `< 2.0%` |
| **`documentary` (`V2`)** | **`-10.0 LUFS`** | `-1.0 dBTP` | `2.8–4.5 LU` | `< 1.0%` |

## Multi-Voice Casting Map
Always prioritize the `.env` `GEMINI_API_KEY` (`..Heew` owns your custom voices; beware stale Windows User env overrides!).

| Speaker Tag | Role | Processing Recipe |
| :--- | :--- | :--- |
| `narrator` | Deep cinema baritone | Custom Gemini TTS `voice_gzl2mpfuwjma` (or Shorts `voice_cwjn1edpzh3y`), gentle `+1.6dB @ 160Hz`, `+2.6dB @ 3.4kHz`, slight room air (`aecho=0.8:0.86:22:0.08`). |
| `villain` | Yamraj / Mahishasur / Rakshasa / Senapati | Separate TTS take pitched down (`asetrate=44100*0.86,aresample=44100,atempo=1.16` ≈ `-2.6 semitones`) + warm low-mid boost (`+3dB @ 110Hz`) + hall slap (`aecho=0.8:0.8:38:0.18`). |
| `deity` | Shiva / Vishnu / Hanuman / Durga | Calm steady delivery + gentle celestial reverb (`aecho=0.8:0.88:55:0.22`) + airy shine (`+2.2dB @ 8kHz`). |
| `hero_mortal` | Indra / Devotee / Arjun / Soul | Crisp dry close-mic presence, zero heavy echo. |
| `crowd_chant` | Army / Devotees | Layer 4 copies with staggered delays (`0ms, 38ms, 74ms, 118ms`) and slight pitch offsets (`0.94x, 0.99x, 1.03x, 1.08x`) + wide cavern reverb + mix with `crowd_roar.wav`. |

## Zero Dead-Air Rule
1. Run `silenceremove=start_periods=1:start_threshold=-42dB:start_silence=0.04:stop_periods=-1:stop_duration=0.22:stop_threshold=-40dB:stop_silence=0.10` on every spoken segment (except deliberate dramatic beats tagged `pause_sec`).
2. Keep continuous ambient music bed (`ambient_dark.wav` for `action`/Narak/Yamalok; `ambient_heaven.wav` for `documentary`/heaven/Vaikuntha) running wall-to-wall under narration with **sidechain ducking** (`ratio=3.5, attack=25ms, release=220ms`) so the audio never drops to cold digital silence.
3. Place Foley hits **exact-frame synchronized** to cold-open actions (`thunder_boom`, `wind_howl`, `bass_drop`, `sword_clash`, `epic_horn`, `fire_crackle`, `ghanta`, `shankh`, `war_drum`).
