from __future__ import annotations
import os, time, re
from typing import Dict, List
import httpx
from dotenv import load_dotenv

# .env 로드 후 환경변수에서 키만 읽음 (pydantic과 분리)
load_dotenv()
KAKAO_REST_KEY = os.getenv("KAKAO_REST_KEY") or os.getenv("kakao_rest_key")
if not KAKAO_REST_KEY:
    raise RuntimeError("KAKAO_REST_KEY not found in .env")

from sqlalchemy import text
from apps.db.engine import engine
from apps.db.repo import upsert_poi

HEADERS = {"Authorization": f"KakaoAK {KAKAO_REST_KEY}"}
KAKAO_URL = "https://dapi.kakao.com/v2/local/search/category.json"
CAT_MAP = {"FD6": "restaurant", "CE7": "cafe", "AD5": "stay"}

CENTERS = [
    (37.5636, 126.982, "Myeongdong"),
    (37.5563, 126.924, "Hongdae"),
    (37.5143, 127.103, "Jamsil"),
    (37.4979, 127.027, "Gangnam"),
]

def extract_district(addr: str) -> str | None:
    if not addr: return None
    m = re.search(r"([가-힣A-Za-z\-]+구)", addr)
    return m.group(1) if m else None

def fetch_category(code: str, y: float, x: float, radius: int = 2000) -> List[Dict]:
    out, page = [], 1
    while True:
        params = {"category_group_code": code, "y": y, "x": x, "radius": radius, "page": page, "size": 15}
        r = httpx.get(KAKAO_URL, headers=HEADERS, params=params, timeout=15)
        if r.status_code != 200:
            print("[KAKAO ERROR]", r.status_code, r.text[:200])
            r.raise_for_status()
        j = r.json()
        docs, meta = j.get("documents", []), j.get("meta", {})
        out.extend(docs)
        if meta.get("is_end") or not docs: break
        page += 1
        time.sleep(0.25)
    return out

def normalize(doc, code: str) -> Dict:
    addr = doc.get("road_address_name") or doc.get("address_name") or ""
    return {
        "source": "kakao",
        "ext_id": str(doc["id"]),
        "name": doc["place_name"][:200],
        "category": CAT_MAP.get(code, "shop"),
        "lat": float(doc["y"]),
        "lon": float(doc["x"]),
        "district": extract_district(addr),
        "has_intl_card": 0,
        "has_multilang_menu": 0,
        "good_price_flag": 0,
    }

def main():
    rows = []
    for (lat, lon, tag) in CENTERS:
        for code in ["FD6", "CE7", "AD5"]:
            docs = fetch_category(code, lat, lon, radius=2000)
            rows.extend(normalize(d, code) for d in docs)
            print(f"[{tag}] {CAT_MAP[code]} fetched: {len(docs)}")
    if not rows:
        print("No rows fetched. Check KAKAO_REST_KEY or network.")
        return
    with engine.begin() as conn:
        n = upsert_poi(conn, rows)
        total = conn.execute(text("SELECT COUNT(*) FROM poi")).scalar_one()
        print(f"[upsert] affected={n}, poi total={total}")

if __name__ == "__main__":
    main()