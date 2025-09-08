# scripts/ingest_kakao_attractions.py
from __future__ import annotations
import os, time
import httpx
from dotenv import load_dotenv
from sqlalchemy import text
from apps.db.engine import engine
from apps.db.repo import upsert_poi

load_dotenv()
REST_KEY = os.getenv("KAKAO_REST_KEY")
assert REST_KEY, "KAKAO_REST_KEY 가 .env 에 필요합니다."

API = "https://dapi.kakao.com/v2/local/search/category.json"

# 서울 핵심 시드 좌표 (반경 1.5km × 3페이지씩)
SEEDS = [
    ("Myeongdong",   37.5636, 126.9820),
    ("Hongdae",      37.5572, 126.9245),
    ("Itaewon",      37.5348, 126.9947),
    ("Gyeongbokgung",37.5796, 126.9770),
    ("Insadong",     37.5740, 126.9859),
    ("Gangnam",      37.4981, 127.0276),
    ("Jamsil",       37.5133, 127.1029),
    ("SeoulForest",  37.5445, 127.0400),
    ("Dongdaemun",   37.5715, 127.0090),
    ("COEX",         37.5112, 127.0592),
]

def fetch_at4(y: float, x: float, radius=1500, max_pages=3):
    headers = {"Authorization": f"KakaoAK {REST_KEY}"}
    out = []
    for page in range(1, max_pages+1):
        params = {
            "category_group_code": "AT4",  # 관광명소
            "y": y, "x": x, "radius": radius,
            "page": page, "size": 15
        }
        r = httpx.get(API, headers=headers, params=params, timeout=12)
        r.raise_for_status()
        docs = r.json().get("documents", [])
        out.extend(docs)
        if not docs or len(docs) < 15:
            break
        time.sleep(0.12)
    return out

def to_row(d: dict) -> dict:
    name = d.get("place_name")
    y = float(d.get("y")); x = float(d.get("x"))
    addr = d.get("road_address_name") or d.get("address_name")
    # district 추출(‘○○구’)
    district = None
    if addr:
        import re
        m = re.search(r"([가-힣A-Za-z\-]+구)", addr)
        if m: district = m.group(1)
    return {
        "source": "kakao",
        "ext_id": f"at4_{d.get('id')}",
        "name": name[:200] if name else "unknown",
        "category": "attraction",
        "lat": y, "lon": x,
        "district": district,
        "has_intl_card": 0,
        "has_multilang_menu": 0,
        "good_price_flag": 0,
    }

def main():
    upserts = []
    for label, lat, lon in SEEDS:
        docs = fetch_at4(lat, lon)
        rows = [to_row(d) for d in docs]
        upserts.extend(rows)
        print(f"[seed] {label}: +{len(rows)}")
    if not upserts:
        print("[warn] no attractions"); return
    with engine.begin() as conn:
        n = upsert_poi(conn, upserts)
        tot = conn.execute(text("SELECT COUNT(*) FROM poi WHERE category='attraction'")).scalar_one()
        print(f"[upsert] attractions affected={n}, total_attractions={tot}")

if __name__ == "__main__":
    main()