"""
Google Trends Integration for Sanatan Shastra Gyan.
Collects real-time India (geo=IN) Google Trends signals for the Sanatana/Hindu
mythology & Shastra niche:
  1. Google Trends Daily/Realtime Trending RSS (geo=IN) filtered for niche waves.
  2. Google Trends Explore API (7-day interest & momentum + Rising/Top related
     queries for Sanatana seed topics across Google Search and YouTube Search).
  3. YouTube India Hindi autocomplete suggestions for top rising niche seeds.

Caches results in google_trends_snapshot.json so downstream scripts
(trend_watcher.py, autonomous_youtuber.py) share a single rate-limit-safe feed.
"""

import argparse
import http.cookiejar
import json
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from panchang_context import is_off_season_topic

IST = timezone(timedelta(hours=5, minutes=30))
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

NICHE_SEED_GROUPS: List[List[str]] = [
    ["shiv puran", "garud puran", "hanuman", "mahabharat", "ramayan"],
    ["ekadashi", "bhagavad gita", "kailash parvat", "kalki avatar", "jyotirlinga"],
    ["sanatan dharma", "hanuman chalisa", "vishnu puran", "krishna", "ayodhya"],
]

NICHE_RSS_KEYWORDS = (
    "temple",
    "mandir",
    "shiva",
    "mahadev",
    "krishna",
    "rama",
    "ramayan",
    "ramayana",
    "mahabharat",
    "mahabharata",
    "gita",
    "vedic",
    "veda",
    "puran",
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
    "hanuman",
    "ganesh",
    "durga",
    "kali",
    "lakshmi",
    "vishnu",
    "vrindavan",
    "mathura",
    "kedarnath",
    "badrinath",
    "panchang",
    "amavasya",
    "purnima",
    "pradosh",
    "vrat",
    "katha",
    "mantra",
    "shastra",
)


NICHE_RSS_PATTERN = re.compile(
    r"\b(?:" + "|".join(re.escape(k) for k in NICHE_RSS_KEYWORDS) + r")\b",
    re.IGNORECASE,
)


def _strip_xssi_prefix(text: str) -> Dict[str, Any]:
    """Google Trends API prepends ')]}\\n' before JSON payloads."""
    if text.startswith(")]}"):
        _, _, rest = text.partition("\n")
        return json.loads(rest)
    return json.loads(text)


def _create_trends_opener() -> urllib.request.OpenerDirector:
    cj = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    opener.addheaders = [
        ("User-Agent", USER_AGENT),
        ("Accept-Language", "en-IN,en;q=0.9,hi;q=0.8"),
    ]
    opener.open("https://trends.google.com/?geo=IN", timeout=12).read()
    return opener


def fetch_google_trends_rss(geo: str = "IN", timeout: int = 12) -> List[Dict[str, Any]]:
    """Fetch Google Trends India RSS and filter for in-season Sanatana/cultural waves."""
    url = f"https://trends.google.com/trending/rss?geo={urllib.parse.quote(geo)}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        xml_bytes = resp.read()

    root = ET.fromstring(xml_bytes)
    ht_ns = "{https://trends.google.com/trending/rss}"
    matches: List[Dict[str, Any]] = []
    for item in root.findall(".//item"):
        title = (item.findtext("title") or "").strip()
        if not title or is_off_season_topic(title):
            continue
        traffic = (item.findtext(f"{ht_ns}approx_traffic") or "").strip()
        pub_date = (item.findtext("pubDate") or "").strip()
        news_titles = [
            (n.findtext(f"{ht_ns}news_item_title") or "").strip()
            for n in item.findall(f"{ht_ns}news_item")
        ]
        combined = f"{title} {' '.join(news_titles)}"
        if NICHE_RSS_PATTERN.search(combined):
            matches.append(
                {
                    "title": title,
                    "approx_traffic": traffic,
                    "pub_date": pub_date,
                    "news_headlines": [t for t in news_titles if t][:3],
                }
            )
    return matches


