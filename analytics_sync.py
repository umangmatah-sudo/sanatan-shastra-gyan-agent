"""
Sanatan Shastra Gyan — Weekly Batched YouTube Analytics Sync
============================================================
Fetches live video statistics via YouTube Data API v3 in batches of up to 50 IDs
per call, aggregates per-cluster average views, like/view ratio, and Short-vs-Long
format performance, and writes `performance_log.json`.
"""

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build


def _get_credentials() -> Credentials:
    creds = Credentials(
        token=None,
        refresh_token=os.environ["YOUTUBE_REFRESH_TOKEN"],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["YOUTUBE_CLIENT_ID"],
        client_secret=os.environ["YOUTUBE_CLIENT_SECRET"],
    )
    creds.refresh(Request())
    return creds


def get_youtube_client():
    return build("youtube", "v3", credentials=_get_credentials())


def get_youtube_analytics_client():
    return build("youtubeAnalytics", "v2", credentials=_get_credentials())


def fetch_video_retention_metrics(video_ids: List[str]) -> Dict[str, Dict[str, Any]]:
    """Fetch per-video retention, watch time, and subscriber gain via YouTube Analytics API v2."""
    metrics_by_id: Dict[str, Dict[str, Any]] = {}
    if not video_ids:
        return metrics_by_id
    try:
        yta = get_youtube_analytics_client()
        end_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        for batch in _chunked(video_ids, 50):
            resp = yta.reports().query(
                ids="channel==MINE",
                startDate="2025-01-01",
                endDate=end_date,
                metrics="views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,subscribersGained",
                dimensions="video",
                filters="video==" + ",".join(batch),
            ).execute()
            for row in resp.get("rows", []) or []:
                vid = str(row[0])
                metrics_by_id[vid] = {
                    "watch_minutes": round(float(row[2] or 0), 2),
                    "avg_view_duration_sec": round(float(row[3] or 0), 1),
                    "avg_view_percentage": round(float(row[4] or 0), 2),
                    "subscribers_gained": int(row[5] or 0),
                }
    except Exception as exc:
        print(f"[warn] YouTube Analytics v2 retention fetch skipped: {exc}")
    return metrics_by_id


def _chunked(items: List[str], size: int = 50) -> List[List[str]]:
    return [items[i : i + size] for i in range(0, len(items), size)]


def _parse_iso_duration_sec(iso_dur: str) -> float:
    import re

    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso_dur or "")
    if not m:
        return 0.0
    h = int(m.group(1) or 0)
    mins = int(m.group(2) or 0)
    s = int(m.group(3) or 0)
    return float(h * 3600 + mins * 60 + s)


