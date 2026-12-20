"""
Closed-Loop Analytics & Self-Optimization Agent for Sanatan Shastra Gyan.
1. Pulls channel video statistics & comments via YouTube Data API v3.
2. Updates performance_memory.json and distills winning_playbook.json via Gemini.
3. Auto-rescues underperforming videos (48h-96h old) using alt_title / Variant B.
4. Mines top viewer questions from comments into topics_queue.json as Shorts.
"""

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

from google import genai
from google.auth.transport.requests import Request
from google.genai import types
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from pydantic import BaseModel

from outlier_miner import mine_youtube_outliers


class WinningPlaybook(BaseModel):
    winning_patterns: List[str]
    patterns_to_avoid: List[str]
    recommended_angles: List[str]


class CommentShortTopic(BaseModel):
    seed_topic: str
    cta_label: str = "सनातन शास्त्र ज्ञान से जुड़ने के लिए सब्सक्राइब करें"


def _get_youtube_client():
    creds = Credentials(
        token=None,
        refresh_token=os.environ["YOUTUBE_REFRESH_TOKEN"],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["YOUTUBE_CLIENT_ID"],
        client_secret=os.environ["YOUTUBE_CLIENT_SECRET"],
    )
    creds.refresh(Request())
    return build("youtube", "v3", credentials=creds)


