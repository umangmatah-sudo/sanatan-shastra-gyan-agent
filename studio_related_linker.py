"""
YouTube Studio Related Video Automation for Sanatan Shastra Gyan.
YouTube Data API v3 does not expose the Shorts 'Related video' link field.
This module automates attaching the paired Long-form video as a Short's
Related Video in YouTube Studio via Playwright using a saved browser session
(studio_auth_state.json or YOUTUBE_STUDIO_STORAGE_STATE env/secret).

One-time login setup:
    python studio_related_linker.py --login
"""

import argparse
import base64
import json
import os
from pathlib import Path
from typing import List, Optional


DEFAULT_STATE_PATH = Path("studio_auth_state.json")


def resolve_studio_state(state_path: Path = DEFAULT_STATE_PATH) -> Optional[Path]:
    """Return path to Playwright storage_state JSON if configured, else None."""
    if state_path.exists():
        return state_path

    raw_env = (os.environ.get("YOUTUBE_STUDIO_STORAGE_STATE") or "").strip()
    if not raw_env:
        return None

    try:
        if raw_env.startswith("{"):
            decoded = raw_env
        else:
            decoded = base64.b64decode(raw_env).decode("utf-8")
        json.loads(decoded)
        state_path.write_text(decoded, encoding="utf-8")
        return state_path
    except Exception as exc:
        print(f"[studio_linker] Invalid YOUTUBE_STUDIO_STORAGE_STATE: {exc}")
        return None


def _launch_browser(p, headless: bool):
    try:
        return p.chromium.launch(channel="chrome", headless=headless)
    except Exception:
        return p.chromium.launch(headless=headless)


