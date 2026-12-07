"""
Hindu Panchang & Vaar (Weekday) Context Engine for Sanatan Shastra Gyan.
Provides IST date, Vaar (weekday + presiding deity), live Tithi lookup,
and an off-season festival guard so uploads stay 100% relevant to today's date.
"""

import json
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

IST = timezone(timedelta(hours=5, minutes=30))

VAAR_MAP: Dict[int, Dict[str, str]] = {
    0: {"vaar": "सोमवार (Somwar)", "deity": "भगवान शिव (Mahadev)", "texts": "शिव पुराण, लिंग पुराण, द्वादश ज्योतिर्लिंग"},
    1: {"vaar": "मंगलवार (Mangalwar)", "deity": "भगवान हनुमान (Hanuman Ji)", "texts": "सुंदरकांड, वाल्मीकि रामायण, हनुमान चालीसा"},
    2: {"vaar": "बुधवार (Budhwar)", "deity": "भगवान गणेश (Ganesh Ji)", "texts": "गणेश पुराण, मुद्गल पुराण, महाभारत लेखन कथा"},
    3: {"vaar": "गुरुवार (Guruwar)", "deity": "भगवान विष्णु एवं बृहस्पति", "texts": "श्रीमद्भागवत पुराण, विष्णु पुराण, गरुड़ पुराण"},
    4: {"vaar": "शुक्रवार (Shukrawar)", "deity": "माँ लक्ष्मी एवं माँ दुर्गा", "texts": "देवी भागवत पुराण, दुर्गा सप्तशती, शक्तिपीठ"},
    5: {"vaar": "शनिवार (Shanivar)", "deity": "शनि देव एवं भगवान हनुमान", "texts": "स्कंद पुराण, सूर्य पुराण, कर्म फल सिद्धांत"},
    6: {"vaar": "रविवार (Ravivar)", "deity": "सूर्य देव (Surya Dev)", "texts": "आदित्य हृदय स्तोत्र, भविष्य पुराण, कोणार्क"},
}

# Allowed IST month numbers per major seasonal festival
SEASONAL_FESTIVAL_MONTHS: Dict[str, tuple[int, ...]] = {
    "दिवाली": (10, 11),
    "दीपावली": (10, 11),
    "diwali": (10, 11),
    "धनतेरस": (10, 11),
    "होली": (2, 3),
    "holi": (2, 3),
    "रक्षाबंधन": (7, 8),
    "raksha bandhan": (7, 8),
    "जन्माष्टमी": (8, 9),
    "janmashtami": (8, 9),
    "महाशिवरात्रि": (2, 3),
    "mahashivratri": (2, 3),
    "गणेश चतुर्थी": (8, 9),
    "राम नवमी": (3, 4),
    "दशहरा": (9, 10),
    "dussehra": (9, 10),
}

TITHI_CANONICAL_MAP: Dict[str, str] = {
    "ekadashi": "Ekadashi",
    "ekadasi": "Ekadashi",
    "एकादशी": "Ekadashi",
    "chaturdashi": "Chaturdashi",
    "chaturdasi": "Chaturdashi",
    "चतुर्दशी": "Chaturdashi",
    "purnima": "Purnima",
    "poornima": "Purnima",
    "पूर्णिमा": "Purnima",
    "amavasya": "Amavasya",
    "amavas": "Amavasya",
    "अमावस्या": "Amavasya",
    "pradosh": "Pradosh",
    "प्रदोष": "Pradosh",
    "chaturthi": "Chaturthi",
    "चतुर्थी": "Chaturthi",
    "ashtami": "Ashtami",
    "अष्टमी": "Ashtami",
    "navami": "Navami",
    "नवमी": "Navami",
    "trayodashi": "Trayodashi",
    "trayodasi": "Trayodashi",
    "त्रयोदशी": "Trayodashi",
    "dwadashi": "Dwadashi",
    "dvadasi": "Dwadashi",
    "dwadasi": "Dwadashi",
    "द्वादशी": "Dwadashi",
    "shivaratri": "Shivaratri",
    "shivratri": "Shivaratri",
    "शिवरात्रि": "Shivaratri",
    "sankashti": "Sankashti",
    "संकष्टी": "Sankashti",
}
TITHI_KEYWORDS = list(TITHI_CANONICAL_MAP.keys())


