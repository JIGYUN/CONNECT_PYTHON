# scripts/ingest_goodprice_csv.py
from __future__ import annotations
import sys, os, time, re
import pandas as pd
from pathlib import Path
from dotenv import load_dotenv
import httpx

from apps.db.engine import engine
from apps.db.repo import upsert_poi

load_dotenv()
KAKAO_REST_KEY = os.getenv("KAKAO_REST_KEY")

def load_table(path: str) -> pd.DataFrame:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"File not found: {p}")
    ext = p.suffix.lower()
    if ext in [".xlsx", ".xls"]:
        return pd.read_excel(p)
    # CSV: 구분자/인코딩 유연 처리
    try:
        return pd.read_csv(p, sep=None, engine="python", encoding="utf-8-sig")
    except UnicodeDecodeError:
        return pd.read_csv(p, sep=None, engine="python", encoding="cp949")

def std_cols(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [str(c).strip().lower() for c in df.columns]
    return df

# 자주 쓰는 한글 컬럼명 매핑 후보
NAME_CANDS = ["name","상호","업소명","업체명","상호명","가게명","매장명"]
CAT_CANDS  = ["category","업종","업종명","음식종류","분류"]
LAT_CANDS  = ["lat","위도","y"]
LON_CANDS  = ["lon","경도","x"]
DIST_CANDS = ["district","구","행정구","시군구","구군","자치구"]
ADDR_CANDS = ["address","도로명주소","지번주소","주소","fulladdr","addr"]

def pick_col(df: pd.DataFrame, cands: list[str]) -> str|None:
    for c in cands:
        if c in df.columns: return c
    return None

def geocode_addr(addr: str) -> tuple[float|None, float|None]:
    if not (KAKAO_REST_KEY and addr): return (None, None)
    try:
        r = httpx.get(
            "https://dapi.kakao.com/v2/local/search/address.json",
            headers={"Authorization": f"KakaoAK {KAKAO_REST_KEY}"},
            params={"query": addr},
            timeout=10,
        )
        if r.status_code != 200:
            return (None, None)
        docs = r.json().get("documents", [])
        if not docs: return (None, None)
        y = float(docs[0]["y"]); x = float(docs[0]["x"])
        return (y, x)
    except Exception:
        return (None, None)

def norm_category(v: str|float|int) -> str:
    if pd.isna(v): return "restaurant"
    s = str(v).strip()
    alias = {"한식":"restaurant","중식":"restaurant","일식":"restaurant","양식":"restaurant",
             "카페":"cafe","커피":"cafe","숙박":"stay","호텔":"stay","모텔":"stay"}
    return alias.get(s, "restaurant" if s=="" else s)

def main():
    csv_path = sys.argv[1] if len(sys.argv) > 1 else "data/goodprice.csv"
    df = load_table(csv_path)
    df = std_cols(df)

    name_col = pick_col(df, NAME_CANDS)
    cat_col  = pick_col(df, CAT_CANDS)
    lat_col  = pick_col(df, LAT_CANDS)
    lon_col  = pick_col(df, LON_CANDS)
    dist_col = pick_col(df, DIST_CANDS)
    addr_col = pick_col(df, ADDR_CANDS)

    print("[preview] columns:", list(df.columns)[:15])
    print(f"[mapping] name={name_col}, category={cat_col}, lat={lat_col}, lon={lon_col}, district={dist_col}, address={addr_col}")

    if not name_col:
        raise RuntimeError("상호/업소명 컬럼을 찾지 못했습니다. CSV 컬럼명 확인 가능?")

    # 좌표가 없고 주소가 있으면, 최대 200건 지오코딩 시도
    need_geocode = (not lat_col or not lon_col) and addr_col and KAKAO_REST_KEY
    if need_geocode:
        lat, lon = [], []
        for i, addr in enumerate(df[addr_col].astype(str).tolist()):
            y, x = geocode_addr(addr)
            lat.append(y); lon.append(x)
            if i % 20 == 0: print(f"  geocoding {i}/{len(df)} ...")
            time.sleep(0.1)  # rate-limit 보호
        df["__lat__"] = lat; df["__lon__"] = lon
        lat_col, lon_col = "__lat__", "__lon__"

    # district 없으면 주소에서 'OO구' 추출 시도
    if not dist_col and addr_col:
        df["__district__"] = df[addr_col].astype(str).str.extract(r"([가-힣A-Za-z\-]+구)", expand=False)
        dist_col = "__district__"

    rows = []
    for _, r in df.iterrows():
        try:
            name = str(r[name_col]).strip()
            if not name: continue
            cat  = norm_category(r[cat_col]) if cat_col else "restaurant"
            district = None
            if dist_col:
                v = str(r[dist_col]).strip()
                district = v if v else None
            lat = float(r[lat_col]) if lat_col and str(r[lat_col]).strip() != "" else None
            lon = float(r[lon_col]) if lon_col and str(r[lon_col]).strip() != "" else None
            if lat is None or lon is None:
                # 좌표가 끝내 없으면 스킵
                continue
            ext = f"gp_{name}_{district or ''}"
            rows.append({
                "source":"goodprice",
                "ext_id": ext[:120],
                "name": name[:200],
                "category": cat,
                "lat": lat, "lon": lon,
                "district": district,
                "has_intl_card": 1,       # 가점 가정
                "has_multilang_menu": 0,
                "good_price_flag": 1,
            })
        except Exception:
            continue

    if not rows:
        print("[warn] 적재할 행이 없습니다. 컬럼 매핑/좌표/주소를 확인하세요.")
        return

    from sqlalchemy import text
    with engine.begin() as conn:
        n = upsert_poi(conn, rows)
        total = conn.execute(text("SELECT COUNT(*) FROM poi WHERE source='goodprice'")).scalar_one()
        print(f"[goodprice upsert] affected={n}, total_goodprice={total}")

if __name__ == "__main__":
    main()