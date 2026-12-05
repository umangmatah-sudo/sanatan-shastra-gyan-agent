"""
Outlier Miner for Sanatan Shastra Gyan.
Queries YouTube Data API v3 for high-outlier Hindi mythology & Shastra videos
(high viewCount relative to channelSubscriberCount) and extracts structural
curiosity/packaging patterns into outlier_patterns.json.
"""

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional

from google import genai
from google.genai import types
from pydantic import BaseModel

SEARCH_QUERIES = [
    "Garuda Purana rahasya hindi",
    "Mahabharata untold story hindi",
    "Shiv Puran katha hindi",
    "Bhagavad Gita life lessons hindi",
]


class OutlierPlaybook(BaseModel):
    structural_hooks: List[str]
    title_formulas: List[str]
    thumbnail_concepts: List[str]


def mine_youtube_outliers(
    youtube,
    gemini_client: Optional[genai.Client] = None,
    output_file: Path = Path("outlier_patterns.json"),
    max_results_per_query: int = 8,
) -> Dict:
    """Discover high-performing Hindi mythology outlier videos and distill packaging formulas."""
    published_after = (datetime.now(timezone.utc) - timedelta(days=90)).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    video_ids: List[str] = []

    for query in SEARCH_QUERIES:
        try:
            resp = (
                youtube.search()
                .list(
                    part="id",
                    q=query,
                    type="video",
                    order="viewCount",
                    relevanceLanguage="hi",
                    regionCode="IN",
                    publishedAfter=published_after,
                    maxResults=max_results_per_query,
                )
                .execute()
            )
            for item in resp.get("items", []):
                vid = (item.get("id") or {}).get("videoId")
                if vid and vid not in video_ids:
                    video_ids.append(vid)
        except Exception as exc:
            print(f"[outlier_miner] Search skipped for '{query}': {exc}")

    if not video_ids:
        return {}

    outliers = []
    try:
        v_resp = (
            youtube.videos()
            .list(part="snippet,statistics", id=",".join(video_ids[:40]))
            .execute()
        )
        items = v_resp.get("items", [])
        chan_ids = list({it["snippet"]["channelId"] for it in items if it.get("snippet")})
        subs_map: Dict[str, int] = {}
        if chan_ids:
            c_resp = (
                youtube.channels()
                .list(part="statistics", id=",".join(chan_ids[:40]))
                .execute()
            )
            for ch in c_resp.get("items", []):
                subs = int(ch.get("statistics", {}).get("subscriberCount", 1) or 1)
                subs_map[ch["id"]] = max(1, subs)

        for it in items:
            snip = it.get("snippet", {})
            stats = it.get("statistics", {})
            views = int(stats.get("viewCount", 0) or 0)
            subs = subs_map.get(snip.get("channelId", ""), 10000)
            ratio = round(views / max(100, subs), 2)
            outliers.append(
                {
                    "title": snip.get("title", ""),
                    "views": views,
                    "subs": subs,
                    "outlier_ratio": ratio,
                }
            )
    except Exception as exc:
        print(f"[outlier_miner] Failed to score videos: {exc}")
        return {}

    outliers.sort(key=lambda x: x["outlier_ratio"], reverse=True)
    top_outliers = outliers[:12]

    result: Dict = {"top_outliers": top_outliers}
    if gemini_client and top_outliers:
        try:
            prompt = (
                "Analyze these high-performing Hindi Hindu mythology & Shastra outlier YouTube videos "
                "(ranked by views-to-subscribers ratio). Distill repeatable structural hooks, "
                "Hindi/Hinglish title formulas, and thumbnail concepts:\n"
                f"{json.dumps(top_outliers, indent=2, ensure_ascii=False)}"
            )
            resp = gemini_client.models.generate_content(
                model="gemini-3.5-flash",
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.3,
                    response_mime_type="application/json",
                    response_schema=OutlierPlaybook,
                ),
            )
            playbook = OutlierPlaybook.model_validate_json(resp.text)
            result["playbook"] = playbook.model_dump()
        except Exception as exc:
            print(f"[outlier_miner] Gemini distillation skipped: {exc}")

    output_file.write_text(
        json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(f"[outlier_miner] Saved {len(top_outliers)} outlier benchmarks to {output_file}")
    return result