def run_analytics_loop(
    memory_file: Path = Path("performance_memory.json"),
    playbook_file: Path = Path("winning_playbook.json"),
    topics_file: Path = Path("topics_queue.json"),
    metadata_log_file: Path = Path("published_metadata.json"),
) -> None:
    if not all(
        os.environ.get(k)
        for k in ("YOUTUBE_REFRESH_TOKEN", "YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET")
    ):
        print("[analytics] YouTube credentials missing; skipping analytics loop.")
        return

    youtube = _get_youtube_client()
    gemini_key = os.environ.get("GEMINI_API_KEY")
    gemini_client = (
        genai.Client(api_key=gemini_key, http_options=types.HttpOptions(timeout=30_000))
        if gemini_key
        else None
    )

    try:
        ch_resp = youtube.channels().list(part="contentDetails", mine=True).execute()
        items = ch_resp.get("items", [])
        if not items:
            print("[analytics] No channel found for OAuth token.")
            return
        own_channel_id = items[0].get("id", "")
        uploads_id = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
        pl_resp = (
            youtube.playlistItems()
            .list(part="contentDetails", playlistId=uploads_id, maxResults=25)
            .execute()
        )
        video_ids = [
            it["contentDetails"]["videoId"] for it in pl_resp.get("items", [])
        ]
    except Exception as exc:
        print(f"[analytics] Failed to list uploads: {exc}")
        return

    if not video_ids:
        print("[analytics] No uploaded videos found yet.")
        return

    v_resp = (
        youtube.videos()
        .list(part="snippet,statistics", id=",".join(video_ids))
        .execute()
    )
    records: List[Dict] = []
    now = datetime.now(timezone.utc)
    for it in v_resp.get("items", []):
        snip = it.get("snippet", {})
        stats = it.get("statistics", {})
        views = int(stats.get("viewCount", 0) or 0)
        likes = int(stats.get("likeCount", 0) or 0)
        comments = int(stats.get("commentCount", 0) or 0)
        pub_str = snip.get("publishedAt", "")
        age_hours = 0.0
        if pub_str:
            try:
                pub_dt = datetime.fromisoformat(pub_str.replace("Z", "+00:00"))
                age_hours = (now - pub_dt).total_seconds() / 3600.0
            except ValueError:
                pass
        records.append(
            {
                "video_id": it["id"],
                "title": snip.get("title", ""),
                "published_at": pub_str,
                "age_hours": round(age_hours, 1),
                "views": views,
                "likes": likes,
                "comments": comments,
                "engagement_score": views + likes * 5 + comments * 10,
            }
        )

    records.sort(key=lambda r: r["engagement_score"], reverse=True)
    perf_log_file = Path("performance_log.json")
    if perf_log_file.exists():
        try:
            perf_data = json.loads(perf_log_file.read_text(encoding="utf-8"))
            perf_by_id = {v["video_id"]: v for v in perf_data.get("videos", []) if isinstance(v, dict) and v.get("video_id")}
            for rec in records:
                p = perf_by_id.get(rec["video_id"], {})
                rec["avg_view_percentage"] = p.get("avg_view_percentage", 0.0)
                rec["avg_view_duration_sec"] = p.get("avg_view_duration_sec", 0.0)
                rec["subscribers_gained"] = p.get("subscribers_gained", 0)
                rec["duration_sec"] = p.get("duration_sec", 0.0)
        except Exception:
            pass
    memory_file.write_text(
        json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(f"[analytics] Updated {memory_file} with {len(records)} videos.")

    auto_rescue_enabled = os.environ.get("ENABLE_AUTO_TITLE_RESCUE", "").strip().lower() in ("1", "true", "yes")
    if auto_rescue_enabled and metadata_log_file.exists():
        meta_list = json.loads(metadata_log_file.read_text(encoding="utf-8"))
        rec_map = {r["video_id"]: r for r in records}
        for entry in meta_list:
            vid = entry.get("video_id")
            if entry.get("rescued") or vid not in rec_map:
                continue
            r = rec_map[vid]
            if 48.0 <= r["age_hours"] <= 96.0 and r["views"] < 40 and entry.get("alt_title"):
                try:
                    v_get = youtube.videos().list(part="snippet", id=vid).execute()
                    if v_get.get("items"):
                        snip = v_get["items"][0]["snippet"]
                        snip["title"] = entry["alt_title"]
                        youtube.videos().update(
                            part="snippet", body={"id": vid, "snippet": snip}
                        ).execute()
                        entry["rescued"] = True
                        print(f"[analytics] Auto-rescued {vid} title -> '{entry['alt_title']}'")
                except Exception as exc:
                    print(f"[analytics] Title rescue failed for {vid}: {exc}")
        metadata_log_file.write_text(
            json.dumps(meta_list, indent=2, ensure_ascii=False), encoding="utf-8"
        )

    if gemini_client and len(records) >= 3:
        prompt = (
            "Analyze this Hindi mythology & Shastra YouTube channel's video performance "
            "(including views, likes, avg_view_percentage retention, duration_sec, and subscribers_gained) "
            "and distill concise, actionable rules for our next scripts, durations, and titles:\n"
            f"{json.dumps(records[:20], indent=2, ensure_ascii=False)}"
        )
        for model_name in ("gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-4-hydrogen"):
            try:
                resp = gemini_client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        temperature=0.3,
                        response_mime_type="application/json",
                        response_schema=WinningPlaybook,
                    ),
                )
                playbook_file.write_text(
                    json.dumps(
                        WinningPlaybook.model_validate_json(resp.text).model_dump(),
                        indent=2,
                        ensure_ascii=False,
                    ),
                    encoding="utf-8",
                )
                print(f"[analytics] Trained {playbook_file} using {model_name}.")
                break
            except Exception as exc:
                print(f"[analytics] Playbook distillation failed on {model_name}: {exc}")

    if gemini_client and records:
        top_vid = records[0]["video_id"]
        try:
            c_resp = (
                youtube.commentThreads()
                .list(part="snippet", videoId=top_vid, maxResults=15, order="relevance")
                .execute()
            )
            replied_count = 0
            for it in c_resp.get("items", []):
                sn = it.get("snippet", {})
                top_c = sn.get("topLevelComment", {})
                top_sn = top_c.get("snippet", {})
                author_id = (top_sn.get("authorChannelId") or {}).get("value", "")
                txt = top_sn.get("textDisplay", "")
                if (
                    replied_count < 3
                    and sn.get("totalReplyCount", 0) == 0
                    and author_id != own_channel_id
                    and "http" not in txt.lower()
                ):
                    try:
                        vid_title = records[0].get("title", "")
                        fallback_replies = (
                            f"🙏 बहुत अच्छा विचार! आपके हिसाब से इस रहस्य के पीछे सबसे बड़ा कारण क्या है? अपने अनुभव ज़रूर बताएं!",
                            f"🙏 जय श्री राम! क्या आप भी घर में यह परंपरा मानते हैं? कमेंट में अपनी राय लिखें — अगला वीडियो किस विषय पर लाएं?",
                            f"🙏 हर हर महादेव! जुड़ने के लिए धन्यवाद — क्या आप इसका दूसरा भाग देखना चाहेंगे? कमेंट में 'हाँ' लिखें!",
                        )
                        reply_text = fallback_replies[replied_count % len(fallback_replies)]
                        if gemini_client is not None and txt.strip():
                            try:
                                r_resp = gemini_client.models.generate_content(
                                    model="gemini-3.5-flash",
                                    contents=(
                                        "Write ONE warm, respectful, 1-sentence Hindi Devanagari reply to this YouTube comment "
                                        "and end with a brief curiosity follow-up question to spark a conversation. Max 25 words.\n"
                                        f"Video title: {vid_title}\nComment: {txt[:200]}"
                                    ),
                                    config=types.GenerateContentConfig(temperature=0.6),
                                )
                                cand_reply = (r_resp.text or "").strip().strip('"')
                                if 12 <= len(cand_reply) <= 220:
                                    reply_text = cand_reply
                            except Exception:
                                pass
                        youtube.comments().insert(
                            part="snippet",
                            body={
                                "snippet": {
                                    "parentId": top_c["id"],
                                    "textOriginal": reply_text,
                                }
                            },
                        ).execute()
                        replied_count += 1
                    except Exception:
                        pass
            if replied_count:
                print(f"[analytics] Auto-replied to {replied_count} viewer comment(s) on {top_vid}.")
            comments_txt = [
                it["snippet"]["topLevelComment"]["snippet"]["textDisplay"]
                for it in c_resp.get("items", [])
                if "?" in it["snippet"]["topLevelComment"]["snippet"]["textDisplay"]
            ]
            if comments_txt:
                prompt = (
                    "Turn the best viewer question from these comments into ONE viral Hindi YouTube Short "
                    "topic for Sanatan Shastra Gyan (output seed_topic in Hindi Devanagari):\n"
                    f"{json.dumps(comments_txt[:6], ensure_ascii=False)}"
                )
                resp = gemini_client.models.generate_content(
                    model="gemini-3.5-flash",
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        temperature=0.5,
                        response_mime_type="application/json",
                        response_schema=CommentShortTopic,
                    ),
                )
                idea = CommentShortTopic.model_validate_json(resp.text)
                queue = (
                    json.loads(topics_file.read_text(encoding="utf-8"))
                    if topics_file.exists()
                    else []
                )
                if queue and isinstance(queue[0], dict) and "long_1" in queue[0]:
                    print(f"[analytics] Mined viewer-comment idea (kept queue Cluster-Pack safe): {idea.seed_topic}")
                elif not any(q.get("source") == "viewer_comment" for q in queue[:2]):
                    queue.insert(
                        0,
                        {
                            "seed_topic": idea.seed_topic,
                            "cta_label": idea.cta_label,
                            "cta_url": "https://www.youtube.com/@SanatanShastraGyanHindi?sub_confirmation=1",
                            "source": "viewer_comment",
                        },
                    )
                    topics_file.write_text(
                        json.dumps(queue, indent=2, ensure_ascii=False), encoding="utf-8"
                    )
                    print(f"[analytics] Queued viewer-comment Short: {idea.seed_topic}")
        except Exception as exc:
            print(f"[analytics] Comment mining skipped: {exc}")

    mine_youtube_outliers(youtube, gemini_client=gemini_client)


if __name__ == "__main__":
    run_analytics_loop()
