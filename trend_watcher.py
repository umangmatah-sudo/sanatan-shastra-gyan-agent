"""
Real-Time Trend-Jacking Engine for Sanatan Shastra Gyan.
Combines Google Trends India (niche keyword momentum, rising queries, YouTube Hindi
autocomplete, and India Trending RSS) with Google News India RSS and today's Panchang
to prepend high-CTR, trending Hindi mythology & Shastra Cluster Packs (or legacy
seed topics) to topics_queue.json.
"""

import json
import os
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Literal, Optional

from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from google_trends import format_trends_for_prompt, get_google_trends_context
from panchang_context import get_panchang_summary, is_off_season_topic

RSS_QUERIES = [
    "Hindu festival temple India",
    "Mahabharata Ramayana Purana discovery",
    "Hindu Panchang Vrat Katha India",
]

TREND_KEYWORDS = (
    "temple",
    "mandir",
    "shiva",
    "krishna",
    "rama",
    "ramayana",
    "mahabharata",
    "gita",
    "vedic",
    "purana",
    "ekadashi",
    "shivratri",
    "navratri",
    "jyotirlinga",
    "sanatan",
    "kumbh",
    "ayodhya",
    "kashi",
    "dwarka",
    "jagannath",
)


class TrendTopicIdea(BaseModel):
    should_queue: bool
    seed_topic: str = ""
    cta_label: str = "सनातन शास्त्र ज्ञान से जुड़ने के लिए सब्सक्राइब करें"


class ClusterLongSpec(BaseModel):
    topic: str
    scripture_sources: str
    angle: str
    bridge_to_title: str
    bridge_to_hook: str


class ClusterShortSpec(BaseModel):
    role: Literal["short_1", "short_2", "short_3"]
    target_long: Literal["long_1", "long_2"]
    topic: str
    hook: str
    core_fact: str


class TrendingClusterPackIdea(BaseModel):
    should_queue: bool
    cluster_id: str = ""
    sub_niche: str = ""
    playlist_title: str = ""
    trend_driver: str = ""
    long_1: Optional[ClusterLongSpec] = None
    long_2: Optional[ClusterLongSpec] = None
    shorts: List[ClusterShortSpec] = Field(default_factory=list)


def _get_gemini_api_key() -> Optional[str]:
    for var in ("GEMINI_API_KEY", "GEMINI_API_KEY_2", "GEMINI_API_KEY_3"):
        val = (os.environ.get(var) or "").strip()
        if val:
            return val
    multi = (os.environ.get("GEMINI_API_KEYS") or "").strip()
    if multi:
        first = multi.split(",")[0].strip()
        if first:
            return first
    return None


