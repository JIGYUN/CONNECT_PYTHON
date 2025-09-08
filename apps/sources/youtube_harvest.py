from __future__ import annotations
import os, re
import httpx
from typing import List, Dict
from dotenv import load_dotenv

load_dotenv()  # .env 지원

YTB_API = "https://www.googleapis.com/youtube/v3"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; kpop-harvester/1.0)"}

# 한국 도로명 주소 러프 패턴 (안전형)
ADDR_RE = re.compile(
    r'([가-힣]+(?:특별시|광역시|시|군|도)\s*[가-힣0-9-]+(?:구|군|시)\s*[가-힣0-9-]+(?:로|길)\s*\d+(?:-\d+)?)'
)

# 제목 앞쪽 괄호/대괄호에 있는 상호 추출 (안전형)
BRACKET_NAME_RE = re.compile(r'^[\[(]([^\]\)]+)[\]\)]')

def _get_key() -> str | None:
    return os.getenv("YOUTUBE_API_KEY")

def _yt(c: httpx.Client, path: str, params: dict, api_key: str) -> dict:
    params = {**params, "key": api_key}
    r = c.get(f"{YTB_API}/{path}", params=params, timeout=20)
    r.raise_for_status()
    return r.json()

def search_videos_by_query(query: str, max_results: int = 200, program: str | None = None) -> List[Dict]:
    api_key = _get_key()
    if not api_key:
        print("[HARVEST][YOUTUBE] YOUTUBE_API_KEY not set -> skip")
        return []

    rows: List[Dict] = []
    with httpx.Client(headers=HEADERS) as c:
        page_token = None
        while len(rows) < max_results:
            params = {
                "part": "snippet",
                "q": query,
                "type": "video",
                "maxResults": 50,
                "relevanceLanguage": "ko",
            }
            if page_token:
                params["pageToken"] = page_token
            data = _yt(c, "search", params, api_key)
            ids = [it["id"]["videoId"] for it in data.get("items", []) if it.get("id", {}).get("videoId")]
            if not ids: break
            v = _yt(c, "videos", {"part": "snippet", "id": ",".join(ids)}, api_key)

            for it in v.get("items", []):
                sn = it.get("snippet", {})
                title = sn.get("title") or ""
                desc  = sn.get("description") or ""
                vid   = it.get("id")

                m = ADDR_RE.search(desc); addr = m.group(1) if m else None
                name = None
                m2 = BRACKET_NAME_RE.search(title)
                if m2: name = m2.group(1).strip()
                else:
                    head = title.split("|")[0].split("-")[0].strip()
                    if 1 < len(head) <= 40: name = head

                rows.append({
                    "name": name, "road_addr": addr,
                    "source_link": f"https://www.youtube.com/watch?v={vid}",
                    "program": program,
                    "region_hint": None, "category": None,
                })
            page_token = data.get("nextPageToken")
            if not page_token: break
    return rows[:max_results]