def _query_explore_group(
    opener: urllib.request.OpenerDirector,
    keywords: List[str],
    geo: str = "IN",
    timeframe: str = "now 7-d",
    search_property: str = "",
    timeout: int = 12,
) -> Dict[str, Any]:
    """Query Google Trends explore + multiline + relatedsearches for <=5 keywords."""
    req_obj = {
        "comparisonItem": [
            {"keyword": kw, "geo": geo, "time": timeframe} for kw in keywords[:5]
        ],
        "category": 0,
        "property": search_property,
    }
    explore_url = (
        "https://trends.google.com/trends/api/explore?hl=en-IN&tz=-330&req="
        + urllib.parse.quote(json.dumps(req_obj))
    )
    explore_data = _strip_xssi_prefix(
        opener.open(explore_url, timeout=timeout).read().decode("utf-8")
    )
    widgets = explore_data.get("widgets", [])

    keyword_stats: List[Dict[str, Any]] = []
    rising_queries: List[Dict[str, Any]] = []
    top_queries: List[str] = []

    ts_widget = next((w for w in widgets if w.get("id") == "TIMESERIES" and w.get("token")), None)
    if ts_widget:
        ml_url = (
            "https://trends.google.com/trends/api/widgetdata/multiline?hl=en-IN&tz=-330&req="
            + urllib.parse.quote(json.dumps(ts_widget["request"]))
            + "&token="
            + urllib.parse.quote(ts_widget["token"])
        )
        ml_data = _strip_xssi_prefix(
            opener.open(ml_url, timeout=timeout).read().decode("utf-8")
        )
        timeline = ml_data.get("default", {}).get("timelineData", [])
        for idx, kw in enumerate(keywords[:5]):
            vals = [
                int(pt["value"][idx])
                for pt in timeline
                if idx < len(pt.get("value", []))
            ]
            if not vals:
                continue
            avg_7d = round(sum(vals) / len(vals), 1)
            split = max(1, len(vals) // 7)
            recent_avg = round(sum(vals[-split:]) / split, 1)
            prior_vals = vals[:-split] or vals
            prior_avg = round(sum(prior_vals) / len(prior_vals), 1)
            momentum = round(recent_avg - prior_avg, 1)
            keyword_stats.append(
                {
                    "keyword": kw,
                    "avg_7d": avg_7d,
                    "recent_24h_avg": recent_avg,
                    "momentum": momentum,
                    "property": search_property or "web",
                }
            )

    rq_widgets = [w for w in widgets if w.get("id") == "RELATED_QUERIES" and w.get("token")]
    for idx, rq in enumerate(rq_widgets):
        seed_kw = keywords[idx] if idx < len(keywords) else keywords[0]
        try:
            rq_url = (
                "https://trends.google.com/trends/api/widgetdata/relatedsearches?hl=en-IN&tz=-330&req="
                + urllib.parse.quote(json.dumps(rq["request"]))
                + "&token="
                + urllib.parse.quote(rq["token"])
            )
            rq_data = _strip_xssi_prefix(
                opener.open(rq_url, timeout=timeout).read().decode("utf-8")
            )
            ranked_lists = rq_data.get("default", {}).get("rankedList", [])
            if len(ranked_lists) >= 1:
                for item in ranked_lists[0].get("rankedKeyword", [])[:4]:
                    q = (item.get("query") or "").strip()
                    if q and not is_off_season_topic(q) and q not in top_queries:
                        top_queries.append(q)
            if len(ranked_lists) >= 2:
                for item in ranked_lists[1].get("rankedKeyword", [])[:4]:
                    q = (item.get("query") or "").strip()
                    val = item.get("formattedValue") or item.get("value") or ""
                    if q and not is_off_season_topic(q):
                        rising_queries.append(
                            {
                                "query": q,
                                "seed": seed_kw,
                                "growth": str(val),
                                "property": search_property or "web",
                            }
                        )
        except Exception:
            continue

    return {
        "keyword_stats": keyword_stats,
        "rising_queries": rising_queries,
        "top_queries": top_queries,
    }


def fetch_youtube_suggest(
    seed: str, geo: str = "IN", lang: str = "hi", timeout: int = 8
) -> List[str]:
    """Fetch live YouTube India Hindi autocomplete queries for a trending seed."""
    url = (
        "https://suggestqueries.google.com/complete/search?"
        + urllib.parse.urlencode(
            {"client": "firefox", "ds": "yt", "gl": geo, "hl": lang, "q": seed}
        )
    )
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if isinstance(data, list) and len(data) > 1 and isinstance(data[1], list):
        return [
            str(s).strip()
            for s in data[1][:8]
            if str(s).strip() and not is_off_season_topic(str(s))
        ]
    return []


def collect_niche_trends(
    snapshot_file: Path = Path("google_trends_snapshot.json"),
    max_age_hours: int = 6,
    force: bool = False,
) -> Dict[str, Any]:
    """Collect and cache Google Trends India signals for the Sanatana niche."""
    now_ist = datetime.now(IST)
    if not force and snapshot_file.exists():
        try:
            cached = json.loads(snapshot_file.read_text(encoding="utf-8"))
            fetched_str = cached.get("fetched_at_ist")
            if fetched_str:
                fetched_dt = datetime.fromisoformat(fetched_str)
                if (now_ist - fetched_dt) < timedelta(hours=max_age_hours):
                    return cached
        except Exception:
            pass

    rss_matches: List[Dict[str, Any]] = []
    try:
        rss_matches = fetch_google_trends_rss(geo="IN")
    except Exception as exc:
        print(f"[google_trends] India RSS fetch skipped: {exc}")

    all_stats: List[Dict[str, Any]] = []
    all_rising: List[Dict[str, Any]] = []
    all_top: List[str] = []

    try:
        opener = _create_trends_opener()
        for prop in ("", "youtube"):
            for group in NICHE_SEED_GROUPS:
                try:
                    res = _query_explore_group(
                        opener, group, geo="IN", timeframe="now 7-d", search_property=prop
                    )
                    all_stats.extend(res["keyword_stats"])
                    all_rising.extend(res["rising_queries"])
                    for q in res["top_queries"]:
                        if q not in all_top:
                            all_top.append(q)
                    time.sleep(0.4)
                except Exception as exc:
                    print(f"[google_trends] Explore skipped ({prop or 'web'} {group[:2]}): {exc}")
    except Exception as exc:
        print(f"[google_trends] Session init skipped: {exc}")

    # Rank niche keywords by momentum first, then 7-day average interest
    ranked_stats = sorted(
        all_stats,
        key=lambda x: (x.get("momentum", 0.0), x.get("avg_7d", 0.0)),
        reverse=True,
    )

    # Fetch Rising/Top related queries for top 3 niche seeds individually
    # (Google Trends omits RELATED_QUERIES on some multi-keyword comparisons)
    if not all_rising:
        try:
            opener = _create_trends_opener()
            seed_candidates: List[str] = []
            for k in ranked_stats:
                if k["keyword"] not in seed_candidates:
                    seed_candidates.append(k["keyword"])
                if len(seed_candidates) >= 3:
                    break
            if not seed_candidates:
                seed_candidates = ["shiv puran", "garud puran", "hanuman"]
            for seed in seed_candidates:
                res = _query_explore_group(
                    opener, [seed], geo="IN", timeframe="now 7-d", search_property=""
                )
                all_rising.extend(res["rising_queries"])
                for q in res["top_queries"]:
                    if q not in all_top:
                        all_top.append(q)
                time.sleep(0.3)
        except Exception as exc:
            print(f"[google_trends] Single-seed related queries skipped: {exc}")

    # Deduplicate rising queries preserving order
    seen_rising = set()
    unique_rising: List[Dict[str, Any]] = []
    for item in all_rising:
        q_low = item["query"].lower()
        if q_low not in seen_rising:
            seen_rising.add(q_low)
            unique_rising.append(item)

    # Fetch YouTube India Hindi autocomplete for top 3 rising/high-interest seeds
    top_seeds: List[str] = []
    for st in ranked_stats:
        if st["keyword"] not in top_seeds:
            top_seeds.append(st["keyword"])
        if len(top_seeds) >= 3:
            break
    if not top_seeds:
        top_seeds = ["shiv puran", "garud puran", "hanuman"]

    yt_suggestions: Dict[str, List[str]] = {}
    for seed in top_seeds:
        try:
            sugg = fetch_youtube_suggest(seed, geo="IN", lang="hi")
            if sugg:
                yt_suggestions[seed] = sugg
        except Exception as exc:
            print(f"[google_trends] YouTube suggest skipped for '{seed}': {exc}")

    snapshot: Dict[str, Any] = {
        "fetched_at_ist": now_ist.isoformat(),
        "geo": "IN",
        "top_niche_keywords": ranked_stats[:12],
        "rising_queries": unique_rising[:15],
        "top_queries": all_top[:15],
        "youtube_hindi_suggestions": yt_suggestions,
        "india_rss_matches": rss_matches[:10],
    }

    # Only overwrite cache if we actually got at least one signal
    has_data = bool(
        ranked_stats or unique_rising or yt_suggestions or rss_matches
    )
    if has_data:
        snapshot_file.write_text(
            json.dumps(snapshot, indent=2, ensure_ascii=False), encoding="utf-8"
        )
    elif snapshot_file.exists():
        try:
            return json.loads(snapshot_file.read_text(encoding="utf-8"))
        except Exception:
            pass
    return snapshot


def get_google_trends_context(
    snapshot_file: Path = Path("google_trends_snapshot.json"),
    max_age_hours: int = 6,
) -> Dict[str, Any]:
    """Safe accessor for pipeline prompts; falls back to cached snapshot on errors."""
    try:
        return collect_niche_trends(snapshot_file=snapshot_file, max_age_hours=max_age_hours)
    except Exception as exc:
        print(f"[google_trends] Context fallback ({exc})")
        if snapshot_file.exists():
            try:
                return json.loads(snapshot_file.read_text(encoding="utf-8"))
            except Exception:
                pass
    return {}


def format_trends_for_prompt(snapshot: Dict[str, Any]) -> str:
    """Return a compact JSON string of trending niche signals for Gemini prompts."""
    if not snapshot:
        return ""
    compact = {
        "fetched_at_ist": snapshot.get("fetched_at_ist", ""),
        "rising_niche_keywords": [
            {
                "keyword": k["keyword"],
                "momentum": k.get("momentum", 0),
                "avg_7d": k.get("avg_7d", 0),
                "source": k.get("property", "web"),
            }
            for k in snapshot.get("top_niche_keywords", [])[:6]
        ],
        "rising_queries_india": snapshot.get("rising_queries", [])[:10],
        "youtube_hindi_suggestions": snapshot.get("youtube_hindi_suggestions", {}),
        "india_trending_rss_niche": snapshot.get("india_rss_matches", [])[:5],
    }
    return json.dumps(compact, ensure_ascii=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Fetch Google Trends India signals for Sanatan Shastra Gyan")
    parser.add_argument("--force", action="store_true", help="Bypass 6h cache and fetch fresh trends")
    parser.add_argument("--output", type=Path, default=Path("google_trends_snapshot.json"))
    args = parser.parse_args()
    snap = collect_niche_trends(snapshot_file=args.output, force=args.force)
    print(format_trends_for_prompt(snap))
