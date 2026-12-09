"""
End-to-end CLI entrypoint for 100% Free 2D Cutout Puppet Shorts.
Usage:
  python -m puppet_engine.build_short --smoke-test
  python -m puppet_engine.build_short --topic "चाणक्य और विषकन्या का रहस्य"
"""

import argparse
import os
from pathlib import Path
from typing import Optional

from .animator import render_puppet_short
from .asset_bootstrap import bootstrap_puppet_assets
from .captions import build_hinglish_ass
from .schema import (
    PUPPET_STORYBOARD_SYSTEM_PROMPT,
    PuppetBeat,
    PuppetCharacterPlacement,
    PuppetStoryboard,
)
from .voice_engine import synthesize_puppet_audio


def _smoke_storyboard() -> PuppetStoryboard:
    """Built-in ~10s 3-beat retention-loop storyboard for zero-API smoke testing."""
    return PuppetStoryboard(
        title_hi="राजा की थाली में रोज़ ज़हर क्यों? 😱 #Shorts",
        alt_title_hi="चाणक्य का सबसे बड़ा रहस्य! #Shorts",
        description_hi="चाणक्य नीति और मौर्य साम्राज्य का यह गुप्त रहस्य जानकर आप हैरान रह जाएंगे।",
        tags=["chanakya", "hindu history", "sanatan", "shorts", "hindi"],
        beats=[
            PuppetBeat(
                beat_number=1,
                narration_hi="रोज़ राजा की थाली में ज़हर मिला देता था, बस एक बूंद।",
                caption_hinglish="ROZ RAJA KI THALI MEIN ZAHAR MILA DETA THA",
                speaker="narrator",
                background="kitchen",
                characters=[
                    PuppetCharacterPlacement(
                        id="cook_villager", position="center", pose="point", expression="smirk"
                    )
                ],
                sunburst=False,
            ),
            PuppetBeat(
                beat_number=2,
                narration_hi="आ गए बूंद बाबा!",
                caption_hinglish="AA GAYE BOOND BABA",
                speaker="character_alt",
                background="palace",
                characters=[
                    PuppetCharacterPlacement(
                        id="king", position="left", pose="idle", expression="shocked"
                    ),
                    PuppetCharacterPlacement(
                        id="rishi_guru", position="right", pose="raise_hand", expression="smirk"
                    ),
                ],
                sunburst=False,
            ),
            PuppetBeat(
                beat_number=3,
                narration_hi="कोई मामूली गुरु नहीं, वो खुद चाणक्य थे, क्योंकि...",
                caption_hinglish="WOH KHUD CHANAKYA THE KYUNKI",
                speaker="narrator",
                background="court",
                characters=[
                    PuppetCharacterPlacement(
                        id="chanakya", position="center", pose="hold_flag", expression="neutral"
                    )
                ],
                sunburst=True,
                top_callout=["Boond Baba the...", "CHANAKYA"],
            ),
        ],
    )


def _generate_storyboard(topic: str) -> PuppetStoryboard:
    from google import genai
    from google.genai import types
    import autonomous_youtuber as ay

    keys = ay.get_gemini_keys()
    if not keys:
        raise EnvironmentError("Set GEMINI_API_KEY to generate custom puppet storyboards.")
    payload = f"Topic: {topic}\nCreate a 6-8 beat (45-55s) retention-loop Hindi Puppet Short."
    for c_idx, active_client in enumerate(ay.get_gemini_clients(genai.Client(api_key=keys[0])), start=1):
        for model_name in ay.TEXT_MODELS:
            try:
                resp = active_client.models.generate_content(
                    model=model_name,
                    contents=payload,
                    config=types.GenerateContentConfig(
                        system_instruction=PUPPET_STORYBOARD_SYSTEM_PROMPT,
                        temperature=0.6,
                        response_mime_type="application/json",
                        response_schema=PuppetStoryboard,
                    ),
                )
                return PuppetStoryboard.model_validate_json(resp.text)
            except Exception as exc:
                print(f"[puppet] Key#{c_idx} {model_name} failed ({exc})")

    nv_json = ay.call_nvidia_nim_text(
        PUPPET_STORYBOARD_SYSTEM_PROMPT, payload, temperature=0.6, json_mode=True
    )
    if nv_json:
        return PuppetStoryboard.model_validate_json(nv_json)
    raise RuntimeError("Could not generate PuppetStoryboard from Gemini or NVIDIA NIM.")


def build_puppet_short(
    topic: Optional[str] = None,
    smoke_test: bool = False,
    output_mp4: Optional[Path] = None,
    work_dir: Path = Path("build_artifacts/puppet_short"),
) -> tuple[Path, PuppetStoryboard]:
    """Generate audio, Hinglish ASS captions, and 5-layer 1080x1920 2D puppet MP4."""
    bootstrap_puppet_assets(Path("assets"))
    sb = _smoke_storyboard() if smoke_test else _generate_storyboard(topic or "चाणक्य का रहस्य")
    out_path = output_mp4 or Path(
        "output/puppet_smoke_test.mp4" if smoke_test else "output/puppet_short.mp4"
    )
    work_dir.mkdir(parents=True, exist_ok=True)
    master_m4a, _voice_wav, beat_infos, rms_30fps, total_dur = synthesize_puppet_audio(
        sb.beats, work_dir, fps=30
    )
    ass_path = build_hinglish_ass(beat_infos, work_dir / "puppet_captions.ass")
    render_puppet_short(
        sb.beats, beat_infos, rms_30fps, master_m4a, ass_path, out_path, fps=30
    )
    print(f"[ok] Puppet Short rendered ({total_dur:.2f}s): {out_path}")
    return out_path, sb


def main() -> None:
    parser = argparse.ArgumentParser(description="100% Free 2D Cutout Puppet Shorts Engine")
    parser.add_argument("--topic", type=str, help="Hindi mythology / Shastra Short topic")
    parser.add_argument("--smoke-test", action="store_true", help="Render 10s test Short with zero LLM calls")
    parser.add_argument("--output", type=Path, default=None, help="Output MP4 path")
    args = parser.parse_args()

    if not args.smoke_test and not args.topic:
        parser.error("Provide --topic '...' or --smoke-test")
    build_puppet_short(topic=args.topic, smoke_test=args.smoke_test, output_mp4=args.output)


if __name__ == "__main__":
    main()
