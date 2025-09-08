# apps/eda/attraction_hotspots.py
from pathlib import Path
from apps.eda.plot_utils import use_korean_font
use_korean_font()

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from sqlalchemy import text
from apps.db.engine import engine

OUT = Path("charts"); OUT.mkdir(exist_ok=True)

RADIUS_M = 500  # 관광명소 반경 500m
CAT_W = {"stay": 3.0, "restaurant": 1.0, "cafe": 0.8}

def haversine(lat1, lon1, lat2, lon2):
    R = 6371000.0
    dlat = np.radians(lat2 - lat1)
    dlon = np.radians(lon2 - lon1)
    a = np.sin(dlat/2)**2 + np.cos(np.radians(lat1))*np.cos(np.radians(lat2))*np.sin(dlon/2)**2
    return 2*R*np.arcsin(np.sqrt(a))

def load_poi():
    q = """
    SELECT id, name, category, lat, lon, district,
           COALESCE(has_intl_card,0) AS has_intl_card,
           COALESCE(has_multilang_menu,0) AS has_multilang_menu,
           COALESCE(good_price_flag,0) AS good_price_flag,
           source
    FROM poi
    WHERE lat IS NOT NULL AND lon IS NOT NULL
    """
    return pd.read_sql(text(q), engine)

def main():
    df = load_poi()
    if df.empty:
        print("[warn] empty poi"); return

    attr = df[df["category"]=="attraction"].copy()
    sup  = df[df["category"].isin(["restaurant","cafe","stay"])].copy()
    if attr.empty:
        print("[warn] no attractions"); return

    # numpy 벡터 연산으로 거리 계산
    results = []
    latA = attr["lat"].values; lonA = attr["lon"].values
    for i, (aid, aname, adist, alat, alon) in enumerate(attr[["id","name","district","lat","lon"]].itertuples(index=False, name=None)):
        d = haversine(alat, alon, sup["lat"].values, sup["lon"].values)
        mask = d <= RADIUS_M
        near = sup[mask].copy()
        if near.empty:
            supp_score = 0; good = intl = mlang = 0
        else:
            near["w"] = near["category"].map(CAT_W).fillna(0.5)
            supp_score = near["w"].sum()
            good = near["good_price_flag"].sum()
            intl = near["has_intl_card"].sum()
            mlang = near["has_multilang_menu"].sum()
        poi_cnt = int(mask.sum())
        ffs = (good + intl + mlang) / (3.0*poi_cnt) if poi_cnt>0 else 0.0
        ips = supp_score * (1.0 - ffs)

        results.append({
            "attr_id": aid, "attraction": aname, "district": adist,
            "poi_cnt_500m": poi_cnt,
            "supp_score": supp_score,
            "good_cnt": int(good), "intl_cnt": int(intl), "mlang_cnt": int(mlang),
            "ffs": round(ffs,3), "ips": round(ips,3),
            "lat": alat, "lon": alon
        })

    out = pd.DataFrame(results).sort_values(["ips","supp_score"], ascending=False)
    out.to_csv(OUT/"attraction_hotspots_top50.csv", index=False, encoding="utf-8-sig")
    print(f"[saved] {OUT/'attraction_hotspots_top50.csv'} ({len(out)} rows)")

    top = out.head(15)
    plt.figure()
    plt.barh(top["attraction"], top["ips"])
    plt.gca().invert_yaxis()
    plt.xlabel("IPS (Intervention Priority)"); plt.title("Attractions IPS Top 15 (r=500m)")
    plt.tight_layout(); plt.savefig(OUT/"attraction_ips_top15.png")
    print(f"[chart] {OUT/'attraction_ips_top15.png'}")

if __name__ == "__main__":
    main()