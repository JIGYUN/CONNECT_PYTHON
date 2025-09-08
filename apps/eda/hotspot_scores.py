.\.venv\Scripts\python.exe -m apps.eda.quick_eda_db# apps/eda/hotspot_scores.py
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from sqlalchemy import text

from apps.db.engine import engine
from apps.eda.plot_utils import use_korean_font

# ===== 공통 설정 =====
use_korean_font()
OUT = Path("charts")
OUT.mkdir(exist_ok=True)

# ===== 파라미터 =====
GRID_DEG = 0.01      # ~1.1km 격자
MIN_POI  = 15        # 그리드 내 최소 표본(노이즈 제거)
ALPHA    = 1.0       # FFS 베이지안 스무딩(α)
CAT_W = {"stay": 3.0, "venue": 3.0, "restaurant": 1.0, "cafe": 0.8, "shop": 0.6}

# ===== 유틸 =====
def grid_key(lat, lon, step=GRID_DEG):
    return (round(lat/step)*step, round(lon/step)*step)

def load_poi() -> pd.DataFrame:
    # noinspection SqlDialectInspection,SqlNoDataSourceInspection
    q = """
    SELECT id, name, category, lat, lon, district,
           COALESCE(has_intl_card,0)    AS has_intl_card,
           COALESCE(has_multilang_menu,0) AS has_multilang_menu,
           COALESCE(good_price_flag,0)  AS good_price_flag,
           source
    FROM poi
    WHERE lat IS NOT NULL AND lon IS NOT NULL
    """
    df = pd.read_sql(text(q), engine)
    df["category"] = df["category"].str.lower().fillna("restaurant")
    return df

def attach_labels(scores: pd.DataFrame, poi: pd.DataFrame) -> pd.DataFrame:
    """
    라벨을 좌표 대신 '가까운 관광명소 이름'으로 붙인다.
    관광명소가 없으면 그리드 좌표를 표시.
    """
    atr = poi[poi["category"] == "attraction"][["lat", "lon", "name"]].copy()
    if atr.empty:
        scores["label"] = scores.apply(
            lambda r: f"{r['grid_lat']:.3f},{r['grid_lon']:.3f}", axis=1
        )
        return scores

    a_lat = atr["lat"].values
    a_lon = atr["lon"].values
    names = atr["name"].values

    def nearest_name(lat, lon):
        dlat = np.radians(a_lat - lat)
        dlon = np.radians(a_lon - lon)
        a = np.sin(dlat/2)**2 + np.cos(np.radians(lat))*np.cos(np.radians(a_lat))*np.sin(dlon/2)**2
        dist = 6371000 * 2 * np.arcsin(np.sqrt(a))
        i = int(dist.argmin())
        return str(names[i])

    scores["label"] = scores.apply(lambda r: nearest_name(r["grid_lat"], r["grid_lon"]), axis=1)
    return scores

def compute_scores(poi: pd.DataFrame) -> pd.DataFrame:
    """
    그리드 단위로 THI/FFS/IPS 계산
    - THI: 카테고리 가중치 합(CAT_W)
    - FFS: (intl + mlang + good + α) / (3*poi_cnt + 3α)
    - IPS: THI * (1 - FFS)
    """
    if poi.empty:
        return pd.DataFrame()

    poi["w"] = poi["category"].map(CAT_W).fillna(0.5)
    poi["grid"] = poi.apply(lambda r: grid_key(r["lat"], r["lon"]), axis=1)

    g = poi.groupby("grid").agg(
        poi_cnt=("id", "count"),
        thi=("w", "sum"),
        intl=("has_intl_card", "sum"),
        mlang=("has_multilang_menu", "sum"),
        good=("good_price_flag", "sum"),
        district=("district", lambda s: s.mode().iloc[0] if not s.mode().empty else None),
    ).reset_index()

    # 최소 표본 필터
    g = g[g["poi_cnt"] >= MIN_POI].copy()

    # 스무딩된 FFS
    g["ffs"] = (g["intl"] + g["mlang"] + g["good"] + ALPHA) / (3.0 * g["poi_cnt"] + 3 * ALPHA)
    g["ffs"] = g["ffs"].clip(0, 1)

    g["ips"] = g["thi"] * (1.0 - g["ffs"])

    g["grid_lat"] = g["grid"].apply(lambda t: t[0])
    g["grid_lon"] = g["grid"].apply(lambda t: t[1])

    return g.sort_values("ips", ascending=False)

def save_table(df: pd.DataFrame, name: str, top=50):
    path = OUT / f"{name}.csv"
    df.head(top).to_csv(path, index=False, encoding="utf-8-sig")
    print(f"[csv] {path}")

def plot_top(df: pd.DataFrame, col: str, title: str, fname: str, top=15):
    topdf = df.head(top).copy()
    plt.figure()
    plt.bar(topdf["label"], topdf[col])
    plt.title(title)
    plt.xlabel("핫스팟(관광명소 인근)")
    plt.ylabel(col.upper())
    plt.xticks(rotation=20)
    plt.tight_layout()
    out = OUT / fname
    plt.savefig(out)
    print(f"[chart] {out}")

def main():
    poi = load_poi()
    if poi.empty:
        print("[warn] poi table empty"); return

    scores = compute_scores(poi)
    if scores.empty:
        print("[warn] no grid passed MIN_POI filter"); return

    scores = attach_labels(scores, poi)

    # 표/차트 저장
    save_table(scores[["label","grid_lat","grid_lon","district","poi_cnt","thi","ffs","ips"]],
               "hotspot_scores_grid_top50")

    plot_top(scores, "ips", "개입 우선순위 (IPS) Top 15", "ips_top15.png")
    plot_top(scores.sort_values("thi", ascending=False), "thi", "관광 밀집도 (THI) Top 15", "thi_top15.png")
    plot_top(scores.sort_values("ffs", ascending=False), "ffs", "친화 지수 (FFS) Top 15", "ffs_top15.png")

    # 구 단위 요약도 함께
    by_gu = scores.groupby("district").agg(
        grids=("label", "count"),
        poi=("poi_cnt", "sum"),
        thi=("thi", "sum"),
        ffs=("ffs", "mean"),
    ).reset_index().sort_values("thi", ascending=False)
    by_gu["ips"] = by_gu["thi"] * (1.0 - by_gu["ffs"])
    save_table(by_gu, "hotspot_scores_by_district")

    print("[done] hotspot_scores")

if __name__ == "__main__":
    main()