"""
Sanatan Shastra Gyan — YouTube Manager Enhancements Pack (All 9 Features)
==========================================================================
1. Auto-regenerate & upload thumbnails for rescued videos.
2. A/B title & thumbnail rollback tracking (72h before/after velocity check).
3. YouTube Analytics traffic-source & CTR-aware diagnosis.
4. Shorts -> Long-form funnel verification & auto CTA comment helper.
5. Proactive alerts (Telegram Bot & Discord Webhook digest).
6. Self-healing GitHub Actions workflow watchdog (flags failures & opens Issue).
7. Topic-queue deduplication & auto-prioritization by trend + playbook score.
8. Script hook pre-flight grader & auto-rewriter for pending queue topics.
9. Competitor / outlier title & packaging benchmark.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.request import Request as UrlRequest, urlopen

from pydantic import BaseModel, Field

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:  # pragma: no cover
    Image = None  # type: ignore
    ImageDraw = None  # type: ignore
    ImageFont = None  # type: ignore

DEFAULT_CHANNEL_CTA = "https://www.youtube.com/@SanatanShastraGyanHindi?sub_confirmation=1"
REPO_SLUG = os.environ.get("GITHUB_REPOSITORY", "umangmatah-sudo/sanatan-shastra-gyan-agent")
WINNING_ENTITY_WORDS = (
    "महाकाल", "महादेव", "शिव", "हनुमान", "श्रीकृष्ण", "कृष्ण", "गरुड़", "अश्वत्थामा",
    "चिरंजीवी", "एकादशी", "ज्योतिर्लिंग", "महाभारत", "रामायण", "गीता", "कल्कि",
    "mahakal", "shiva", "hanuman", "krishna", "gita", "ekadashi", "garud",
)
HOOK_POWER_WORDS = ("क्या आप जानते", "क्यों", "कभी", "असली सच", "गुप्त", "रहस्य", "चौंकाने", "😱", "?", "!")


class HookRewrite(BaseModel):
    hook_score: int = Field(ge=0, le=100)
    improved_hook: str
    reason: str


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _norm_text(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\u0900-\u097F]+", " ", (s or "").lower())).strip()


# ---------------------------------------------------------------------------
# #1 Auto-regenerate & upload thumbnail for rescued videos
# ---------------------------------------------------------------------------

def _find_devanagari_font(size: int = 72) -> Any:
    if ImageFont is None:
        return None
    candidates = [
        "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
        "/usr/share/fonts/truetype/lohit-devanagari/Lohit-Devanagari.ttf",
        "C:/Windows/Fonts/NirmalaB.ttf",
        "C:/Windows/Fonts/Nirmala.ttf",
        "C:/Windows/Fonts/mangalb.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def generate_rescue_thumbnail(
    video_id: str,
    overlay_text: str,
    is_short: bool = False,
    out_dir: Path = Path("build_artifacts/rescue_thumbs"),
) -> Optional[Path]:
    """Generate a high-contrast saffron/obsidian rescue thumbnail with bold Hindi text."""
    if Image is None or ImageDraw is None:
        return None
    out_dir.mkdir(parents=True, exist_ok=True)
    size = (720, 1280) if is_short else (1280, 720)
    w, h = size
    img = Image.new("RGB", size, (18, 10, 6))
    draw = ImageDraw.Draw(img)

    # Radial-like layered saffron/gold energy bands
    cx, cy = w // 2, int(h * 0.42)
    for step in range(18, 0, -1):
        ratio = step / 18.0
        r = int(18 + (235 - 18) * (1 - ratio) * 0.9)
        g = int(10 + (120 - 10) * (1 - ratio) * 0.7)
        b = int(6 + (20 - 6) * (1 - ratio) * 0.4)
        rx = int(w * 0.75 * ratio)
        ry = int(h * 0.65 * ratio)
        draw.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=(r, g, b))

    # Crisp gold frame border
    pad = 16
    draw.rectangle((pad, pad, w - pad, h - pad), outline=(255, 200, 60), width=6)

    label = (overlay_text or "यह गुप्त सच!").strip()
    words = label.split()
    lines: List[str] = []
    if len(words) <= 2:
        lines = [label]
    else:
        mid = max(1, len(words) // 2)
        lines = [" ".join(words[:mid]), " ".join(words[mid:])]

    font_size = 76 if is_short else 92
    font = _find_devanagari_font(font_size)
    y = int(h * 0.36) - (len(lines) * font_size // 2)
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        tw = bbox[2] - bbox[0]
        tx = max(24, (w - tw) // 2)
        # Drop shadow + gold/yellow fill
        draw.text((tx + 5, y + 6), line, font=font, fill=(0, 0, 0))
        draw.text((tx, y), line, font=font, fill=(255, 224, 65))
        y += font_size + 22

    # Sub-banner badge
    badge_font = _find_devanagari_font(34 if is_short else 38)
    badge = "सनातन शास्त्र ज्ञान"
    bb = draw.textbbox((0, 0), badge, font=badge_font)
    bw = bb[2] - bb[0]
    by = int(h * 0.80)
    draw.rounded_rectangle((w // 2 - bw // 2 - 24, by - 10, w // 2 + bw // 2 + 24, by + 48), radius=14, fill=(170, 28, 12))
    draw.text((w // 2 - bw // 2, by), badge, font=badge_font, fill=(255, 255, 255))

    out_path = out_dir / f"rescue_{video_id}.jpg"
    img.save(out_path, "JPEG", quality=92)
    return out_path


def maybe_regenerate_and_upload_thumbnail(
    youtube: Optional[Any],
    video: Dict[str, Any],
    overlay_text: str,
    apply_live: bool = False,
) -> Dict[str, Any]:
    vid = video["video_id"]
    path = generate_rescue_thumbnail(vid, overlay_text, is_short=bool(video.get("is_short")))
    if not path:
        return {"generated": False, "uploaded": False, "path": ""}
    uploaded = False
    if apply_live and youtube is not None:
        try:
            from googleapiclient.http import MediaFileUpload
            youtube.thumbnails().set(
                videoId=vid,
                media_body=MediaFileUpload(str(path), mimetype="image/jpeg"),
            ).execute()
            uploaded = True
            print(f"[manager:thumb] Uploaded rescue thumbnail for {vid} -> {path.name}")
        except Exception as exc:
            print(f"[manager:thumb] Upload skipped for {vid}: {exc}")
    return {"generated": True, "uploaded": uploaded, "path": str(path)}


# ---------------------------------------------------------------------------
# #2 A/B title & thumbnail rollback tracking (72h check)
# ---------------------------------------------------------------------------

def record_ab_experiment(meta_entry: Dict[str, Any], video: Dict[str, Any], new_title: str) -> None:
    age_days = max(0.5, float(video.get("age_hours", 24)) / 24.0)
    views = int(video.get("views", 0))
    history = meta_entry.setdefault("ab_history", [])
    history.append({
        "variant": f"B_{len(history) + 1}",
        "before_title": video.get("title", ""),
        "after_title": new_title,
        "before_views": views,
        "before_views_per_day": round(views / age_days, 2),
        "edited_at": _now_utc().isoformat(),
        "status": "ACTIVE",
    })


def evaluate_ab_experiments(
    youtube: Optional[Any],
    meta_list: List[Dict[str, Any]],
    videos_by_id: Dict[str, Dict[str, Any]],
    apply_rollback: bool = False,
    min_hours: float = 72.0,
) -> Dict[str, Any]:
    now = _now_utc()
    evaluated = 0
    wins = 0
    rollbacks = 0
    results: List[Dict[str, Any]] = []

    for entry in meta_list:
        if not isinstance(entry, dict):
            continue
        vid = entry.get("video_id")
        ab_hist = entry.get("ab_history") or []
        if not vid or not ab_hist or vid not in videos_by_id:
            continue
        last = ab_hist[-1]
        if last.get("status") != "ACTIVE":
            continue
        try:
            edited_dt = datetime.fromisoformat(str(last["edited_at"]).replace("Z", "+00:00"))
        except Exception:
            continue
        elapsed_h = (now - edited_dt).total_seconds() / 3600.0
        if elapsed_h < min_hours:
            continue

        evaluated += 1
        current = videos_by_id[vid]
        delta_views = max(0, int(current.get("views", 0)) - int(last.get("before_views", 0)))
        after_vpd = round(delta_views / max(1.0, elapsed_h / 24.0), 2)
        before_vpd = float(last.get("before_views_per_day", 0.0))

        last["evaluated_at"] = now.isoformat()
        last["after_views_per_day"] = after_vpd
        last["delta_views"] = delta_views

        if after_vpd >= max(before_vpd * 1.15, before_vpd + 5):
            last["status"] = "WIN"
            wins += 1
        elif after_vpd < before_vpd * 0.85 and before_vpd > 0:
            last["status"] = "LOSS_ROLLBACK"
            if apply_rollback and youtube is not None and last.get("before_title"):
                try:
                    resp = youtube.videos().list(part="snippet", id=vid).execute()
                    if resp.get("items"):
                        snip = resp["items"][0]["snippet"]
                        snip["title"] = last["before_title"][:100]
                        youtube.videos().update(part="snippet", body={"id": vid, "snippet": snip}).execute()
                        rollbacks += 1
                        print(f"[manager:ab] Rolled back {vid} to '{snip['title']}'")
                except Exception as exc:
                    print(f"[manager:ab] Rollback failed for {vid}: {exc}")
        else:
            last["status"] = "FLAT_RETRY_VARIANT_C"
            entry["rescued"] = False  # allow fresh experiment

        results.append({
            "video_id": vid,
            "status": last["status"],
            "before_vpd": before_vpd,
            "after_vpd": after_vpd,
            "delta_views": delta_views,
        })

    return {"evaluated": evaluated, "wins": wins, "rollbacks": rollbacks, "results": results}


# ---------------------------------------------------------------------------
# #3 Traffic-source & CTR-aware Analytics
# ---------------------------------------------------------------------------

def fetch_traffic_sources(yta: Optional[Any], video_ids: List[str]) -> Dict[str, Dict[str, int]]:
    out: Dict[str, Dict[str, int]] = {}
    if yta is None or not video_ids:
        return out
    end_date = _now_utc().strftime("%Y-%m-%d")
    try:
        for i in range(0, len(video_ids), 25):
            batch = video_ids[i : i + 25]
            resp = yta.reports().query(
                ids="channel==MINE",
                startDate="2025-01-01",
                endDate=end_date,
                metrics="views",
                dimensions="video,insightTrafficSourceType",
                filters="video==" + ",".join(batch),
            ).execute()
            for row in resp.get("rows", []) or []:
                vid, src, views = str(row[0]), str(row[1]), int(row[2] or 0)
                out.setdefault(vid, {})[src] = views
    except Exception as exc:
        print(f"[manager:traffic] Traffic source query skipped: {exc}")
    return out


# ---------------------------------------------------------------------------
# #4 Shorts -> Long-form funnel audit & auto CTA comment
# ---------------------------------------------------------------------------

def audit_shorts_funnel(
    youtube: Optional[Any],
    videos: List[Dict[str, Any]],
    meta_by_id: Dict[str, Dict[str, Any]],
    apply_live: bool = False,
    max_comments: int = 3,
) -> Dict[str, Any]:
    shorts = [v for v in videos if v.get("is_short")]
    longs = sorted([v for v in videos if not v.get("is_short")], key=lambda x: x.get("views", 0), reverse=True)
    fallback_long_url = f"https://www.youtube.com/watch?v={longs[0]['video_id']}" if longs else DEFAULT_CHANNEL_CTA

    checked = 0
    missing_cta = 0
    commented = 0
    flagged: List[str] = []

    for s in sorted(shorts, key=lambda x: x.get("views", 0), reverse=True)[:10]:
        vid = s["video_id"]
        checked += 1
        meta = meta_by_id.get(vid, {})
        has_link = bool(meta.get("related_long_id") or meta.get("funnel_comment_id") or "youtube.com/watch" in (s.get("description") or ""))
        if has_link:
            continue
        missing_cta += 1
        flagged.append(vid)
        if apply_live and youtube is not None and commented < max_comments:
            try:
                body = {
                    "snippet": {
                        "videoId": vid,
                        "topLevelComment": {
                            "snippet": {
                                "textOriginal": f"🙏 पूरा शास्त्र रहस्य यहाँ देखें: {fallback_long_url}\nहर हर महादेव! सब्सक्राइब करना न भूलें।"
                            }
                        },
                    }
                }
                resp = youtube.commentThreads().insert(part="snippet", body=body).execute()
                cid = resp.get("id", "")
                if vid in meta_by_id and cid:
                    meta_by_id[vid]["funnel_comment_id"] = cid
                commented += 1
                print(f"[manager:funnel] Posted Long-form funnel comment on Short {vid}")
            except Exception as exc:
                print(f"[manager:funnel] Funnel comment skipped for {vid}: {exc}")

    return {"shorts_checked": checked, "missing_cta": missing_cta, "comments_posted": commented, "flagged_ids": flagged}


# ---------------------------------------------------------------------------
# #5 Proactive alerts (Telegram / Discord)
# ---------------------------------------------------------------------------

def send_digest_alert(report: Dict[str, Any]) -> Dict[str, Any]:
    s = report["summary"]
    wd = report.get("watchdog") or {}
    msg = (
        f"📊 Sanatan Shastra Gyan — Daily Manager\n"
        f"Health Score: {s['avg_seo_score']}/100 ({s['total_videos']} videos)\n"
        f"Winners: {s['winners']} | Needs Rescue: {s['needs_rescue']} | Edited Live: {s['applied_edits']}\n"
        f"A/B Checked: {(report.get('ab_tracking') or {}).get('evaluated', 0)} | "
        f"Queued Ideas: {s['ideas_queued']}\n"
        f"Watchdog: {wd.get('status', 'unknown')} (failed_24h={wd.get('failed_24h', 0)})"
    )
    sent: List[str] = []

    tg_token = os.environ.get("TELEGRAM_BOT_TOKEN")
    tg_chat = os.environ.get("TELEGRAM_CHAT_ID")
    if tg_token and tg_chat:
        try:
            payload = json.dumps({"chat_id": tg_chat, "text": msg}).encode("utf-8")
            req = UrlRequest(
                f"https://api.telegram.org/bot{tg_token}/sendMessage",
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            urlopen(req, timeout=8).read()
            sent.append("telegram")
        except Exception as exc:
            print(f"[manager:alert] Telegram failed: {exc}")

    discord_url = os.environ.get("DISCORD_WEBHOOK_URL")
    if discord_url:
        try:
            payload = json.dumps({"content": msg}).encode("utf-8")
            req = UrlRequest(
                discord_url,
                data=payload,
                headers={"Content-Type": "application/json", "User-Agent": "YouTubeManager/1.0"},
                method="POST",
            )
            urlopen(req, timeout=8).read()
            sent.append("discord")
        except Exception as exc:
            print(f"[manager:alert] Discord failed: {exc}")

    return {"configured": bool(tg_token and tg_chat) or bool(discord_url), "sent_channels": sent}


# ---------------------------------------------------------------------------
# #6 Self-healing GitHub Actions workflow watchdog
# ---------------------------------------------------------------------------

def check_workflow_watchdog(open_issue_on_failure: bool = False) -> Dict[str, Any]:
    headers = {"User-Agent": "YouTubeManager/1.0", "Accept": "application/vnd.github+json"}
    gh_token = os.environ.get("GITHUB_TOKEN")
    if gh_token:
        headers["Authorization"] = f"Bearer {gh_token}"

    try:
        url = f"https://api.github.com/repos/{REPO_SLUG}/actions/workflows/youtube_agent.yml/runs?per_page=10"
        req = UrlRequest(url, headers=headers)
        data = json.loads(urlopen(req, timeout=8).read().decode("utf-8"))
        runs = data.get("workflow_runs", [])
        cutoff = _now_utc() - timedelta(hours=24)
        recent = []
        failed_24h = []
        for r in runs:
            try:
                created = datetime.fromisoformat(str(r["created_at"]).replace("Z", "+00:00"))
            except Exception:
                continue
            if created >= cutoff:
                recent.append(r)
                if r.get("conclusion") == "failure":
                    failed_24h.append({"id": r["id"], "url": r.get("html_url", ""), "created_at": r["created_at"]})

        status = "HEALTHY"
        if failed_24h:
            status = "FAILURES_DETECTED"
        elif not recent:
            status = "NO_RUNS_24H"

        issue_opened = False
        if open_issue_on_failure and gh_token and len(failed_24h) >= 2:
            try:
                issue_payload = json.dumps({
                    "title": f"[Watchdog] {len(failed_24h)} upload workflow failure(s) in last 24h",
                    "body": "Automated alert from `youtube_manager.py`:\n\n" + "\n".join(
                        f"- Run `{x['id']}` ({x['created_at']}): {x['url']}" for x in failed_24h
                    ),
                }).encode("utf-8")
                ireq = UrlRequest(
                    f"https://api.github.com/repos/{REPO_SLUG}/issues",
                    data=issue_payload,
                    headers={**headers, "Content-Type": "application/json"},
                    method="POST",
                )
                urlopen(ireq, timeout=8).read()
                issue_opened = True
            except Exception as exc:
                print(f"[manager:watchdog] Issue creation skipped: {exc}")

        return {
            "status": status,
            "runs_24h": len(recent),
            "failed_24h": len(failed_24h),
            "failures": failed_24h,
            "issue_opened": issue_opened,
        }
    except Exception as exc:
        return {"status": "UNAVAILABLE", "runs_24h": 0, "failed_24h": 0, "error": str(exc)}


# ---------------------------------------------------------------------------
# #7 Topic-queue deduplication & auto-prioritization
# ---------------------------------------------------------------------------

def score_queue_item(item: Dict[str, Any], trend_keywords: List[str], playbook: Dict[str, Any]) -> float:
    blob = " ".join([
        str(item.get("sub_niche", "")),
        str(item.get("trend_driver", "")),
        str((item.get("long_1") or {}).get("topic", "")),
        " ".join(str(s.get("topic", "")) for s in (item.get("shorts") or []) if isinstance(s, dict)),
    ]).lower()
    score = 50.0
    for kw in trend_keywords[:12]:
        if kw and kw.lower() in blob:
            score += 12.0
    for ent in WINNING_ENTITY_WORDS:
        if ent.lower() in blob:
            score += 6.0
    if any(w in blob for w in ("क्यों", "रहस्य", "सच", "गुप्त", "श्राप", "वरदान", "?")):
        score += 10.0
    if item.get("source") == "viewer_comment":
        score += 15.0
    if item.get("source") == "youtube_manager":
        score += 8.0
    if playbook and "short" in json.dumps(playbook, ensure_ascii=False).lower() and item.get("shorts"):
        score += 5.0
    return round(min(100.0, score), 1)


def dedupe_and_prioritize_queue(
    topics_file: Path,
    trend_keywords: List[str],
    playbook: Dict[str, Any],
    save: bool = False,
) -> Dict[str, Any]:
    if not topics_file.exists():
        return {"total": 0, "deduped": 0, "pending_sorted": 0}
    raw = json.loads(topics_file.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        return {"total": 0, "deduped": 0, "pending_sorted": 0}

    seen_topics = set()
    kept_pending: List[Dict[str, Any]] = []
    kept_other: List[Dict[str, Any]] = []
    deduped = 0

    for item in raw:
        if not isinstance(item, dict):
            continue
        if item.get("status") == "pending":
            key = _norm_text(str((item.get("long_1") or {}).get("topic") or item.get("seed_topic") or item.get("cluster_id")))
            if key and key in seen_topics:
                deduped += 1
                continue
            if key:
                seen_topics.add(key)
            item["priority_score"] = score_queue_item(item, trend_keywords, playbook)
            kept_pending.append(item)
        else:
            kept_other.append(item)

    kept_pending.sort(key=lambda x: float(x.get("priority_score", 0.0)), reverse=True)
    merged = kept_pending + kept_other
    if save:
        topics_file.write_text(json.dumps(merged, indent=2, ensure_ascii=False), encoding="utf-8")
    return {
        "total": len(merged),
        "deduped": deduped,
        "pending_sorted": len(kept_pending),
        "top_pending": [
            {"cluster_id": x.get("cluster_id", x.get("seed_topic", "")), "priority_score": x.get("priority_score")}
            for x in kept_pending[:5]
        ],
    }


# ---------------------------------------------------------------------------
# #8 Script hook pre-flight grader & auto-rewriter
# ---------------------------------------------------------------------------

def _heuristic_hook_score(hook: str) -> Tuple[int, str]:
    h = (hook or "").strip()
    if not h:
        return 0, "Missing opening hook"
    score = 35
    if any(p in h for p in HOOK_POWER_WORDS):
        score += 30
    if 25 <= len(h) <= 130:
        score += 20
    if "?" in h or "!" in h:
        score += 15
    return min(100, score), ("Strong curiosity hook" if score >= 70 else "Needs stronger curiosity/question opener in first 3s")


def grade_pending_hooks(
    topics_file: Path,
    gemini_client: Optional[Any],
    gemini_models: Tuple[str, ...],
    save: bool = False,
    max_rewrites: int = 3,
) -> Dict[str, Any]:
    if not topics_file.exists():
        return {"graded": 0, "rewritten": 0, "details": []}
    raw = json.loads(topics_file.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        return {"graded": 0, "rewritten": 0, "details": []}

    graded = 0
    rewritten = 0
    details: List[Dict[str, Any]] = []

    for item in raw:
        if not isinstance(item, dict) or item.get("status") != "pending":
            continue
        shorts = item.get("shorts") or []
        if not shorts or not isinstance(shorts[0], dict):
            continue
        hook = str(shorts[0].get("hook", "")).strip()
        topic = str(shorts[0].get("topic", "")).strip()
        score, reason = _heuristic_hook_score(hook)
        graded += 1
        improved = hook
        if score < 70 and rewritten < max_rewrites:
            if gemini_client is not None:
                from google.genai import types
                prompt = (
                    "Score and rewrite this Hindi YouTube Short opening hook (first 3 seconds) "
                    "to maximize scroll-stop curiosity in pure Hindi Devanagari.\n"
                    f"Topic: {topic}\nCurrent Hook: {hook}\n"
                )
                for m in gemini_models:
                    try:
                        r = gemini_client.models.generate_content(
                            model=m,
                            contents=prompt,
                            config=types.GenerateContentConfig(
                                temperature=0.5,
                                response_mime_type="application/json",
                                response_schema=HookRewrite,
                            ),
                        )
                        hw = HookRewrite.model_validate_json(r.text)
                        improved = hw.improved_hook
                        reason = hw.reason
                        score = hw.hook_score
                        break
                    except Exception:
                        continue
            else:
                improved = f"क्या आप जानते हैं? {hook.rstrip('.।')} — सच जानकर चौंक जाएंगे! 😱"
                reason = "Auto-wrapped with curiosity opener"
            if improved != hook:
                shorts[0]["hook"] = improved
                shorts[0]["hook_score"] = score
                rewritten += 1
        else:
            shorts[0]["hook_score"] = score
        details.append({"cluster_id": item.get("cluster_id"), "score": score, "rewritten": improved != hook, "reason": reason})

    if save and (rewritten or graded):
        topics_file.write_text(json.dumps(raw, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"graded": graded, "rewritten": rewritten, "details": details[:6]}


# ---------------------------------------------------------------------------
# #9 Competitor / outlier benchmark
# ---------------------------------------------------------------------------

def build_outlier_benchmark(
    videos: List[Dict[str, Any]],
    outlier_file: Path = Path("outlier_patterns.json"),
) -> Dict[str, Any]:
    raw = json.loads(outlier_file.read_text(encoding="utf-8")) if outlier_file.exists() else {}
    patterns = raw if isinstance(raw, dict) else {"patterns": raw}
    sample_titles: List[str] = []
    if isinstance(patterns, dict):
        for v in patterns.values():
            if isinstance(v, list):
                for item in v:
                    if isinstance(item, dict) and item.get("title"):
                        sample_titles.append(str(item["title"]))
                    elif isinstance(item, str) and len(item) > 8:
                        sample_titles.append(item)

    bench_len = round(sum(len(t) for t in sample_titles) / len(sample_titles), 1) if sample_titles else 52.0
    bench_q_rate = round(
        sum(1 for t in sample_titles if "?" in t or "क्यों" in t or "रहस्य" in t) / len(sample_titles), 2
    ) if sample_titles else 0.70

    own_titles = [str(v.get("title", "")) for v in videos if v.get("title")]
    own_len = round(sum(len(t) for t in own_titles) / len(own_titles), 1) if own_titles else 0.0
    own_q_rate = round(
        sum(1 for t in own_titles if "?" in t or "क्यों" in t or "रहस्य" in t) / len(own_titles), 2
    ) if own_titles else 0.0

    gaps: List[str] = []
    if own_q_rate < bench_q_rate - 0.15:
        gaps.append(f"Curiosity-hook title rate ({own_q_rate*100:.0f}%) trails niche winners ({bench_q_rate*100:.0f}%).")
    if own_len > bench_len + 15:
        gaps.append(f"Average title length ({own_len:.0f} chars) is longer than niche winners ({bench_len:.0f} chars).")

    return {
        "niche_sample_size": len(sample_titles),
        "niche_avg_title_len": bench_len,
        "niche_curiosity_rate": bench_q_rate,
        "channel_avg_title_len": own_len,
        "channel_curiosity_rate": own_q_rate,
        "gaps": gaps or ["Channel title structure matches or exceeds niche outlier benchmark."],
    }
