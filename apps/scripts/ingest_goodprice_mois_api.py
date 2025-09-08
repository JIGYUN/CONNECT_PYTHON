# scripts/ingest_goodprice_mois_api.py
from __future__ import annotations

import os
import re
import time
from typing import Optional, Tuple, List, Dict

import httpx
from dotenv import load_dotenv
from sqlalchemy import text

from apps.db.engine import engine
from apps.db.repo import upsert_poi

# ------------------------------------------------------------
# 환경 변수 (.env)
# ------------------------------------------------------------
load_dotenv()

# ODCloud (행안부 착한가격업소) — .env에서 교체 가능
API_URL: str = os.getenv(
    "MOIS_API_URL",
    # 예시: 2023-04-28 스냅샷 UDDI (포털에서 최신 UDDI로 바꿔도 됨)
    "https://api.odcloud.kr/api/3045247/v1/uddi:00389e44-9981-41c5-81b9-c31008cd0210",
)
# ⚠️ 반드시 "일반 인증키(Decoding)" 값을 그대로 넣으세요 (이중 인코딩 금지)
SERVICE_KEY: Optional[str] = os.getenv("MOIS_SERVICE_KEY")
PER_PAGE: int = int(os.getenv("MOIS_PER_PAGE", "1000"))

# 선택 필터 (데이터셋의 실제 컬럼명/값일 때만 사용)
COND_FIELD: Optional[str] = os.getenv("MOIS_COND_FIELD")  # 예: SGG_NM
COND_VALUE: Optional[str] = os.getenv("MOIS_COND_VALUE")  # 예: 강남구

# Kakao 지오코딩 (좌표 없는 행 보강용 — 선택)
KAKAO_REST_KEY: Optional[str] = os.getenv("KAKAO_REST_KEY")
GEOCODE_LIMIT: int = int(os.getenv("MOIS_GEOCODE_LIMIT", "300"))  # 1회 최대 지오코딩 수

# ------------------------------------------------------------
# 유틸
# ------------------------------------------------------------
def pick(row: dict, *names: str, default=None):
    for n in names:
        if n in row and str(row[n]).strip() != "":
            return row[n]
    return default

def to_float(v) -> Optional[float]:
    try:
        if v is None:
            return None
        s = str(v).strip()
        if s == "":
            return None
        return float(s)
    except Exception:
        return None

def extract_district(addr: Optional[str]) -> Optional[str]:
    if not addr:
        return None
    m = re.search(r"([가-힣A-Za-z\-]+구)", addr)
    return m.group(1) if m else None

def geocode_addr(addr: str) -> Tuple[Optional[float], Optional[float]]:
    """카카오 주소검색 → (lat, lon)"""
    if not (KAKAO_REST_KEY and addr):
        return (None, None)
    try:
        r = httpx.get(
            "https://dapi.kakao.com/v2/local/search/address.json",
            headers={"Authorization": f"KakaoAK {KAKAO_REST_KEY}"},
            params={"query": addr},
            timeout=12,
        )
        if r.status_code != 200:
            return (None, None)
        docs = r.json().get("documents", [])
        if not docs:
            return (None, None)
        y = float(docs[0]["y"]); x = float(docs[0]["x"])  # y=lat, x=lon
        return (y, x)
    except Exception:
        return (None, None)

# ------------------------------------------------------------
# ODCloud 호출
# ------------------------------------------------------------
def fetch_page(page: int):
    if not SERVICE_KEY:
        raise RuntimeError("MOIS_SERVICE_KEY 가 .env에 설정되어야 합니다. (일반/Decoding 키 그대로)")

    params = {"serviceKey": SERVICE_KEY, "page": page, "perPage": PER_PAGE}
    if COND_FIELD and COND_VALUE:
        params[f"cond[{COND_FIELD}::EQ]"] = COND_VALUE

    r = httpx.get(API_URL, params=params, timeout=25)
    if r.status_code != 200:
        print("[ODCLOUD ERROR]", r.status_code, r.text[:300])
        r.raise_for_status()
    j = r.json()
    rows = j.get("data") or j.get("records") or []
    return rows

# ------------------------------------------------------------
# 정규화
# ------------------------------------------------------------
NAME_CANDS = ["업소명", "상호", "상호명", "업체명", "가게명", "매장명", "NAME", "name"]
ADDR_CANDS = ["주소", "도로명주소", "지번주소", "소재지도로명주소", "소재지지번주소", "address", "ADDR"]
SGG_CANDS  = ["시군구명", "시군구", "SGG_NM", "자치구", "구"]
LAT_CANDS  = ["위도", "Y", "lat", "LAT"]
LON_CANDS  = ["경도", "X", "lon", "LON"]
CAT_CANDS  = ["업종", "업종구분", "업태명", "업종명", "category", "분류", "음식종류"]

CAT_ALIAS = {
    "카페": "cafe", "커피": "cafe", "카페/디저트": "cafe",
    "숙박": "stay", "호텔": "stay", "모텔": "stay",
    "한식": "restaurant", "중식": "restaurant", "일식": "restaurant",
    "양식": "restaurant", "분식": "restaurant", "패스트푸드": "restaurant",
}

def normalize(row: dict, gc_ctx: Dict[str, int]) -> Optional[dict]:
    name = pick(row, *NAME_CANDS)
    if not name:
        return None

    addr = pick(row, *ADDR_CANDS)
    sgg  = pick(row, *SGG_CANDS) or extract_district(addr)
    lat  = to_float(pick(row, *LAT_CANDS))
    lon  = to_float(pick(row, *LON_CANDS))
    cat  = str(pick(row, *CAT_CANDS, default="restaurant")).strip()

    # 좌표 없으면 지오코딩 (쿼터 보호)
    if (lat is None or lon is None) and addr and KAKAO_REST_KEY and gc_ctx["cnt"] < GEOCODE_LIMIT:
        y, x = geocode_addr(addr)
        if y and x:
            lat, lon = y, x
            gc_ctx["cnt"] += 1
            time.sleep(0.12)

    if lat is None or lon is None:
        return None

    cat_std = CAT_ALIAS.get(cat, "restaurant")

    return {
        "source": "mois",
        "ext_id": f"mois_{name}_{sgg or ''}"[:120],
        "name": str(name)[:200],
        "category": cat_std,
        "lat": lat,
        "lon": lon,
        "district": sgg,
        "has_intl_card": 1,
        "has_multilang_menu": 0,
        "good_price_flag": 1,
    }

# ------------------------------------------------------------
# 메인
# ------------------------------------------------------------
def main():
    page = 1
    gc_ctx = {"cnt": 0}
    upserts: List[dict] = []

    while True:
        rows = fetch_page(page)
        if not rows:
            break

        for r in rows:
            doc = normalize(r, gc_ctx)
            if doc:
                upserts.append(doc)

        print(f"[fetch] page={page:>3}, rows={len(rows)}, collected={len(upserts)}, geocoded={gc_ctx['cnt']}")
        if len(rows) < PER_PAGE:
            break
        page += 1
        time.sleep(0.2)

    if not upserts:
        print("[warn] nothing to upsert.")
        return

    with engine.begin() as conn:
        n = upsert_poi(conn, upserts)
        tot = conn.execute(text("SELECT COUNT(*) FROM poi WHERE source='mois'")).scalar_one()
        print(f"[upsert] affected={n}, poi(source='mois') total={tot}")

if __name__ == "__main__":
    main()