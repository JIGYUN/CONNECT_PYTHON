import os, httpx
from dotenv import load_dotenv

load_dotenv()
KAKAO_REST_KEY = os.getenv("KAKAO_REST_KEY")
HEADERS = {"Authorization": f"KakaoAK {KAKAO_REST_KEY}"} if KAKAO_REST_KEY else {}

BASE = "https://dapi.kakao.com/v2/local"

def _client():
    return httpx.Client(timeout=12, headers=HEADERS, follow_redirects=True)

def search_keyword(q: str, size: int = 5, si: str | None = None, gu: str | None = None):
    """음식점(FD6) 우선, 지역 바이어스 적용"""
    if not KAKAO_REST_KEY: return []
    params = {"query": q, "size": size, "category_group_code": "FD6"}  # 음식점
    with _client() as c:
        r = c.get(f"{BASE}/search/keyword.json", params=params)
        r.raise_for_status()
        docs = r.json().get("documents", [])
    # 지역 바이어스(점수 가중치)
    for d in docs:
        score = 0
        name = d.get("place_name") or ""
        addr = d.get("road_address_name") or d.get("address_name") or ""
        if si and si in addr: score += 2
        if gu and gu in addr: score += 2
        if any(k in name for k in ["본점","본사","1호점"]): score -= 0.5
        d["_score"] = score
    docs.sort(key=lambda x: x.get("_score",0), reverse=True)
    return docs

def geocode(addr: str):
    if not KAKAO_REST_KEY: return None
    with _client() as c:
        r = c.get(f"{BASE}/search/address.json", params={"query": addr})
        r.raise_for_status()
        docs = r.json().get("documents", [])
        return docs[0] if docs else None