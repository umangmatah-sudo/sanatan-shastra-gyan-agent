"""
Sanatan Shastra Gyan — Autonomous YouTube Channel Manager
========================================================
Runs periodically (via GitHub Actions or locally) to reduce manual work:
1. Pulls live channel stats & metadata via YouTube Data API v3 (or falls back to
   local `performance_log.json` / `performance_memory.json` in dry-run/offline mode).
2. Audits SEO optimization (title, description, tags, duration) per video.
3. Checks thumbnail quality & resolution (live YouTube thumbnail or local files).
4. Diagnoses *why* underperforming videos are not working.
5. Generates concrete suggested edits (title, description, tags, thumbnail brief,
   hook/script advice) using Gemini structured output with a deterministic fallback.
6. Safely applies metadata edits to underperforming videos when `--apply` is passed.
7. Generates viral Hindi content ideas (aligned with `winning_playbook.json` and
   `google_trends_snapshot.json`) and optionally queues them into `topics_queue.json`.
8. Outputs `manager_report.json` and `manager_report.md`.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.request import Request as UrlRequest, urlopen

from pydantic import BaseModel, Field

from manager_enhancements import (
    audit_shorts_funnel,
    build_outlier_benchmark,
    check_workflow_watchdog,
    dedupe_and_prioritize_queue,
    evaluate_ab_experiments,
    fetch_traffic_sources,
    grade_pending_hooks,
    maybe_regenerate_and_upload_thumbnail,
    record_ab_experiment,
    send_digest_alert,
)

try:
    from PIL import Image, ImageStat
except ImportError:  # pragma: no cover
    Image = None  # type: ignore
    ImageStat = None  # type: ignore

DEFAULT_CHANNEL_CTA = "https://www.youtube.com/@SanatanShastraGyanHindi?sub_confirmation=1"
CORE_DHARMIK_TAGS = [
    "Sanatan Dharma",
    "Hindu Mythology",
    "Shastra Gyan",
    "Hindi Mythology",
    "Sanatan Shastra Gyan",
    "Puranas",
    "Mahadev",
    "Hanuman Ji",
    "Bhagavad Gita",
    "Mythology Facts Hindi",
]
CURIOSITY_WORDS = (
    "क्यों", "क्या", "कैसे", "कब", "कहाँ", "रहस्य", "सच", "गुप्त", "चमत्कार",
    "श्राप", "वरदान", "अद्भुत", "अनसुना", "?", "!", "why", "secret", "mystery",
)
GEMINI_MODELS = (
    "gemini-3.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-4-hydrogen",
)


# ---------------------------------------------------------------------------
# Pydantic schemas for Gemini structured outputs
# ---------------------------------------------------------------------------

class SuggestedVideoEdit(BaseModel):
    suggested_title: str = Field(description="High-CTR Hindi Devanagari title with curiosity hook. Include #Shorts for Shorts.")
    suggested_description: str = Field(description="SEO-optimized Hindi + English description with hashtags and CTA link.")
    suggested_tags: List[str] = Field(description="10-15 high-intent Hindi/English YouTube tags.")
    thumbnail_text_overlay: str = Field(description="Max 4 punchy Hindi words for thumbnail overlay.")
    thumbnail_redesign_brief: str = Field(description="Specific visual, contrast, facial expression, and color direction.")
    hook_diagnosis_advice: str = Field(description="Why viewers may be scrolling/dropping off and how to fix the first 3 seconds.")


class ViralClusterIdea(BaseModel):
    cluster_id: str = Field(description="Snake_case ASCII ID ending with _mgr")
    sub_niche: str = Field(description="Hindi sub-niche / scripture source")
    playlist_title: str = Field(description="Hindi playlist title")
    long_topic: str = Field(description="Curiosity-driven Hindi long-form title")
    long_angle: str = Field(description="Concise Hindi angle focusing on a mystery, curse, or ritual")
    long_hook: str = Field(description="Opening 3-second Hindi hook question")
    short_topic: str = Field(description="Punchy Hindi Short title ending with #Shorts")
    short_hook: str = Field(description="Viral Hindi 3-second hook for the Short")
    short_core_fact: str = Field(description="Core scripture fact revealed in 35-42 seconds")
    why_viral: str = Field(description="Data-backed reason this idea matches winning playbook and trends")


class ViralIdeaBatch(BaseModel):
    ideas: List[ViralClusterIdea]


# ---------------------------------------------------------------------------
# Helpers & data loading
# ---------------------------------------------------------------------------

def _load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _save_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def _parse_iso_duration_sec(iso_dur: str) -> float:
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso_dur or "")
    if not m:
        return 0.0
    h = int(m.group(1) or 0)
    mins = int(m.group(2) or 0)
    s = int(m.group(3) or 0)
    return float(h * 3600 + mins * 60 + s)


def _has_devanagari(text: str) -> bool:
    return bool(re.search(r"[\u0900-\u097F]", text or ""))


def _get_gemini_client():
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GEMINI_API_KEY_2") or os.environ.get("GEMINI_API_KEY_3")
    if not key:
        keys = os.environ.get("GEMINI_API_KEYS", "")
        if keys:
            key = keys.split(",")[0].strip()
    if not key:
        return None
    try:
        from google import genai
        from google.genai import types
        return genai.Client(api_key=key, http_options=types.HttpOptions(timeout=30_000))
    except Exception as exc:
        print(f"[manager] Gemini client init skipped: {exc}")
        return None


def _get_youtube_clients() -> Tuple[Optional[Any], Optional[Any]]:
    needed = ("YOUTUBE_REFRESH_TOKEN", "YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET")
    if not all(os.environ.get(k) for k in needed):
        return None, None
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build

        creds = Credentials(
            token=None,
            refresh_token=os.environ["YOUTUBE_REFRESH_TOKEN"],
            token_uri="https://oauth2.googleapis.com/token",
            client_id=os.environ["YOUTUBE_CLIENT_ID"],
            client_secret=os.environ["YOUTUBE_CLIENT_SECRET"],
        )
        creds.refresh(Request())
        yt = build("youtube", "v3", credentials=creds)
        yta = build("youtubeAnalytics", "v2", credentials=creds)
        return yt, yta
    except Exception as exc:
        print(f"[manager] YouTube API auth failed, falling back to local logs: {exc}")
        return None, None


def _trim_tags_budget(tags: List[str], max_chars: int = 400) -> List[str]:
    """Strictly sanitize YouTube tags to prevent HTTP 400 invalidTags errors."""
    seen = set()
    out: List[str] = []
    used = 0
    for raw in tags:
        # Remove angle brackets, hashes, quotes, commas, and control chars disallowed by YouTube
        t = re.sub(r"[<>#\"',\r\n\t]+", " ", str(raw))
        t = re.sub(r"\s+", " ", t).strip()
        if not t or len(t) < 2 or len(t) > 60 or t.lower() in seen:
            continue
        # YouTube counts 2 extra quote chars for tags containing spaces
        cost = len(t) + (2 if " " in t else 0) + (1 if out else 0)
        if used + cost > max_chars:
            continue
        out.append(t)
        seen.add(t.lower())
        used += cost
    return out


# ---------------------------------------------------------------------------
# Fetching video records (live API or local fallback)
# ---------------------------------------------------------------------------

def _chunked(items: List[str], size: int = 50) -> List[List[str]]:
    return [items[i : i + size] for i in range(0, len(items), size)]


def load_channel_videos(
    youtube: Optional[Any],
    yta: Optional[Any],
    max_videos: int = 50,
    perf_log_file: Path = Path("performance_log.json"),
    metadata_file: Path = Path("published_metadata.json"),
) -> Tuple[List[Dict[str, Any]], str]:
    now = datetime.now(timezone.utc)
    meta_raw = _load_json(metadata_file, [])
    meta_by_id = {
        m["video_id"]: m for m in meta_raw if isinstance(m, dict) and m.get("video_id")
    } if isinstance(meta_raw, list) else {}

    if youtube is not None:
        try:
            ch_resp = youtube.channels().list(part="contentDetails,snippet", mine=True).execute()
            items = ch_resp.get("items", [])
            if items:
                uploads_id = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
                video_ids: List[str] = []
                page_token = None
                while len(video_ids) < max_videos:
                    pl_resp = youtube.playlistItems().list(
                        part="contentDetails",
                        playlistId=uploads_id,
                        maxResults=min(50, max_videos - len(video_ids)),
                        pageToken=page_token,
                    ).execute()
                    for it in pl_resp.get("items", []):
                        video_ids.append(it["contentDetails"]["videoId"])
                    page_token = pl_resp.get("nextPageToken")
                    if not page_token:
                        break

                retention_by_id: Dict[str, Dict[str, Any]] = {}
                if yta is not None and video_ids:
                    end_date = now.strftime("%Y-%m-%d")
                    try:
                        for batch in _chunked(video_ids, 50):
                            r = yta.reports().query(
                                ids="channel==MINE",
                                startDate="2025-01-01",
                                endDate=end_date,
                                metrics="views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,subscribersGained",
                                dimensions="video",
                                filters="video==" + ",".join(batch),
                            ).execute()
                            for row in r.get("rows", []) or []:
                                retention_by_id[str(row[0])] = {
                                    "watch_minutes": round(float(row[2] or 0), 2),
                                    "avg_view_duration_sec": round(float(row[3] or 0), 1),
                                    "avg_view_percentage": round(float(row[4] or 0), 2),
                                    "subscribers_gained": int(row[5] or 0),
                                }
                    except Exception as exc:
                        print(f"[manager] Retention query skipped: {exc}")

                records: List[Dict[str, Any]] = []
                for batch in _chunked(video_ids, 50):
                    v_resp = youtube.videos().list(
                        part="snippet,statistics,contentDetails,status",
                        id=",".join(batch),
                    ).execute()
                    for it in v_resp.get("items", []):
                        vid = it["id"]
                        snip = it.get("snippet", {})
                        stats = it.get("statistics", {})
                        cd = it.get("contentDetails", {})
                        dur_sec = _parse_iso_duration_sec(cd.get("duration", ""))
                        views = int(stats.get("viewCount", 0) or 0)
                        likes = int(stats.get("likeCount", 0) or 0)
                        comments = int(stats.get("commentCount", 0) or 0)
                        pub_str = snip.get("publishedAt", "")
                        age_hours = 0.0
                        if pub_str:
                            try:
                                pub_dt = datetime.fromisoformat(pub_str.replace("Z", "+00:00"))
                                age_hours = round((now - pub_dt).total_seconds() / 3600.0, 1)
                            except ValueError:
                                pass
                        meta = meta_by_id.get(vid, {})
                        role = meta.get("role") or ("shorts" if dur_sec <= 65 else "long_form")
                        is_short = str(role).startswith("short") or dur_sec <= 65
                        thumbs = snip.get("thumbnails", {})
                        thumb_url = (
                            (thumbs.get("maxres") or thumbs.get("standard") or thumbs.get("high") or thumbs.get("default") or {}).get("url", "")
                        )
                        ret = retention_by_id.get(vid, {})
                        records.append({
                            "video_id": vid,
                            "title": snip.get("title", ""),
                            "description": snip.get("description", ""),
                            "tags": snip.get("tags", []) or [],
                            "category_id": snip.get("categoryId", "27"),
                            "published_at": pub_str,
                            "age_hours": age_hours,
                            "duration_sec": dur_sec,
                            "format": "shorts" if is_short else "long_form",
                            "is_short": is_short,
                            "views": views,
                            "likes": likes,
                            "comments": comments,
                            "like_view_ratio": round(likes / views, 4) if views > 0 else 0.0,
                            "avg_view_percentage": ret.get("avg_view_percentage", 0.0),
                            "avg_view_duration_sec": ret.get("avg_view_duration_sec", 0.0),
                            "watch_minutes": ret.get("watch_minutes", 0.0),
                            "subscribers_gained": ret.get("subscribers_gained", 0),
                            "thumbnail_url": thumb_url,
                            "privacy_status": it.get("status", {}).get("privacyStatus", "unknown"),
                            "cluster_id": meta.get("cluster_id", "legacy"),
                            "alt_title": meta.get("alt_title", ""),
                            "rescued": bool(meta.get("rescued", False)),
                            "snippet_raw": snip,
                        })
                return records, "youtube_api_live"
        except Exception as exc:
            print(f"[manager] Live YouTube fetch failed, using local fallback: {exc}")

    # Offline / local fallback
    perf = _load_json(perf_log_file, {})
    local_rows = perf.get("videos", []) if isinstance(perf, dict) else []
    records = []
    for row in local_rows:
        vid = row.get("video_id", "")
        if not vid:
            continue
        pub_str = row.get("published_at", "")
        age_hours = 0.0
        if pub_str:
            try:
                pub_dt = datetime.fromisoformat(pub_str.replace("Z", "+00:00"))
                age_hours = round((now - pub_dt).total_seconds() / 3600.0, 1)
            except ValueError:
                pass
        dur_sec = float(row.get("duration_sec", 0.0) or 0.0)
        is_short = row.get("format") == "shorts" or (0 < dur_sec <= 65)
        meta = meta_by_id.get(vid, {})
        views = int(row.get("views", 0) or 0)
        likes = int(row.get("likes", 0) or 0)
        records.append({
            "video_id": vid,
            "title": row.get("title", meta.get("title", "")),
            "description": meta.get("description", ""),
            "tags": meta.get("tags", []),
            "category_id": "27",
            "published_at": pub_str,
            "age_hours": age_hours,
            "duration_sec": dur_sec,
            "format": "shorts" if is_short else "long_form",
            "is_short": is_short,
            "views": views,
            "likes": likes,
            "comments": int(row.get("comments", 0) or 0),
            "like_view_ratio": float(row.get("like_view_ratio", round(likes / views, 4) if views > 0 else 0.0)),
            "avg_view_percentage": float(row.get("avg_view_percentage", 0.0) or 0.0),
            "avg_view_duration_sec": float(row.get("avg_view_duration_sec", 0.0) or 0.0),
            "watch_minutes": float(row.get("watch_minutes", 0.0) or 0.0),
            "subscribers_gained": int(row.get("subscribers_gained", 0) or 0),
            "thumbnail_url": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
            "privacy_status": "public",
            "cluster_id": row.get("cluster_id", meta.get("cluster_id", "legacy")),
            "alt_title": meta.get("alt_title", ""),
            "rescued": bool(meta.get("rescued", False)),
            "snippet_raw": None,
        })
    return records, "local_performance_log"


# ---------------------------------------------------------------------------
# Audits: SEO, Title, Thumbnail, Performance Diagnosis
# ---------------------------------------------------------------------------

def audit_title(title: str, is_short: bool) -> Tuple[int, List[str]]:
    score = 0
    issues: List[str] = []
    t = (title or "").strip()
    if not t:
        return 0, ["Missing title"]

    length = len(t)
    if 25 <= length <= 70:
        score += 10
    elif length > 70:
        score += 5
        issues.append(f"Title too long ({length} chars) — may truncate on mobile")
    else:
        score += 4
        issues.append(f"Title too short ({length} chars) — add curiosity hook")

    if _has_devanagari(t):
        score += 8
    else:
        issues.append("Title lacks Hindi Devanagari text for target audience")

    low = t.lower()
    if any(w in low or w in t for w in CURIOSITY_WORDS):
        score += 12
    else:
        issues.append("Title lacks a curiosity/question hook (क्यों / क्या / रहस्य / ?)")

    if t.endswith(("...", "…")):
        score -= 5
        issues.append("Title appears abruptly truncated")

    if is_short:
        if "#shorts" in low:
            score += 5
        else:
            issues.append("Short title missing #Shorts tag")
    else:
        score += 5

    return max(0, min(35, score)), issues


def audit_seo(video: Dict[str, Any], metadata_available: bool = True) -> Dict[str, Any]:
    title = video.get("title", "")
    desc = video.get("description", "")
    tags = video.get("tags", []) or []
    is_short = bool(video.get("is_short"))
    dur = float(video.get("duration_sec", 0.0) or 0.0)

    t_score, issues = audit_title(title, is_short)
    score = t_score

    # Description audit (25 pts)
    if not metadata_available and not desc:
        score += 15  # neutral credit when offline log lacks snippet
        issues.append("Description not present in offline log (run with YouTube API for full audit)")
    else:
        if len(desc.strip()) >= 120:
            score += 12
        else:
            score += 4
            issues.append("Description too short (<120 chars) — add keyword-rich summary")
        if "#" in desc:
            score += 7
        else:
            issues.append("Description missing hashtags")
        if "http" in desc or "subscribe" in desc.lower() or "सब्सक्राइब" in desc:
            score += 6
        else:
            issues.append("Description missing CTA / channel link")

    # Tags audit (20 pts)
    if not metadata_available and not tags:
        score += 12
        issues.append("Tags not present in offline log (run with YouTube API for full audit)")
    else:
        tag_chars = sum(len(str(x)) + 1 for x in tags)
        if len(tags) >= 8:
            score += 12
        elif len(tags) >= 4:
            score += 7
            issues.append(f"Only {len(tags)} tags — target 10-15 high-intent Dharmik tags")
        else:
            issues.append("Too few tags (<4) — hurting search discovery")
        if 100 <= tag_chars <= 480:
            score += 8
        elif tag_chars > 480:
            score += 4
            issues.append(f"Tags exceed budget ({tag_chars} chars)")

    # Duration audit vs winning playbook (20 pts)
    if is_short:
        if 30 <= dur <= 45:
            score += 20
        elif 20 <= dur <= 55:
            score += 13
            issues.append(f"Short duration {dur:.0f}s outside 35-43s retention sweet spot")
        elif dur > 55:
            score += 5
            issues.append(f"Short too long ({dur:.0f}s) — retention drops sharply past 45-50s")
        else:
            score += 10
    else:
        if dur >= 240:
            score += 18
        elif dur >= 120:
            score += 14
        else:
            score += 10
            issues.append(f"Long-form video short ({dur:.0f}s)")

    return {
        "seo_score": max(0, min(100, score)),
        "title_score": t_score,
        "issues": issues,
    }


def check_thumbnail(video: Dict[str, Any], fetch_remote: bool = False) -> Dict[str, Any]:
    url = video.get("thumbnail_url", "")
    result: Dict[str, Any] = {
        "url": url,
        "status": "unchecked",
        "width": 0,
        "height": 0,
        "brightness": None,
        "contrast": None,
        "issues": [],
    }
    if not fetch_remote or not url or Image is None:
        return result

    try:
        req = UrlRequest(url, headers={"User-Agent": "Mozilla/5.0"})
        with urlopen(req, timeout=6) as resp:
            raw = resp.read()
        img = Image.open(io.BytesIO(raw)).convert("RGB")
        w, h = img.size
        gray = img.convert("L")
        stat = ImageStat.Stat(gray)
        brightness = round(float(stat.mean[0]), 1)
        contrast = round(float(stat.stddev[0]), 1)
        result.update({
            "status": "checked",
            "width": w,
            "height": h,
            "brightness": brightness,
            "contrast": contrast,
        })
        if w < 480:
            result["issues"].append(f"Low thumbnail resolution ({w}x{h})")
        if brightness < 55:
            result["issues"].append(f"Thumbnail too dark (brightness {brightness}) — boost golden/saffron glow")
        elif brightness > 215:
            result["issues"].append(f"Thumbnail washed out (brightness {brightness})")
        if contrast < 38:
            result["issues"].append(f"Low visual contrast ({contrast}) — add bolder subject/text separation")
    except Exception as exc:
        result["status"] = "error"
        result["issues"].append(f"Could not inspect thumbnail: {exc}")
    return result


def diagnose_video(video: Dict[str, Any], seo_audit: Dict[str, Any], thumb: Dict[str, Any]) -> Dict[str, Any]:
    views = int(video.get("views", 0))
    age_h = float(video.get("age_hours", 0))
    is_short = bool(video.get("is_short"))
    dur = float(video.get("duration_sec", 0))
    ret = float(video.get("avg_view_percentage", 0))
    like_ratio = float(video.get("like_view_ratio", 0))
    seo_score = int(seo_audit.get("seo_score", 0))

    reasons: List[str] = []
    if age_h < 24:
        return {"status": "MONITORING", "reasons": ["Video is <24h old — still gathering impressions"]}

    # Winners
    if (is_short and views >= 500 and ret >= 50) or (not is_short and views >= 150 and ret >= 30):
        return {"status": "WINNER", "reasons": ["Strong views and retention — replicate this topic/hook pattern"]}

    if is_short and views < 100 and age_h >= 48:
        reasons.append("LOW_VIEWS_OR_WEAK_HOOK: Low Short reach after 48h — hook or title failed to stop scrolling")
    if (not is_short) and views < 40 and age_h >= 48:
        reasons.append("LOW_CTR_LONG_FORM: Long-form title/thumbnail not attracting clicks")

    if ret > 0:
        if is_short and ret < 45:
            reasons.append(f"RETENTION_DROP: Avg view {ret:.1f}% < 45% target — tighten opening 3 seconds & pacing")
        if (not is_short) and ret < 25:
            reasons.append(f"RETENTION_DROP: Avg view {ret:.1f}% < 25% target — cut intro fluff, reveal mystery earlier")

    if is_short and dur > 50:
        reasons.append(f"OVER_DURATION_SHORT: {dur:.0f}s exceeds winning 35-43s sweet spot")

    if views >= 30 and like_ratio < 0.02:
        reasons.append(f"LOW_ENGAGEMENT: Like/view ratio {like_ratio*100:.1f}% < 2% — add stronger emotional CTA")

    if seo_score < 65:
        reasons.append(f"WEAK_SEO: SEO score {seo_score}/100 — optimize title hook, description, and tags")

    if thumb.get("issues"):
        reasons.append("THUMBNAIL_WEAKNESS: " + "; ".join(thumb["issues"]))

    status = "NEEDS_RESCUE" if reasons else "HEALTHY"
    return {"status": status, "reasons": reasons or ["No critical issues detected"]}


# ---------------------------------------------------------------------------
# Edit suggestions (Gemini + deterministic fallback)
# ---------------------------------------------------------------------------

def _fallback_edit(video: Dict[str, Any], trends: List[str]) -> SuggestedVideoEdit:
    title = (video.get("title") or "").replace("#Shorts", "").replace("#shorts", "").strip()
    is_short = bool(video.get("is_short"))
    has_hook = any(
        tok in title.lower()
        for tok in ("?", "!", "।", "क्यों", "क्या", "कैसे", "कब", "कहाँ", "रहस्य", "सच", "गुप्त", "श्राप", "वरदान", "secret", "mystery", "why")
    )
    if not has_hook and len(title) <= 58:
        suggested_title = f"{title} का असली रहस्य?{' #Shorts' if is_short else ''}"
    else:
        suggested_title = f"{title}{' #Shorts' if is_short and '#shorts' not in title.lower() else ''}"
    if len(suggested_title) > 95:
        suffix = " #Shorts" if is_short else ""
        max_base = 95 - len(suffix)
        base = title[:max_base].rsplit(" ", 1)[0].rstrip(" ,:-—|")
        suggested_title = f"{base}{suffix}".strip()

    existing_desc = (video.get("description") or "").strip()
    if len(existing_desc) >= 180 and ("sub_confirmation" in existing_desc or "youtube.com/@" in existing_desc):
        desc = existing_desc
    else:
        hashtags = "#Shorts #SanatanDharma #HinduMythology #ShastraGyan #Mahadev" if is_short else "#SanatanDharma #HinduMythology #ShastraGyan #Puranas"
        desc = (
            f"{suggested_title}\n\n"
            f"जानिए सनातन शास्त्रों और पुराणों का यह अनसुना रहस्य।\n"
            f"🙏 रोज़ाना ऐसे गुप्त रहस्यों के लिए सब्सक्राइब करें:\n{DEFAULT_CHANNEL_CTA}\n\n"
            f"{hashtags}"
        )
    tags = _trim_tags_budget(list(video.get("tags", [])) + CORE_DHARMIK_TAGS + trends)
    return SuggestedVideoEdit(
        suggested_title=suggested_title,
        suggested_description=desc,
        suggested_tags=tags,
        thumbnail_text_overlay="यह गुप्त सच!",
        thumbnail_redesign_brief="High-contrast saffron/gold glow behind central deity or symbol, bold yellow Devanagari text (3 words max) with dark drop shadow, shocked/divine focal expression.",
        hook_diagnosis_advice="Open immediately with a direct 'क्या आप जानते हैं...' question in the first 2.5 seconds and cut straight to the twist before 8 seconds.",
    )


def generate_edit_suggestion(
    video: Dict[str, Any],
    diagnosis: Dict[str, Any],
    seo_audit: Dict[str, Any],
    gemini_client: Optional[Any],
    trend_keywords: List[str],
) -> SuggestedVideoEdit:
    if gemini_client is None:
        return _fallback_edit(video, trend_keywords)

    from google.genai import types

    prompt = (
        "You are a viral Hindi YouTube Growth Manager for 'Sanatan Shastra Gyan' (Hindi mythology & scriptures).\n"
        "An underperforming video needs SEO + packaging rescue. Return concise, high-CTR edits in pure Hindi Devanagari "
        "(include #Shorts in title for Shorts). Max 4 words for thumbnail overlay.\n\n"
        f"Title: {video.get('title')}\n"
        f"Format: {video.get('format')} ({video.get('duration_sec')}s)\n"
        f"Stats: views={video.get('views')}, likes={video.get('likes')}, retention={video.get('avg_view_percentage')}%\n"
        f"SEO Score: {seo_audit.get('seo_score')}/100, Issues: {seo_audit.get('issues')}\n"
        f"Diagnosis: {diagnosis.get('reasons')}\n"
        f"Live Trend Keywords: {trend_keywords[:8]}\n"
    )
    for model_name in GEMINI_MODELS:
        try:
            resp = gemini_client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.4,
                    response_mime_type="application/json",
                    response_schema=SuggestedVideoEdit,
                ),
            )
            edit = SuggestedVideoEdit.model_validate_json(resp.text)
            edit.suggested_tags = _trim_tags_budget(edit.suggested_tags + trend_keywords[:4])
            return edit
        except Exception as exc:
            print(f"[manager] Edit suggestion failed on {model_name}: {exc}")
    return _fallback_edit(video, trend_keywords)


def apply_video_edit(youtube: Any, video: Dict[str, Any], edit: SuggestedVideoEdit) -> bool:
    vid = video["video_id"]
    try:
        snip = video.get("snippet_raw")
        if not snip:
            resp = youtube.videos().list(part="snippet", id=vid).execute()
            if not resp.get("items"):
                return False
            snip = resp["items"][0]["snippet"]
        snip["title"] = edit.suggested_title[:100]
        if edit.suggested_description:
            snip["description"] = edit.suggested_description[:4900]
        if edit.suggested_tags:
            snip["tags"] = _trim_tags_budget(edit.suggested_tags)
        snip.setdefault("categoryId", "27")
        resp_loc = youtube.videos().list(part="localizations", id=vid).execute()
        existing_locs = ((resp_loc.get("items") or [{}])[0].get("localizations")) or {}
        if existing_locs and "hi" in existing_locs:
            existing_locs["hi"] = {
                "title": snip["title"],
                "description": snip.get("description", ""),
            }
            youtube.videos().update(
                part="snippet,localizations",
                body={"id": vid, "snippet": snip, "localizations": existing_locs},
            ).execute()
        else:
            youtube.videos().update(part="snippet", body={"id": vid, "snippet": snip}).execute()
        print(f"[manager] APPLIED live edit to {vid} -> '{snip['title']}'")
        return True
    except Exception as exc:
        print(f"[manager] Failed to apply edit to {vid}: {exc}")
        return False


# ---------------------------------------------------------------------------
# Viral Content Generator & Queue Integration
# ---------------------------------------------------------------------------

def generate_viral_ideas(
    playbook: Dict[str, Any],
    trends: List[str],
    past_titles: List[str],
    gemini_client: Optional[Any],
    count: int = 3,
) -> List[ViralClusterIdea]:
    if gemini_client is None:
        return [
            ViralClusterIdea(
                cluster_id=f"mahakal_ritual_secret_{datetime.now(timezone.utc).strftime('%Y%m%d')}_mgr",
                sub_niche="शिव पुराण एवं महाकाल रहस्य",
                playlist_title="महादेव और महाकाल के गुप्त रहस्य",
                long_topic="महाकाल मंदिर में भस्म आरती का असली गुप्त सच जो 99% लोग नहीं जानते!",
                long_angle="शिव पुराण के अनुसार भस्म आरती का ऐतिहासिक और आध्यात्मिक रहस्य।",
                long_hook="क्या आप जानते हैं कि महाकाल को आरती में केवल ताज़ी भस्म ही क्यों चढ़ाई जाती है?",
                short_topic="महाकाल को सुबह सबसे पहले भस्म क्यों चढ़ती है? #Shorts",
                short_hook="क्या आप जानते हैं कि महाकाल की भस्म आरती के वक्त महिलाएं घूंघट क्यों करती हैं? 😱",
                short_core_fact="पौराणिक मान्यता के अनुसार उस क्षण महादेव निराकार से साकार रूप में आते हैं, जिसे देखने की विशेष मर्यादा होती है।",
                why_viral="Matches top-performing Mahakal/Shiva ritual mystery pattern (1900+ views, 65% retention).",
            ),
            ViralClusterIdea(
                cluster_id=f"hanuman_boon_mystery_{datetime.now(timezone.utc).strftime('%Y%m%d')}_mgr",
                sub_niche="वाल्मीकि रामायण एवं हनुमान रहस्य",
                playlist_title="हनुमान जी और चिरंजीवियों के अनसुने रहस्य",
                long_topic="हनुमान जी के 5 ऐसे गुप्त वरदान जिनके कारण आज भी कोई उन्हें हरा नहीं सकता!",
                long_angle="चिरंजीवी हनुमान जी को देवताओं से मिले अद्भुत वरदानों की प्रामाणिक कथा।",
                long_hook="क्या आप जानते हैं कि कलियुग में भी हनुमान जी आज धरती पर कहाँ निवास करते हैं?",
                short_topic="हनुमान जी को सिंदूर क्यों चढ़ाया जाता है? असली सच #Shorts",
                short_hook="एक दिन माता सीता की मांग में सिंदूर देखकर हनुमान जी ने क्या कर दिया? 😱",
                short_core_fact="श्रीराम की लंबी आयु के लिए हनुमान जी ने पूरे शरीर पर सिंदूर लगा लिया था, तभी से यह परंपरा शुरू हुई।",
                why_viral="Hanuman Ji cluster is #2 performer on the channel (7.5% like ratio).",
            ),
        ][:count]

    from google.genai import types

    prompt = (
        f"Generate {count} high-conviction viral Hindi content cluster ideas for YouTube channel "
        "'Sanatan Shastra Gyan' (Hindi Devanagari). Every Short must fit a crisp 35-40 second script "
        "with a shocking opening hook (NO slow 'क्या आप जानते हैं' lead-in).\n"
        "PRIMARY CHANNEL PILLAR (MANDATORY): Revolve ideas around Garuda Purana (गरुड़ पुराण) stories — "
        "death ke baad kya hota hai, Yamdoot (यमदूत), Yamraj (यमराज), Yamalok journey, Chitragupta & karma, "
        "Vaitarani river, Narak punishments, Pind Daan/13-day rituals, signs before death, and rebirth (punarjanm).\n\n"
        f"Winning Playbook: {json.dumps(playbook, ensure_ascii=False)}\n"
        f"Live Trend Keywords: {trends[:10]}\n"
        f"Avoid repeating these recent titles: {json.dumps(past_titles[-20:], ensure_ascii=False)}\n"
    )
    for model_name in GEMINI_MODELS:
        try:
            resp = gemini_client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.6,
                    response_mime_type="application/json",
                    response_schema=ViralIdeaBatch,
                ),
            )
            return ViralIdeaBatch.model_validate_json(resp.text).ideas
        except Exception as exc:
            print(f"[manager] Viral idea generation failed on {model_name}: {exc}")
    return []


def queue_viral_ideas(
    ideas: List[ViralClusterIdea],
    topics_file: Path = Path("topics_queue.json"),
    published_titles_file: Path = Path("published_titles.json"),
) -> int:
    queue = _load_json(topics_file, [])
    if not isinstance(queue, list):
        queue = []
    past_titles = set(_load_json(published_titles_file, []))
    existing_ids = {q.get("cluster_id") for q in queue if isinstance(q, dict)}
    added = 0
    for idea in ideas:
        if idea.cluster_id in existing_ids or idea.short_topic in past_titles or idea.long_topic in past_titles:
            continue
        queue.append({
            "cluster_id": idea.cluster_id,
            "sub_niche": idea.sub_niche,
            "playlist_title": idea.playlist_title,
            "status": "pending",
            "pack_type": "paired_duo",
            "source": "youtube_manager",
            "trend_driver": idea.why_viral,
            "long_1": {
                "topic": idea.long_topic,
                "scripture_sources": idea.sub_niche,
                "angle": idea.long_angle,
                "bridge_to_title": idea.long_topic,
                "bridge_to_hook": idea.long_hook,
            },
            "shorts": [
                {
                    "role": "short_1",
                    "target_long": "long_1",
                    "topic": idea.short_topic,
                    "hook": idea.short_hook,
                    "core_fact": idea.short_core_fact,
                }
            ],
            "uploaded_ids": {},
        })
        existing_ids.add(idea.cluster_id)
        added += 1
    if added:
        _save_json(topics_file, queue)
        print(f"[manager] Queued {added} viral cluster idea(s) into {topics_file}.")
    return added


# ---------------------------------------------------------------------------
# Report Rendering
# ---------------------------------------------------------------------------

def render_markdown_report(report: Dict[str, Any]) -> str:
    s = report["summary"]
    lines = [
        "# Sanatan Shastra Gyan — YouTube Manager Report",
        "",
        f"- **Generated:** `{report['generated_at']}`",
        f"- **Data Source:** `{report['data_source']}`",
        f"- **Mode:** `apply_edits={report['apply_edits']}`, `auto_queue={report['auto_queue']}`",
        f"- **Channel Health Score:** **{s['avg_seo_score']}/100** (avg SEO across {s['total_videos']} videos)",
        f"- **Winners:** {s['winners']} | **Needs Rescue:** {s['needs_rescue']} | **Applied Edits:** {s['applied_edits']} | **Ideas Queued:** {s['ideas_queued']}",
        "",
        "## Underperforming Videos — Diagnosis & Suggested Edits",
        "",
    ]
    rescues = [v for v in report["videos"] if v["diagnosis"]["status"] == "NEEDS_RESCUE"]
    if not rescues:
        lines.append("_No underperforming videos requiring rescue right now._")
    else:
        for v in rescues[:12]:
            ed = v.get("suggested_edit") or {}
            lines.extend([
                f"### `{v['video_id']}` — {v['title']}",
                f"- **Format:** {v['format']} ({v['duration_sec']:.0f}s) | **Views:** {v['views']} | **Retention:** {v['avg_view_percentage']:.1f}% | **SEO Score:** {v['seo']['seo_score']}/100",
                f"- **Why it's not working:** {'; '.join(v['diagnosis']['reasons'])}",
                f"- **Suggested Title:** {ed.get('suggested_title', '—')}",
                f"- **Thumbnail Overlay:** `{ed.get('thumbnail_text_overlay', '—')}` — {ed.get('thumbnail_redesign_brief', '—')}",
                f"- **Hook Fix:** {ed.get('hook_diagnosis_advice', '—')}",
                f"- **Edit Applied Live:** {'YES' if v.get('edit_applied') else 'NO (suggestion only)'}",
                "",
            ])

    lines.extend(["## Top Winning Videos", ""])
    winners = [v for v in report["videos"] if v["diagnosis"]["status"] == "WINNER"]
    if not winners:
        lines.append("_No winners flagged yet._")
    else:
        for v in winners[:8]:
            lines.append(
                f"- **`{v['video_id']}`** ({v['views']} views, {v['avg_view_percentage']:.1f}% retention, SEO {v['seo']['seo_score']}/100): {v['title']}"
            )

    lines.extend(["", "## New Viral Content Ideas", ""])
    for idea in report.get("viral_ideas", []):
        lines.extend([
            f"### {idea['short_topic']}",
            f"- **Long Companion:** {idea['long_topic']}",
            f"- **Hook:** {idea['short_hook']}",
            f"- **Why Viral:** {idea['why_viral']}",
            "",
        ])

    ab = report.get("ab_tracking") or {}
    funnel = report.get("shorts_funnel") or {}
    wd = report.get("watchdog") or {}
    qp = report.get("queue_prioritization") or {}
    hk = report.get("hook_grader") or {}
    bm = report.get("outlier_benchmark") or {}
    al = report.get("alerts") or {}
    lines.extend([
        "## Automation & Growth Pack Summary",
        "",
        f"- **A/B Title Experiments:** evaluated={ab.get('evaluated', 0)}, wins={ab.get('wins', 0)}, rollbacks={ab.get('rollbacks', 0)}",
        f"- **Shorts→Long Funnel:** checked={funnel.get('shorts_checked', 0)}, missing_cta={funnel.get('missing_cta', 0)}, comments_posted={funnel.get('comments_posted', 0)}",
        f"- **Workflow Watchdog:** `{wd.get('status', 'unknown')}` (runs_24h={wd.get('runs_24h', 0)}, failed_24h={wd.get('failed_24h', 0)}, issue_opened={wd.get('issue_opened', False)})",
        f"- **Queue Prioritizer:** deduped={qp.get('deduped', 0)}, pending_sorted={qp.get('pending_sorted', 0)}",
        f"- **Hook Pre-Flight Grader:** graded={hk.get('graded', 0)}, rewritten={hk.get('rewritten', 0)}",
        f"- **Outlier Benchmark:** channel_curiosity={bm.get('channel_curiosity_rate', 0)*100:.0f}% vs niche={bm.get('niche_curiosity_rate', 0)*100:.0f}% | {' ; '.join(bm.get('gaps', []))}",
        f"- **Digest Alerts:** configured={al.get('configured', False)}, sent={al.get('sent_channels', [])}",
        "",
    ])

    return "\n".join(lines).strip() + "\n"


# ---------------------------------------------------------------------------
# Main Runner
# ---------------------------------------------------------------------------

def run_manager(
    apply_edits: bool = False,
    auto_queue: bool = False,
    check_thumbnails: bool = False,
    max_videos: int = 40,
    max_apply: int = 5,
    max_gemini_edits: int = 5,
    idea_count: int = 3,
    report_json: Path = Path("manager_report.json"),
    report_md: Path = Path("manager_report.md"),
) -> Dict[str, Any]:
    youtube, yta = _get_youtube_clients()
    gemini_client = _get_gemini_client()

    videos, data_source = load_channel_videos(youtube, yta, max_videos=max_videos)
    metadata_available = data_source == "youtube_api_live"

    playbook = _load_json(Path("winning_playbook.json"), {})
    trends_snap = _load_json(Path("google_trends_snapshot.json"), {})
    trend_keywords = [
        str(k["keyword"]).strip()
        for k in (trends_snap.get("top_niche_keywords") or [])
        if isinstance(k, dict) and k.get("keyword")
    ]
    past_titles = _load_json(Path("published_titles.json"), [])

    metadata_file = Path("published_metadata.json")
    topics_file = Path("topics_queue.json")
    meta_list = _load_json(metadata_file, [])
    meta_by_id = {m["video_id"]: m for m in meta_list if isinstance(m, dict) and m.get("video_id")} if isinstance(meta_list, list) else {}
    if not isinstance(meta_list, list):
        meta_list = []
    meta_by_id = {m["video_id"]: m for m in meta_list if isinstance(m, dict) and m.get("video_id")}
    videos_by_id = {v["video_id"]: v for v in videos}

    # #3 Traffic-source enrichment
    traffic_by_id = fetch_traffic_sources(yta, list(videos_by_id.keys()))
    for v in videos:
        v["traffic_sources"] = traffic_by_id.get(v["video_id"], {})

    # #2 Evaluate active A/B title experiments (72h+)
    ab_tracking = evaluate_ab_experiments(youtube, meta_list, videos_by_id, apply_rollback=apply_edits)

    audited_videos: List[Dict[str, Any]] = []
    applied_count = 0
    thumbnails_uploaded = 0
    gemini_edits_used = 0
    winners = 0
    needs_rescue = 0
    seo_scores: List[int] = []

    for v in videos:
        seo = audit_seo(v, metadata_available=metadata_available)
        thumb = check_thumbnail(v, fetch_remote=check_thumbnails)
        diag = diagnose_video(v, seo, thumb)
        seo_scores.append(seo["seo_score"])

        # Enrich diagnosis with traffic sources when available
        ts = v.get("traffic_sources") or {}
        if ts and sum(ts.values()) >= 20:
            total_ts = sum(ts.values())
            search_share = ts.get("YT_SEARCH", 0) / total_ts
            if search_share < 0.05 and diag["status"] == "NEEDS_RESCUE":
                diag["reasons"].append("LOW_SEARCH_DISCOVERY: <5% traffic from YouTube Search — strengthen title/tag keywords")

        edit_dict = None
        edit_applied = False
        thumb_action = None
        if diag["status"] == "WINNER":
            winners += 1
        elif diag["status"] == "NEEDS_RESCUE":
            needs_rescue += 1
            use_gemini = gemini_client is not None and gemini_edits_used < max_gemini_edits and not v.get("rescued")
            if use_gemini:
                gemini_edits_used += 1
            edit = generate_edit_suggestion(
                v, diag, seo, gemini_client if use_gemini else None, trend_keywords
            )
            edit_dict = edit.model_dump()
            if (
                apply_edits
                and youtube is not None
                and applied_count < max_apply
                and not v.get("rescued")
                and v.get("age_hours", 0) >= 48
            ):
                if apply_video_edit(youtube, v, edit):
                    edit_applied = True
                    applied_count += 1
                    if v["video_id"] in meta_by_id:
                        meta_by_id[v["video_id"]]["rescued"] = True
                        meta_by_id[v["video_id"]]["manager_edited_at"] = datetime.now(timezone.utc).isoformat()
                    entry = meta_by_id.get(v["video_id"])
                    if entry is None:
                        entry = {"video_id": v["video_id"], "title": v.get("title", "")}
                        meta_list.append(entry)
                        meta_by_id[v["video_id"]] = entry
                    record_ab_experiment(entry, v, edit.suggested_title)
                    entry["rescued"] = True
                    entry["manager_edited_at"] = datetime.now(timezone.utc).isoformat()
                    # #1 Auto-regenerate & upload rescue thumbnail
                    thumb_action = maybe_regenerate_and_upload_thumbnail(
                        youtube, v, edit.thumbnail_text_overlay, apply_live=True
                    )
                    if thumb_action.get("uploaded"):
                        thumbnails_uploaded += 1
            elif thumb.get("issues"):
                thumb_action = maybe_regenerate_and_upload_thumbnail(
                    None, v, edit.thumbnail_text_overlay, apply_live=False
                )

        audited_videos.append({
            "video_id": v["video_id"],
            "title": v["title"],
            "format": v["format"],
            "duration_sec": v["duration_sec"],
            "age_hours": v["age_hours"],
            "views": v["views"],
            "likes": v["likes"],
            "avg_view_percentage": v["avg_view_percentage"],
            "traffic_sources": ts,
            "seo": seo,
            "thumbnail": thumb,
            "thumbnail_action": thumb_action,
            "diagnosis": diag,
            "suggested_edit": edit_dict,
            "edit_applied": edit_applied,
        })

    # #4 Shorts -> Long-form funnel verification & auto CTA comments
    shorts_funnel = audit_shorts_funnel(youtube, videos, meta_by_id, apply_live=apply_edits)

    if applied_count or ab_tracking.get("evaluated") or shorts_funnel.get("comments_posted"):
        _save_json(metadata_file, meta_list)

    ideas = generate_viral_ideas(playbook, trend_keywords, past_titles, gemini_client, count=idea_count)
    ideas_queued = queue_viral_ideas(ideas) if (auto_queue and ideas) else 0

    # #7 Topic-queue dedupe & auto-prioritization
    queue_prioritization = dedupe_and_prioritize_queue(topics_file, trend_keywords, playbook, save=auto_queue)

    # #8 Script hook pre-flight grader & auto-rewriter
    hook_grader = grade_pending_hooks(topics_file, gemini_client, GEMINI_MODELS, save=auto_queue)

    # #9 Competitor / outlier benchmark
    outlier_benchmark = build_outlier_benchmark(videos)

    # #6 Self-healing GitHub Actions workflow watchdog
    watchdog = check_workflow_watchdog(open_issue_on_failure=apply_edits)

    avg_seo = round(sum(seo_scores) / len(seo_scores), 1) if seo_scores else 0.0
    report: Dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "data_source": data_source,
        "apply_edits": apply_edits,
        "auto_queue": auto_queue,
        "summary": {
            "total_videos": len(audited_videos),
            "avg_seo_score": avg_seo,
            "winners": winners,
            "needs_rescue": needs_rescue,
            "applied_edits": applied_count,
            "thumbnails_uploaded": thumbnails_uploaded,
            "ideas_generated": len(ideas),
            "ideas_queued": ideas_queued,
        },
        "ab_tracking": ab_tracking,
        "shorts_funnel": shorts_funnel,
        "queue_prioritization": queue_prioritization,
        "hook_grader": hook_grader,
        "outlier_benchmark": outlier_benchmark,
        "watchdog": watchdog,
        "videos": audited_videos,
        "viral_ideas": [i.model_dump() for i in ideas],
    }

    # #5 Proactive digest alert (Telegram / Discord)
    report["alerts"] = send_digest_alert(report)

    _save_json(report_json, report)
    report_md.write_text(render_markdown_report(report), encoding="utf-8")
    print(
        f"[manager] Done! source={data_source}, videos={len(audited_videos)}, "
        f"avg_seo={avg_seo}/100, winners={winners}, needs_rescue={needs_rescue}, "
        f"applied={applied_count}, ideas={len(ideas)}, queued={ideas_queued}"
    )
    print(f"[manager] Reports written to {report_json} and {report_md}")
    return report


def inspect_thumbnail_with_vision(
    thumbnail_path: Path,
    title: str,
    is_short: bool = True,
    min_score: int = 6,
) -> Dict[str, Any]:
    """
    Use Gemini Vision (gemini-3.8-flash) to verify the thumbnail actually depicts
    compelling Hindu mythology / spiritual / topic-matched art rather than an
    empty hallway, generic blur, garbled text, or irrelevant fallback image.
    """
    if not thumbnail_path.exists():
        return {"checked": False, "passed": False, "reason": "thumbnail file missing"}

    keys: List[str] = []
    multi = os.environ.get("GEMINI_API_KEYS", "")
    if multi:
        keys.extend(k.strip() for k in multi.split(",") if k.strip())
    for var in ("GEMINI_API_KEY", "GEMINI_API_KEY_2", "GEMINI_API_KEY_3"):
        val = os.environ.get(var, "").strip()
        if val and val not in keys:
            keys.append(val)
    if not keys:
        return {"checked": False, "passed": True, "reason": "no GEMINI_API_KEY configured"}

    try:
        from google import genai
        from google.genai import types
    except Exception as exc:
        return {"checked": False, "passed": True, "reason": f"genai import failed: {exc}"}

    mime = "image/png" if thumbnail_path.suffix.lower() == ".png" else "image/jpeg"
    img_bytes = thumbnail_path.read_bytes()
    prompt = (
        f"You are a strict YouTube thumbnail QA reviewer for the Hindi Hindu mythology channel "
        f"'Sanatan Shastra Gyan'. Evaluate this {'9:16 Short' if is_short else '16:9 Long-form'} "
        f"thumbnail for the video titled: '{title}'.\n"
        f"FAIL (passed=false, score<=4) if ANY of these apply: "
        f"(1) the background is an empty hallway/room, blurry abstract blob, or unrelated stock photo; "
        f"(2) lacks a clear focal subject (deity/temple/diya/symbolic art); "
        f"(3) has garbled/gibberish AI text, random stray letters, or unreadable Devanagari anywhere in the image (including top margins); "
        f"(4) shows wrong Hindu deity iconography or weapons (e.g., Hanuman Ji holding a Trishul instead of a Gada/mace, deformed/extra hands or faces).\n"
        f"Return STRICT JSON ONLY:\n"
        f'{{"passed": true/false, "score": 1-10, "subject_match": true/false, "reason": "short 1-line reason"}}'
    )

    last_err = ""
    for key in keys:
        for model_name in ("gemini-3.8-flash", "gemini-3.5-flash"):
            try:
                client = genai.Client(api_key=key, http_options=types.HttpOptions(timeout=40_000))
                resp = client.models.generate_content(
                    model=model_name,
                    contents=[
                        types.Part.from_bytes(data=img_bytes, mime_type=mime),
                        prompt,
                    ],
                    config=types.GenerateContentConfig(
                        temperature=0.1,
                        response_mime_type="application/json",
                    ),
                )
                data = json.loads((resp.text or "{}").strip())
                score = int(data.get("score", 0) or 0)
                subject_match = bool(data.get("subject_match", score >= min_score))
                passed = bool(data.get("passed", False)) and score >= min_score and subject_match
                return {
                    "checked": True,
                    "passed": passed,
                    "score": score,
                    "subject_match": subject_match,
                    "reason": str(data.get("reason", ""))[:200],
                    "model": model_name,
                }
            except Exception as exc:
                last_err = str(exc)[:160]
                continue
    return {"checked": False, "passed": False, "reason": f"vision QA unavailable: {last_err}"}


def pre_upload_inspect_and_fix(
    video_path: Path,
    thumbnail_path: Path,
    title: str,
    description: str,
    tags: List[str],
    is_short: bool,
    duration_sec: float = 0.0,
    audit_log_file: Path = Path("pre_upload_audit_log.json"),
) -> Tuple[str, str, List[str], Dict[str, Any]]:
    """
    Mandatory pre-upload inspection gate called by autonomous_youtuber.py before
    every YouTube upload. Audits title, description, tags, duration, and local
    thumbnail pixels — automatically applying fixes BEFORE publishing.
    """
    fixes: List[str] = []
    trends_snap = _load_json(Path("google_trends_snapshot.json"), {})
    trend_keywords = [
        str(k["keyword"]).strip()
        for k in (trends_snap.get("top_niche_keywords") or [])
        if isinstance(k, dict) and k.get("keyword")
    ]

    # 1. Baseline audit BEFORE fixes
    before_video = {
        "title": title,
        "description": description,
        "tags": tags,
        "is_short": is_short,
        "duration_sec": duration_sec,
    }
    before_seo = audit_seo(before_video, metadata_available=True)

    # 2. Title inspection & auto-fix
    fixed_title = (title or "").strip()
    if is_short and "#shorts" not in fixed_title.lower():
        fixed_title = f"{fixed_title} #Shorts".strip()
        fixes.append("Added missing #Shorts tag to Short title")
    low_t = fixed_title.lower()
    if not any(w in low_t or w in fixed_title for w in CURIOSITY_WORDS):
        base = re.sub(r"\s*#shorts\b", "", fixed_title, flags=re.IGNORECASE).strip()
        suffix = " #Shorts" if is_short else ""
        if len(base) + len(" — असली सच?") + len(suffix) <= (88 if is_short else 98):
            fixed_title = f"{base} — असली सच?{suffix}"
        elif not base.endswith(("?", "!")):
            fixed_title = f"{base}?{suffix}"
        fixes.append("Added curiosity/question hook to title")
    max_t_len = 88 if is_short else 98
    if len(fixed_title) > max_t_len:
        if is_short:
            base = re.sub(r"\s*#shorts\b", "", fixed_title, flags=re.IGNORECASE).strip()
            base = base[: max_t_len - 8].rsplit(" ", 1)[0].strip()
            fixed_title = f"{base} #Shorts"
        else:
            fixed_title = fixed_title[:max_t_len].rsplit(" ", 1)[0].strip()
        fixes.append(f"Trimmed title cleanly to <= {max_t_len} chars")

    # 3. Description inspection & auto-fix
    fixed_desc = (description or "").strip()
    if len(fixed_desc) < 120:
        fixed_desc = (
            f"{fixed_title}\n\n"
            "जानिए सनातन शास्त्रों और पुराणों का यह प्रामाणिक और अनसुना रहस्य।\n"
            f"{fixed_desc}"
        ).strip()
        fixes.append("Expanded short description with Hindi SEO summary")
    if "youtube.com/@" not in fixed_desc and "sub_confirmation" not in fixed_desc and "सब्सक्राइब" not in fixed_desc:
        fixed_desc = f"{fixed_desc}\n\n🙏 सब्सक्राइब करें: {DEFAULT_CHANNEL_CTA}"
        fixes.append("Injected channel subscribe CTA link into description")
    if "#" not in fixed_desc:
        htags = "#Shorts #SanatanDharma #HinduMythology #ShastraGyan #Mahadev" if is_short else "#SanatanDharma #HinduMythology #HinduPuran #ShastraGyan"
        fixed_desc = f"{fixed_desc}\n\n{htags}"
        fixes.append("Added niche hashtags to description")

    # 4. Tags inspection & strict sanitization
    raw_tags = list(tags or [])
    if len(raw_tags) < 8:
        raw_tags.extend(CORE_DHARMIK_TAGS)
        raw_tags.extend(trend_keywords[:8])
        fixes.append("Enriched sparse tags with core Dharmik + live trend keywords")
    fixed_tags = _trim_tags_budget(raw_tags, max_chars=400)
    if fixed_tags != list(tags or []):
        fixes.append(f"Sanitized tags to YouTube-safe budget ({len(fixed_tags)} tags, <=400 chars)")

    # 5. Thumbnail pixel inspection & auto-enhancement
    thumb_info: Dict[str, Any] = {"checked": False, "enhanced": False}
    if Image is not None and ImageStat is not None and thumbnail_path.exists():
        try:
            from PIL import ImageEnhance
            with Image.open(thumbnail_path) as raw_im:
                im = raw_im.convert("RGB")
                w, h = im.size
                gray = im.convert("L")
                stat = ImageStat.Stat(gray)
                bright = round(float(stat.mean[0]), 1)
                contrast = round(float(stat.stddev[0]), 1)
                changed = False

                min_w = 540 if is_short else 1080
                if w < min_w:
                    scale = min_w / max(1, w)
                    im = im.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)
                    fixes.append(f"Upscaled low-res thumbnail ({w}x{h} -> {im.size[0]}x{im.size[1]})")
                    changed = True

                if bright < 48.0:
                    factor = 1.32 if bright < 34.0 else 1.18
                    im = ImageEnhance.Brightness(im).enhance(factor)
                    fixes.append(f"Boosted dark thumbnail brightness ({bright} -> x{factor})")
                    changed = True
                elif bright > 218.0:
                    im = ImageEnhance.Brightness(im).enhance(0.88)
                    fixes.append(f"Reduced washed-out thumbnail brightness ({bright})")
                    changed = True

                if contrast < 36.0:
                    im = ImageEnhance.Contrast(im).enhance(1.24)
                    im = ImageEnhance.Color(im).enhance(1.14)
                    fixes.append(f"Boosted flat thumbnail contrast ({contrast})")
                    changed = True

                if changed:
                    for q in (92, 85, 78, 70):
                        im.save(thumbnail_path, format="JPEG", quality=q, optimize=True)
                        if thumbnail_path.stat().st_size <= 1_950_000:
                            break
                    g2 = ImageStat.Stat(im.convert("L"))
                    thumb_info = {
                        "checked": True,
                        "enhanced": True,
                        "before": {"w": w, "h": h, "brightness": bright, "contrast": contrast},
                        "after": {"w": im.size[0], "h": im.size[1], "brightness": round(float(g2.mean[0]), 1), "contrast": round(float(g2.stddev[0]), 1)},
                    }
                else:
                    thumb_info = {
                        "checked": True,
                        "enhanced": False,
                        "before": {"w": w, "h": h, "brightness": bright, "contrast": contrast},
                    }
        except Exception as exc:
            thumb_info = {"checked": False, "error": str(exc)}

    # 5b. Gemini Vision semantic thumbnail QA (catches irrelevant/empty/hallway/bad AI art)
    vision_qa = inspect_thumbnail_with_vision(thumbnail_path, fixed_title, is_short=is_short)
    thumb_info["vision_qa"] = vision_qa
    if vision_qa.get("checked") and not vision_qa.get("passed", True):
        fixes.append(
            f"VISION_QA_FAIL (score={vision_qa.get('score', '?')}/10): {vision_qa.get('reason', 'irrelevant/low-quality background')}"
        )
        print(
            f"[manager:vision-qa FAIL] score={vision_qa.get('score', '?')}/10 | "
            f"subject_match={vision_qa.get('subject_match')} | reason={vision_qa.get('reason')}"
        )
    elif vision_qa.get("checked"):
        print(
            f"[manager:vision-qa PASS] score={vision_qa.get('score', '?')}/10 | "
            f"subject_match={vision_qa.get('subject_match')} | reason={vision_qa.get('reason')}"
        )

    after_seo = audit_seo(
        {
            "title": fixed_title,
            "description": fixed_desc,
            "tags": fixed_tags,
            "is_short": is_short,
            "duration_sec": duration_sec,
        },
        metadata_available=True,
    )

    audit_entry = {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "video": video_path.name,
        "format": "shorts" if is_short else "long_form",
        "duration_sec": round(duration_sec, 1),
        "before_seo_score": before_seo["seo_score"],
        "after_seo_score": after_seo["seo_score"],
        "before_issues": before_seo["issues"],
        "remaining_issues": after_seo["issues"],
        "fixes_applied": fixes,
        "thumbnail": thumb_info,
    }
    try:
        log_data = _load_json(audit_log_file, [])
        if not isinstance(log_data, list):
            log_data = []
        log_data.append(audit_entry)
        _save_json(audit_log_file, log_data[-50:])
    except Exception:
        pass

    print(
        f"[manager:pre-upload] SEO {before_seo['seo_score']} -> {after_seo['seo_score']}/100 | "
        f"fixes={len(fixes)} | thumb_enhanced={thumb_info.get('enhanced', False)} | "
        f"title='{fixed_title}'"
    )
    for fx in fixes:
        print(f"   -> AUTO-FIXED: {fx}")
    return fixed_title, fixed_desc, fixed_tags, audit_entry


def main() -> None:
    parser = argparse.ArgumentParser(description="Autonomous YouTube Channel Manager for Sanatan Shastra Gyan")
    parser.add_argument("--apply", action="store_true", help="Safely apply suggested SEO edits live to underperforming videos (48h+ old)")
    parser.add_argument("--auto-queue", action="store_true", help="Append generated viral cluster ideas into topics_queue.json")
    parser.add_argument("--check-thumbnails", action="store_true", help="Fetch and inspect thumbnail brightness/contrast/resolution")
    parser.add_argument("--max-videos", type=int, default=40, help="Maximum recent channel videos to audit")
    parser.add_argument("--max-apply", type=int, default=5, help="Maximum live video edits to apply per run")
    parser.add_argument("--max-gemini-edits", type=int, default=5, help="Maximum videos to send to Gemini for rescue edits per run")
    parser.add_argument("--ideas", type=int, default=3, help="Number of viral content cluster ideas to generate")
    args = parser.parse_args()

    run_manager(
        apply_edits=args.apply,
        auto_queue=args.auto_queue,
        check_thumbnails=args.check_thumbnails,
        max_videos=args.max_videos,
        max_apply=args.max_apply,
        max_gemini_edits=args.max_gemini_edits,
        idea_count=args.ideas,
    )


if __name__ == "__main__":
    main()
