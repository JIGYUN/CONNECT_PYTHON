

# apps/eda/map_viz.py
from pathlib import Path
import math
import folium
from folium.plugins import MarkerCluster, HeatMap
import pandas as pd
from sqlalchemy import text
from apps.db.engine import engine

color_map = {
    "stay":"purple","venue":"darkred","restaurant":"blue","cafe":"green","shop":"orange",
    "attraction":"red"   # ← 추가
}

OUT = Path("charts"); OUT.mkdir(exist_ok=True)

# 가중치(관광 핫스팟 지수용)
CAT_W = {"stay": 3.0, "venue": 3.0, "restaurant": 1.0, "cafe": 0.8, "shop": 0.6}

def grid_key(lat, lon, step=0.01):
    return (round(lat/step)*step, round(lon/step)*step)

def load_poi() -> pd.DataFrame:
    q = """
    SELECT id, name, category, lat, lon, district, source,
           COALESCE(has_intl_card,0) AS has_intl_card,
           COALESCE(has_multilang_menu,0) AS has_multilang_menu,
           COALESCE(good_price_flag,0) AS good_price_flag
    FROM poi
    WHERE lat IS NOT NULL AND lon IS NOT NULL
    """
    df = pd.read_sql(text(q), engine)
    df["category"] = df["category"].str.lower().fillna("restaurant")
    return df

def make_poi_map(df: pd.DataFrame):
    if df.empty:
        print("[warn] no POI to plot"); return
    # 중심점: 서울 시청 근처(데이터에 맞게 평균으로 바꿔도 됨)
    center = [df["lat"].mean(), df["lon"].mean()] if len(df) > 0 else [37.5665,126.9780]
    m = folium.Map(location=center, zoom_start=12, tiles="CartoDB positron")

    # 레이어 그룹
    all_fg = folium.FeatureGroup(name="All POIs", show=True)
    good_fg = folium.FeatureGroup(name="GoodPrice (착한업소)", show=True)
    intl_fg = folium.FeatureGroup(name="Intl/MultiLang", show=False)
    kakao_fg = folium.FeatureGroup(name="Source: Kakao", show=False)
    mois_fg  = folium.FeatureGroup(name="Source: MOIS/Goodprice", show=False)

    # 클러스터
    cluster_all = MarkerCluster(name="All Cluster").add_to(all_fg)
    cluster_good = MarkerCluster(name="GoodPrice Cluster").add_to(good_fg)

    # 마커 색상(카테고리)
    color_map = {
        "stay": "purple", "venue": "darkred",
        "restaurant": "blue", "cafe": "green", "shop":"orange"
    }

    for _, r in df.iterrows():
        color = color_map.get(r["category"], "gray")
        popup = folium.Popup(
            f"<b>{r['name']}</b><br>"
            f"category: {r['category']}<br>"
            f"district: {r['district'] or '-'}<br>"
            f"source: {r['source']}<br>"
            f"intl_card: {r['has_intl_card']} / multilang: {r['has_multilang_menu']} / goodprice: {r['good_price_flag']}",
            max_width=300
        )
        marker = folium.CircleMarker(
            location=[r["lat"], r["lon"]],
            radius=4,
            color=color,
            fill=True,
            fill_opacity=0.8,
        )
        marker.add_child(popup)

        # 전체
        marker.add_to(cluster_all)
        # 착한업소
        if r["good_price_flag"] == 1:
            folium.CircleMarker(
                location=[r["lat"], r["lon"]],
                radius=5, color="red", fill=True, fill_opacity=0.9
            ).add_child(folium.Popup(f"GOODPRICE: {r['name']}")).add_to(cluster_good)
        # 국제카드/다국어
        if r["has_intl_card"] == 1 or r["has_multilang_menu"] == 1:
            folium.CircleMarker(
                location=[r["lat"], r["lon"]],
                radius=4, color="darkgreen", fill=True, fill_opacity=0.8
            ).add_child(folium.Popup(f"Friendly: {r['name']}")).add_to(intl_fg)
        # 소스별
        if str(r["source"]).lower() == "kakao":
            folium.CircleMarker(
                location=[r["lat"], r["lon"]],
                radius=3, color="black", fill=True, fill_opacity=0.7
            ).add_to(kakao_fg)
        if str(r["source"]).lower() in ("mois","goodprice"):
            folium.CircleMarker(
                location=[r["lat"], r["lon"]],
                radius=3, color="red", fill=True, fill_opacity=0.7
            ).add_to(mois_fg)

    all_fg.add_to(m); good_fg.add_to(m); intl_fg.add_to(m); kakao_fg.add_to(m); mois_fg.add_to(m)

    # 핫스팟 히트맵(가중치 적용)
    df["w"] = df["category"].map(CAT_W).fillna(0.5)
    heat_points = df[["lat","lon","w"]].values.tolist()
    HeatMap(heat_points, name="Hotspot Heat (THI)", radius=14, blur=22, min_opacity=0.25).add_to(m)

    folium.LayerControl(collapsed=False).add_to(m)
    out = OUT / "kpop_poi_map.html"
    m.save(str(out))
    print(f"[map] {out}")

def make_ips_heatmap(df: pd.DataFrame):
    if df.empty:
        return
    # 그리드 집계(FFS/THI/IPS)
    df["w"] = df["category"].map(CAT_W).fillna(0.5)
    df["grid"] = df.apply(lambda r: grid_key(r["lat"], r["lon"], step=0.01), axis=1)
    g = df.groupby("grid").agg(
        thi=("w","sum"),
        poi_cnt=("id","count"),
        intl=("has_intl_card","sum"),
        mlang=("has_multilang_menu","sum"),
        good=("good_price_flag","sum"),
    ).reset_index()
    g["ffs"] = (g["intl"] + g["mlang"] + g["good"]) / (3.0 * g["poi_cnt"])
    g["ffs"] = g["ffs"].fillna(0).clip(0,1)
    g["ips"] = g["thi"] * (1.0 - g["ffs"])
    g["lat"] = g["grid"].apply(lambda t: t[0])
    g["lon"] = g["grid"].apply(lambda t: t[1])

    center = [g["lat"].mean(), g["lon"].mean()] if len(g) else [37.5665,126.9780]
    m = folium.Map(location=center, zoom_start=12, tiles="CartoDB positron")
    # IPS 히트맵
    heat = g[["lat","lon","ips"]].values.tolist()
    HeatMap(heat, name="Intervention Priority (IPS)", radius=20, blur=28, min_opacity=0.25).add_to(m)

    # Top 그리드에 표시
    top = g.sort_values("ips", ascending=False).head(20)
    for _, r in top.iterrows():
        folium.CircleMarker(
            location=[r["lat"], r["lon"]], radius=6, color="red", fill=True, fill_opacity=0.9
        ).add_child(folium.Popup(
            f"IPS: {r['ips']:.2f}<br>THI: {r['thi']:.1f} / FFS: {r['ffs']:.2f}<br>POIs: {r['poi_cnt']}"
        )).add_to(m)

    folium.LayerControl(collapsed=False).add_to(m)
    out = OUT / "kpop_ips_map.html"
    m.save(str(out))
    print(f"[map] {out}")

def main():
    df = load_poi()
    if df.empty:
        print("[warn] poi table empty"); return
    make_poi_map(df)
    make_ips_heatmap(df)
    print("[done] map viz complete.")

if __name__ == "__main__":
    main()