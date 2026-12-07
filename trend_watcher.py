"""
Real-Time Trend-Jacking Engine for Sanatan Shastra Gyan.
Polls Google News India RSS for trending Hindu festivals, temple discoveries,
Purana/Vedic/Ramayana/Mahabharata cultural waves, and prepends high-CTR Hindi
mythology & Shastra topics to topics_queue.json.
"""

import json
import os
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Optional

from google import genai
from google.genai import types
from pydantic import BaseModel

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


def _fetch_rss_items(query: str, timeout: int = 12) -> List[Dict]:
    encoded = urllib.parse.quote(query)
    url = f"https://news.google.com/rss/search?q={encoded}&hl=en-IN&gl=IN&ceid=IN:en"
    req = urllib.request.Request(
        url, headers={"User-Agent": "SanatanShastraGyan-TrendWatcher/1.0"}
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


def run_trend_watcher(
    topics_file: Path = Path("topics_queue.json"),
    history_file: Path = Path("published_titles.json"),
    state_file: Path = Path("trend_state.json"),
) -> Optional[dict]:
    """Check surging cultural/temple/festival news and prepend 1 Hindi Shastra topic if novel."""
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        print("[trend_watcher] GEMINI_API_KEY unset; skipping.")
        return None

    panchang = get_panchang_summary()
    today_date = panchang["ist_date"]

    stories: List[Dict] = []
    for q in RSS_QUERIES:
        try:
            for item in _fetch_rss_items(q):
                if not is_off_season_topic(item["title"]):
                    stories.extend([item])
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
    if queue and isinstance(queue[0], dict) and "long_1" in queue[0]:
        print("[trend_watcher] Cluster Pack queue active; skipping legacy topic prepend.")
        return None
    if any(q.get("panchang_date") == today_date for q in queue[:2]):
        print(f"[trend_watcher] Panchang-aligned topic already queued for {today_date}.")
        return None

    client = genai.Client(api_key=api_key)
    prompt = (
        "You are the trend & Panchang editor for Sanatan Shastra Gyan (Hindi Hindu mythology & Shastra channel). "
        f"TODAY'S PANCHANG (IST): {json.dumps(panchang, ensure_ascii=False)}\n"
        f"Recent non-seasonal India news headlines: {json.dumps(fresh[:5], ensure_ascii=False)}\n"
        f"Already published titles (never repeat): {json.dumps(past_titles[-40:], ensure_ascii=False)}\n\n"
        "TASK: Create ONE high-CTR, clickbait-yet-factual Hindi seed_topic aligned with TODAY'S Vaar/Deity/Tithi "
        "(e.g., on Somwar/Chaturdashi -> Mahadev/Shiva Purana mystery; on Mangalwar -> Hanuman ji; on Ekadashi -> Vishnu/Ekadashi katha). "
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

    seen_urls.extend(s["url"] for s in fresh[:6])
    state_file.write_text(json.dumps(seen_urls[-150:], indent=2), encoding="utf-8")

    if not idea.should_queue or not idea.seed_topic.strip() or is_off_season_topic(idea.seed_topic):
        print("[trend_watcher] No suitable in-season Panchang topic queued this run.")
        return None

    new_item = {
        "seed_topic": idea.seed_topic.strip(),
        "cta_label": idea.cta_label.strip() or "सनातन शास्त्र ज्ञान से जुड़ने के लिए सब्सक्राइब करें",
        "cta_url": "https://www.youtube.com/@SanatanShastraGyanHindi?sub_confirmation=1",
        "source": "trend_watcher",
        "panchang_date": today_date,
    }
    queue.insert(0, new_item)
    topics_file.write_text(
        json.dumps(queue, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(f"[trend_watcher] Queued trending Hindi topic at #1: {new_item['seed_topic']}")
    return new_item


if __name__ == "__main__":
    run_trend_watcher()