def save_studio_login(state_path: Path = DEFAULT_STATE_PATH) -> Path:
    """Open a visible Chrome window for one-time YouTube Studio login and save session."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = _launch_browser(p, headless=False)
        context = browser.new_context()
        page = context.new_page()
        page.goto("https://studio.youtube.com", wait_until="domcontentloaded")
        print(
            "[studio_linker] Please log into your Sanatan Shastra Gyan Google account "
            "in the opened browser window..."
        )
        # Wait until Studio dashboard loads (URL stays on studio.youtube.com/channel/...)
        page.wait_for_url("**/studio.youtube.com/channel/**", timeout=300_000)
        context.storage_state(path=str(state_path))
        browser.close()

    print(f"[studio_linker] Saved YouTube Studio session to {state_path}")
    return state_path


def link_related_video_in_studio(
    short_id: str,
    long_id: str,
    long_title: str = "",
    state_path: Path = DEFAULT_STATE_PATH,
    headless: bool = True,
) -> bool:
    """Attach `long_id` as the Related Video on `short_id` in YouTube Studio."""
    resolved = resolve_studio_state(state_path)
    if not resolved:
        print(
            f"[studio_linker] No studio_auth_state.json / YOUTUBE_STUDIO_STORAGE_STATE "
            f"found; skipping Related Video link for {short_id} -> {long_id}."
        )
        return False

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("[studio_linker] Playwright not installed; skipping Related Video link.")
        return False

    edit_url = f"https://studio.youtube.com/video/{short_id}/edit"
    search_term = long_title.strip()[:45] if long_title.strip() else long_id

    try:
        with sync_playwright() as p:
            browser = _launch_browser(p, headless=headless)
            context = browser.new_context(storage_state=str(resolved))
            page = context.new_page()
            page.goto(edit_url, wait_until="domcontentloaded", timeout=45_000)
            page.wait_for_timeout(3_000)

            if "accounts.google.com" in page.url:
                print(
                    "[studio_linker] Saved Studio session expired. "
                    "Re-run: python studio_related_linker.py --login"
                )
                browser.close()
                return False

            # Locate and open the Related video selector in the right-hand side panel
            related_trigger = page.locator(
                "ytcp-video-metadata-editor-sidepanel [aria-label*='Related video' i], "
                "ytcp-video-metadata-editor-sidepanel :text-is('Related video'), "
                "[id='related-video-container'] ytcp-dropdown-trigger, "
                "ytcp-video-relationship-section ytcp-dropdown-trigger"
            ).first
            related_trigger.wait_for(state="visible", timeout=20_000)
            related_trigger.click()
            page.wait_for_timeout(1_500)

            # Search inside the Related Video picker dialog
            search_input = page.locator(
                "ytcp-video-picker-dialog input, "
                "tp-yt-paper-dialog input[type='text'], "
                "tp-yt-paper-dialog input[placeholder*='Search' i]"
            ).first
            if search_input.is_visible(timeout=5_000):
                search_input.fill(search_term)
                page.wait_for_timeout(2_000)

            # Click matching video row (by long_id href/data or title text, fallback first row)
            target_row = page.locator(
                f"ytcp-video-picker-dialog [href*='{long_id}'], "
                f"ytcp-video-picker-dialog :text('{search_term[:25]}')"
            ).first
            if target_row.count() > 0 and target_row.is_visible(timeout=5_000):
                target_row.click()
            else:
                page.locator("ytcp-video-picker-dialog ytcp-entity-card, tp-yt-paper-dialog ytcp-video-row").first.click()

            page.wait_for_timeout(1_500)

            # Save changes in Video Details
            save_btn = page.locator("#save, ytcp-button#save").first
            save_btn.wait_for(state="visible", timeout=10_000)
            if save_btn.get_attribute("aria-disabled") != "true":
                save_btn.click()
                page.wait_for_timeout(3_000)

            browser.close()
            print(f"[ok] Linked Related Video in YouTube Studio: {short_id} -> {long_id}")
            return True
    except Exception as exc:
        print(f"[studio_linker] Could not link Related Video in Studio ({exc})")
        return False


def upload_ab_thumbnails_in_studio(
    video_id: str,
    thumb_paths: List[Path],
    state_path: Path = DEFAULT_STATE_PATH,
    headless: bool = True,
    titles: Optional[List[str]] = None,
) -> bool:
    """Upload 3 A/B/C thumbnails (and optional 3 A/B/C titles) into YouTube Studio's Test & compare modal."""
    existing_thumbs = [Path(p) for p in thumb_paths if Path(p).exists()]
    if len(existing_thumbs) < 2:
        print(f"[studio_linker] Need at least 2 thumbnails for A/B test on {video_id}; skipping.")
        return False

    resolved = resolve_studio_state(state_path)
    if not resolved:
        print(
            f"[studio_linker] No studio_auth_state.json / YOUTUBE_STUDIO_STORAGE_STATE "
            f"found; skipping 3-way A/B thumbnail upload for {video_id}."
        )
        return False

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("[studio_linker] Playwright not installed; skipping A/B thumbnail upload.")
        return False

    edit_url = f"https://studio.youtube.com/video/{video_id}/edit"
    try:
        with sync_playwright() as p:
            browser = _launch_browser(p, headless=headless)
            context = browser.new_context(storage_state=str(resolved))
            page = context.new_page()
            page.goto(edit_url, wait_until="domcontentloaded", timeout=45_000)
            page.wait_for_timeout(3_000)

            if "accounts.google.com" in page.url:
                print(
                    "[studio_linker] Saved Studio session expired. "
                    "Re-run: python studio_related_linker.py --login"
                )
                browser.close()
                return False

            # Open Thumbnail Options menu -> A/B Testing / Test & compare
            options_btn = page.locator(
                "ytcp-thumbnail-editor [aria-label*='Options' i], "
                "ytcp-thumbnail-editor ytcp-icon-button"
            ).first
            options_btn.wait_for(state="visible", timeout=20_000)
            options_btn.click()
            page.wait_for_timeout(1_000)

            ab_item = page.locator(
                "tp-yt-paper-item:has-text('A/B Testing'), "
                "tp-yt-paper-item:has-text('Test & compare')"
            ).first
            ab_item.wait_for(state="visible", timeout=10_000)
            ab_item.click()
            page.wait_for_timeout(2_000)

            # Upload Thumbnails (slot 0 already has thumb_A from API; upload B & C into remaining slots)
            file_inputs = page.locator("tp-yt-paper-dialog input[type='file']")
            count = file_inputs.count()
            if count >= 2:
                for idx in range(min(count, len(existing_thumbs))):
                    # If 2 inputs (slots 2 & 3), map B -> 0, C -> 1; if 3 inputs, map A,B,C -> 0,1,2
                    src_idx = idx + (len(existing_thumbs) - count) if count < len(existing_thumbs) else idx
                    file_inputs.nth(idx).set_input_files(str(existing_thumbs[src_idx]))
                    page.wait_for_timeout(2_000)

            # Fill 3 A/B/C Titles if Studio's Test & compare modal exposes title inputs
            clean_titles = [t.strip() for t in (titles or []) if t and t.strip()]
            if len(clean_titles) >= 2:
                title_inputs = page.locator(
                    "tp-yt-paper-dialog #textbox[contenteditable='true'], "
                    "tp-yt-paper-dialog input[type='text'], "
                    "tp-yt-paper-dialog textarea"
                )
                t_count = title_inputs.count()
                if t_count >= 2:
                    for idx in range(min(t_count, len(clean_titles))):
                        src_idx = idx + (len(clean_titles) - t_count) if t_count < len(clean_titles) else idx
                        box = title_inputs.nth(idx)
                        box.click()
                        page.keyboard.press("Control+A")
                        box.fill(clean_titles[src_idx]) if hasattr(box, "fill") else page.keyboard.type(clean_titles[src_idx])
                        page.wait_for_timeout(500)

            set_btn = page.locator(
                "tp-yt-paper-dialog ytcp-button:has-text('Set test'), "
                "tp-yt-paper-dialog ytcp-button:has-text('Done')"
            ).first
            set_btn.wait_for(state="visible", timeout=15_000)
            set_btn.click()
            page.wait_for_timeout(2_000)

            save_btn = page.locator("#save, ytcp-button#save").first
            save_btn.wait_for(state="visible", timeout=10_000)
            if save_btn.get_attribute("aria-disabled") != "true":
                save_btn.click()
                page.wait_for_timeout(3_000)

            browser.close()
            print(f"[ok] Uploaded 3-way A/B thumbnails in YouTube Studio for {video_id}")
            return True
    except Exception as exc:
        print(f"[studio_linker] Could not upload A/B thumbnails in Studio ({exc})")
        return False


