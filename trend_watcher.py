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

RSS_QUERIES = [
    "Hindu festival temple India",
    "Mahabharata Ramayana Purana discovery",
    "Ekadashi Shivratri Navratri Gita India",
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

    stories: List[Dict] = []
    for q in RSS_QUERIES:
        try:
            stories.extend(_fetch_rss_items(q))
        except Exception as exc:
            print(f"[trend_watcher] RSS fetch skipped for '{q}': {exc}")

    if not stories:
        print("[trend_watcher] No matching cultural/festival trends found right now.")
        return None

    seen_urls: List[str] = (
        json.loads(state_file.read_text(encoding="utf-8")) if state_file.exists() else []
    )
    fresh = [s for s in stories if s.get("url") and s["url"] not in seen_urls]
    if not fresh:
        print("[trend_watcher] All recent stories already processed.")
        return None

    past_titles = (
        json.loads(history_file.read_text(encoding="utf-8")) if history_file.exists() else []
    )
    queue = (
        json.loads(topics_file.read_text(encoding="utf-8")) if topics_file.exists() else []
    )
    if any(q.get("source") == "trend_watcher" for q in queue[:2]):
        print("[trend_watcher] Breaking trend topic already queued at top.")
        return None

    client = genai.Client(api_key=api_key)
    prompt = (
        "You are the trend editor for Sanatan Shastra Gyan (Hindi Hindu mythology, Puranas, and Shastra storytelling channel). "
        "Review these trending Indian cultural/festival/temple headlines and decide if ONE inspires a respectful, "
        "mass-appeal Hindi mythology or Shastra video topic (NEVER political or controversial; focus purely on Puranic history, "
        "Shastra significance, or spiritual meaning).\n"
        f"Headlines: {json.dumps(fresh[:6], ensure_ascii=False)}\n"
        f"Already published titles (do not repeat): {json.dumps(past_titles[-40:], ensure_ascii=False)}\n"
        "If none fit cleanly, return should_queue=false. Otherwise return seed_topic in natural Hindi (Devanagari)."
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

    if not idea.should_queue or not idea.seed_topic.strip():
        print("[trend_watcher] No suitable cultural trend topic queued this run.")
        return None

    new_item = {
        "seed_topic": idea.seed_topic.strip(),
        "cta_label": idea.cta_label.strip() or "सनातन शास्त्र ज्ञान से जुड़ने के लिए सब्सक्राइब करें",
        "cta_url": "https://www.youtube.com/@SanatanShastraGyanHindi?sub_confirmation=1",
        "source": "trend_watcher",
    }
    queue.insert(0, new_item)
    topics_file.write_text(
        json.dumps(queue, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(f"[trend_watcher] Queued trending Hindi topic at #1: {new_item['seed_topic']}")
    return new_item


if __name__ == "__main__":
    run_trend_watcher()