def sync_analytics(
    metadata_file: Path = Path("published_metadata.json"),
    output_file: Path = Path("performance_log.json"),
) -> Dict[str, Any]:
    meta_raw = json.loads(metadata_file.read_text(encoding="utf-8")) if metadata_file.exists() else []
    meta_list = [m for m in meta_raw if isinstance(m, dict) and m.get("video_id")] if isinstance(meta_raw, list) else []
    meta_by_id = {m["video_id"]: m for m in meta_list}
    video_ids = list(meta_by_id.keys())

    if not video_ids:
        payload = {
            "synced_at": datetime.now(timezone.utc).isoformat(),
            "total_videos": 0,
            "clusters": {},
            "format_summary": {"long_form": {}, "shorts": {}},
            "top_clusters": [],
            "videos": [],
        }
        output_file.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        return payload

    youtube = get_youtube_client()
    retention_by_id = fetch_video_retention_metrics(video_ids)
    video_rows: List[Dict[str, Any]] = []

    for batch in _chunked(video_ids, 50):
        resp = youtube.videos().list(part="snippet,statistics,contentDetails", id=",".join(batch)).execute()
        for item in resp.get("items", []):
            vid = item["id"]
            stats = item.get("statistics", {})
            snippet = item.get("snippet", {})
            dur_sec = _parse_iso_duration_sec(item.get("contentDetails", {}).get("duration", ""))
            views = int(stats.get("viewCount", 0) or 0)
            likes = int(stats.get("likeCount", 0) or 0)
            comments = int(stats.get("commentCount", 0) or 0)
            like_ratio = round(likes / views, 4) if views > 0 else 0.0
            meta = meta_by_id.get(vid, {})
            role = meta.get("role") or ("shorts" if dur_sec <= 65 else "long_form")
            fmt = "shorts" if str(role).startswith("short") or dur_sec <= 65 else "long_form"
            ret = retention_by_id.get(vid, {})
            video_rows.append(
                {
                    "video_id": vid,
                    "title": snippet.get("title", meta.get("title", "")),
                    "cluster_id": meta.get("cluster_id", "legacy"),
                    "role": role,
                    "format": fmt,
                    "duration_sec": dur_sec,
                    "views": views,
                    "likes": likes,
                    "comments": comments,
                    "like_view_ratio": like_ratio,
                    "avg_view_percentage": ret.get("avg_view_percentage", 0.0),
                    "avg_view_duration_sec": ret.get("avg_view_duration_sec", 0.0),
                    "watch_minutes": ret.get("watch_minutes", 0.0),
                    "subscribers_gained": ret.get("subscribers_gained", 0),
                    "published_at": snippet.get("publishedAt", meta.get("published_at", "")),
                }
            )

    clusters: Dict[str, Dict[str, Any]] = {}
    fmt_buckets: Dict[str, List[Dict[str, Any]]] = {"long_form": [], "shorts": []}

    for row in video_rows:
        cid = row["cluster_id"]
        c_entry = clusters.setdefault(cid, {"videos": 0, "total_views": 0, "total_likes": 0})
        c_entry["videos"] += 1
        c_entry["total_views"] += row["views"]
        c_entry["total_likes"] += row["likes"]
        fmt_buckets[row["format"]].append(row)

    for cid, c_entry in clusters.items():
        v_count = max(1, c_entry["videos"])
        tot_v = c_entry["total_views"]
        c_entry["avg_views"] = round(tot_v / v_count, 2)
        c_entry["like_view_ratio"] = round(c_entry["total_likes"] / tot_v, 4) if tot_v > 0 else 0.0

    def _fmt_stats(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
        if not rows:
            return {
                "count": 0,
                "total_views": 0,
                "avg_views": 0.0,
                "avg_like_ratio": 0.0,
                "avg_view_percentage": 0.0,
                "total_subscribers_gained": 0,
            }
        tot_v = sum(r["views"] for r in rows)
        tot_l = sum(r["likes"] for r in rows)
        ret_vals = [r["avg_view_percentage"] for r in rows if r.get("avg_view_percentage", 0) > 0]
        return {
            "count": len(rows),
            "total_views": tot_v,
            "avg_views": round(tot_v / len(rows), 2),
            "avg_like_ratio": round(tot_l / tot_v, 4) if tot_v > 0 else 0.0,
            "avg_view_percentage": round(sum(ret_vals) / len(ret_vals), 2) if ret_vals else 0.0,
            "total_subscribers_gained": sum(r.get("subscribers_gained", 0) for r in rows),
        }

    top_clusters = sorted(
        [{"cluster_id": k, **v} for k, v in clusters.items()],
        key=lambda x: (x["avg_views"], x["like_view_ratio"]),
        reverse=True,
    )
    top_retained_shorts = sorted(
        [r for r in fmt_buckets["shorts"] if r["views"] >= 50 and r.get("avg_view_percentage", 0) > 0],
        key=lambda r: (r["avg_view_percentage"], r["subscribers_gained"], r["views"]),
        reverse=True,
    )[:5]

    payload = {
        "synced_at": datetime.now(timezone.utc).isoformat(),
        "total_videos": len(video_rows),
        "clusters": clusters,
        "format_summary": {
            "long_form": _fmt_stats(fmt_buckets["long_form"]),
            "shorts": _fmt_stats(fmt_buckets["shorts"]),
        },
        "top_clusters": top_clusters[:5],
        "top_retained_shorts": top_retained_shorts,
        "videos": sorted(video_rows, key=lambda r: r["views"], reverse=True),
    }
    output_file.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[ok] Synced {len(video_rows)} videos into {output_file}")
    return payload


if __name__ == "__main__":
    sync_analytics()
