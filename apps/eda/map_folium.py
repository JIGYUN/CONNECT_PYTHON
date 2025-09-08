import folium
from folium.plugins import MarkerCluster

def build_map(df, lat_col="lat", lng_col="lng"):
    if df.empty:
        return folium.Map(location=[37.5665, 126.9780], zoom_start=11)  # 서울 기본
    m = folium.Map(location=[df[lat_col].mean(), df[lng_col].mean()], zoom_start=12)
    cl = MarkerCluster().add_to(m)

    def popup_html(r):
        parts = [
            f"<b>{r.get('name','')}</b>",
            f"{r.get('road_addr','') or ''}",
            f"{r.get('si','') or ''} {r.get('gu','') or ''} {r.get('dong','') or ''}",
            f"프로그램: {r.get('program','')} / 회차: {r.get('episode','') or ''}",
        ]
        if r.get("phone"): parts.append(f"전화: {r.get('phone')}")
        if r.get("source_link"): parts.append(f"<a href='{r.get('source_link')}' target='_blank'>출처 링크</a>")
        return "<br/>".join([p for p in parts if p])

    for _, r in df.dropna(subset=[lat_col, lng_col]).iterrows():
        folium.Marker(
            location=[r[lat_col], r[lng_col]],
            popup=folium.Popup(popup_html(r), max_width=300),
            tooltip=r.get("name", "")
        ).add_to(cl)
    return m