def pin_comment_in_studio(
    video_id: str,
    state_path: Path = DEFAULT_STATE_PATH,
    headless: bool = True,
) -> bool:
    """Pin the channel's latest comment on `video_id` in YouTube Studio."""
    resolved = resolve_studio_state(state_path)
    if not resolved:
        return False

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return False

    comments_url = f"https://studio.youtube.com/video/{video_id}/comments"
    try:
        with sync_playwright() as p:
            browser = _launch_browser(p, headless=headless)
            context = browser.new_context(storage_state=str(resolved))
            page = context.new_page()
            page.goto(comments_url, wait_until="domcontentloaded", timeout=45_000)
            page.wait_for_timeout(3_000)

            if "accounts.google.com" in page.url:
                browser.close()
                return False

            # Clear default 'Unresponded' filter chip if present so channel's own comment appears
            clear_filter = page.locator("ytcp-chip-bar [aria-label*='Remove' i], ytcp-chip-bar #delete-icon").first
            if clear_filter.count() > 0 and clear_filter.is_visible(timeout=3_000):
                clear_filter.click()
                page.wait_for_timeout(2_000)

            action_menu = page.locator("ytcp-comment-thread [aria-label*='Action menu' i], ytcp-comment-thread ytcp-icon-button#action-menu-button").first
            action_menu.wait_for(state="visible", timeout=15_000)
            action_menu.click()
            page.wait_for_timeout(1_000)

            pin_item = page.locator("tp-yt-paper-item:has-text('Pin')").first
            pin_item.wait_for(state="visible", timeout=8_000)
            pin_item.click()
            page.wait_for_timeout(1_000)

            confirm_btn = page.locator("tp-yt-paper-dialog ytcp-button:has-text('Pin')").first
            if confirm_btn.count() > 0 and confirm_btn.is_visible(timeout=5_000):
                confirm_btn.click()
                page.wait_for_timeout(2_000)

            browser.close()
            print(f"[ok] Pinned companion comment in YouTube Studio for {video_id}")
            return True
    except Exception as exc:
        print(f"[studio_linker] Could not pin comment in Studio ({exc})")
        return False


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="YouTube Studio Related Video & A/B Thumbnail Linker")
    parser.add_argument("--login", action="store_true", help="Save YouTube Studio login session")
    parser.add_argument("--short-id", type=str, help="Shorts video ID")
    parser.add_argument("--long-id", type=str, help="Paired Long-form video ID")
    parser.add_argument("--long-title", type=str, default="", help="Long-form video title")
    parser.add_argument("--ab-video-id", type=str, help="Long-form video ID for 3-way A/B thumbnail upload")
    parser.add_argument("--thumbs", nargs="+", type=Path, help="Paths to A/B/C thumbnail JPEGs")
    parser.add_argument("--headed", action="store_true", help="Show browser window")
    args = parser.parse_args()

    if args.login:
        save_studio_login()
    elif args.ab_video_id and args.thumbs:
        ok = upload_ab_thumbnails_in_studio(
            args.ab_video_id, args.thumbs, headless=not args.headed
        )
        raise SystemExit(0 if ok else 1)
    elif args.short_id and args.long_id:
        ok = link_related_video_in_studio(
            args.short_id, args.long_id, args.long_title, headless=not args.headed
        )
        raise SystemExit(0 if ok else 1)
    else:
        parser.print_help()