def _fetch_rss_items(query: str, timeout: int = 12) -> List[Dict]:
    encoded = urllib.parse.quote(query)
    url = f"https://news.google.com/rss/search?q={encoded}&hl=en-IN&gl=IN&ceid=IN:en"
    req = urllib.request.Request(
        url, headers={"User-Agent": "SanatanShastraGyan-TrendWatcher/2.0"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        xml_bytes = resp.read()

    root = ET.fromstring(xml_bytes)
    items: List[Dict] = []
    for item in root.findall(".//item")[:10]:
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        pub_date = (item.findtext("pubDate") or "").strip()
        if not title or not link:
            continue
        low = title.lower()
        if any(k in low for k in TREND_KEYWORDS):
            items.append({"title": title, "url": link, "pub_date": pub_date})
    return items


def _pack_has_off_season_text(pack: TrendingClusterPackIdea) -> bool:
    texts = [pack.sub_niche, pack.playlist_title, pack.trend_driver]
    if pack.long_1:
        texts.extend([pack.long_1.topic, pack.long_1.angle])
    if pack.long_2:
        texts.extend([pack.long_2.topic, pack.long_2.angle])
    for s in pack.shorts:
        texts.extend([s.topic, s.hook, s.core_fact])
    return any(is_off_season_topic(t) for t in texts if t)


def run_trend_watcher(
    topics_file: Path = Path("topics_queue.json"),
    history_file: Path = Path("published_titles.json"),
    state_file: Path = Path("trend_state.json"),
    trends_snapshot_file: Path = Path("google_trends_snapshot.json"),
) -> Optional[dict]:
    """Check Google Trends India + news RSS and prepend 1 trending niche pack/topic if novel."""
    api_key = _get_gemini_api_key()
    if not api_key:
        print("[trend_watcher] GEMINI_API_KEY unset; skipping.")
        return None

    panchang = get_panchang_summary()
    today_date = panchang["ist_date"]

    trends_snapshot = get_google_trends_context(snapshot_file=trends_snapshot_file)
    trends_ctx = format_trends_for_prompt(trends_snapshot)

    stories: List[Dict] = []
    for q in RSS_QUERIES:
        try:
            for item in _fetch_rss_items(q):
                if not is_off_season_topic(item["title"]):
                    stories.append(item)
        except Exception as exc:
            print(f"[trend_watcher] RSS fetch skipped for '{q}': {exc}")

    seen_urls: List[str] = (
        json.loads(state_file.read_text(encoding="utf-8")) if state_file.exists() else []
    )
    fresh = [s for s in stories if s.get("url") and s["url"] not in seen_urls]

    past_titles = (
        json.loads(history_file.read_text(encoding="utf-8")) if history_file.exists() else []
    )
    queue = (
        json.loads(topics_file.read_text(encoding="utf-8")) if topics_file.exists() else []
    )

    is_cluster_queue = bool(queue and isinstance(queue[0], dict) and "long_1" in queue[0])
    if any(
        isinstance(q, dict) and q.get("panchang_date") == today_date
        for q in queue[:2]
    ):
        print(f"[trend_watcher] Trend/Panchang item already queued for {today_date}.")
        return None

    client = genai.Client(api_key=api_key)

    if is_cluster_queue:
        existing_sub_niches = [
            q.get("sub_niche", "") for q in queue if isinstance(q, dict)
        ]
        prompt = (
            "You are the Google Trends & Panchang content strategist for Sanatan Shastra Gyan "
            "(Hindi Hindu mythology & Shastra YouTube channel).\n"
            f"TODAY'S PANCHANG (IST): {json.dumps(panchang, ensure_ascii=False)}\n"
            f"GOOGLE TRENDS INDIA SIGNALS (geo=IN): {trends_ctx or 'unavailable'}\n"
            f"Recent India news headlines: {json.dumps(fresh[:5], ensure_ascii=False)}\n"
            f"Already queued sub-niches (do not duplicate): {json.dumps(existing_sub_niches, ensure_ascii=False)}\n"
            f"Already published titles (never repeat): {json.dumps(past_titles[-40:], ensure_ascii=False)}\n\n"
            "TASK (1-SHORT + 1-LONG SHORT-FIRST SOP): Using the Google Trends rising keywords, rising queries, "
            "YouTube Hindi suggestions, and India RSS/news aligned with TODAY'S Panchang:\n"
            "1. FIRST select a high-CTR, viral Short topic (`shorts[0]` with role='short_1', target_long='long_1') "
            "that hooks viewers around what is trending right now in the Sanatana niche.\n"
            "2. THEN design its paired Long-form deep-dive (`long_1`) that the Short will funnel viewers into "
            "(published BEFORE the Short).\n"
            "PRIMARY CHANNEL PILLAR (MANDATORY): Anchor the cluster tightly in Garuda Purana (गरुड़ पुराण) "
            "mysteries — death ke baad kya hota hai (afterlife), Yamdoot (यमदूत), Yamraj (यमराज), Yamalok "
            "journey, Chitragupta & karma, Vaitarani river, Narak punishments, soul rituals (13 days/Pind Daan), "
            "signs before death, and rebirth (punarjanm). Only use trend keywords that connect naturally to this pillar.\n"
            "- Leave `long_2` null/omitted and return exactly 1 item in `shorts` (role='short_1', target_long='long_1').\n"
            "- All titles, playlist_title, hooks, and topics must be in natural Devanagari Hindi.\n"
            "- NEVER pick off-season festivals (Diwali, Holi, etc.) unless today is actually that festival.\n"
            "- Set should_queue=true only if you produced a strong, distinct, trend-driven 1-Short + 1-Long pack."
        )
        try:
            resp = client.models.generate_content(
                model="gemini-3.5-flash",
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.45,
                    response_mime_type="application/json",
                    response_schema=TrendingClusterPackIdea,
                ),
            )
            pack_idea = TrendingClusterPackIdea.model_validate_json(resp.text)
        except Exception as exc:
            print(f"[trend_watcher] Gemini cluster evaluation failed: {exc}")
            return None

        if fresh:
            seen_urls.extend(s["url"] for s in fresh[:6])
            state_file.write_text(json.dumps(seen_urls[-150:], indent=2), encoding="utf-8")

        if (
            not pack_idea.should_queue
            or not pack_idea.long_1
            or len(pack_idea.shorts) < 1
            or _pack_has_off_season_text(pack_idea)
        ):
            print("[trend_watcher] No suitable in-season Google Trends 1-Short+1-Long pack queued this run.")
            return None

        new_pack = {
            "cluster_id": pack_idea.cluster_id.strip() or f"trend_{today_date.replace('-', '')}",
            "sub_niche": pack_idea.sub_niche.strip(),
            "playlist_title": pack_idea.playlist_title.strip(),
            "playlist_id": "",
            "status": "pending",
            "pack_type": "paired_duo",
            "source": "google_trends_watcher",
            "trend_driver": pack_idea.trend_driver.strip(),
            "panchang_date": today_date,
            "long_1": pack_idea.long_1.model_dump(),
            "shorts": [s.model_dump() for s in pack_idea.shorts[:1]],
        }
        if pack_idea.long_2:
            new_pack["long_2"] = pack_idea.long_2.model_dump()
        # Insert after any currently in-progress pack, or at #1 if index 0 is pending
        queue.insert(0, new_pack)
        topics_file.write_text(
            json.dumps(queue, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        print(f"[trend_watcher] Queued Google Trends Cluster Pack at #1: {new_pack['sub_niche']} ({new_pack['trend_driver']})")
        return new_pack

    # Legacy flat topic queue mode
    prompt = (
        "You are the trend & Panchang editor for Sanatan Shastra Gyan (Hindi Hindu mythology & Shastra channel). "
        f"TODAY'S PANCHANG (IST): {json.dumps(panchang, ensure_ascii=False)}\n"
        f"GOOGLE TRENDS INDIA SIGNALS (geo=IN): {trends_ctx or 'unavailable'}\n"
        f"Recent non-seasonal India news headlines: {json.dumps(fresh[:5], ensure_ascii=False)}\n"
        f"Already published titles (never repeat): {json.dumps(past_titles[-40:], ensure_ascii=False)}\n\n"
        "TASK: Create ONE high-CTR, clickbait-yet-factual Hindi seed_topic driven by the Google Trends "
        "rising niche queries/keywords AND aligned with TODAY'S Vaar/Deity/Tithi. "
        "NEVER pick off-season festivals like Diwali or Holi unless today is actually that festival. "
        "Set should_queue=true and return seed_topic in punchy natural Hindi (Devanagari)."
    )

    try:
        resp = client.models.generate_content(
            model="gemini-3.5-flash",
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0.4,
                response_mime_type="application/json",
                response_schema=TrendTopicIdea,
            ),
        )
        idea = TrendTopicIdea.model_validate_json(resp.text)
    except Exception as exc:
        print(f"[trend_watcher] Gemini evaluation failed: {exc}")
        return None

    if fresh:
        seen_urls.extend(s["url"] for s in fresh[:6])
        state_file.write_text(json.dumps(seen_urls[-150:], indent=2), encoding="utf-8")

    if not idea.should_queue or not idea.seed_topic.strip() or is_off_season_topic(idea.seed_topic):
        print("[trend_watcher] No suitable in-season Panchang/Trends topic queued this run.")
        return None

    new_item = {
        "seed_topic": idea.seed_topic.strip(),
        "cta_label": idea.cta_label.strip() or "सनातन शास्त्र ज्ञान से जुड़ने के लिए सब्सक्राइब करें",
        "cta_url": "https://www.youtube.com/@SanatanShastraGyanHindi?sub_confirmation=1",
        "source": "google_trends_watcher",
        "panchang_date": today_date,
    }
    queue.insert(0, new_item)
    topics_file.write_text(
        json.dumps(queue, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(f"[trend_watcher] Queued Google Trends Hindi topic at #1: {new_item['seed_topic']}")
    return new_item


if __name__ == "__main__":
    run_trend_watcher()