def _extract_canonical_tithis(text: str) -> List[str]:
    found: List[str] = []
    for kw, canonical in TITHI_CANONICAL_MAP.items():
        if re.search(rf"(?<!\w){re.escape(kw)}(?!\w)", text, re.IGNORECASE):
            if canonical not in found:
                found.append(canonical)
    return found


def get_ist_now() -> datetime:
    return datetime.now(IST)


def fetch_today_tithi(ist_now: Optional[datetime] = None) -> str:
    """Fetch today's Hindu Tithi / Vrat hint from live DrikPanchang title/tithi or India news."""
    dt = ist_now or get_ist_now()
    date_str = dt.strftime("%d %B %Y")
    try:
        dp_url = f"https://www.drikpanchang.com/panchang/day-panchang.html?date={dt.strftime('%d/%m/%Y')}"
        req = urllib.request.Request(dp_url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            html = resp.read().decode("utf-8", errors="ignore")[:60000]
        # Extract only the Tithi row or <title>/<meta description> to avoid nav-menu false positives
        m = re.search(r"Tithi\s*[:<][^A-Za-z0-9]{0,40}([A-Za-z\s]{4,40})", html, re.IGNORECASE)
        snippet = m.group(1) if m else ""
        if not snippet:
            m_desc = re.search(r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']+)', html, re.IGNORECASE)
            snippet = m_desc.group(1) if m_desc else ""
        found = _extract_canonical_tithis(snippet)
        if found:
            return ", ".join(found[:2])
    except Exception:
        pass

    try:
        q = urllib.parse.quote(f"panchang tithi {date_str} India")
        rss_url = f"https://news.google.com/rss/search?q={q}&hl=en-IN&gl=IN&ceid=IN:en"
        req = urllib.request.Request(rss_url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            root = ET.fromstring(resp.read())
        raw_titles = [(it.findtext("title") or "").strip() for it in root.findall(".//item")[:8]]
        day_tokens = {
            dt.strftime("%B %d, %Y").lower(),
            dt.strftime("%d %B %Y").lower(),
            f"{dt.strftime('%B')} {dt.day}, {dt.year}".lower(),
            f"{dt.strftime('%B').lower()} {dt.day:02d}",
            f"{dt.strftime('%B').lower()} {dt.day}",
        }
        # 1. Prefer headlines explicitly matching today's date (excluding monthly roundups)
        date_matched = [
            t for t in raw_titles
            if "monthly" not in t.lower() and any(tok and tok in t.lower() for tok in day_tokens)
        ]
        for t in date_matched:
            found = _extract_canonical_tithis(t)
            if found:
                return ", ".join(found[:2])
        # 2. Fallback to non-monthly headlines from the current year
        year_str = str(dt.year)
        non_monthly = [
            t for t in raw_titles
            if "monthly" not in t.lower() and (year_str in t or str(dt.year - 1) not in t)
        ]
        for t in non_monthly:
            found = _extract_canonical_tithis(t)
            if found:
                return ", ".join(found[:2])
    except Exception:
        pass

    return ""


def get_panchang_summary(ist_now: Optional[datetime] = None) -> Dict[str, str]:
    """Return structured Panchang context for today's IST date."""
    dt = ist_now or get_ist_now()
    info = VAAR_MAP[dt.weekday()]
    tithi = fetch_today_tithi(dt)
    return {
        "ist_date": dt.strftime("%Y-%m-%d"),
        "ist_readable": dt.strftime("%A, %d %B %Y"),
        "vaar": info["vaar"],
        "presiding_deity": info["deity"],
        "recommended_texts": info["texts"],
        "tithi_hint": tithi or "Check today's Shukla/Krishna Paksha Tithi",
    }


def is_off_season_topic(text: str, ist_now: Optional[datetime] = None) -> bool:
    """Return True if text refers to a seasonal festival outside its calendar window."""
    dt = ist_now or get_ist_now()
    low = (text or "").lower()
    for fest, allowed_months in SEASONAL_FESTIVAL_MONTHS.items():
        if fest in low and dt.month not in allowed_months:
            return True
    return False
